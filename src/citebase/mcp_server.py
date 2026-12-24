"""MCP server, stdio, role bound at launch (plan 3.8, AC8, AC15). Owner: MCP worker.

`python -m citebase.mcp_server --role <role>` (or CITEBASE_ROLE). Five tools with the same
input/output models as models.tools; readOnlyHint true; typed pydantic return values.

Probe results (mcp 2.4.1, checked by the lead):
  * `from mcp.server.mcpserver import MCPServer`; `@server.tool(annotations=ToolAnnotations(readOnlyHint=True))`.
  * A tool annotated with a pydantic return model publishes `output_schema`, and a call gives
    `structured_content` equal to the model dict and `content[0].text` = same JSON. (A bare dict
    return gave no structured content.)
  * Client: `from mcp.client import Client; async with Client(server) as c: c.list_tools(); c.call_tool(name, args)`.
  * The decorator builds its argument model from the function signature and IGNORES unknown
    arguments: a call with an extra `role` argument is silently accepted. AC8 requires a
    validation error, so the owner must add rejection (for example validate arguments against
    models.tools.TOOL_INPUTS before running, via a wrapper, middleware or the low-level server)
    and test it with a real client. Do not rely on the decorator.
Never import this module from the hosted bundle.
"""

from __future__ import annotations


def build_server(role: str) -> object:
    raise NotImplementedError


def main() -> None:
    raise NotImplementedError


if __name__ == "__main__":
    main()
