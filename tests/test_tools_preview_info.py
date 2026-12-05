"""preview(layout, window), drawing_info and linked files through the server tools, on a
generated plan set in a client folder outside the drawings folder."""

from __future__ import annotations

import hashlib
from pathlib import Path

import ezdxf
import pytest

import autocad_mcp as server
from drawings import plan_set
from test_dwg import real_oda, real_option  # noqa: F401  (real_option is a fixture)


@pytest.fixture
def drawings(tmp_path, monkeypatch):
    d = tmp_path / "drawings"
    d.mkdir()
    monkeypatch.setattr(server, "DRAWINGS_DIR", d)
    server._set_current(None, None)
    return d


@pytest.fixture
def project(tmp_path):
    """A plan set in a client folder outside the drawings folder."""
    return plan_set(tmp_path / "client", sheets=3, entities=300)


def digest(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def test_preview_tool_notes(drawings, project):
    server.open_drawing(str(project))
    text, image = server.preview(width_px=400)
    assert image.data.startswith(b"\x89PNG")
    assert "Preview of model space" in text and "on frozen/off layers skipped" in text
    assert "(5:1)" in text  # 115 x 24 inches
    assert "3 layout tab(s): PL-00 (1 viewport), PL-01 (1 viewport), PL-02 (1 viewport)" in text
    assert "preview(layout='PL-00')" in text
    assert "Missing linked images" in text and "missing.png" in text
    text, _ = server.preview(width_px=400, layout="PL-01")
    assert "layout 'PL-01'" in text and "layout tab(s)" not in text
    text, _ = server.preview(width_px=400, window=[0, 0, 36, 24])
    assert "area [0, 0] to [36, 24]" in text and "layout tab(s)" not in text


def test_preview_note_without_layouts(drawings):
    server.new_drawing("strip")
    server.add_entities([{"type": "line", "start": [0, 0], "end": [100, 1]}])
    text, _ = server.preview(width_px=300)
    assert "(100:1)" in text and "preview(window=" in text
    server.new_drawing("square")
    server.add_entities([{"type": "circle", "center": [0, 0], "radius": 5}])
    text, _ = server.preview(width_px=300)
    assert "layout tab" not in text and "window=" not in text


def test_preview_returns_text_and_image_over_mcp(drawings, project):
    import anyio

    async def call():
        server.open_drawing(str(project))
        return await server.mcp.call_tool("preview", {"width_px": 300, "layout": "PL-00"})

    result = anyio.run(call)
    kinds = [c.type for c in result.content]
    assert kinds == ["text", "image"], kinds


def test_open_relinks_images_and_xrefs_to_the_originals(drawings, project):
    client = project.parent
    before = digest(client)
    msg = server.open_drawing(str(project))
    assert "Linked images (2 found, 1 missing)" in msg
    work = ezdxf.readfile(server._path)
    files = sorted(Path(d.dxf.filename) for d in work.objects.query("IMAGEDEF"))
    assert files == sorted([client.resolve() / "images" / n
                            for n in ("plan.png", "stamp.png", "missing.png")])
    xrefs = {b.name: Path(b.block.dxf.xref_path) for b in work.blocks if b.block.is_xref}
    assert xrefs == {"BASE": client.resolve() / "xrefs" / "base.dwg",
                     "GONE": client.resolve() / "xrefs" / "gone.dwg"}
    assert not any(p.suffix == ".png" and p.parent != drawings for p in drawings.rglob("*"))
    assert not (drawings / "images").exists()  # nothing copied

    msg = server.save_as("rev B")
    assert "absolute path (not copied)" in msg and "stamp.png (found)" in msg
    saved = ezdxf.readfile(drawings / "rev B.dxf")
    assert sorted(Path(d.dxf.filename) for d in saved.objects.query("IMAGEDEF")) == files
    assert digest(client) == before  # source drawing, images and xrefs untouched


def test_drawing_info_fields(drawings, project):
    server.open_drawing(str(project))
    info = server.drawing_info()
    assert "Layout tabs (3): PL-00 (2 entities, 1 viewport), PL-01 (2 entities, 1 viewport)" in info
    assert "P-PIPE-00 (true colour #0064ff)" in info and "P-PIPE-01 (ACI 2)" in info
    assert "P-FROZEN (ACI 3, frozen)" in info and "P-OFF (ACI 4, off)" in info
    assert "PLAN-MISSING (nosuchfont-voltas.ttf, MISSING)" in info
    assert "Xrefs (1 found, 1 missing): BASE:" in info and "gone.dwg (MISSING)" in info
    assert "Proxy or unsupported objects: 0" in info
    assert "Model space extents: [0.000, 0.000] to [115.0" in info


@real_oda
@pytest.mark.usefixtures("real_option")
def test_dwg_round_trip_keeps_layouts_colours_and_links(drawings, project):
    server.open_drawing(str(project))
    assert "Saved new DWG" in server.save_as_dwg("PL-set", version="R2018")
    msg = server.open_drawing(str(drawings / "PL-set.dwg"))
    assert "Read DWG" in msg
    assert "P-PIPE-00 (true colour #0064ff)" in msg and "P-PIPE-01 (ACI 2)" in msg
    assert "Layout tabs (3): PL-00 (2 entities, 1 viewport)" in msg
    assert "Linked images (2 found, 1 missing)" in msg
    # the converter drops xrefs that are never inserted (GONE); BASE keeps its absolute path
    assert "Xrefs (1 found" in msg and "BASE:" in msg
    text, _ = server.preview(width_px=400, layout="PL-00")
    assert "layout 'PL-00'" in text


def test_preview_errors_reach_the_client(drawings, project):
    import anyio

    async def call(args):
        server.open_drawing(str(project))
        return await server.mcp.call_tool("preview", args)

    for args, message in (({"layout": "PL-09"}, "Layouts: PL-00, PL-01, PL-02"),
                          ({"window": [5, 0, 1, 1]}, "xmin < xmax")):
        with pytest.raises(Exception, match=message):
            anyio.run(call, args)
