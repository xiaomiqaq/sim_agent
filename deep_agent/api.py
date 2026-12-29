"""Single-process, same-origin FastAPI service for the Planner workbench."""

import asyncio
import hmac
import json
import re
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, Field

from .authoring import PREFIX, load_sources
from .conversation import stream, validate_resume
from .history import History
from .mcp_config import settings_router
from .protocol import uid
from .simulation import read_run_log
from .storage import Project, Settings, scoped, validate_id

CAPABILITIES = {
    "humanInTheLoop": {
        "approveWithEdits": False,
        "interrupts": True,
        "supported": True,
        "approvals": True,
    },
    "multimodal": {
        "input": {"audio": False, "file": False, "image": True, "pdf": True, "video": False},
        "output": {"audio": False, "image": False},
    },
    "output": {"structuredOutput": True},
    "reasoning": {"supported": False},
    "state": {"deltas": False, "persistentState": True, "snapshots": False},
    "tools": {"clientProvided": False, "parallelCalls": True, "supported": True},
    "transport": {"httpBinary": False, "streaming": True},
}


class RunInput(BaseModel):
    threadId: str
    runId: str = Field(min_length=1, max_length=200)
    messages: list[dict] = []
    resume: list[dict] = []
    forwardedProps: dict = {}


def create_app(settings=None):
    settings = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app):
        settings.db.mkdir(parents=True, exist_ok=True)
        app.state.active = {}
        app.state.history = History(settings)
        try:
            async with AsyncSqliteSaver.from_conn_string(str(settings.db / "graph.sqlite")) as saver:
                await saver.setup()
                app.state.saver = saver
                try:
                    yield
                finally:
                    tasks = list(app.state.active.values())
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            app.state.history.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
    app.include_router(settings_router(settings))
    service = app.state

    def principal(request: Request):
        expected = settings.get("B4_INTERNAL_TOKEN")
        if not expected:
            return "local"
        visitor = request.headers.get("x-b4-visitor", "")
        token = request.headers.get("x-internal-token", "")
        if not hmac.compare_digest(token.encode(), expected.encode()) or not re.fullmatch(
            r"v-[\w-]{8,64}", visitor, re.ASCII
        ):
            raise HTTPException(401, "unauthorized")
        return visitor

    def project_for(thread, owner):
        try:
            return Project(settings, owner, validate_id(thread))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    async def existing(thread: str, owner=Depends(principal)):
        project = project_for(thread, owner)
        state = service.history.get(project)
        if not state:
            raise HTTPException(404, "thread not found")
        return project, state

    def status(project, state):
        if project.key in service.active:
            return "busy"
        return "interrupted" if state["pending"] else "idle"

    @app.get("/healthz")
    @app.get("/readyz")
    async def health():
        return {"ok": True, "runtime": "python-deepagents"}

    @app.get("/threads/__afsim_delete_guard__")
    async def guard(owner=Depends(principal)):
        if owner != "local":
            raise HTTPException(403)
        return JSONResponse(settings.guard(), status_code=404)

    @app.get("/threads/{thread}")
    async def thread_info(context=Depends(existing)):
        project, state = context
        return dict(
            thread_id=project.thread,
            status=status(project, state),
            created_at=state["created_at"],
            updated_at=state["updated_at"],
            metadata={"route": "/afsim#agent"},
        )

    @app.get("/threads/{thread}/state")
    async def checkpoint(context=Depends(existing)):
        project, state = context
        return dict(
            values={"messages": state["messages"], "project": project.read()},
            next=["__interrupt__"] if state["pending"] else [],
            created_at=state["updated_at"],
        )

    @app.get("/threads/{thread}/events")
    async def events(context=Depends(existing)):
        project, state = context
        return dict(
            threadId=project.thread,
            status=status(project, state),
            events=service.history.events(project),
            warnings=[],
            truncated=False,
        )

    @app.get("/threads/{thread}/pending_interrupts")
    async def parked(context=Depends(existing)):
        return {"interrupts": context[1]["pending"]}

    @app.get("/threads/{thread}/scenarios/{scenario_id}/files")
    async def scenario_files(scenario_id: str, context=Depends(existing)):
        project, _ = context
        try:
            ident = validate_id(scenario_id)
            if not ident.startswith(PREFIX):
                raise HTTPException(404, "仅支持查看 WSF 源码版本")
            files = load_sources(project, ident)
            manifest = json.loads(
                scoped(project.file("scenarios", ident), "source.json").read_text("utf8")
            )
            return {
                "scenarioId": ident,
                "files": files,
                "check": manifest.get("check"),
                "sceneRef": manifest.get("sceneRef"),
                "planPath": manifest.get("planPath"),
                "inputSha256": manifest.get("inputSha256"),
                "endTimeSeconds": manifest.get("endTimeSeconds"),
            }
        except HTTPException:
            raise
        except FileNotFoundError as exc:
            raise HTTPException(404, "未找到该场景版本") from exc
        except (ValueError, OSError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/threads/{thread}/runs/{run_id}/logs")
    async def run_logs(
        run_id: str,
        stream: str = "stdout",
        offset: int = 0,
        limit: int = 120,
        context=Depends(existing),
    ):
        project, _ = context
        try:
            return read_run_log(project, run_id, stream=stream, offset=offset, limit=limit)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/threads/{thread}/cancel")
    async def cancel(context=Depends(existing)):
        task = service.active.get(context[0].key)
        if task:
            task.cancel()
        return {"ok": True}

    @app.delete("/threads/{thread}")
    async def delete(context=Depends(existing)):
        project, _ = context
        if project.principal != "local" or not settings.tombstone(project.thread).is_file():
            raise HTTPException(403, "请通过本机工程删除入口执行清理")
        journal = json.loads(settings.tombstone(project.thread).read_text("utf8"))
        if journal.get("version") != 1 or journal.get("threadId") != project.thread:
            raise HTTPException(403, "删除记录与工程不匹配")
        if project.key in service.active:
            raise HTTPException(409, "工程正在运行")
        await service.saver.adelete_thread(project.key)
        service.history.delete(project)
        return {"ok": True}

    @app.get("/agui/{route:path}")
    async def capabilities(route: str, owner=Depends(principal)):
        if route != "/afsim#agent":
            raise HTTPException(404)
        return CAPABILITIES

    @app.post("/agui/{route:path}")
    async def run(route: str, body: RunInput, owner=Depends(principal)):
        if route != "/afsim#agent":
            raise HTTPException(404)
        project = project_for(body.threadId, owner)
        if settings.tombstone(project.thread).exists():
            raise HTTPException(403, "此工程已删除")
        if project.key in service.active:
            raise HTTPException(409, "工程正在运行")
        state = service.history.get(project, create=True)
        try:
            decisions = validate_resume(state["pending"], body.resume)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        user = None
        if not decisions:
            last = body.messages[-1] if body.messages else {}
            if last.get("role") != "user" or not isinstance(last.get("content"), (str, list)):
                raise HTTPException(400, "请提交用户消息")
            user = {"id": uid(), "role": "user", "content": last["content"]}
            schema = body.forwardedProps.get("responseSchema")
            if schema is not None and not isinstance(schema, dict):
                raise HTTPException(422, "invalid_response_schema")
            state["response"] = (
                None
                if schema is None
                else {
                    "type": "json_schema",
                    "json_schema": {"name": "b4_response", "strict": True, "schema": schema},
                }
            )
        return StreamingResponse(
            stream(service, project, state, body.runId, user, body.resume, decisions),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app
