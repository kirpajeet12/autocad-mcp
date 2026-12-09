"""AutoCAD MCP server for macOS and Windows.

Claude builds and edits 2D and 3D DXF drawings with ezdxf, renders PNG previews
(flat plans and shaded 3D views) so it can see its own work, and opens the result
in AutoCAD. DWG files are read and written
through the ODA File Converter.
"""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf import bbox, colors
from ezdxf.document import Drawing
from ezdxf.lldxf.const import acad_release
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from autocad_mcp import dwg, launcher, plan, solids

import logging
logging.getLogger("ezdxf").setLevel(logging.WARNING)

# `or`: plugin settings left empty arrive as "" and mean "use the default"
DRAWINGS_DIR = Path(os.path.expandvars(
    os.environ.get("AUTOCAD_MCP_DIR") or str(Path.home() / "AutoCAD-Claude"))).expanduser()
AUTOCAD_APP = os.environ.get("AUTOCAD_APP") or "AutoCAD 2027"
STARTUP_WAIT = float(os.environ.get("AUTOCAD_STARTUP_WAIT") or "20")
UNITS = {"unitless": 0, "in": 1, "ft": 2, "mm": 4, "cm": 5, "m": 6}

mcp = MCPServer(
    "autocad",
    instructions=(
        "Draw in AutoCAD on macOS or Windows, in 2D and 3D. Workflow: new_drawing or "
        "open_drawing -> add_layer -> add_entities (2D, batch many shapes in one call) and/or "
        "add_3d_shapes (boxes, cylinders, extrusions... as meshes or 3D solids) -> preview "
        "(2D plan) or preview_3d (shaded 3D view) to check your work (check_drawing lists text "
        "crossed by lines) -> open_in_autocad. "
        "Use set_view to make AutoCAD open on an isometric view for 3D models. Every edit auto-saves the DXF. Coordinates are in the "
        "drawing's units. Entities are identified by their handle (hex string). "
        "open_drawing reads a DXF or DWG into a working DXF copy in the drawings folder (the "
        "original is never changed); save_as and save_as_dwg write new files and never "
        "overwrite."
    ),
)

class DrawingError(ToolError, ValueError):
    """Error shown to the model as a tool error (also a ValueError for callers/tests)."""


def _ann(title: str, *, read_only: bool = False, destructive: bool = False,
         idempotent: bool = False) -> dict:
    """Tool title plus annotations. Every tool works on local files only (closed world)."""
    return {
        "title": title,
        "annotations": ToolAnnotations(
            title=title,
            read_only_hint=read_only,
            destructive_hint=None if read_only else destructive,
            idempotent_hint=idempotent,
            open_world_hint=False,
        ),
    }


_doc: Drawing | None = None
_path: Path | None = None
_source: Path | None = None  # DXF/DWG the current drawing was read from (never written)
_source_version: str | None = None
_edits = 0  # incremented on every saved edit
_last_dwg: tuple[Path, int] | None = None  # last save_as_dwg target and _edits at that time


# ---------- helpers ----------

def _require() -> Drawing:
    if _doc is None:
        raise DrawingError("No drawing is open. Call new_drawing or open_drawing first.")
    return _doc


# Custom drawing property on every DXF the server writes; only such files inside the
# drawings folder are edited in place, everything else is opened as a read-only source.
_MARKER, _MARKER_VALUE = "autocad-mcp", "working copy"
_VIEW_VAR = "autocad-mcp-view"  # view AutoCAD opens on (set_view), kept in the DXF


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())


def _save(edit: bool = True) -> None:
    global _edits
    if edit:
        _edits += 1
    if _doc is not None and _path is not None:
        if _source is not None and _same_file(_path, _source):
            raise DrawingError(f"Refusing to write the source file {_source}.")
        if not _doc.header.custom_vars.has_tag(_MARKER):
            _doc.header.custom_vars.append(_MARKER, _MARKER_VALUE)
        from ezdxf import zoom
        if len(_doc.modelspace()):
            zoom.extents(_doc.modelspace(), factor=1.1)  # AutoCAD opens framed on the drawing
            view = _doc.header.custom_vars.get(_VIEW_VAR)
            if view and view != "top":
                solids.apply_view(_doc, view)  # zoom.extents resets the view to plan
        try:
            _doc.saveas(_path)
        except PermissionError as exc:  # Windows locks files that another program has open
            raise DrawingError(
                f"Cannot write {_path} ({exc.strerror or exc}). It is probably open in "
                f"AutoCAD or another program: close it there, or use save_as with a new "
                f"name. The change is kept in memory and will be saved on the next edit."
            ) from exc


