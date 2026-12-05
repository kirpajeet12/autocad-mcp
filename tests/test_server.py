from __future__ import annotations

import pytest

import autocad_mcp as server
from mcp.server.mcpserver.exceptions import ToolError


@pytest.fixture
def drawings(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DRAWINGS_DIR", tmp_path)
    monkeypatch.setattr(server, "_doc", None)
    monkeypatch.setattr(server, "_path", None)
    return tmp_path


@pytest.mark.parametrize("name, expected", [
    ("room", "room"),
    ("Plan: Level 1", "Plan_ Level 1"),
    ('a<b>c"d|e?f*g', "a_b_c_d_e_f_g"),
    ("trailing. ", "trailing"),
    ("CON", "_CON"),
    ("nul.dxf", "_nul.dxf"),
    ("lpt9", "_lpt9"),
    ("console", "console"),
    ("...", "drawing"),
])
def test_safe_filename(name, expected):
    assert server._safe_filename(name) == expected


def test_resolve_for_write_sanitizes_only_the_file_name(drawings):
    p = server._resolve("site A/Plan: L1", for_write=True)
    assert p == drawings / "site A" / "Plan_ L1.dxf"


def test_resolve_for_read_keeps_name(drawings):
    assert server._resolve("Plan: L1") == drawings / "Plan: L1.dxf"
    assert server._resolve("ROOM.DXF") == drawings / "ROOM.DXF"


def test_new_drawing_preview_and_list_are_case_insensitive(drawings):
    server.new_drawing("Plan: Level 1")
    server.add_entities([{"type": "rectangle", "corner": [0, 0], "width": 10, "height": 5}])
    (drawings / "sub").mkdir()
    (drawings / "sub" / "FROM_WINDOWS.DXF").write_bytes((drawings / "Plan_ Level 1.dxf").read_bytes())
    (drawings / "notes.txt").write_text("x")
    listed = server.list_drawings()
    assert listed == sorted([str(drawings / "Plan_ Level 1.dxf"),
                             str(drawings / "sub" / "FROM_WINDOWS.DXF")])
    text, image = server.preview(width_px=300)
    assert image.data.startswith(b"\x89PNG") and "Preview of model space" in text
    assert not list(drawings.rglob("*.png"))  # rendered in memory


@pytest.mark.parametrize("width", [199, 4001])
def test_preview_width_is_limited(drawings, width):
    server.new_drawing("a")
    with pytest.raises(ToolError, match="between 200 and 4000"):
        server.preview(width_px=width)


def test_unknown_units_and_colors_are_tool_errors(drawings):
    with pytest.raises(ToolError, match="Unknown units 'yards'"):
        server.new_drawing("a", units="yards")
    server.new_drawing("a")
    with pytest.raises(ToolError, match="Unknown color 'purple'"):
        server.add_layer("X", color="purple")


def test_locked_file_gives_clear_error(drawings, monkeypatch):
    server.new_drawing("room")

    def locked(path):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(server._doc, "saveas", locked)
    with pytest.raises(ToolError, match="probably open in AutoCAD"):
        server.add_entities([{"type": "line", "start": [0, 0], "end": [1, 1]}])


def test_open_in_autocad_saves_and_delegates(drawings, monkeypatch):
    server.new_drawing("room")
    calls = []
    monkeypatch.setattr(server.launcher, "open_in_autocad",
                        lambda path, app, startup_wait: calls.append((path, app, startup_wait)) or "ok")
    assert server.open_in_autocad() == "ok"
    assert calls == [(drawings / "room.dxf", server.AUTOCAD_APP, server.STARTUP_WAIT)]


def test_open_in_autocad_on_linux_returns_path(drawings, monkeypatch):
    monkeypatch.setattr(server.launcher.sys, "platform", "linux")
    server.new_drawing("room")
    msg = server.open_in_autocad()
    assert str(drawings / "room.dxf") in msg
