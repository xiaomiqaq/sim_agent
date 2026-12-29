"""Local-only workbench overrides for planning and sampling MCP connections."""

import base64
import ipaddress
import json
import os
import re
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .storage import Settings, scoped, write_json


def endpoint(url):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ValueError("MCP 服务地址或端口无效") from None
    if (
        not parts.hostname
        or parts.username is not None
        or parts.fragment
        or parts.query
        or port == 0
        or "\\" in url
        or any(ord(c) <= 32 for c in url)
    ):
        raise ValueError("请填写不含凭据、空格、查询参数或片段的 MCP 地址")
    try:
        local = ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        local = parts.hostname == "localhost"
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ValueError("远程 MCP 需要 HTTPS，本机可使用 HTTP")
    return url


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    mode: Literal["demo", "http", "off"]
    url: str = Field(default="", max_length=2048)
    tool: str = Field(default="", max_length=128)
    token: str = Field(default="", max_length=4096, repr=False)
    clearToken: bool = False


def protect(token):
    if os.name != "nt":
        raise ValueError("请在服务端环境变量 AFSIM_MCP_TOKEN 中配置令牌")
    import win32crypt

    try:
        blob = win32crypt.CryptProtectData(token.encode(), None, None, None, None, 1)
        return base64.b64encode(blob).decode()
    except Exception:
        raise ValueError("无法使用当前 Windows 账户保存令牌") from None


def config_path(settings):
    return scoped(settings.db, "mcp.json")


def current(settings):
    try:
        config = json.loads(config_path(settings).read_text("utf8"))
    except FileNotFoundError:
        url = settings.get("AFSIM_MCP_URL")
        try:
            endpoint(url)
        except ValueError:
            url = ""
        return dict(
            mode=settings.get("AFSIM_MCP_MODE", "demo"),
            url=url,
            tool=settings.get("AFSIM_MCP_TOOL", "plan_project"),
            secret="env" if url and settings.get("AFSIM_MCP_TOKEN") else "",
            source="env",
        )
    except (OSError, ValueError):
        raise ValueError("无法读取 MCP 设置，请恢复环境配置") from None
    if not isinstance(config, dict) or not all(
        isinstance(config.get(k), str) for k in ("mode", "url", "tool", "secret")
    ):
        raise ValueError("MCP 设置文件格式无效，请恢复环境配置")
    if config["secret"] == "env" and (
        config["url"] != settings.get("AFSIM_MCP_URL") or not settings.get("AFSIM_MCP_TOKEN")
    ):
        config["secret"] = ""
    return {**config, "source": "web"}


def public(config):
    return {k: config[k] for k in ("mode", "url", "tool", "source")} | {
        "hasToken": bool(config["secret"])
    }


def prepare(settings, draft):
    previous = current(settings)
    if draft.mode != "http":
        tool = "plan_project" if draft.mode == "demo" else previous["tool"]
        return {**previous, "mode": draft.mode, "tool": tool, "source": "web"}
    endpoint(draft.url)
    if draft.tool and not re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", draft.tool):
        raise ValueError("工具名只能包含英文字母、数字、点、连字符或下划线")
    if draft.token and (draft.clearToken or not re.fullmatch(r"[!-~]+", draft.token)):
        raise ValueError("请检查令牌，不能包含空格或控制字符")
    secret = previous["secret"] if draft.url == previous["url"] and not draft.clearToken else ""
    return dict(
        mode="http",
        url=draft.url,
        tool=draft.tool,
        source="web",
        secret=protect(draft.token) if draft.token else secret,
    )


def effective(settings, config=None):
    config = current(settings) if config is None else config
    token = ""
    if config["mode"] == "http" and config["secret"]:
        if config["secret"] == "env":
            if config["url"] == settings.get("AFSIM_MCP_URL"):
                token = settings.get("AFSIM_MCP_TOKEN")
        else:
            try:
                import win32crypt

                token = win32crypt.CryptUnprotectData(
                    base64.b64decode(config["secret"]), None, None, None, 1
                )[1].decode()
            except Exception:
                raise ValueError("无法读取令牌，请重新填写或清除") from None
    return Settings(
        settings.root,
        {
            "AFSIM_MCP_MODE": config["mode"],
            "AFSIM_MCP_URL": config["url"],
            "AFSIM_MCP_TOOL": config["tool"],
            "AFSIM_MCP_SAMPLING_TOOL": settings.get("AFSIM_MCP_SAMPLING_TOOL", "plan_sampling"),
            "AFSIM_MCP_TOKEN": token,
        },
    )


def settings_router(settings):
    from .planner_mcp import discover_planner

    router = APIRouter()

    @router.api_route("/settings/mcp", methods=["GET", "PUT", "POST", "DELETE"])
    async def handle(request: Request):
        def reply(data, status=200):
            return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})

        if (
            settings.get("B4_INTERNAL_TOKEN")
            or request.headers.get("x-afsim-settings") != "workbench"
            or request.headers.get("origin")
            or not request.client
            or request.client.host not in ("127.0.0.1", "::1")
        ):
            return reply({"error": "仅允许本机单用户工作台管理 MCP 设置"}, 403)
        try:
            if request.method == "DELETE":
                config_path(settings).unlink(missing_ok=True)
            if request.method in ("GET", "DELETE"):
                return reply(public(current(settings)))
            try:
                body = await request.body()
                if len(body) > 16384:
                    return reply({"error": "MCP 配置过长"}, 413)
                draft = Draft.model_validate_json(body)
            except ValidationError:
                return reply({"error": "请检查 MCP 模式、工具名和输入长度"}, 400)
            config = prepare(settings, draft)
            if request.method == "POST":
                result = await discover_planner(settings, config=config)
                return reply(result)
            write_json(config_path(settings), config)
            return reply(public(config))
        except ValueError as exc:
            return reply({"error": str(exc)}, 400)
        except OSError:
            return reply({"error": "无法保存 MCP 设置，请检查数据目录权限"}, 500)

    return router