_INVALID_NAME_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                   *(f"LPT{i}" for i in range(1, 10))}


def _safe_filename(name: str) -> str:
    """File name that is valid on Windows and macOS, so drawings can be shared.
    (On Windows a ':' would otherwise silently write an NTFS alternate data stream.)"""
    name = _INVALID_NAME_CHARS.sub("_", name).rstrip(" .") or "drawing"
    if name.split(".")[0].upper() in _RESERVED_NAMES:
        name = "_" + name
    return name


def _resolve(name_or_path: str, for_write: bool = False, suffix: str = ".dxf") -> Path:
    p = Path(name_or_path).expanduser()
    if not p.is_absolute():
        p = DRAWINGS_DIR / p
    if for_write:
        p = p.with_name(_safe_filename(p.name))
    if p.suffix.lower() != suffix:
        p = p.with_suffix(suffix)
    return p


def _is_dwg(name: str) -> bool:
    return Path(name).suffix.lower() == ".dwg"


def _set_current(doc: Drawing, path: Path, source: Path | None = None,
                 source_version: str | None = None) -> None:
    global _doc, _path, _source, _source_version, _last_dwg
    _doc, _path = doc, path
    _source, _source_version, _last_dwg = source, source_version, None


def _new_file(requested: Path) -> Path:
    """`requested`, or 'name (2).ext'... if it exists; never the source file."""
    requested.parent.mkdir(parents=True, exist_ok=True)
    target = dwg.unique_path(requested)
    if _source is not None and _same_file(target, _source):
        target = dwg.unique_path(target.with_name(f"{target.stem} (2){target.suffix}"))
    return target


def _not_overwritten(target: Path, requested: Path) -> str:
    return f"; {requested.name} already exists, so it was not overwritten" if target != requested else ""


def _working_copy(src: Path) -> Path:
    return _new_file(DRAWINGS_DIR / f"{_safe_filename(src.stem)}.dxf")


def _is_working_file(path: Path, doc: Drawing) -> bool:
    return (path.resolve().is_relative_to(DRAWINGS_DIR.resolve())
            and doc.header.custom_vars.get(_MARKER) == _MARKER_VALUE)


def _entities(handles: list[str]) -> tuple[list, list[str]]:
    """Model-space entities for these handles, plus the handles that weren't found."""
    msp = _require().modelspace()
    found, missing = [], []
    for h in handles:
        e = _doc.entitydb.get(str(h).upper())
        if e is not None and e.is_alive and e in msp:
            found.append(e)
        else:
            missing.append(h)
    if not found:
        raise DrawingError(f"No shapes found in model space for handles {missing}. "
                           "Use list_entities to see valid handles.")
    return found, missing


def _missing_note(missing: list[str]) -> str:
    return f" Not found: {missing}" if missing else ""


def _attribs(spec: dict) -> dict:
    a: dict[str, Any] = {"layer": spec.get("layer", "0")}
    if "color" in spec:
        a["color"] = _color(spec["color"])
    if "linetype" in spec:
        a["linetype"] = spec["linetype"]
    return a


_NAMED = {"red": 1, "yellow": 2, "green": 3, "cyan": 4, "blue": 5, "magenta": 6,
          "white": 7, "black": 7, "gray": 8, "grey": 8, "lightgray": 9, "bylayer": 256}


def _color(c: int | str) -> int:
    if isinstance(c, int):
        return c
    if c.lower() in _NAMED:
        return _NAMED[c.lower()]
    return int(c)


def _xy(p) -> tuple[float, float]:
    return (float(p[0]), float(p[1]))


