"""Renderer and drawing report on generated plan sets (tests/drawings.py): masks by pixel,
layouts and windows, frozen/off layers, linked files, fonts, layer colours, proxies."""

from __future__ import annotations

from pathlib import Path

import ezdxf
import pytest
from PIL import Image as PILImage

from autocad_mcp import render, report
from drawings import MASK_Y, SHEET_H, SHEET_W, plan_set, sheet_x

WHITE, BLACK = (255, 255, 255), (0, 0, 0)


class Picture:
    """A rendered window whose aspect fits the image exactly, so drawing units map to pixels."""

    def __init__(self, doc, tmp_path, window, *, layout=None, dark=False, px_per_unit=50,
                 document_dir=None):
        self.window = window
        self.scale = px_per_unit
        width = int(round((window[2] - window[0]) * px_per_unit))
        out = tmp_path / f"pic-{layout}-{dark}-{window[0]:.0f}.png"
        self.result = render.render(doc, out, layout=layout, window=list(window), width_px=width,
                                    dark=dark, document_dir=document_dir)
        self.image = PILImage.open(out).convert("RGB")

    def at(self, x, y):
        col = int((x - self.window[0]) * self.scale)
        row = int((self.window[3] - y) * self.scale)
        return self.image.getpixel((col, row))


def is_red(c):
    return c[0] > 180 and c[1] < 90 and c[2] < 90


def near(c, target, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(c, target))


MASK_WINDOW = (0.0, 0.0, 13.0, 17.0)  # sheet 0 corner with the masks


def mask_points(to_view=lambda x, y: (x, y)):
    """(name, point) of each mask over a red line, and a bare point on the red line."""
    return {
        "red line": to_view(1.6, MASK_Y),
        "wipeout": to_view(5.5, MASK_Y),
        "aci7 hatch": to_view(5.5, MASK_Y + 4),
        "white hatch": to_view(5.5, MASK_Y + 8),
        "mtext mask": to_view(3.32, MASK_Y + 12),  # inside the mask border, left of the text
    }


@pytest.mark.parametrize("dark", [False, True])
def test_masks_in_model_space(tmp_path, dark):
    doc = ezdxf.readfile(plan_set(tmp_path / "set", sheets=1, entities=0))
    pic = Picture(doc, tmp_path, MASK_WINDOW, dark=dark)
    p = {k: pic.at(*v) for k, v in mask_points().items()}
    background, foreground = (BLACK, WHITE) if dark else (WHITE, BLACK)
    assert is_red(p["red line"]), p
    assert near(p["wipeout"], background), p
    assert near(p["aci7 hatch"], foreground), p  # ACI 7 plots black on white, white on black
    assert near(p["white hatch"], WHITE), p  # true colour white stays white
    assert near(p["mtext mask"], background), p


@pytest.mark.parametrize("dark", [False, True])
def test_mtext_mask_colours(tmp_path, dark):
    doc = ezdxf.new()
    msp = doc.modelspace()
    for k, color in enumerate([7, (255, 255, 255), 1]):  # ACI 7, true white, red
        y = 1 + 3 * k
        msp.add_line((0, y), (10, y), dxfattribs={"color": 3, "lineweight": 100})  # green
        mtext = msp.add_mtext("{\\fArial|b0|i0;M}", dxfattribs={"char_height": 1})
        mtext.set_location((4, y + 0.5))
        mtext.set_bg_color(color, scale=1.5)
    pic = Picture(doc, tmp_path, (0.0, 0.0, 10.0, 10.0), dark=dark)
    background = BLACK if dark else WHITE
    assert near(pic.at(1, 1), (0, 255, 0), 80)  # line outside the masks
    assert near(pic.at(3.7, 1), background)  # ACI 7 mask: drawing background
    assert near(pic.at(3.7, 4), background)  # true white mask: drawing background
    assert is_red(pic.at(3.7, 7))  # coloured masks keep their colour


