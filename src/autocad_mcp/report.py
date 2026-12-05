"""What a drawing contains beyond model-space geometry, and the files it links to.

Linked files (raster images, PDF/DWF/DGN underlays, xrefs) are usually stored relative to
the drawing (e.g. images/plan.png). The server edits a working copy in another folder, so
open_drawing rewrites those links to absolute paths of the original files (relink); the
files themselves are never copied or changed.
"""

from __future__ import annotations

import glob
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Iterator, Optional

from ezdxf.document import Drawing

UNDERLAY_DEFS = "PDFDEFINITION DWFDEFINITION DGNDEFINITION"
PROXY_TYPES = ("ACAD_PROXY_ENTITY", "ACAD_PROXY_OBJECT")


@dataclass
class Link:
    kind: str  # "image", "underlay" or "xref"
    name: str  # image/underlay definition handle or xref block name
    ref: str  # path as stored in the drawing
    path: Path  # where it was found, or where it is expected
    found: bool


def _is_absolute(ref: str) -> bool:
    return ref.startswith(("/", "\\")) or bool(PureWindowsPath(ref).drive)


def resolve(ref: str, base_dir: Optional[Path]) -> tuple[Path, bool]:
    """Find a linked file like AutoCAD does: the stored path (absolute, or relative to the
    drawing's folder), then the file name in the drawing's folder."""
    norm = ref.strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    candidates: list[Path] = []
    if _is_absolute(ref):
        candidates.append(Path(norm if os.sep == "/" else ref))
    elif base_dir is not None:
        candidates.append(base_dir / norm)
    if base_dir is not None and norm:
        candidates.append(base_dir / norm.rsplit("/", 1)[-1])
    for c in candidates:
        if c.is_file():
            return c.resolve(), True
    if _is_absolute(ref) or not candidates:
        return Path(ref), False
    return candidates[0].resolve(), False


def _link_targets(doc: Drawing) -> Iterator[tuple[str, str, object, str]]:
    """(kind, name, dxf namespace, attribute) for every linked file reference."""
    for obj in doc.objects.query("IMAGEDEF"):
        yield "image", obj.dxf.handle, obj.dxf, "filename"
    for obj in doc.objects.query(UNDERLAY_DEFS):
        yield "underlay", obj.dxf.handle, obj.dxf, "filename"
    for block in doc.blocks:
        if block.block is not None and block.block.is_xref:
            yield "xref", block.name, block.block.dxf, "xref_path"


def links(doc: Drawing, base_dir: Optional[Path]) -> list[Link]:
    out = []
    for kind, name, dxf, attr in _link_targets(doc):
        ref = dxf.get(attr, "")
        path, found = resolve(ref, base_dir)
        out.append(Link(kind, name, ref, path, found))
    return out


def relink(doc: Drawing, base_dir: Path) -> list[Link]:
    """Rewrite relative links to absolute paths of the files next to the source drawing,
    so the working copy and anything saved from it still find them."""
    out = []
    for kind, name, dxf, attr in _link_targets(doc):
        ref = dxf.get(attr, "")
        if not ref.strip():
            continue
        path, found = resolve(ref, base_dir)
        if found or not _is_absolute(ref):
            dxf.set(attr, str(path))
        out.append(Link(kind, name, ref, path, found))
    return out


def links_summary(items: list[Link]) -> str:
    if not items:
        return ""
    lines = []
    for kind, label in (("image", "Linked images"), ("underlay", "Underlays"), ("xref", "Xrefs")):
        group = [l for l in items if l.kind == kind]
        if not group:
            continue
        missing = sum(not l.found for l in group)
        entries = []
        for l in group:
            name = f"{l.name}: " if kind == "xref" else ""
            entries.append(f"{name}{l.path} ({'found' if l.found else 'MISSING'})")
        head = f"{label} ({len(group) - missing} found, {missing} missing)"
        lines.append(f"{head}: " + "; ".join(entries))
    return "\n".join(lines)


# ---------- fonts ----------

def _autocad_font_dirs() -> list[Path]:
    if sys.platform == "win32":
        pf = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
        return [Path(p) for p in glob.glob(os.path.join(pf, "Autodesk", "AutoCAD*", "Fonts"))]
    if sys.platform == "darwin":
        return [Path(p) for p in glob.glob(
            "/Applications/Autodesk/AutoCAD*/AutoCAD*.app/Contents/Resources/Fonts")]
    return []


