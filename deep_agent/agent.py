from typing import get_args

from deepagents import (
    FsToolName,
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from langchain.agents.middleware import TodoListMiddleware, wrap_model_call
from langchain_core.messages import SystemMessage
from langchain_openai import ChatOpenAI

from .afsim_agent import author_agent
from .analysis_agent import analysis_agent
from .module_registry import render_catalog
from .planner_agent import planner_agent
from .storage import HERE, RESOURCES
from .study_agent import GUIDANCE, reference_agent
from .tools import bind_tools

register_harness_profile(
    "openai",
    HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        excluded_tools=frozenset(get_args(FsToolName)),
    ),
)


@wrap_model_call
async def compatible_prompt(request, handler):
    """Some compatible chat endpoints require system content to be a string."""
    system = request.system_message
    if system and isinstance(system.content, list):
        prompt = "\n\n".join(block["text"] for block in system.content_blocks if block["type"] == "text")
        request = request.override(system_message=SystemMessage(prompt))
    return await handler(request)


def build_agent(project, saver, response_format=None, *, force_approval=False):
    get = project.settings.get
    base = get("OPENAI_BASE_URL")
    key = get("OPENAI_API_KEY", "local" if base else "")
    if not key:
        raise ValueError("请配置 OPENAI_API_KEY 或本地 OPENAI_BASE_URL")
    model = ChatOpenAI(
        model=get("AFSIM_MODEL", get("B4_MODEL", "gpt-5-mini")),
        api_key=key,
        base_url=base or "https://api.openai.com/v1",
        streaming=True,
        use_responses_api=False,
        max_retries=2,
        timeout=120,
        model_kwargs={"response_format": response_format} if response_format else {},
    )
    prompt = (RESOURCES / "prompt.md").read_text("utf8")
    max_rounds = get("AFSIM_MAX_AUTO_ROUNDS", "3")
    require_approval = force_approval or get("AFSIM_REQUIRE_RUN_APPROVAL", "0") == "1"
    prompt += f"""
Automatic iteration limit per user request: up to {max_rounds} consecutive rounds. Once the
mission goal is met or {max_rounds} rounds in this turn have completed, stop iterating and
present a clear round-by-round comparison to the user.
"""
    module_catalog = render_catalog("manager", project.settings)
    if module_catalog:
        prompt += module_catalog
    plain = model.model_copy(update={"model_kwargs": {}}) if response_format else model
    references = get("AFSIM_REFERENCE_SEARCH", "1") == "1"
    subagents = [
        planner_agent(plain, project),
        author_agent(plain, project, HERE if references else None),
        analysis_agent(plain, project),
    ]
    if references:
        subagents.append(reference_agent(plain, HERE))
        prompt += GUIDANCE
    return create_deep_agent(
        model=model,
        system_prompt=prompt,
        subagents=subagents,
        tools=bind_tools(project),
        middleware=[TodoListMiddleware(), compatible_prompt],
        interrupt_on={"runScenario": {"allowed_decisions": ["approve", "reject"]}}
        if require_approval
        else {},
        checkpointer=saver,
    )
