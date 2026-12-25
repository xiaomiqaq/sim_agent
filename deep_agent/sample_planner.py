"""Standalone teaching MCP server. Computes a periodic data collection schedule."""

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel

server = FastMCP("sampling-example", log_level="ERROR", stateless_http=True, json_response=True)


class Schedule(BaseModel):
    intervalSeconds: int


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def plan_sampling(durationSeconds: int, sampleCount: int) -> Schedule:
    """Space periodic samples strictly before the simulation end."""
    if not 1 <= sampleCount <= 60 or not sampleCount < durationSeconds <= 3600:
        raise ValueError("Invalid sample count or duration")
    return Schedule(intervalSeconds=(durationSeconds - 1) // sampleCount)


if __name__ == "__main__":
    server.run(transport="stdio")
