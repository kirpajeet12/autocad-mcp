"""Start the installed `autocad-mcp` entry point over stdio, as an MCP client would,
list its tools and run a short drawing session. Run with: uv run python scripts/smoke_stdio.py"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters, stdio_client

ODA_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"

EXPECTED_TOOLS = {
    "new_drawing", "open_drawing", "list_drawings", "drawing_info", "add_layer",
    "add_entities", "list_entities", "delete_entities", "transform_entities",
    "set_entity_props", "create_block", "insert_block", "preview", "open_in_autocad",
    "save_as", "save_as_dwg",
}


def _text(result) -> str:
    if result.is_error:
        raise SystemExit(f"tool error: {result.content}")
    return "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")


async def main() -> None:
    exe = shutil.which("autocad-mcp")
    if exe is None:
        raise SystemExit("autocad-mcp entry point not found on PATH; run `uv sync` first")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "AUTOCAD_MCP_DIR": tmp, "AUTOCAD_STARTUP_WAIT": "0"}
        params = StdioServerParameters(command=exe, args=[], env=env)
        with anyio.fail_after(120):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = {t.name for t in (await session.list_tools()).tools}
                    print(f"{len(tools)} tools: {', '.join(sorted(tools))}")
                    missing = EXPECTED_TOOLS - tools
                    if missing:
                        raise SystemExit(f"missing tools: {sorted(missing)}")

                    print(_text(await session.call_tool("new_drawing", {"name": "smoke: test"})))
                    print(_text(await session.call_tool("add_entities", {"entities": [
                        {"type": "rectangle", "corner": [0, 0], "width": 100, "height": 50},
                        {"type": "text", "text": "SMOKE", "position": [10, 20], "height": 5},
                    ]})))
                    preview = await session.call_tool("preview", {"width_px": 400})
                    if preview.is_error or not any(c.type == "image" for c in preview.content):
                        raise SystemExit(f"preview failed: {preview.content}")
                    drawings = _text(await session.call_tool("list_drawings", {}))
                    dxf = Path(tmp) / "smoke_ test.dxf"
                    if str(dxf) not in drawings:
                        raise SystemExit(f"{dxf} not listed: {drawings}")
                    saved = _text(await session.call_tool("save_as_dwg", {"name": "smoke"}))
                    print("save_as_dwg:", saved)
                    if "Saved new DWG" in saved:
                        dwg = Path(tmp) / "smoke.dwg"
                        reopened = _text(await session.call_tool("open_drawing", {"path": str(dwg)}))
                        print("open_drawing(dwg):", reopened.splitlines()[0])
                        if "'TEXT': 1" not in reopened or "LWPOLYLINE" not in reopened:
                            raise SystemExit("DWG round-trip lost entities")
                        dxf = Path(tmp) / "smoke.dxf"
                    elif os.environ.get("REQUIRE_ODA") or ODA_URL not in saved:
                        raise SystemExit("save_as_dwg failed")

                    # No AutoCAD on CI machines: the tool must return a message that
                    # names the saved file instead of failing.
                    opened = _text(await session.call_tool("open_in_autocad", {}))
                    print(f"open_in_autocad ({sys.platform}): {opened}")
                    if str(dxf) not in opened:
                        raise SystemExit("open_in_autocad did not report the saved DXF path")
    print("smoke test passed")


if __name__ == "__main__":
    anyio.run(main)