def _add_one(msp, spec: dict):
    t = spec["type"].lower()
    a = _attribs(spec)
    if t == "line":
        return msp.add_line(_xy(spec["start"]), _xy(spec["end"]), dxfattribs=a)
    if t == "circle":
        return msp.add_circle(_xy(spec["center"]), float(spec["radius"]), dxfattribs=a)
    if t == "arc":
        return msp.add_arc(_xy(spec["center"]), float(spec["radius"]),
                           float(spec["start_angle"]), float(spec["end_angle"]), dxfattribs=a)
    if t == "polyline":
        pts = [_xy(p) for p in spec["points"]]
        return msp.add_lwpolyline(pts, close=bool(spec.get("closed", False)), dxfattribs=a)
    if t == "rectangle":
        x, y = _xy(spec["corner"])
        w, h = float(spec["width"]), float(spec["height"])
        return msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                                  close=True, dxfattribs=a)
    if t == "text":
        a["height"] = float(spec.get("height", 2.5))
        a["rotation"] = float(spec.get("rotation", 0))
        return msp.add_text(spec["text"], dxfattribs=a).set_placement(_xy(spec["position"]))
    if t == "mtext":
        a["char_height"] = float(spec.get("height", 2.5))
        m = msp.add_mtext(spec["text"], dxfattribs=a)
        m.set_location(_xy(spec["position"]))
        if "width" in spec:
            m.dxf.width = float(spec["width"])
        return m
    if t == "dimension":
        p1, p2 = _xy(spec["p1"]), _xy(spec["p2"])
        angle = spec.get("angle")
        if angle is None:  # aligned with the measured points
            angle = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
        # text/arrow size: explicit, else scaled to the measured length so it stays readable
        th = float(spec.get("text_height") or max(2.5, math.dist(p1, p2) / 25))
        dim = msp.add_linear_dim(base=_xy(spec["base"]), p1=p1, p2=p2, angle=float(angle),
                                 dimstyle="EZDXF", dxfattribs=a,
                                 override={"dimlfac": 1, "dimtxt": th, "dimasz": th * 0.8,
                                           "dimexe": th * 0.5, "dimexo": th * 0.3, "dimgap": th * 0.3})
        dim.render()
        return dim.dimension
    if t == "hatch":
        h = msp.add_hatch(color=a.get("color", 256), dxfattribs={"layer": a["layer"]})
        pattern = spec.get("pattern", "SOLID").upper()
        if pattern != "SOLID":
            h.set_pattern_fill(pattern, scale=float(spec.get("scale", 1)))
        h.paths.add_polyline_path([_xy(p) for p in spec["points"]], is_closed=True)
        return h
    if t == "point":
        return msp.add_point(_xy(spec["position"]), dxfattribs=a)
    raise DrawingError(f"Unknown entity type '{t}'")


def _describe(e) -> dict:
    d: dict[str, Any] = {"handle": e.dxf.handle, "type": e.dxftype(), "layer": e.dxf.layer}
    t = e.dxftype()
    r = lambda v: [round(v[0], 4), round(v[1], 4)]  # noqa: E731
    if t == "LINE":
        d.update(start=r(e.dxf.start), end=r(e.dxf.end))
    elif t == "CIRCLE":
        d.update(center=r(e.dxf.center), radius=round(e.dxf.radius, 4))
    elif t == "ARC":
        d.update(center=r(e.dxf.center), radius=round(e.dxf.radius, 4),
                 start_angle=e.dxf.start_angle, end_angle=e.dxf.end_angle)
    elif t == "LWPOLYLINE":
        d.update(points=[r(p) for p in e.get_points("xy")], closed=e.closed)
    elif t in ("TEXT", "MTEXT"):
        d.update(text=e.plain_text() if t == "MTEXT" else e.dxf.text,
                 position=r(e.dxf.insert))
    elif t == "INSERT":
        d.update(block=e.dxf.name, position=r(e.dxf.insert))
    elif t == "DIMENSION":
        d.update(measurement=round(e.get_measurement(), 4))
    elif t in ("MESH", "3DSOLID", "POLYFACE", "3DFACE"):
        m = solids.measure(e)
        d.update({k: m[k] for k in ("bbox_min", "bbox_max", "volume") if k in m})
    if t == "LINE" and (e.dxf.start.z or e.dxf.end.z):
        d.update(start=[round(v, 4) for v in e.dxf.start], end=[round(v, 4) for v in e.dxf.end])
    elif t == "POLYLINE" and e.is_3d_polyline:
        d.update(points=[[round(v, 4) for v in p] for p in e.points()], closed=e.is_closed)
    return d


# ---------- tools ----------

