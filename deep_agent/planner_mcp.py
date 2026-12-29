"""Configured read-only project-planning and fixed-sampling MCP clients."""

import argparse
import asyncio
import json
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator, ValidationError as JsonSchemaValidationError
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .mcp_config import effective, endpoint
from .storage import Settings, dump


class SamplingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    durationSeconds: int = Field(default=61, ge=2, le=3600)
    sampleCount: int = Field(default=6, ge=1, le=60)

    @model_validator(mode="after")
    def feasible(self):
        if self.sampleCount >= self.durationSeconds:
            raise ValueError("采样次数必须小于仿真秒数")
        return self


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intervalSeconds: int = Field(ge=1, le=3599)


def _check_local_schema(schema):
    if isinstance(schema, dict):
        for key in ("$ref", "$dynamicRef", "$recursiveRef"):
            ref = schema.get(key)
            if ref is not None and (not isinstance(ref, str) or not ref.startswith("#")):
                raise ValueError("MCP schema 仅允许本地 JSON Schema 引用")
        identity = schema.get("$id")
        if identity is not None and (not isinstance(identity, str) or not identity.startswith("#")):
            raise ValueError("MCP schema 不允许远程标识符")
        if schema.get("$schema") not in (
            None,
            "https://json-schema.org/draft/2020-12/schema",
            "http://json-schema.org/draft/2020-12/schema#",
        ):
            raise ValueError("MCP schema 必须使用 JSON Schema 2020-12")
        for value in schema.values():
            _check_local_schema(value)
    elif isinstance(schema, list):
        for value in schema:
            _check_local_schema(value)


@asynccontextmanager
async def transport(settings):
    mode = settings.get("AFSIM_MCP_MODE", "demo")
    if mode == "demo":
        script = Path(__file__).with_name("sample_planner.py")
        args = StdioServerParameters(command=sys.executable, args=["-I", str(script)])
        async with stdio_client(args) as streams:
            yield streams
    elif mode == "http":
        url = endpoint(settings.get("AFSIM_MCP_URL"))
        token = settings.get("AFSIM_MCP_TOKEN")
        headers = {"Authorization": "Bearer " + token} if token else {}
        async with httpx.AsyncClient(
            headers=headers, timeout=10, follow_redirects=False, trust_env=False
        ) as http:
            async with streamable_http_client(url, http_client=http) as (reader, writer, _):
                yield reader, writer
    else:
        raise ValueError("MCP 未启用或配置无效")


