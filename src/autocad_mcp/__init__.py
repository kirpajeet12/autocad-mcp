"""AutoCAD MCP server for macOS.

Claude builds and edits DXF drawings with ezdxf, renders PNG previews so it can
see its own work, and opens the result in AutoCAD for Mac.
"""

from __future__ import annotations

import math
import os
import subprocess
from pathlib import Path
from typing import Any

import ezdxf
from ezdxf import bbox, colors
from ezdxf.document import Drawing
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

import logging
logging.getLogger("ezdxf").setLevel(logging.WARNING)

DRAWINGS_DIR = Path(os.environ.get("AUTOCAD_MCP_DIR") or "~/AutoCAD-Claude").expanduser()
AUTOCAD_APP = os.environ.get("AUTOCAD_APP") or "AutoCAD 2027"
UNITS = {"unitless": 0, "in": 1, "ft": 2, "mm": 4, "cm": 5, "m": 6}

mcp = MCPServer(
    "autocad",
    instructions=(
        "Draw in AutoCAD on macOS. Workflow: new_drawing or open_drawing -> add_layer -> "
        "add_entities (batch many shapes in one call) -> preview (look at the PNG to check "
        "your work) -> open_in_autocad. Every edit auto-saves the DXF. Coordinates are in the "
        "drawing's units. Entities are identified by their handle (hex string)."
    ),
)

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


# ---------- helpers ----------

def _require() -> Drawing:
    if _doc is None:
        raise ToolError("No drawing is open. Call new_drawing or open_drawing first.")
    return _doc


def _save() -> None:
    if _doc is not None and _path is not None:
        from ezdxf import zoom
        if len(_doc.modelspace()):
            zoom.extents(_doc.modelspace(), factor=1.1)  # AutoCAD opens framed on the drawing
        _doc.saveas(_path)


def _resolve(name_or_path: str) -> Path:
    p = Path(name_or_path).expanduser()
    if not p.is_absolute():
        p = DRAWINGS_DIR / p
    if p.suffix.lower() != ".dxf":
        p = p.with_suffix(".dxf")
    return p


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
        raise ToolError(f"No shapes found in model space for handles {missing}. "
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
    raise ToolError(f"Unknown entity type '{t}'")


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
    return d


# ---------- tools ----------

@mcp.tool(**_ann("New drawing", destructive=True))
def new_drawing(name: str, units: str = "mm", overwrite: bool = False) -> str:
    """Create a new empty drawing (DXF, AutoCAD 2018 format) and make it current.
    name: file name or path (saved under ~/AutoCAD-Claude by default).
    units: mm, cm, m, in, ft, or unitless.
    overwrite: replace an existing file with the same name (default False)."""
    global _doc, _path
    if units not in UNITS:
        raise ToolError(f"Unknown units '{units}'. Use one of: {', '.join(UNITS)}")
    path = _resolve(name)
    if path.exists() and not overwrite:
        raise ToolError(f"{path} already exists. Use open_drawing to edit it, "
                         "or pass overwrite=true to replace it.")
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = UNITS[units]
    doc.header["$MEASUREMENT"] = 0 if units in ("in", "ft") else 1
    _doc, _path = doc, path
    _save()
    return f"Created {path} ({units})"


@mcp.tool(**_ann("Open drawing", read_only=True))
def open_drawing(path: str) -> str:
    """Open an existing DXF file and make it current. (For DWG files, use
    File > Save As > DXF in AutoCAD first.)"""
    global _doc, _path
    p = _resolve(path)
    if not p.exists():
        raise ToolError(f"File not found: {p}")
    try:
        doc = ezdxf.readfile(p)
    except (OSError, ezdxf.DXFError) as exc:
        raise ToolError(f"Could not read {p} as DXF: {exc}") from exc
    _doc, _path = doc, p
    return drawing_info()


@mcp.tool(**_ann("List drawings", read_only=True))
def list_drawings() -> list[str]:
    """List DXF files in the drawings folder (~/AutoCAD-Claude)."""
    DRAWINGS_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(str(p) for p in DRAWINGS_DIR.rglob("*.dxf"))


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
    extents = (f"[{ext.extmin.x:.3f}, {ext.extmin.y:.3f}] to [{ext.extmax.x:.3f}, {ext.extmax.y:.3f}]"
               if ext.has_data else "empty")
    return (f"File: {_path}\nUnits: {units}\nLayers: {', '.join(layers)}\n"
            f"Entities: {counts or 'none'}\nExtents: {extents}")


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
                       base: list[float] | None = None, copy: bool = False) -> str:
    """Move / rotate / scale entities (around `base`, default origin). With copy=True
    the originals stay and transformed copies are added. Returns resulting handles."""
    from ezdxf.math import Matrix44
    doc = _require()
    msp = doc.modelspace()
    bx, by = (base or [0, 0])[:2]
    m = (Matrix44.translate(-bx, -by, 0) @ Matrix44.scale(scale) @
         Matrix44.z_rotate(math.radians(rotate_deg)) @ Matrix44.translate(bx + dx, by + dy, 0))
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
        raise ToolError(f"Block '{name}' already exists. Pick another name or insert it.")
    blk = doc.blocks.new(name=name, base_point=tuple((base_point or [0, 0])[:2]))
    for spec in entities:
        _add_one(blk, spec)
    _save()
    return f"Block '{name}' defined with {len(entities)} entities"