@mcp.tool(**_ann("New drawing"))
def new_drawing(name: str, units: str = "mm") -> str:
    """Create a new empty drawing (DXF, AutoCAD 2018 format) and make it current.
    name: file name or path (saved under ~/AutoCAD-Claude by default). A .dwg name
    creates the working .dxf; call save_as_dwg to write the DWG.
    units: mm, cm, m, in, ft, or unitless."""
    if units not in UNITS:
        raise DrawingError(f"Unknown units '{units}'. Use one of: {', '.join(UNITS)}")
    requested = _resolve(name, for_write=True)
    _set_current(None, None)
    path = _new_file(requested)
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = UNITS[units]
    doc.header["$MEASUREMENT"] = 0 if units in ("in", "ft") else 1
    _set_current(doc, path)
    _save()
    hint = f"; call save_as_dwg('{Path(name).name}') to write the DWG" if _is_dwg(name) else ""
    return f"Created {path} ({units}){_not_overwritten(path, requested)}{hint}"


@mcp.tool(**_ann("Open drawing"))
def open_drawing(path: str) -> str:
    """Open an existing DXF or DWG file and make it current. The file is read into a new
    working DXF in the drawings folder and is never modified (DWGs are converted with the
    ODA File Converter). Only the server's own working files in the drawings folder are
    edited in place. Use save_as or save_as_dwg to write new revisions."""
    if _is_dwg(path):
        return _open_dwg(_resolve(path, suffix=".dwg"))
    p = _resolve(path)
    if not p.is_file():
        raise DrawingError(f"File not found: {p}")
    try:
        doc = ezdxf.readfile(p)
    except (OSError, ezdxf.DXFError) as exc:
        raise DrawingError(f"Could not read {p} as DXF: {exc}") from exc
    if _is_working_file(p, doc):
        _set_current(doc, p)
        return drawing_info()
    _set_current(None, None)
    work = _working_copy(p)
    _set_current(doc, work, source=p.resolve(),
                 source_version=acad_release.get(doc.dxfversion, doc.dxfversion))
    _save()
    return (f"Read DXF {p} (read-only). Editing the working copy {work}; {p.name} is not "
            f"changed. Use save_as or save_as_dwg to write new revisions.\n{drawing_info()}")


def _open_dwg(src: Path) -> str:
    if not src.is_file():
        raise DrawingError(f"File not found: {src}")
    try:
        doc, version = dwg.read_dwg(src)
    except dwg.DWGUnavailable as exc:
        return str(exc)
    _set_current(None, None)
    work = _working_copy(src)
    _set_current(doc, work, source=src.resolve(), source_version=version)
    _save()
    return (f"Read DWG {src} ({version}). Editing the working copy {work}; the DWG is not "
            f"changed. Use save_as_dwg to write a new DWG revision.\n{drawing_info()}")


@mcp.tool(**_ann("List drawings", read_only=True))
def list_drawings() -> list[str]:
    """List DXF and DWG files in the drawings folder (~/AutoCAD-Claude)."""
    DRAWINGS_DIR.mkdir(parents=True, exist_ok=True)
    # suffix check instead of glob("*.dxf"): globbing is case-sensitive on macOS/Linux,
    # and files from Windows are often named *.DXF
    return sorted(str(p) for p in DRAWINGS_DIR.rglob("*")
                  if p.suffix.lower() in (".dxf", ".dwg") and p.is_file())


@mcp.tool(**_ann("Drawing info", read_only=True))
def drawing_info() -> str:
    """Summary of the current drawing: path, units, layers, entity counts, extents."""
    doc = _require()
    msp = doc.modelspace()
    counts: dict[str, int] = {}
    for e in msp:
        counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
    ext = bbox.extents(msp)
    units = {v: k for k, v in UNITS.items()}.get(doc.header.get("$INSUNITS", 0), "?")
    layers = [f"{l.dxf.name} (color {l.color})" for l in doc.layers]
    if not ext.has_data:
        extents = "empty"
    elif abs(ext.extmin.z) > 1e-9 or abs(ext.extmax.z) > 1e-9:
        extents = (f"[{ext.extmin.x:.3f}, {ext.extmin.y:.3f}, {ext.extmin.z:.3f}] to "
                   f"[{ext.extmax.x:.3f}, {ext.extmax.y:.3f}, {ext.extmax.z:.3f}] (3D)")
    else:
        extents = (f"[{ext.extmin.x:.3f}, {ext.extmin.y:.3f}] to "
                   f"[{ext.extmax.x:.3f}, {ext.extmax.y:.3f}]")
    info = (f"File: {_path}\nUnits: {units}\nLayers: {', '.join(layers)}\n"
            f"Entities: {counts or 'none'}\nExtents: {extents}")
    if _source is not None:
        info += (f"\nSource {_source.suffix.lstrip('.').upper()}: {_source} "
                 f"({_source_version}, read-only)")
    if _last_dwg is not None:
        info += f"\nLast DWG saved: {_last_dwg[0]}"
    return info


