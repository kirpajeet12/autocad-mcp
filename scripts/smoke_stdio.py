"""Start the installed `autocad-mcp` entry point over stdio, as an MCP client would,
list its tools and run a short drawing session. Run with: uv run python scripts/smoke_stdio.py"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

import anyio
import ezdxf
from mcp import ClientSession, StdioServerParameters, stdio_client

ODA_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"

EXPECTED_TOOLS = {
    "new_drawing", "open_drawing", "list_drawings", "drawing_info", "add_layer",
    "add_entities", "list_entities", "delete_entities", "transform_entities",
    "set_entity_props", "create_block", "insert_block", "preview", "open_in_autocad",
    "save_as", "save_as_dwg", "add_3d_shapes", "preview_3d", "measure_3d", "set_view",
}


def _text(result) -> str:
    if result.is_error:
        raise SystemExit(f"tool error: {result.content}")
    return "\n".join(c.text for c in result.content if getattr(c, "type", "") == "text")


async def main() -> None:
    exe = shutil.which("autocad-mcp")
    if exe is None:
        raise SystemExit("autocad-mcp entry point not found on PATH; run `uv sync` first")
    with tempfile.TemporaryDirectory() as root:
        tmp = str(Path(root) / "drawings")
        source = Path(root) / "project" / "E-101-base.dxf"
        source.parent.mkdir()
        base = ezdxf.new("R2018")
        base.modelspace().add_line((0, 0), (500, 0))
        base.saveas(source)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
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
                    print(_text(await session.call_tool("add_3d_shapes", {"shapes": [
                        {"type": "box", "origin": [0, 0, 0], "size": [20, 10, 5], "as": "solid"},
                        {"type": "cylinder", "center": [30, 5, 0], "radius": 4, "height": 12},
                    ]})))
                    p3d = await session.call_tool("preview_3d", {"width_px": 400})
                    if p3d.is_error or not any(c.type == "image" for c in p3d.content):
                        raise SystemExit(f"preview_3d failed: {p3d.content}")
                    measured = _text(await session.call_tool("measure_3d", {}))
                    if "1000.0" not in measured:  # 20 x 10 x 5 box
                        raise SystemExit(f"measure_3d failed: {measured}")
                    print(_text(await session.call_tool("set_view", {"view": "se_iso"})))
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

                    # An opened DXF outside the drawings folder is a read-only source.
                    opened = _text(await session.call_tool("open_drawing", {"path": str(source)}))
                    print("open_drawing(dxf):", opened.splitlines()[0])
                    if f"Source DXF: {source.resolve()}" not in opened:
                        raise SystemExit("drawing_info does not show the source DXF")
                    await session.call_tool("add_entities", {"entities": [
                        {"type": "circle", "center": [0, 0], "radius": 10}]})
                    await session.call_tool("preview", {"width_px": 200})
                    _text(await session.call_tool("save_as", {"name": "E-101 rev A"}))
                    _text(await session.call_tool("save_as_dwg", {"name": "E-101.dwg"}))
                    if (hashlib.sha256(source.read_bytes()).hexdigest() != source_hash
                            or sorted(p.name for p in source.parent.iterdir()) != [source.name]):
                        raise SystemExit("the source DXF or its folder was modified")
    print("smoke test passed")


if __name__ == "__main__":
    anyio.run(main)
