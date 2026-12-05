"""Write a small sample DWG (layers, hatch, block with attribute, text, a second layout with a
viewport, and a raster image linked as images/logo.png next to the DWG) for trying
scripts/dwg_check.py. Needs the ODA File Converter.

    uv run python scripts/make_sample_dwg.py "<new file.dwg>"
"""

from __future__ import annotations

import sys
from pathlib import Path

import ezdxf

from autocad_mcp import dwg


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].lower().endswith(".dwg"):
        raise SystemExit(__doc__)
    out = Path(sys.argv[1]).expanduser()
    doc = ezdxf.new("R2013", setup=True)
    doc.header["$INSUNITS"] = 4  # mm
    doc.layers.add("WALLS", color=7)
    doc.layers.add("DUCTS", color=4)
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (4000, 0), (4000, 3000), (0, 3000)], close=True,
                       dxfattribs={"layer": "WALLS"})
    msp.add_line((500, 2500), (3500, 2500), dxfattribs={"layer": "DUCTS"})
    hatch = msp.add_hatch(color=2)
    hatch.set_pattern_fill("ANSI31", scale=10)
    hatch.paths.add_polyline_path([(0, 0), (500, 0), (500, 500)], is_closed=True)
    msp.add_text("PLANT ROOM", height=200).set_placement((1000, 1500))
    msp.add_mtext("AHU-1\\PSUPPLY 2.5 m3/s").set_location((100, 2800))
    tag = doc.blocks.new("TAG")
    tag.add_circle((0, 0), 50)
    tag.add_attdef("NO", (0, 0), dxfattribs={"height": 30})
    msp.add_blockref("TAG", (2000, 2000)).add_auto_attribs({"NO": "AHU-1"})
    # a raster image linked relative to the drawing, as offices usually keep them
    from PIL import Image
    (out.parent / "images").mkdir(parents=True, exist_ok=True)
    logo = out.parent / "images" / "logo.png"
    if not logo.exists():
        Image.new("RGB", (64, 32), (0, 90, 160)).save(logo)
    msp.add_image(doc.add_image_def("images/logo.png", size_in_pixel=(64, 32)),
                  insert=(3000, 100), size_in_units=(800, 400))
    sheet = doc.layouts.new("Sheet 2")
    sheet.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    sheet.add_viewport(center=(210, 148.5), size=(400, 280), view_center_point=(2000, 1500),
                       view_height=3200)
    sheet.add_line((0, 0), (100, 100))
    try:
        dwg.export_dwg(doc, out, "R2013")
    except (dwg.DWGUnavailable, FileExistsError) as exc:
        raise SystemExit(str(exc)) from None
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