@mcp.tool(**_ann("Add or update layer", idempotent=True))
def add_layer(name: str, color: int | str = 7, linetype: str = "Continuous",
              lineweight: int = -3) -> str:
    """Create or update a layer. color: ACI number (1 red, 2 yellow, 3 green, 4 cyan,
    5 blue, 6 magenta, 7 white/black, 8 gray) or a name. linetype: Continuous, DASHED,
    CENTER, HIDDEN, PHANTOM, DOT... lineweight in 1/100 mm (e.g. 50 = 0.50mm), -3 default."""
    doc = _require()
    if name in doc.layers:
        layer = doc.layers.get(name)
    else:
        layer = doc.layers.add(name)
    layer.color = _color(color)
    layer.dxf.linetype = linetype
    layer.dxf.lineweight = lineweight
    _save()
    return f"Layer '{name}' ready"


@mcp.tool(**_ann("Add shapes"))
def add_entities(entities: list[dict]) -> str:
    """Add many entities in one call. Each item is a dict with "type" plus fields:
    - line: start [x,y], end [x,y]
    - circle: center, radius
    - arc: center, radius, start_angle, end_angle (degrees, counter-clockwise)
    - polyline: points [[x,y],...], closed (bool)
    - rectangle: corner [x,y] (lower-left), width, height
    - text: text, position, height, rotation
    - mtext: text (use \\P for new line), position (top-left), height, width
    - dimension: p1, p2 (measured points), base (point the dimension line passes
      through), angle (0 horizontal, 90 vertical; omit to align with p1->p2),
      text_height (optional; auto-scales to the length if omitted)
    - hatch: points (closed boundary), pattern (SOLID, ANSI31, ...), scale
    - point: position
    Optional on all: layer, color, linetype.
    Returns the handles of the created entities."""
    msp = _require().modelspace()
    handles, errors = [], []
    for i, spec in enumerate(entities):
        try:
            handles.append(_add_one(msp, spec).dxf.handle)
        except Exception as exc:  # keep going, report per item
            errors.append(f"#{i} ({spec.get('type')}): {exc}")
    _save()
    out = f"Added {len(handles)} entities: {handles}"
    return out + (f"\nErrors: {errors}" if errors else "")


@mcp.tool(**_ann("List shapes", read_only=True))
def list_entities(layer: str | None = None, entity_type: str | None = None,
                  limit: int = 200) -> list[dict]:
    """List entities in model space with their geometry. Filter by layer and/or type
    (LINE, CIRCLE, ARC, LWPOLYLINE, TEXT, MTEXT, INSERT, DIMENSION, HATCH)."""
    out = []
    for e in _require().modelspace():
        if layer and e.dxf.layer != layer:
            continue
        if entity_type and e.dxftype() != entity_type.upper():
            continue
        out.append(_describe(e))
        if len(out) >= limit:
            break
    return out


@mcp.tool(**_ann("Delete shapes", destructive=True, idempotent=True))
def delete_entities(handles: list[str]) -> str:
    """Delete entities by handle."""
    found, missing = _entities(handles)
    msp = _doc.modelspace()
    for e in found:
        msp.delete_entity(e)
    _save()
    return f"Deleted {len(found)} of {len(handles)}." + _missing_note(missing)


@mcp.tool(**_ann("Move, rotate, scale or copy shapes", destructive=True))
def transform_entities(handles: list[str], dx: float = 0, dy: float = 0,
                       rotate_deg: float = 0, scale: float = 1,
                       base: list[float] | None = None, copy: bool = False,
                       dz: float = 0, rotate_axis: str = "z") -> str:
    """Move / rotate / scale entities (around `base` [x,y] or [x,y,z], default origin).
    rotate_axis: z (in plan, default), x or y (tilt 3D shapes). dz moves up/down.
    With copy=True the originals stay and transformed copies are added.
    Returns resulting handles."""
    from ezdxf.math import Matrix44
    if rotate_axis.lower() not in ("x", "y", "z"):
        raise DrawingError("rotate_axis must be x, y or z")
    doc = _require()
    msp = doc.modelspace()
    b = list(base or [0, 0, 0]) + [0, 0, 0]
    bx, by, bz = float(b[0]), float(b[1]), float(b[2])
    rot = getattr(Matrix44, f"{rotate_axis.lower()}_rotate")(math.radians(rotate_deg))
    m = (Matrix44.translate(-bx, -by, -bz) @ Matrix44.scale(scale) @
         rot @ Matrix44.translate(bx + dx, by + dy, bz + dz))
    found, missing = _entities(handles)
    result = []
    for e in found:
        if copy:
            e = e.copy()
            msp.add_entity(e)
        e.transform(m)
        result.append(e.dxf.handle)
    _save()
    return f"Transformed: {result}" + _missing_note(missing)


