"""Generated drawings that look like a real plan set, for tests and scripts/bench_preview.py."""

from __future__ import annotations

import random
from pathlib import Path

import ezdxf
from ezdxf.document import Drawing

SHEET_W, SHEET_H, GAP = 36.0, 24.0, 3.5  # ARCH D sheets in inches, drawn side by side
RED, MASK_Y = 1, 2.0


def sheet_x(i: int) -> float:
    return i * (SHEET_W + GAP)


def write_png(path: Path, size=(40, 20), color=(30, 120, 200)) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)


def plan_set(folder: Path, *, sheets: int = 8, entities: int = 2000, name: str = "PL-set",
             seed: int = 1) -> Path:
    """A DXF in `folder` with `sheets` sheets side by side in model space (inches), one
    paper-space layout per sheet (PL-00...) with a viewport on it, and:
    - layers with ACI and true colours, one frozen and one off layer
    - on sheet 0, drawn after everything else: a WIPEOUT, an ACI 7 solid hatch, a true-white
      solid hatch and an MTEXT with a 'use background colour' mask, each over a red line
    - linked images images/plan.png (found), images\\stamp.png (found, Windows separator)
      and images/missing.png (missing), relative to the drawing
    - text styles with a found TTF font and a missing font
    - an xref xrefs/base.dwg (found) and xrefs/gone.dwg (missing)
    """
    rnd = random.Random(seed)
    folder.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 1
    doc.header["$MEASUREMENT"] = 0
    layers = []
    for i in range(12):
        layer = doc.layers.add(f"P-PIPE-{i:02d}", color=(i % 6) + 1)
        if i % 3 == 0:
            layer.rgb = (20 * i, 100, 255 - 20 * i)
        layers.append(layer.dxf.name)
    doc.layers.add("P-FROZEN", color=3).freeze()
    doc.layers.add("P-OFF", color=4).off()
    doc.styles.add("PLAN-TTF", font="DejaVuSans.ttf")
    doc.styles.add("PLAN-MISSING", font="nosuchfont-voltas.ttf")

    msp = doc.modelspace()
    for i in range(sheets):
        x0 = sheet_x(i)
        msp.add_lwpolyline([(x0, 0), (x0 + SHEET_W, 0), (x0 + SHEET_W, SHEET_H), (x0, SHEET_H)],
                           close=True)
        msp.add_text(f"SHEET PL-{i:02d}", height=0.5, dxfattribs={"style": "PLAN-TTF"}
                     ).set_placement((x0 + 1, SHEET_H - 1.5))
    msp.add_text("missing font", height=0.3, dxfattribs={"style": "PLAN-MISSING"}
                 ).set_placement((1, SHEET_H - 3))
    # one entity on each hidden layer, far from everything else
    msp.add_circle((sheet_x(1) + 18, 12), 3, dxfattribs={"layer": "P-FROZEN", "color": 1})
    msp.add_circle((sheet_x(2) + 18, 12), 3, dxfattribs={"layer": "P-OFF", "color": 1})

    # linked images relative to the drawing
    write_png(folder / "images" / "plan.png")
    write_png(folder / "images" / "stamp.png", color=(200, 40, 40))
    for k, ref in enumerate(["images/plan.png", "images\\stamp.png", "images/missing.png"]):
        image_def = doc.add_image_def(ref, size_in_pixel=(40, 20))
        msp.add_image(image_def, insert=(sheet_x(k) + 25, 2), size_in_units=(8, 4))

    # xrefs relative to the drawing
    (folder / "xrefs").mkdir(exist_ok=True)
    (folder / "xrefs" / "base.dwg").write_bytes(b"AC1032 xref placeholder")
    doc.add_xref_def("xrefs/base.dwg", "BASE")
    doc.add_xref_def("xrefs\\gone.dwg", "GONE")
    msp.add_blockref("BASE", (0, 0))

    # bulk geometry spread over all sheets
    n = max(0, entities - len(msp))
    for j in range(n):
        x0 = sheet_x(rnd.randrange(sheets))
        x, y = x0 + rnd.uniform(1, SHEET_W - 1), rnd.uniform(1, SHEET_H - 1)
        a = {"layer": layers[j % len(layers)]}
        r = j % 100
        if r < 56:
            msp.add_line((x, y), (x + rnd.uniform(-2, 2), y + rnd.uniform(-2, 2)), dxfattribs=a)
        elif r < 74:
            msp.add_lwpolyline([(x, y), (x + 1, y), (x + 1, y + 0.5), (x + 1.5, y + 0.5)], dxfattribs=a)
        elif r < 88:
            msp.add_point((x, y), dxfattribs=a)
        elif r < 93:
            h = msp.add_hatch(color=256, dxfattribs=a)
            h.paths.add_polyline_path([(x, y), (x + 0.2, y), (x + 0.2, y + 0.2), (x, y + 0.2)])
        elif r < 98:
            msp.add_text("2\" CW", height=0.1, dxfattribs=a).set_placement((x, y))
        elif r < 99:
            msp.add_arc((x, y), 0.3, 0, 90, dxfattribs=a)
        else:
            msp.add_circle((x, y), 0.15, dxfattribs=a)

    # masks on sheet 0, drawn last (on top), each over a thick red line at y = MASK_Y + 4 * k
    for k in range(4):
        y = MASK_Y + 4 * k
        msp.add_line((1, y), (12, y), dxfattribs={"color": RED, "lineweight": 100})
    msp.add_wipeout([(3, MASK_Y - 1), (8, MASK_Y - 1), (8, MASK_Y + 1), (3, MASK_Y + 1)])
    aci7 = msp.add_hatch(color=7)
    aci7.paths.add_polyline_path([(3, MASK_Y + 3), (8, MASK_Y + 3), (8, MASK_Y + 5), (3, MASK_Y + 5)])
    white = msp.add_hatch()
    white.rgb = (255, 255, 255)
    white.paths.add_polyline_path([(3, MASK_Y + 7), (8, MASK_Y + 7), (8, MASK_Y + 9), (3, MASK_Y + 9)])
    mask = msp.add_mtext("{\\fArial|b0|i0;MASKED}", dxfattribs={"char_height": 0.6})
    mask.set_location((3.5, MASK_Y + 12.4))
    mask.set_bg_color("canvas", scale=1.5)  # 'use drawing background colour'

    for i in range(sheets):
        layout = doc.layouts.new(f"PL-{i:02d}")
        layout.page_setup(size=(SHEET_W, SHEET_H), margins=(0, 0, 0, 0), units="inch", scale=1)
        layout.add_viewport(center=(SHEET_W / 2, SHEET_H / 2), size=(SHEET_W - 1, SHEET_H - 1),
                            view_center_point=(sheet_x(i) + SHEET_W / 2, SHEET_H / 2),
                            view_height=SHEET_H)
        layout.add_text(f"TITLE PL-{i:02d}", height=0.4).set_placement((1, 0.6))
    for name_ in ("Layout1",):
        if name_ in doc.layouts:
            doc.layouts.delete(name_)

    path = folder / f"{name}.dxf"
    doc.saveas(path)
    return path


def read(path: Path) -> Drawing:
    return ezdxf.readfile(path)
