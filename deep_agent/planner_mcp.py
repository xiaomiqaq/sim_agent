"""A narrow planner contract over MCP. No dynamic imports or model-defined URLs."""

import argparse
import asyncio
import ipaddress
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field, model_validator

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


def endpoint(url):
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None or parts.fragment or parts.query:
        raise ValueError("请配置不含凭据、查询参数或片段的 MCP 地址")
    try:
        local = ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        local = parts.hostname == "localhost"
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ValueError("远程 MCP 需要 HTTPS，本机可使用 HTTP")
    return url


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


async def query(settings, request=None):
    mode = settings.get("AFSIM_MCP_MODE", "demo")
    name = settings.get("AFSIM_MCP_TOOL", "plan_sampling") if mode == "http" else "plan_sampling"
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