@mcp.tool(**_ann("Change shape properties", destructive=True, idempotent=True))
def set_entity_props(handles: list[str], layer: str | None = None,
                     color: int | str | None = None, text: str | None = None) -> str:
    """Change layer, color, or text content of entities."""
    found, missing = _entities(handles)
    for e in found:
        if layer:
            e.dxf.layer = layer
        if color is not None:
            e.dxf.color = _color(color)
        if text is not None and e.dxftype() == "TEXT":
            e.dxf.text = text
        elif text is not None and e.dxftype() == "MTEXT":
            e.text = text
    _save()
    return f"Updated {len(found)} entities." + _missing_note(missing)


@mcp.tool(**_ann("Define block"))
def create_block(name: str, entities: list[dict], base_point: list[float] | None = None) -> str:
    """Define a reusable block (e.g. a door, bolt, symbol) from entity specs (same format
    as add_entities, coordinates relative to base_point). Place it with insert_block."""
    doc = _require()
    if name in doc.blocks:
        raise DrawingError(f"Block '{name}' already exists. Pick another name or insert it.")
    blk = doc.blocks.new(name=name, base_point=tuple((base_point or [0, 0])[:2]))
    for spec in entities:
        _add_one(blk, spec)
    _save()
    return f"Block '{name}' defined with {len(entities)} entities"


@mcp.tool(**_ann("Insert block"))
def insert_block(name: str, position: list[float], rotation: float = 0, scale: float = 1,
                 layer: str = "0", cut_wall: bool = False, opening_width: float | None = None,
                 wall_thickness: float | None = None) -> str:
    """Insert a block reference.
    cut_wall: for a door or window, also trim the wall lines under it and close the cut
    ends with jamb lines. The opening runs along the block's x-axis (rotated with it):
    the block's width, or opening_width from the insertion point. Walls are lines or
    straight polyline segments parallel to that axis within wall_thickness of the
    insertion point (default half the opening width). Insert on a wall face or centre."""
    doc = _require()
    if name not in doc.blocks:
        raise DrawingError(f"No block named '{name}'. Define it with create_block first.")
    msp = doc.modelspace()
    ref = msp.add_blockref(name, _xy(position), dxfattribs={
        "rotation": rotation, "xscale": scale, "yscale": scale, "layer": layer})
    note = ""
    if cut_wall:
        try:
            note = _opening_note(plan.cut_opening(doc, ref, opening_width, wall_thickness))
        except ValueError as e:
            msp.delete_entity(ref)
            raise DrawingError(str(e)) from None
    _save()
    return f"Inserted '{name}' handle {ref.dxf.handle}" + note


def _opening_note(r: dict) -> str:
    if not r["wall_lines_cut"]:
        return (". No wall lines found under it to cut: check rotation (the opening runs "
                "along the block's x-axis), position, or wall_thickness.")
    return (f". Cut a {r['opening_width']:g} opening through {r['wall_lines_cut']} wall "
            f"line(s), added {r['jambs_added']} jamb(s).")


@mcp.tool(**_ann("Check drawing", read_only=True))
def check_drawing() -> dict:
    """Measured check to run with preview: lists text and dimension values whose box is
    crossed by a line (walls, other dimensions, block geometry) or that overlap other
    text, with handles and positions so you can move them. Empty list = no clashes."""
    issues = plan.find_text_clashes(_require())
    return {"clashes": len(issues), "issues": issues}