def font_found(font: str, family: str, base_dir: Optional[Path]) -> bool:
    from ezdxf.fonts import fonts
    manager = fonts.font_manager
    if font:
        name = PureWindowsPath(font).name  # handles both separators
        if not Path(name).suffix:
            name += ".shx"
        if manager.has_font(name):
            return True
        folders = [d for d in (base_dir, base_dir / "fonts" if base_dir else None) if d]
        folders += _autocad_font_dirs()
        return any((d / name).is_file() for d in folders)
    if family:
        match = manager.find_font_name(fonts.FontFace(family=family))
        return manager.get_font_face(match).family.lower() == family.lower()
    return False


@dataclass
class StyleFont:
    style: str
    font: str  # font file (SHX/TTF) or TrueType family name
    found: bool
    bigfont: str = ""
    bigfont_found: bool = True


def text_styles(doc: Drawing, base_dir: Optional[Path]) -> list[StyleFont]:
    out = []
    for style in doc.styles:
        if style.dxf.get("flags", 0) & 1:  # shape file used by complex linetypes
            continue
        font = style.dxf.get("font", "")
        family = style.get_extended_font_data()[0] if style.has_extended_font_data else ""
        big = style.dxf.get("bigfont", "")
        out.append(StyleFont(style.dxf.name, font or family, font_found(font, family, base_dir),
                             big, font_found(big, "", base_dir) if big else True))
    return out


def styles_summary(styles: list[StyleFont]) -> str:
    def desc(s: StyleFont) -> str:
        d = f"{s.style} ({s.font or 'no font'}{', found' if s.found else ', MISSING'}"
        if s.bigfont:
            d += f"; big font {s.bigfont}{', found' if s.bigfont_found else ', MISSING'}"
        return d + ")"
    missing = [s for s in styles if not (s.found and s.bigfont_found)]
    head = f"Text styles ({len(styles)}, fonts missing for {len(missing)}; previews use a substitute)"
    if len(styles) <= 12:
        return f"{head}: " + ", ".join(desc(s) for s in styles)
    return f"{head}. Missing: " + (", ".join(desc(s) for s in missing) or "none")


# ---------- layouts, layers, unsupported objects ----------

@dataclass
class LayoutInfo:
    name: str
    entities: int
    viewports: int


def layouts(doc: Drawing) -> list[LayoutInfo]:
    out = []
    for name in doc.layouts.names_in_taborder():
        if name.lower() == "model":
            continue
        layout = doc.layouts.get(name)
        main = [v for v in layout.query("VIEWPORT") if v.dxf.get("id", 0) == 1]
        vps = len(layout.query("VIEWPORT")) - len(main)
        out.append(LayoutInfo(name, len(layout) - len(main), vps))
    return out


def layouts_summary(items: list[LayoutInfo]) -> str:
    if not items:
        return "Layout tabs: none"
    return f"Layout tabs ({len(items)}): " + ", ".join(
        f"{l.name} ({l.entities} {'entity' if l.entities == 1 else 'entities'}, "
        f"{l.viewports} viewport{'' if l.viewports == 1 else 's'})" for l in items)


def layer_desc(layer) -> str:
    if layer.dxf.hasattr("true_color"):
        r, g, b = layer.rgb
        color = f"true colour #{r:02x}{g:02x}{b:02x}"
    else:
        color = f"ACI {layer.color}"
    state = [s for s, on in (("off", not layer.is_on()), ("frozen", layer.is_frozen())) if on]
    return f"{layer.dxf.name} ({', '.join([color, *state])})"


VERTICAL_PREFIXES = ("AEC", "MAP", "AECC", "AECB", "ACPP", "ACMP")


def unsupported(doc: Drawing) -> Counter:
    """By type name: proxy objects (from AutoCAD verticals such as MEP), entity types ezdxf
    can't draw, and non-graphical objects from verticals. Standard AutoCAD objects that
    ezdxf only keeps as data (SCALE, TABLESTYLE, ...) are written back unchanged and not
    counted."""
    from ezdxf.entities.dxfentity import DXFTagStorage

    def from_vertical(name: str) -> bool:
        if name.startswith(VERTICAL_PREFIXES):
            return True
        return any(c.dxf.name == name and c.dxf.get("was_a_proxy", 0)
                   for c in doc.classes.classes.values())

    c: Counter = Counter()
    for e in doc.entitydb.values():
        name = e.dxftype()
        if name in PROXY_TYPES:
            c[name] += 1
        elif isinstance(e, DXFTagStorage) and (e.is_graphic_entity or from_vertical(name)):
            c[name] += 1
    return c


def unsupported_summary(c: Counter) -> str:
    total = sum(c.values())
    if not total:
        return "Proxy or unsupported objects: 0"
    kinds = ", ".join(f"{k} {n}" for k, n in c.most_common(8))
    return f"Proxy or unsupported objects: {total} ({kinds}); they may not show in previews"