async def query(settings, request=None, *, config=None):
    settings = effective(settings, config)
    mode = settings.get("AFSIM_MCP_MODE", "demo")
    name = settings.get("AFSIM_MCP_SAMPLING_TOOL", "plan_sampling")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", name):
        raise ValueError("MCP 工具名无效")
    if mode == "http":
        endpoint(settings.get("AFSIM_MCP_URL"))
    if mode not in ("demo", "http"):
        raise ValueError("MCP 未启用或配置无效")
    try:
        async with (
            asyncio.timeout(20),
            transport(settings) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            cursor = None
            selected = None
            for _ in range(10):
                page = await session.list_tools(cursor=cursor)
                selected = next((tool for tool in page.tools if tool.name == name), None)
                if selected or not page.nextCursor:
                    break
                cursor = page.nextCursor
            if not selected:
                return {"ok": False, "error": "服务未提供指定的规划工具"}
            schema = selected.inputSchema
            keys = {"durationSeconds", "sampleCount"}
            fields = schema.get("properties", {})
            if (
                any(fields.get(key, {}).get("type") != "integer" for key in keys)
                or not set(schema.get("required", [])).issubset(keys)
                or (selected.annotations and selected.annotations.readOnlyHint is False)
            ):
                return {"ok": False, "error": "工具与只读采样规划接口不匹配"}
            info = {"ok": True, "transport": mode, "tool": name}
            if request is None:
                return info
            result = await session.call_tool(name, request.model_dump())
            if result.isError or result.structuredContent is None:
                return {"ok": False, "error": "规划服务未返回有效的结构化采样计划"}
            raw = result.structuredContent
    except TimeoutError:
        raise ValueError("MCP 规划服务超时") from None
    except Exception:
        raise ValueError("MCP 通信失败，请检查服务地址、认证和协议") from None
    try:
        schedule = Schedule.model_validate(raw)
    except ValueError:
        raise ValueError("MCP 采样间隔格式无效") from None
    if (request.durationSeconds - 1) // schedule.intervalSeconds != request.sampleCount:
        raise ValueError("当前时长与采样次数无法匹配返回的整秒间隔")
    return {**info, **request.model_dump(), **schedule.model_dump()}


async def list_planner_tools(settings, *, config=None):
    """Discover all valid read-only tools exposed by the configured planning MCP server."""
    settings = effective(settings, config)
    mode = settings.get("AFSIM_MCP_MODE", "demo")
    configured_name = settings.env.get("AFSIM_MCP_TOOL", "")
    if configured_name is None:
        configured_name = ""
    configured_name = configured_name.strip()
    if configured_name and not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", configured_name):
        raise ValueError("MCP 工具名无效")
    if mode not in ("demo", "http"):
        raise ValueError("MCP 未启用或配置无效")
    try:
        async with (
            asyncio.timeout(20),
            transport(settings) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            cursor = None
            raw_tools = []
            for _ in range(10):
                page = await session.list_tools(cursor=cursor)
                raw_tools.extend(page.tools)
                if not page.nextCursor:
                    break
                cursor = page.nextCursor
            discovered = []
            for item in raw_tools:
                if item.annotations and item.annotations.readOnlyHint is False:
                    continue
                schema = item.inputSchema
                if not isinstance(schema, dict) or len(dump(schema)) > 65536:
                    continue
                try:
                    _check_local_schema(schema)
                except ValueError:
                    continue
                discovered.append(
                    {
                        "name": item.name,
                        "description": (item.description or "")[:2000],
                        "inputSchema": schema,
                        "required": list(schema.get("required", [])),
                    }
                )
            return {
                "ok": True,
                "transport": mode,
                "configuredTool": configured_name,
                "tools": discovered,
            }
    except TimeoutError:
        raise ValueError("MCP 规划服务超时") from None
    except ValueError:
        raise
    except Exception:
        raise ValueError("MCP 通信失败，请检查服务地址、认证和协议") from None


async def discover_planner(settings, *, config=None, tool_name=None):
    """Inspect the configured or selected planning tool without calling it or mutating MCP state."""
    listing = await list_planner_tools(settings, config=config)
    tools = listing["tools"]
    configured_name = listing["configuredTool"]
    if listing["transport"] == "demo" and not configured_name:
        configured_name = "plan_project"
    target = (tool_name or "").strip() or configured_name
    if target:
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", target):
            raise ValueError("MCP 工具名无效")
        selected = next((t for t in tools if t["name"] == target), None)
        if not selected:
            raise ValueError("MCP 服务未提供配置的只读规划工具")
    else:
        if not tools:
            raise ValueError("MCP 服务未提供可用的只读规划工具")
        selected = tools[0]
    return {
        "ok": True,
        "transport": listing["transport"],
        "tool": selected["name"],
        "description": selected["description"],
        "inputSchema": selected["inputSchema"],
        "tools": [
            {
                "name": t["name"],
                "description": t["description"],
                "required": t["required"],
            }
            for t in tools
        ],
    }


async def invoke_planner(settings, arguments, *, tool_name=None):
    """Call the selected, schema-validated read-only planning MCP tool."""
    if not isinstance(arguments, dict) or len(dump(arguments).encode("utf8")) > 65536:
        raise ValueError("规划 MCP 参数必须为不超过 64 KiB 的 JSON 对象")
    eff = effective(settings)
    configured_name = (eff.env.get("AFSIM_MCP_TOOL") or "").strip()
    if tool_name and configured_name and tool_name != configured_name:
        raise ValueError(f"当前已限定仅允许调用规划工具 {configured_name}")
    schema_info = await discover_planner(settings, tool_name=tool_name)
    try:
        _check_local_schema(schema_info["inputSchema"])
        Draft202012Validator.check_schema(schema_info["inputSchema"])
        Draft202012Validator(schema_info["inputSchema"]).validate(arguments)
    except (JsonSchemaValidationError, ValueError) as exc:
        raise ValueError("规划参数不符合 MCP 工具 schema") from exc
    try:
        async with (
            asyncio.timeout(60),
            transport(eff) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            result = await session.call_tool(schema_info["tool"], arguments)
            if result.isError:
                raise ValueError("规划 MCP 工具返回错误")
            raw = result.structuredContent
            if raw is None:
                texts = [item.text for item in result.content if hasattr(item, "text")]
                if not texts:
                    raise ValueError("规划 MCP 未返回结构化结果")
                text = "\n".join(texts)
                try:
                    raw = json.loads(text)
                except ValueError:
                    raw = text
            if len(dump(raw).encode("utf8")) > 262144:
                raise ValueError("规划 MCP 返回内容超过 256 KiB")
            return {
                "ok": True,
                "transport": schema_info["transport"],
                "tool": schema_info["tool"],
                "result": raw,
            }
    except TimeoutError:
        raise ValueError("MCP 规划工具调用超时") from None
    except ValueError:
        raise
    except Exception:
        raise ValueError("MCP 通信失败，请检查规划工具返回和服务状态") from None


if __name__ == "__main__":
    cli = argparse.ArgumentParser(
        description="检查 MCP 工具接口。传入 --sample 时额外调用一次规划工具。"
    )
    cli.add_argument("--sample", action="store_true")
    args = cli.parse_args()
    try:
        result = asyncio.run(query(Settings.load(), SamplingRequest() if args.sample else None))
    except ValueError as exc:
        cli.exit(1, str(exc) + "\n")
    print(dump(result))
    sys.exit(0 if result["ok"] else 1)