@mcp.tool(**_ann("Preview drawing", read_only=True))
def preview(width_px: int = 1600, dark: bool = False) -> Image:
    """Render the current drawing (plan view) to a PNG image and return it, so you can
    check the drawing visually. Nothing is written to disk. For 3D models use preview_3d."""
    import io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    if not 200 <= width_px <= 4000:
        raise DrawingError("width_px must be between 200 and 4000")
    from .fonts import ensure_fonts

    ensure_fonts()
    doc = _require()
    fig = plt.figure(figsize=(width_px / 100, width_px / 100 * 0.7), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    cfg = Configuration(
        background_policy=BackgroundPolicy.BLACK if dark else BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace())
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100)
    plt.close(fig)
    return Image(data=buf.getvalue(), format="png")

# ---------- 3D ----------

def _add_3d_one(msp, spec: dict):
    t = str(spec.get("type", "")).lower()
    a = _attribs(spec)
    if t in ("line3d", "3dline"):
        return msp.add_line(solids._v3(spec["start"], "start"), solids._v3(spec["end"], "end"),
                            dxfattribs=a)
    if t in ("polyline3d", "3dpolyline"):
        pts = [solids._v3(p, "points item") for p in spec["points"]]
        if len(pts) < 2:
            raise DrawingError("polyline3d needs at least 2 points")
        return msp.add_polyline3d(pts, close=bool(spec.get("closed", False)), dxfattribs=a)
    if t in ("face3d", "3dface"):
        pts = [solids._v3(p, "points item") for p in spec["points"]]
        if len(pts) not in (3, 4):
            raise DrawingError("face3d needs 3 or 4 points")
        return msp.add_3dface(pts, dxfattribs=a)
    return solids.add_shape(msp, spec, a)


@mcp.tool(**_ann("Add 3D shapes"))
def add_3d_shapes(shapes: list[dict]) -> str:
    """Add 3D shapes in one call. Points are [x, y, z]; sizes in drawing units, angles in
    degrees. Each item is a dict with "type" plus fields:
    - box: origin [x,y,z] (min corner), size [dx,dy,dz]
    - cylinder: center [x,y,z] (centre of the base), radius, height, segments (32)
    - cone: center, radius, height, top_radius (0 = pointed; >0 = frustum)
    - sphere: center, radius, segments (24)
    - torus: center, radius (ring), tube_radius
    - pyramid: center (base centre), size [dx,dy] (or radius + sides), height
    - extrude: points [[x,y],...] closed profile (e.g. a floor plan outline, an L-bracket),
      height, elevation (z of the base); or direction [dx,dy,dz] instead of height
    - revolve: points [[r,z],...] half-profile (r = distance from the axis), center,
      angle (360) - for shafts, vases, bottles, pipes, columns
    - line3d: start, end;  polyline3d: points, closed;  face3d: points (3 or 4)
    Optional on solids: as ("mesh" = editable MESH, default; "solid" = 3DSOLID that AutoCAD
    can UNION/SUBTRACT/SLICE), rotation [rx,ry,rz] degrees about the base point.
    Optional on all: layer, color.
    Returns the handles of the created entities. Check with preview_3d."""
    msp = _require().modelspace()
    handles, errors = [], []
    for i, spec in enumerate(shapes):
        try:
            handles.append(_add_3d_one(msp, spec).dxf.handle)
        except Exception as exc:  # keep going, report per item
            errors.append(f"#{i} ({spec.get('type')}): {exc}")
    _save()
    out = f"Added {len(handles)} 3D shapes: {handles}"
    return out + (f"\nErrors: {errors}" if errors else "")


@mcp.tool(**_ann("Preview 3D model", read_only=True))
def preview_3d(view: str = "iso", width_px: int = 1200, dark: bool = False,
               layer: str | None = None) -> Image:
    """Render the model as a shaded 3D image and return it, so you can check 3D work.
    view: iso (= se_iso), sw_iso, ne_iso, nw_iso, top, bottom, front, back, left, right.
    layer: only show this layer. Nothing is written to disk."""
    if not 200 <= width_px <= 4000:
        raise DrawingError("width_px must be between 200 and 4000")
    msp = _require().modelspace()
    ents = [e for e in msp if layer is None or e.dxf.layer == layer]
    try:
        png = solids.render_png(ents, view=view, width_px=width_px, dark=dark)
    except solids.ShapeError as exc:
        raise DrawingError(str(exc)) from exc
    return Image(data=png, format="png")


