"""AG-UI projections. Read legacy JSON blobs as data, never deserialize JS constructors."""

import json
import sqlite3
from contextlib import closing

from .protocol import approval, replay, uid
from .storage import dump, now, scoped


def read_only(file):
    return closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True))


def legacy(project):
    base = scoped(project.settings.root, ".b4")
    index = scoped(base, "threads.sqlite")
    checkpoints = scoped(base, "checkpoints.sqlite")
    if not index.is_file() or not checkpoints.is_file():
        return None
    with read_only(index) as db:
        row = db.execute(
            "SELECT metadata,status FROM threads WHERE thread_id=?", (project.thread,)
        ).fetchone()
    if not row:
        return None
    meta = json.loads(row[0])
    if (
        meta.get("b4:access", {}).get("ownerId") != project.principal
        or meta.get("route") != "/afsim#agent"
    ):
        return None
    with read_only(checkpoints) as db:
        found = db.execute(
            """SELECT checkpoint_id,checkpoint FROM checkpoints
            WHERE thread_id=? AND checkpoint_ns='' ORDER BY checkpoint_id DESC LIMIT 1""",
            (project.thread,),
        ).fetchone()
        if not found:
            return [], [], None
        values = json.loads(found[1])["channel_values"]
        writes = db.execute(
            """SELECT value FROM writes WHERE thread_id=? AND checkpoint_ns=''
            AND checkpoint_id=? AND channel='__interrupt__'""",
            (project.thread, found[0]),
        ).fetchall()
    messages = []
    for item in values.get("messages", []):
        fields = item.get("kwargs", item)
        role = item.get("role")
        if isinstance(item.get("id"), list):
            role = {
                "HumanMessage": "user",
                "AIMessage": "assistant",
                "AIMessageChunk": "assistant",
                "ToolMessage": "tool",
            }.get(item["id"][-1])
        if role not in ("user", "assistant", "tool"):
            continue
        msg = dict(id=fields.get("id") or uid(), role=role, content=fields.get("content") or "")
        if role == "assistant":
            msg["tool_calls"] = [
                dict(name=c["name"], args=c["args"], id=c["id"]) for c in fields.get("tool_calls", [])
            ]
        if role == "tool":
            msg.update(
                name=fields.get("name", "tool"),
                tool_call_id=fields["tool_call_id"],
                status=fields.get("status", "success"),
                step=fields.get("additional_kwargs", {}).get("b4_step"),
            )
        messages.append(msg)
    pending = []
    if row[1] == "interrupted" and messages:
        for (blob,) in writes:
            value = json.loads(blob)
            for envelope in value if isinstance(value, list) else [value]:
                park = envelope["value"]
                for call in messages[-1].get("tool_calls", []):
                    if call["name"] == "runScenario" and park.get("toolCallId") == call["id"]:
                        pending.append(approval(call, park["interruptId"]))
    return messages, pending, values.get("project")


class History:
    def __init__(self, settings):
        self.db = sqlite3.connect(settings.db / "events.sqlite")
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS threads (
                key TEXT PRIMARY KEY, created TEXT, updated TEXT, messages TEXT, pending TEXT,
                response TEXT, legacy INTEGER);
            CREATE TABLE IF NOT EXISTS turns (key TEXT, events TEXT);
            CREATE INDEX IF NOT EXISTS turns_key ON turns(key);
        """)

    def get(self, project, create=False):
        row = self.db.execute("SELECT * FROM threads WHERE key=?", (project.key,)).fetchone()
        if row is None:
            if project.settings.tombstone(project.thread).exists():
                return None
            old = legacy(project)
            snapshot = project.read()
            if old is None and not snapshot and not create:
                return None
            messages, pending, saved = old or ([], [], None)
            if not snapshot and saved and saved.get("projectId") == project.thread:
                project.save(saved)
            row = (project.key, now(), now(), dump(messages), dump(pending), "null", int(bool(messages)))
            with self.db:
                self.db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?)", row)
                if messages:
                    self.db.execute(
                        "INSERT INTO turns VALUES (?,?)",
                        (project.key, dump(replay(project.thread, messages, pending))),
                    )
        return dict(
            created_at=row[1],
            updated_at=row[2],
            messages=json.loads(row[3]),
            pending=json.loads(row[4]),
            response=json.loads(row[5]),
            legacy=bool(row[6]),
        )

    def finish(self, project, state, events):
        with self.db:
            self.db.execute(
                """UPDATE threads SET updated=?, messages=?,pending=?,response=?,legacy=? WHERE key=?""",
                (
                    now(),
                    dump(state["messages"]),
                    dump(state["pending"]),
                    dump(state["response"]),
                    int(state["legacy"]),
                    project.key,
                ),
            )
            self.db.execute("INSERT INTO turns VALUES (?,?)", (project.key, dump(events)))

    def events(self, project):
        rows = self.db.execute("SELECT events FROM turns WHERE key=? ORDER BY rowid", (project.key,))
        return [e for row in rows for e in json.loads(row[0])]

    def delete(self, project):
        # The existing local UI explicitly selected permanent removal and
        # wrote its deletion journal. Never remove a different legacy owner.
        index = scoped(project.settings.root, ".b4", "threads.sqlite")
        old = scoped(project.settings.root, ".b4", "checkpoints.sqlite")
        if index.is_file() and old.is_file():
            with closing(sqlite3.connect(index)) as db:
                db.execute("ATTACH DATABASE ? AS old", (str(old),))
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    key = (project.thread,)
                    row = db.execute("SELECT metadata FROM threads WHERE thread_id=?", key).fetchone()
                    meta = json.loads(row[0]) if row else {}
                    if (
                        meta.get("b4:access", {}).get("ownerId") == project.principal
                        and meta.get("route") == "/afsim#agent"
                    ):
                        db.execute("DELETE FROM old.writes WHERE thread_id=?", key)
                        db.execute("DELETE FROM old.checkpoints WHERE thread_id=?", key)
                        db.execute("DELETE FROM threads WHERE thread_id=?", key)
        with self.db:
            self.db.execute("DELETE FROM threads WHERE key=?", (project.key,))
            self.db.execute("DELETE FROM turns WHERE key=?", (project.key,))
