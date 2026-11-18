from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from ..database import connect
from ..models import KnowledgeEntry
from ..security import require_internal_token

router = APIRouter(prefix="/api/v1/knowledge/blue-force", tags=["knowledge"])


def row_to_entry(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "platformType": row["platform_type"],
        "lat": row["lat"],
        "lon": row["lon"],
        "altM": row["alt_m"],
        "side": row["side"],
        "sensors": row["sensors"],
        "weapons": row["weapons"],
        "region": row["region"],
        "notes": row["notes"],
        "createdAt": row["created_at"],
    }


@router.get("")
def list_entries(
    region: str | None = Query(default=None, max_length=200),
    platform_type: str | None = Query(default=None, max_length=100),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float | None = Query(default=None, gt=0, le=20_000),
    owner_id: str = Depends(require_internal_token),
) -> list[dict[str, Any]]:
    clauses: list[str] = ["owner_id=?"]
    values: list[Any] = [owner_id]
    if region:
        clauses.append("region LIKE ?")
        values.append(f"%{region}%")
    if platform_type:
        clauses.append("platform_type LIKE ?")
        values.append(f"%{platform_type}%")
    sql = "SELECT * FROM kb_blue_force" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY created_at DESC"
    with connect() as connection:
        rows = connection.execute(sql, values).fetchall()
    entries = [row_to_entry(row) for row in rows]
    if lat is not None and lon is not None and radius_km is not None:
        entries = [
            entry for entry in entries
            if math.hypot((entry["lat"] - lat) * 111.32, (entry["lon"] - lon) * 111.32 * math.cos(math.radians(lat))) <= radius_km
        ]
    return entries


@router.post("", status_code=201)
def add_entry(entry: KnowledgeEntry, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    columns = ("owner_id", "name", "platform_type", "lat", "lon", "alt_m", "side", "sensors", "weapons", "region", "notes")
    values = entry.model_dump()
    db_values = (owner_id, values["name"], values["platform_type"], values["lat"], values["lon"], values["alt_m"], values["side"], values["sensors"], values["weapons"], values["region"], values["notes"])
    with connect() as connection:
        cursor = connection.execute(f"INSERT INTO kb_blue_force({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", db_values)
        row = connection.execute("SELECT * FROM kb_blue_force WHERE id=?", (cursor.lastrowid,)).fetchone()
    assert row is not None
    return row_to_entry(row)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: int, owner_id: str = Depends(require_internal_token)) -> None:
    with connect() as connection:
        cursor = connection.execute("DELETE FROM kb_blue_force WHERE id=? AND owner_id=?", (entry_id, owner_id))
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="knowledge entry not found")