@mcp.tool(**_ann("Measure 3D shapes", read_only=True))
def measure_3d(handles: list[str] | None = None) -> list[dict]:
    """Bounding box, surface area and (for closed shapes) volume of 3D shapes. Without
    handles, measures every 3D shape in model space. Volumes are in cubic drawing units."""
    if handles:
        found, missing = _entities(handles)
        out = [solids.measure(e) for e in found]
        out += [{"handle": h, "error": "not found"} for h in missing]
        return out
    return [solids.measure(e) for e in _require().modelspace()
            if e.dxftype() in ("MESH", "3DSOLID", "POLYFACE", "3DFACE")
            or (e.dxftype() == "POLYLINE" and e.is_poly_face_mesh)]


@mcp.tool(**_ann("Set AutoCAD view", idempotent=True))
def set_view(view: str = "se_iso") -> str:
    """Choose the view AutoCAD opens the drawing in: se_iso (default), sw_iso, ne_iso,
    nw_iso, top (plan), bottom, front, back, left, right. Saved in the DXF."""
    doc = _require()
    if view.lower() not in solids.VIEWS:
        raise DrawingError(f"Unknown view '{view}'. Use one of: {', '.join(solids.VIEWS)}")
    view = "se_iso" if view.lower() == "iso" else view.lower()
    if doc.header.custom_vars.has_tag(_VIEW_VAR):
        doc.header.custom_vars.replace(_VIEW_VAR, view)
    else:
        doc.header.custom_vars.append(_VIEW_VAR, view)
    if view == "top":
        vp = doc.viewports.get("*Active")
        for v in (vp if isinstance(vp, list) else [vp]):
            if v is not None:
                v.dxf.direction = (0, 0, 1)
    _save()
    return f"AutoCAD will open {_path.name} in the {view} view"


@mcp.tool(**_ann("Open in AutoCAD"))
def open_in_autocad() -> str:
    """Save and open the current drawing in AutoCAD (macOS or Windows). Opens the DWG
    from the last save_as_dwg if nothing changed since, otherwise the working DXF. If it
    is already open in AutoCAD, close it there first (or use REOPEN) to see the changes."""
    _require()
    target = _last_dwg[0] if _last_dwg and _last_dwg[1] == _edits else _path
    _save(edit=False)
    return launcher.open_in_autocad(target, AUTOCAD_APP, startup_wait=STARTUP_WAIT)


@mcp.tool(**_ann("Save drawing as"))
def save_as(name: str) -> str:
    """Save the current drawing as a NEW DXF and make that the current file. Never
    overwrites: if the name exists, ' (2)', ' (3)'... is added. A .dwg name writes a new
    DWG instead (same as save_as_dwg)."""
    global _path
    _require()
    if _is_dwg(name):
        return save_as_dwg(name)
    requested = _resolve(name, for_write=True)
    _path = _new_file(requested)
    _save()
    return f"Saved as {_path}{_not_overwritten(_path, requested)}"


@mcp.tool(**_ann("Save as DWG"))
def save_as_dwg(name: str, version: str | None = None) -> str:
    """Write the current drawing as a NEW DWG file (via the ODA File Converter). Never
    overwrites: if the name exists, ' (2)', ' (3)'... is added, and the source DWG is
    never written. name: file name or path (under ~/AutoCAD-Claude by default).
    version: DWG format, e.g. R2018 (AutoCAD 2018+), R2013, R2010, R2007, R2004, R2000;
    an AutoCAD year like 2024 also works. Default: the source DWG's version, else R2018.
    The working DXF stays the current file."""
    global _last_dwg
    doc = _require()
    if version is not None:
        version = dwg.normalize_version(version)
    elif _source_version in dwg.VERSIONS:
        version = _source_version
    else:
        version = dwg.DEFAULT_VERSION
    requested = _resolve(name, for_write=True, suffix=".dwg")
    target = _new_file(requested)
    _save(edit=False)
    if doc.header.custom_vars.has_tag(_MARKER):  # keep the working-copy marker out of DWGs
        doc.header.custom_vars.remove(_MARKER, all=True)
    try:
        dwg.export_dwg(doc, target, version)
    except dwg.DWGUnavailable as exc:
        return str(exc)
    finally:
        doc.header.custom_vars.append(_MARKER, _MARKER_VALUE)
    _last_dwg = (target, _edits)
    msg = f"Saved new DWG {target} ({version}){_not_overwritten(target, requested)}"
    if _source is not None:
        msg += f". Source {_source} was not changed"
    return msg + f". Working DXF: {_path}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
