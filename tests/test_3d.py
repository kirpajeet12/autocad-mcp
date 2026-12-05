"""3D tools: every shape builds, volumes match the formulas, solids survive a DXF round
trip, the 3D preview renders and the chosen AutoCAD view is saved."""

from __future__ import annotations

import ast
import math

import ezdxf
import pytest

import autocad_mcp as server
from autocad_mcp import solids


@pytest.fixture
def drawings(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DRAWINGS_DIR", tmp_path)
    monkeypatch.setattr(server, "_doc", None)
    monkeypatch.setattr(server, "_path", None)
    monkeypatch.setattr(server, "_source", None)
    monkeypatch.setattr(server, "_last_dwg", None)
    return tmp_path


def _handles(msg: str) -> list[str]:
    return ast.literal_eval(msg.split(":", 1)[1].split("\n")[0].strip())


VOLUMES = [
    ({"type": "box", "origin": [1, 2, 3], "size": [10, 6, 4]}, 240.0, 1e-9),
    ({"type": "cylinder", "center": [0, 0, 0], "radius": 2, "height": 5, "segments": 128},
     math.pi * 4 * 5, 0.01),
    ({"type": "cone", "radius": 3, "height": 6, "segments": 128}, math.pi * 9 * 6 / 3, 0.01),
    ({"type": "cone", "radius": 2, "top_radius": 1, "height": 3, "segments": 128},
     math.pi * 3 / 3 * (4 + 2 + 1), 0.01),
    ({"type": "sphere", "radius": 2, "segments": 64}, 4 / 3 * math.pi * 8, 0.02),
    ({"type": "torus", "radius": 3, "tube_radius": 1, "segments": 64},
     2 * math.pi ** 2 * 3 * 1, 0.02),
    ({"type": "pyramid", "size": [4, 4], "height": 3}, 16.0, 1e-9),
    ({"type": "extrude", "points": [[0, 0], [5, 0], [5, 1], [1, 1], [1, 4], [0, 4]],
      "height": 2}, 16.0, 1e-9),
    ({"type": "extrude", "points": [[0, 4], [1, 4], [1, 1], [5, 1], [5, 0], [0, 0]],
      "height": 2}, 16.0, 1e-9),  # clockwise outline works too
    ({"type": "revolve", "points": [[0, 0], [2, 0], [2, 3], [0, 3]], "segments": 128},
     math.pi * 4 * 3, 0.01),
]


@pytest.mark.parametrize("spec, volume, rel", VOLUMES, ids=lambda v: v.get("type") if isinstance(v, dict) else "")
@pytest.mark.parametrize("kind", ["mesh", "solid"])
def test_shape_volumes(spec, volume, rel, kind):
    doc = ezdxf.new("R2018")
    e = solids.add_shape(doc.modelspace(), dict(spec, **{"as": kind}), {"layer": "0"})
    assert e.dxftype() == ("MESH" if kind == "mesh" else "3DSOLID")
    m = solids.measure(e)
    assert m["volume"] == pytest.approx(volume, rel=rel or 1e-9, abs=1e-6)


def test_box_bbox_and_rotation():
    doc = ezdxf.new("R2018")
    e = solids.add_shape(doc.modelspace(), {"type": "box", "origin": [1, 2, 3],
                                            "size": [10, 6, 4]}, {})
    m = solids.measure(e)
    assert m["bbox_min"] == [1, 2, 3] and m["bbox_max"] == [11, 8, 7]
    e = solids.add_shape(doc.modelspace(), {"type": "box", "size": [10, 2, 2],
                                            "rotation": [0, 0, 90]}, {})
    assert solids.measure(e)["size"] == pytest.approx([2, 10, 2])


@pytest.mark.parametrize("spec, msg", [
    ({"type": "box", "size": [1, 0, 1]}, "greater than 0"),
    ({"type": "cylinder", "radius": -1}, "greater than 0"),
    ({"type": "torus", "radius": 1, "tube_radius": 2}, "smaller than radius"),
    ({"type": "extrude", "points": [[0, 0], [1, 1]]}, "at least 3"),
    ({"type": "revolve", "points": [[-1, 0], [1, 1]]}, ">= 0"),
    ({"type": "blob"}, "Unknown 3D shape"),
    ({"type": "box", "as": "brick"}, "mesh' or 'solid"),
    ({"type": "sphere", "segments": 1000}, "segments"),
])
def test_bad_specs(spec, msg):
    with pytest.raises(solids.ShapeError, match=msg):
        solids.add_shape(ezdxf.new().modelspace(), spec, {})


def test_tools_end_to_end(drawings):
    server.new_drawing("house", units="m")
    server.add_layer("SLAB", color=8)
    out = server.add_3d_shapes([
        {"type": "box", "origin": [0, 0, 0], "size": [12, 8, 0.2], "layer": "SLAB", "as": "solid"},
        {"type": "cylinder", "center": [0.5, 0.5, 0.2], "radius": 0.15, "height": 2.8,
         "color": "red"},
        {"type": "line3d", "start": [0, 0, 0], "end": [0, 0, 3]},
        {"type": "polyline3d", "points": [[0, 0, 3], [12, 0, 3], [12, 8, 3]], "closed": True},
        {"type": "face3d", "points": [[0, 0, 3], [1, 0, 3], [1, 1, 3]]},
        {"type": "nope"},
    ])
    assert "Errors" in out and "#5 (nope)" in out
    handles = _handles(out)
    assert len(handles) == 5

    info = server.drawing_info()
    assert "(3D)" in info and "3DSOLID" in info and "MESH" in info

    listed = {d["handle"]: d for d in server.list_entities()}
    assert listed[handles[0]]["volume"] == pytest.approx(12 * 8 * 0.2)
    assert listed[handles[2]]["end"] == [0, 0, 3]
    assert len(listed[handles[3]]["points"]) == 3

    measured = server.measure_3d()
    assert {m["type"] for m in measured} == {"3DSOLID", "MESH", "3DFACE"}
    assert server.measure_3d([handles[0], "FFFF"])[1] == {"handle": "FFFF", "error": "not found"}

    # 3D transforms: lift the column and tip it over about the x axis
    server.transform_entities([handles[1]], dz=1)
    assert server.measure_3d([handles[1]])[0]["bbox_min"][2] == pytest.approx(1.2)
    server.transform_entities([handles[1]], rotate_deg=90, rotate_axis="x",
                              base=[0.5, 0.5, 1.2])
    size = server.measure_3d([handles[1]])[0]["size"]
    assert size[1] == pytest.approx(2.8) and size[2] == pytest.approx(0.3, rel=0.01)
    with pytest.raises(ValueError, match="rotate_axis"):
        server.transform_entities([handles[1]], rotate_axis="w")

    for view in ("iso", "top", "front", "nw_iso"):
        img = server.preview_3d(view=view, width_px=400)
        assert img.data.startswith(b"\x89PNG")
    assert server.preview_3d(layer="SLAB", width_px=300).data.startswith(b"\x89PNG")
    with pytest.raises(ValueError, match="Unknown view"):
        server.preview_3d(view="sideways")
    assert server.preview(width_px=300).data.startswith(b"\x89PNG")
    assert not list(drawings.glob("*.png"))

    # the view survives later edits and a reload, and reaches the *Active viewport
    assert "se_iso" in server.set_view("iso")
    server.add_3d_shapes([{"type": "sphere", "center": [6, 4, 5], "radius": 1}])
    doc = ezdxf.readfile(drawings / "house.dxf")
    assert doc.header.custom_vars.get("autocad-mcp-view") == "se_iso"
    vp = doc.viewports.get("*Active")
    vp = vp[0] if isinstance(vp, list) else vp
    assert tuple(vp.dxf.direction) == (1, -1, 1)

    # solids written by the server can be read back and measured after reopening
    server.open_drawing(str(drawings / "house.dxf"))
    slab = [m for m in server.measure_3d() if m["type"] == "3DSOLID"][0]
    assert slab["volume"] == pytest.approx(12 * 8 * 0.2)

    server.set_view("top")
    doc = ezdxf.readfile(drawings / "house.dxf")
    vp = doc.viewports.get("*Active")
    vp = vp[0] if isinstance(vp, list) else vp
    assert tuple(vp.dxf.direction) == (0, 0, 1)


def test_handles_are_checked(drawings):
    server.new_drawing("h")
    with pytest.raises(ValueError, match="No shapes found"):
        server.delete_entities(["ABC"])
    with pytest.raises(ValueError, match="Unknown units"):
        server.new_drawing("x", units="furlong")