def test_masks_through_a_layout_viewport(tmp_path):
    doc = ezdxf.readfile(plan_set(tmp_path / "set", sheets=1, entities=0))
    k = (SHEET_H - 1) / SHEET_H  # viewport scale: model 24 high shown 23 high

    def to_paper(x, y):
        return SHEET_W / 2 + (x - SHEET_W / 2) * k, SHEET_H / 2 + (y - SHEET_H / 2) * k

    pic = Picture(doc, tmp_path, MASK_WINDOW, layout="PL-00")
    assert pic.result.space == "layout 'PL-00'"
    p = {k_: pic.at(*v) for k_, v in mask_points(to_paper).items()}
    assert is_red(p["red line"]), p
    assert near(p["wipeout"], WHITE) and near(p["mtext mask"], WHITE), p
    assert near(p["aci7 hatch"], BLACK) and near(p["white hatch"], WHITE), p


def test_frozen_and_off_layers_are_skipped(tmp_path):
    doc = ezdxf.readfile(plan_set(tmp_path / "set", sheets=3, entities=0))
    for i in (1, 2):  # P-FROZEN circle on sheet 1, P-OFF circle on sheet 2 (red, r=3)
        cx = sheet_x(i) + 18
        pic = Picture(doc, tmp_path, (cx - 4, 8.0, cx + 4, 16.0))
        assert not is_red(pic.at(cx + 3, 12)) and not is_red(pic.at(cx, 15))
        assert pic.result.hidden == 2  # skipped by layer before any window test


def test_linked_image_resolved_against_the_source_folder(tmp_path):
    src = plan_set(tmp_path / "set", sheets=2, entities=0)
    doc = ezdxf.readfile(src)
    report.relink(doc, src.parent)
    work = tmp_path / "elsewhere" / "work.dxf"
    work.parent.mkdir()
    doc.saveas(work)
    # images\stamp.png (red) on sheet 1, rendered from a copy in another folder
    pic = Picture(ezdxf.readfile(work), tmp_path, (sheet_x(1) + 24, 1.0, sheet_x(1) + 34, 7.0),
                  document_dir=work.parent)
    assert near(pic.at(sheet_x(1) + 29, 4), (200, 40, 40)), pic.at(sheet_x(1) + 29, 4)


def test_window_and_layout_cull_entities(tmp_path):
    doc = ezdxf.readfile(plan_set(tmp_path / "set", sheets=4, entities=2000))
    full = render.render(doc, tmp_path / "full.png", width_px=400)
    win = render.render(doc, tmp_path / "win.png", window=[0, 0, SHEET_W, SHEET_H], width_px=400)
    sheet = render.render(doc, tmp_path / "pl.png", layout="PL-02", width_px=400)
    assert full.culled == 0 and full.drawn > 1900
    assert win.culled > 1000 and 300 < win.drawn < 900
    assert sheet.culled > 1000 and 300 < sheet.drawn < 900
    assert sheet.region == pytest.approx((0, 0, SHEET_W, SHEET_H))
    assert full.extreme_aspect and "extents are" in full.notes[0]
    assert not win.extreme_aspect and not sheet.extreme_aspect


def test_unknown_layout_and_bad_window(tmp_path):
    doc = ezdxf.readfile(plan_set(tmp_path / "set", sheets=2, entities=0))
    with pytest.raises(ValueError, match="Layouts: PL-00, PL-01"):
        render.render(doc, tmp_path / "x.png", layout="PL-09")
    with pytest.raises(ValueError, match="xmin < xmax"):
        render.render(doc, tmp_path / "x.png", window=[5, 0, 1, 1])
    assert render.render(doc, tmp_path / "x.png", layout="pl-01").space == "layout 'PL-01'"
    assert render.render(doc, tmp_path / "x.png", layout="Model").space == "model space"


