"""Wall openings cut by insert_block(cut_wall=True) and the check_drawing text clash check."""

from __future__ import annotations

import pytest

import autocad_mcp as server

DOOR = [{"type": "line", "start": [0, 0], "end": [0, 900]},
        {"type": "arc", "center": [0, 0], "radius": 900, "start_angle": 0, "end_angle": 90}]


@pytest.fixture
def drawings(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DRAWINGS_DIR", tmp_path)
    monkeypatch.setattr(server, "_doc", None)
    monkeypatch.setattr(server, "_path", None)
    server.new_drawing("plan")
    return tmp_path


def _lines():
    return sorted((round(e.dxf.start.x), round(e.dxf.start.y), round(e.dxf.end.x), round(e.dxf.end.y))
                  for e in server._doc.modelspace().query("LINE"))


def test_door_cuts_both_wall_faces_and_adds_jambs(drawings):
    server.add_entities([{"type": "line", "start": [0, 0], "end": [5000, 0], "layer": "WALLS"},
                         {"type": "line", "start": [0, 200], "end": [5000, 200], "layer": "WALLS"}])
    server.create_block("DOOR", DOOR)
    msg = server.insert_block("DOOR", [1000, 200], cut_wall=True)
    assert "900 opening through 2 wall line(s), added 2 jamb(s)" in msg
    assert _lines() == [(0, 0, 1000, 0), (0, 200, 1000, 200), (1000, 0, 1000, 200),
                        (1900, 0, 1900, 200), (1900, 0, 5000, 0), (1900, 200, 5000, 200)]
    jambs = [e for e in server._doc.modelspace().query("LINE") if e.dxf.start.x == e.dxf.end.x]
    assert {e.dxf.layer for e in jambs} == {"WALLS"}


def test_rotated_window_in_rectangle_wall(drawings):
    # a vertical wall drawn as one closed rectangle; window runs up the wall (rotation 90)
    server.add_entities([{"type": "rectangle", "corner": [0, 0], "width": 200, "height": 4000}])
    server.create_block("WIN", [{"type": "rectangle", "corner": [0, 0], "width": 1200, "height": 200}])
    msg = server.insert_block("WIN", [200, 1000], rotation=90, cut_wall=True, wall_thickness=200)
    assert "1200 opening through 2 wall line(s)" in msg
    msp = server._doc.modelspace()
    assert not msp.query("LWPOLYLINE")  # the rectangle was split so it could be cut
    assert (0, 1000, 0, 0) in _lines() or (0, 0, 0, 1000) in _lines()
    assert any(l[1] == 2200 or l[3] == 2200 for l in _lines() if l[0] == l[2] == 200)


def test_no_wall_found_is_reported_and_nothing_changes(drawings):
    server.add_entities([{"type": "line", "start": [0, 0], "end": [5000, 0]}])
    server.create_block("DOOR", DOOR)
    before = _lines()
    msg = server.insert_block("DOOR", [1000, 0], rotation=90, cut_wall=True)  # across the wall
    assert "No wall lines found" in msg
    assert _lines() == before


def test_opening_width_override_and_wall_end(drawings):
    server.add_entities([{"type": "line", "start": [0, 0], "end": [1500, 0]},
                         {"type": "line", "start": [0, 200], "end": [1500, 200]}])
    server.create_block("DOOR", DOOR)
    msg = server.insert_block("DOOR", [800, 0], cut_wall=True, opening_width=700)
    # the opening runs off the end of the wall: only the start side gets a jamb
    assert "700 opening" in msg and "1 jamb(s)" in msg
    assert _lines() == [(0, 0, 800, 0), (0, 200, 800, 200), (800, 0, 800, 200)]


def test_empty_block_needs_opening_width(drawings):
    server._doc.blocks.new("EMPTY")
    with pytest.raises(server.DrawingError, match="opening_width"):
        server.insert_block("EMPTY", [0, 0], cut_wall=True)
    assert not server._doc.modelspace().query("INSERT")


def test_check_drawing_flags_text_crossing_a_line(drawings):
    server.add_entities([{"type": "line", "start": [0, 0], "end": [100, 0]},
                         {"type": "text", "text": "KITCHEN", "position": [10, -1], "height": 5},
                         {"type": "text", "text": "BED", "position": [10, 20], "height": 5}])
    r = server.check_drawing()
    assert r["clashes"] == 1
    assert r["issues"][0]["issue"] == "text crosses a line" and r["issues"][0]["text"] == "KITCHEN"


def test_check_drawing_flags_dimension_value_crossed_by_wall(drawings):
    server.add_entities([{"type": "dimension", "p1": [0, 0], "p2": [4000, 0], "base": [0, 500]},
                         {"type": "line", "start": [2000, 300], "end": [2000, 900]}])
    issues = server.check_drawing()["issues"]
    assert [i["issue"] for i in issues] == ["text crosses a line"]
    assert issues[0]["text"].startswith("dimension 4000")


def test_check_drawing_clean_plan_and_text_overlap(drawings):
    server.add_entities([{"type": "rectangle", "corner": [0, 0], "width": 4000, "height": 3000},
                         {"type": "dimension", "p1": [0, 0], "p2": [4000, 0], "base": [0, -600]},
                         {"type": "text", "text": "LIVING", "position": [1500, 1500], "height": 200}])
    assert server.check_drawing() == {"clashes": 0, "issues": []}
    server.add_entities([{"type": "mtext", "text": "ROOM", "position": [1600, 1650], "height": 200}])
    issues = server.check_drawing()["issues"]
    assert [i["issue"] for i in issues] == ["text overlaps text"]


def test_hosted_server_has_the_same_tools():
    from autocad_mcp import hosted
    import ezdxf

    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_line((0, 0), (3000, 0))
    msp.add_line((0, 150), (3000, 150))
    blk = doc.blocks.new("D")
    blk.add_line((0, 0), (800, 0))
    ref = msp.add_blockref("D", (1000, 0))
    assert server.plan.cut_opening(doc, ref) == {"wall_lines_cut": 2, "jambs_added": 2,
                                                  "opening_width": 800}
    assert callable(hosted.check_drawing) and "cut_wall" in hosted.insert_block.__code__.co_varnames