@mcp.tool(**_ann("Insert block"))
def insert_block(name: str, position: list[float], rotation: float = 0, scale: float = 1,
                 layer: str = "0") -> str:
    """Insert a block reference."""
    doc = _require()
    if name not in doc.blocks:
        raise ToolError(f"No block named '{name}'. Define it with create_block first.")
    msp = doc.modelspace()
    ref = msp.add_blockref(name, _xy(position), dxfattribs={
        "rotation": rotation, "xscale": scale, "yscale": scale, "layer": layer})
    _save()
    return f"Inserted '{name}' handle {ref.dxf.handle}"


@mcp.tool(**_ann("Preview drawing", read_only=True))
def preview(width_px: int = 1600, dark: bool = False) -> Image:
    """Render the current drawing to a PNG image and return it, so you can check the
    drawing visually. Nothing is written to disk."""
    import io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    if not 200 <= width_px <= 4000:
        raise ToolError("width_px must be between 200 and 4000")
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


@mcp.tool(**_ann("Open in AutoCAD"))
def open_in_autocad() -> str:
    """Save and open the current drawing in AutoCAD for Mac. If it is already open in
    AutoCAD, close it there first (or use REOPEN) to see the latest changes."""
    import sys
    import time
    _require()
    if sys.platform != "darwin":
        raise ToolError("open_in_autocad only works on macOS. The DXF is saved at "
                        f"{_path}; open it in your CAD app.")
    _save()
    running = subprocess.run(["pgrep", "-f", f"{AUTOCAD_APP}.app/Contents/MacOS"],
                             capture_output=True).returncode == 0
    if not running:  # a cold launch drops the file, so start AutoCAD first and wait
        subprocess.run(["open", "-a", AUTOCAD_APP], check=True)
        time.sleep(20)
    r = subprocess.run(["open", "-a", AUTOCAD_APP, str(_path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise ToolError(r.stderr.strip() or "Failed to launch AutoCAD")
    return f"Opened {_path} in {AUTOCAD_APP}"


@mcp.tool(**_ann("Save drawing as", destructive=True))
def save_as(name: str) -> str:
    """Save the current drawing under a new name/path and make that the current file."""
    global _path
    _require()
    _path = _resolve(name)
    _path.parent.mkdir(parents=True, exist_ok=True)
    _save()
    return f"Saved as {_path}"


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
