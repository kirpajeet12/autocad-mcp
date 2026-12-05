"""The hosted server's Linea view (MCP App): tool and resource metadata, load and save."""
import asyncio
import os

import pytest

os.environ.setdefault("DXF_DATA_DIR", "/tmp/dxf-drafter-test")

from autocad_mcp import hosted  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def test_view_tool_and_resource_metadata():
    tools = {t.name: t for t in run(hosted.mcp.list_tools())}
    assert tools["open_in_linea_view"].meta["ui"]["resourceUri"] == hosted.LINEA_VIEW_URI
    assert tools["open_in_linea_view"].meta["ui/resourceUri"] == hosted.LINEA_VIEW_URI
    for name in ("linea_view_get_dxf", "linea_view_save_dxf"):
        assert tools[name].meta["ui"]["visibility"] == ["app"]
    res = {str(r.uri): r for r in run(hosted.mcp.list_resources())}
    assert res[hosted.LINEA_VIEW_URI].mime_type == "text/html;profile=mcp-app"


def test_open_load_and_save_round_trip():
    did = hosted.new_drawing("mm").split()[2]
    hosted.add_entities(did, [{"type": "line", "start": [0, 0], "end": [10, 0]}])
    opened = hosted.open_in_linea_view(did)
    assert opened.structured_content == {"drawing_id": did}
    assert opened.meta["ui"]["resourceUri"] == hosted.LINEA_VIEW_URI
    dxf = hosted.linea_view_get_dxf(did).structured_content["dxf"]
    assert "LINE" in dxf
    # The view sends back an edited R12 DXF; here: same drawing plus a circle.
    import ezdxf, io
    doc = ezdxf.new("R12")
    doc.modelspace().add_line((0, 0), (10, 0))
    doc.modelspace().add_circle((5, 5), 2)
    buf = io.StringIO(); doc.write(buf)
    assert "2 entities" in hosted.linea_view_save_dxf(did, buf.getvalue())
    assert "CIRCLE" in hosted.drawing_info(did)


def test_save_needs_existing_drawing_and_valid_dxf():
    with pytest.raises(Exception):
        hosted.linea_view_save_dxf("0" * 32, "0\nEOF\n")
    did = hosted.new_drawing("mm").split()[2]
    with pytest.raises(Exception):
        hosted.linea_view_save_dxf(did, "not a dxf")
