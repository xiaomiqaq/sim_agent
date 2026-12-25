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


def build_agent(project, saver, response_format=None):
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
    prompt += """
For a fixed-station sampling lesson, use createSamplingLesson. Its MCP plan and WSF files
are authoritative. Say whether the transport was demo or HTTP. Distinguish preview, saving,
syntax checking and execution. A missing checker is not a pass. Never request execution
when the user asks for generation or syntax checking only.
"""
    plain = model.model_copy(update={"model_kwargs": {}}) if response_format else model
    references = get("AFSIM_REFERENCE_SEARCH", "1") == "1"
    subagents = [author_agent(plain, project, HERE if references else None)]
    if references:
        subagents.append(reference_agent(plain, HERE))
        prompt += GUIDANCE
    return create_deep_agent(
        model=model,
        system_prompt=prompt,
        subagents=subagents,
        tools=bind_tools(project),
        middleware=[TodoListMiddleware(), compatible_prompt],
        interrupt_on={"runScenario": {"allowed_decisions": ["approve", "reject"]}},
        checkpointer=saver,
    )