def test_resolve_order(tmp_path):
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "a.png").write_bytes(b"x")
    (tmp_path / "b.png").write_bytes(b"x")
    assert report.resolve("images/a.png", tmp_path) == ((tmp_path / "images" / "a.png").resolve(), True)
    assert report.resolve(".\\images\\a.png", tmp_path)[1]
    # an absolute path from another machine falls back to the file name beside the drawing
    assert report.resolve(r"C:\Projects\Voltas\b.png", tmp_path) == ((tmp_path / "b.png").resolve(), True)
    assert report.resolve("/Volumes/X/b.png", tmp_path)[1]
    assert report.resolve(r"C:\Projects\gone.png", tmp_path) == (Path(r"C:\Projects\gone.png"), False)
    assert report.resolve(str((tmp_path / "images" / "a.png").resolve()), None)[1]


def test_relink_keeps_missing_absolute_paths(tmp_path):
    doc = ezdxf.new()
    doc.add_image_def(r"C:\Projects\gone.png", size_in_pixel=(1, 1))
    report.relink(doc, tmp_path)
    assert doc.objects.query("IMAGEDEF")[0].dxf.filename == r"C:\Projects\gone.png"


def test_font_beside_the_drawing_counts_as_found(tmp_path):
    from ezdxf.fonts import fonts
    src = plan_set(tmp_path / "set", sheets=1, entities=0)
    doc = ezdxf.readfile(src)
    doc.styles.add("CLIENT", font="voltas-client.shx")
    doc.styles.add("CLIENT-WIN", font=r"C:\Fonts\voltas-client.shx")
    styles = {s.style: s for s in report.text_styles(doc, src.parent)}
    assert not styles["CLIENT"].found and not styles["PLAN-MISSING"].found
    (src.parent / "voltas-client.shx").write_bytes(b"AutoCAD-86 shapes 1.0")
    styles = {s.style: s for s in report.text_styles(doc, src.parent)}
    assert styles["CLIENT"].found and styles["CLIENT-WIN"].found
    assert styles["PLAN-TTF"].found == fonts.font_manager.has_font("DejaVuSans.ttf")


def test_layer_colours():
    doc = ezdxf.new()
    doc.layers.add("A", color=1)
    b = doc.layers.add("B", color=5)
    b.rgb = (255, 128, 0)
    c = doc.layers.add("C", color=7)
    c.off()
    descs = {l.dxf.name: report.layer_desc(l) for l in doc.layers}
    assert descs["A"] == "A (ACI 1)" and descs["B"] == "B (true colour #ff8000)"
    assert descs["C"] == "C (ACI 7, off)"


def test_unsupported_objects_are_counted(tmp_path):
    doc = ezdxf.new()
    doc.modelspace().add_line((0, 0), (1, 1))
    doc.saveas(tmp_path / "a.dxf")
    text = (tmp_path / "a.dxf").read_text()
    proxy = ("  0\nACAD_PROXY_ENTITY\n  5\nABC1\n330\n1F\n100\nAcDbEntity\n  8\n0\n"
             "100\nAcDbProxyEntity\n 90\n498\n 91\n499\n 95\n0\n 70\n0\n")
    entity = "  0\nVOLTAS_PIPE\n  5\nABC2\n330\n1F\n100\nAcDbEntity\n  8\n0\n100\nAcDbVoltasPipe\n"
    vertical = "  0\nAEC_THING\n  5\nABC3\n330\n0\n100\nAcDbAecThing\n  1\nhello\n"
    data = "  0\nVOLTAS_DATA\n  5\nABC4\n330\n0\n100\nAcDbVoltasData\n  1\nhello\n"
    end_of_entities = text.index("  0\nENDSEC", text.index("ENTITIES\n"))
    text = text[:end_of_entities] + proxy + entity + text[end_of_entities:]
    end_of_objects = text.rfind("  0\nENDSEC", 0, text.index("  0\nEOF"))
    text = text[:end_of_objects] + vertical + data + text[end_of_objects:]
    (tmp_path / "b.dxf").write_text(text)
    c = report.unsupported(ezdxf.readfile(tmp_path / "b.dxf"))
    # VOLTAS_DATA is kept as data and written back unchanged, like SCALE or TABLESTYLE
    assert c == {"ACAD_PROXY_ENTITY": 1, "VOLTAS_PIPE": 1, "AEC_THING": 1}
    assert report.unsupported_summary(c).startswith("Proxy or unsupported objects: 3 (")
