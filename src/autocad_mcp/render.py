"""PNG previews of model space or of a paper-space layout (with what its viewports show).

Built on ezdxf's drawing add-on with two changes for large drawings:
- a matplotlib backend that batches primitives into a few collections instead of one
  matplotlib artist per line, point or fill (that overhead dominated: about 55 s for
  100,000 entities), keeping draw order so wipeouts and fills still cover what is below;
- cheap, conservative culling: only entities whose bounds intersect the rendered window
  or a viewport are drawn, and entities on frozen or off layers are skipped up front.
MTEXT background masks are drawn as masks (see PreviewFrontend.draw_mtext_entity).
"""

from __future__ import annotations

import copy
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Iterable, Iterator, Optional

import numpy as np
from ezdxf import bbox
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
from ezdxf.addons.drawing.properties import Filling
from ezdxf.document import Drawing
from ezdxf.lldxf import const
from ezdxf.math import Vec2
from ezdxf.npshapes import to_matplotlib_path
from matplotlib.collections import LineCollection, PathCollection
from matplotlib.figure import Figure
from matplotlib.path import Path as MplPath

Bounds = tuple[float, float, float, float]  # xmin, ymin, xmax, ymax

EXTREME_ASPECT = 4.0  # wider (or taller) than 4:1 is hard to read in one image
MIN_HEIGHT_RATIO, MAX_HEIGHT_RATIO = 0.1, 1.5  # image height / width
WHITE = 0xFFFFFF


@dataclass
class Preview:
    path: Path | BinaryIO  # where the PNG was written
    region: Bounds
    space: str  # "model space" or "layout 'PL-00'"
    seconds: float
    drawn: int
    culled: int
    hidden: int
    notes: list[str] = field(default_factory=list)
    extreme_aspect: bool = False


# ---------- bounds and culling ----------

def _flat(dxf) -> bool:
    ext = dxf.get("extrusion")
    return ext is None or (abs(ext[0]) < 1e-9 and abs(ext[1]) < 1e-9 and ext[2] > 0)


def _box(points: Iterable) -> Optional[Bounds]:
    xs, ys = [], []
    for p in points:
        xs.append(p[0])
        ys.append(p[1])
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _around(x: float, y: float, r: float) -> Bounds:
    return (x - r, y - r, x + r, y + r)


def _hatch_bounds(hatch) -> Optional[Bounds]:
    pts: list = []
    bulges = False
    for path in hatch.paths:
        if hasattr(path, "vertices"):  # polyline path
            pts.extend(path.vertices)
            bulges = bulges or any(len(v) > 2 and v[2] for v in path.vertices)
            continue
        for edge in path.edges:
            kind = type(edge).__name__
            if kind == "LineEdge":
                pts += [edge.start, edge.end]
            elif kind == "ArcEdge":
                c, r = edge.center, edge.radius
                pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
            elif kind == "EllipseEdge":
                c, r = edge.center, math.hypot(*edge.major_axis[:2])
                pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
            elif kind == "SplineEdge":
                pts += list(edge.control_points)
            else:
                return None
    b = _box(pts)
    if b is None or not bulges:
        return b
    pad = max(b[2] - b[0], b[3] - b[1])  # arcs between vertices can bow out of the hull
    return (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)


def quick_bounds(e) -> Optional[Bounds]:
    """Conservative 2D bounds for common entity types from their DXF attributes alone
    (None = unknown). Much cheaper than an exact bounding box."""
    t = e.dxftype()
    dxf = e.dxf
    if t == "LINE":
        s, n = dxf.start, dxf.end
        return (min(s.x, n.x), min(s.y, n.y), max(s.x, n.x), max(s.y, n.y))
    if t == "POINT":
        p = dxf.location
        return (p.x, p.y, p.x, p.y)
    if t in ("CIRCLE", "ARC") and _flat(dxf):
        c = dxf.center
        return _around(c.x, c.y, dxf.radius)
    if t == "LWPOLYLINE" and _flat(dxf):
        a = np.frombuffer(e.lwpoints.values, dtype=np.float64).reshape(-1, 5)
        if not len(a):
            return None
        xmin, ymin = a[:, 0].min(), a[:, 1].min()
        xmax, ymax = a[:, 0].max(), a[:, 1].max()
        pad = max(abs(a[:, 2:4]).max(), dxf.get("const_width", 0)) / 2
        if a[:, 4].any():  # arcs bow out by at most half the chord times the bulge
            pad += max(xmax - xmin, ymax - ymin) * max(1.0, abs(a[:, 4]).max())
        return (xmin - pad, ymin - pad, xmax + pad, ymax + pad)
    if t == "TEXT" and _flat(dxf):
        p = dxf.insert
        r = dxf.height * max(1.0, dxf.get("width", 1)) * (len(dxf.text) + 2) * 1.2
        return _around(p.x, p.y, r)
    if t == "MTEXT":
        p = dxf.insert
        r = dxf.get("width", 0) + dxf.char_height * (len(e.text) + 2) * 1.2
        return _around(p.x, p.y, r)
    if t == "HATCH" and _flat(dxf):
        return _hatch_bounds(e)
    if t == "VIEWPORT":
        c = dxf.center
        return (c.x - dxf.width / 2, c.y - dxf.height / 2, c.x + dxf.width / 2, c.y + dxf.height / 2)
    return None


def _intersects(b: Bounds, w: Bounds) -> bool:
    return b[0] <= w[2] and b[2] >= w[0] and b[1] <= w[3] and b[3] >= w[1]


class Culler:
    """Decides which top-level entities to draw and counts what it skipped."""

    def __init__(self, doc: Drawing):
        self.frozen = {layer.dxf.name.lower() for layer in doc.layers if layer.is_frozen()}
        self.off = {layer.dxf.name.lower() for layer in doc.layers if not layer.is_on()}
        self._bounds: dict[str, Optional[Bounds]] = {}
        self._bbox_cache = bbox.Cache()
        self.drawn = self.culled = self.hidden = 0

    def on_visible_layer(self, e) -> bool:
        name = e.dxf.layer.lower()
        if name in self.frozen:
            return False
        # entities of a block on an off layer can still show (those on visible layers)
        return name not in self.off or e.dxftype() == "INSERT"

    def bounds(self, e) -> Optional[Bounds]:
        handle = e.dxf.handle
        try:
            return self._bounds[handle]
        except KeyError:
            pass
        try:
            b = quick_bounds(e)
        except Exception:  # odd entity data: fall back to the exact bounding box
            b = None
        if b is None:
            box = bbox.extents([e], fast=True, cache=self._bbox_cache)
            b = (box.extmin.x, box.extmin.y, box.extmax.x, box.extmax.y) if box.has_data else None
        self._bounds[handle] = b
        return b

    def keep(self, e, window: Optional[Bounds]) -> bool:
        if not self.on_visible_layer(e):
            self.hidden += 1
            return False
        if window is not None:
            b = self.bounds(e)
            if b is not None and not _intersects(b, window):
                self.culled += 1
                return False
        self.drawn += 1
        return True

    def entities(self, layout, window: Optional[Bounds]) -> Iterator:
        return (e for e in layout if self.keep(e, window))

    def _tight_bounds(self, e) -> Optional[Bounds]:
        if e.dxftype() not in ("TEXT", "MTEXT"):  # text culling bounds are generous
            return self.bounds(e)
        box = bbox.extents([e], fast=True, cache=self._bbox_cache)
        return (box.extmin.x, box.extmin.y, box.extmax.x, box.extmax.y) if box.has_data else None

    def extents(self, layout) -> Optional[Bounds]:
        boxes = [b for e in layout if self.on_visible_layer(e) and (b := self._tight_bounds(e))]
        if not boxes:
            return None
        a = np.array(boxes)
        return (a[:, 0].min(), a[:, 1].min(), a[:, 2].max(), a[:, 3].max())


# ---------- batching matplotlib backend ----------

class BatchingBackend(MatplotlibBackend):
    """Collects consecutive strokes (lines, curves, points) or consecutive fills into one
    matplotlib collection each. A new batch starts when the kind changes, so a fill drawn
    after some lines still covers them (wipeouts, masks), as in AutoCAD's draw order."""

    def __init__(self, ax, pixel: float):
        super().__init__(ax, adjust_figure=False)
        self.pixel = pixel  # drawing units per pixel, for dimensionless points
        self._kind = ""
        self._reset()

    def _reset(self) -> None:
        self._segs: list = []
        self._seg_style: list[tuple[str, float]] = []
        self._curves: list = []
        self._curve_style: list[tuple[str, float]] = []
        self._fills: list = []
        self._fill_colors: list[str] = []

    def _switch(self, kind: str) -> None:
        if kind != self._kind:
            self.flush()
            self._kind = kind

    def flush(self) -> None:
        z = self._get_z()
        if self._segs:
            colors, widths = zip(*self._seg_style)
            self.ax.add_collection(LineCollection(self._segs, colors=colors, linewidths=widths,
                                                  capstyle="round", zorder=z), autolim=False)
        if self._curves:
            colors, widths = zip(*self._curve_style)
            self.ax.add_collection(PathCollection(self._curves, facecolors="none", edgecolors=colors,
                                                  linewidths=widths, zorder=z), autolim=False)
        if self._fills:
            self.ax.add_collection(PathCollection(self._fills, facecolors=self._fill_colors,
                                                  edgecolors="none", linewidths=0, zorder=z),
                                   autolim=False)
        self._reset()

    def draw_point(self, pos: Vec2, properties) -> None:
        self._switch("stroke")
        self._segs.append(((pos.x, pos.y), (pos.x + self.pixel, pos.y)))
        self._seg_style.append((properties.color, self.config.min_lineweight))

    def draw_line(self, start: Vec2, end: Vec2, properties) -> None:
        if start.isclose(end):
            self.draw_point(start, properties)
            return
        self._switch("stroke")
        self._segs.append(((start.x, start.y), (end.x, end.y)))
        self._seg_style.append((properties.color, self.get_lineweight(properties)))

    def draw_solid_lines(self, lines, properties) -> None:
        for s, e in lines:
            self.draw_line(s, e, properties)

    def draw_path(self, path, properties) -> None:
        self._switch("stroke")
        style = (properties.color, self.get_lineweight(properties))
        if not path.has_curves and not path.has_sub_paths:
            v = path.np_vertices()
            if len(v) > 1:
                self._segs.append(v)
                self._seg_style.append(style)
            return
        try:
            self._curves.append(to_matplotlib_path([path]))
        except ValueError:
            return
        self._curve_style.append(style)

    def draw_filled_paths(self, paths, properties) -> None:
        self._switch("fill")
        try:
            self._fills.append(to_matplotlib_path(paths, detect_holes=True))
        except ValueError:
            return
        self._fill_colors.append(properties.color)

    def draw_filled_polygon(self, points, properties) -> None:
        v = points.np_vertices() if hasattr(points, "np_vertices") else np.array(
            [(p.x, p.y) for p in points.vertices()])
        if len(v) < 3:
            return
        self._switch("fill")
        self._fills.append(MplPath(np.vstack([v, v[:1]]), closed=True))
        self._fill_colors.append(properties.color)

    def draw_image(self, image_data, properties) -> None:
        self.flush()
        self._kind = ""
        super().draw_image(image_data, properties)

    def finalize(self) -> None:
        self.flush()


# ---------- frontend ----------

class PreviewFrontend(Frontend):
    def __init__(self, ctx: RenderContext, backend: BatchingBackend, config: Configuration,
                 culler: Culler):
        super().__init__(ctx, backend, config=config)
        self.culler = culler

    def draw_viewport(self, vp) -> None:
        # same as Frontend.draw_viewport, with the cheap culling instead of exact bboxes
        if vp.dxf.status < 1:
            return
        if not vp.is_top_view:
            self.log_message("Cannot render non top-view viewports")
            return
        try:
            limits = vp.get_modelspace_limits()
        except ValueError:
            return
        pipeline = self.pipeline
        if pipeline.enter_viewport(vp):
            pipeline.draw_entities(self.ctx.from_viewport(vp),
                                   self.culler.entities(vp.doc.modelspace(), tuple(limits)))
            pipeline.exit_viewport()

    def _mask_color(self, mtext, properties) -> str:
        """Background masks in the 'drawing background' colour, ACI 7 or true white are
        drawn in the preview's background colour (that is what they are for), others in
        their own colour."""
        dxf = mtext.dxf
        background = self.ctx.current_layout_properties.background_color
        if (dxf.bg_fill & const.MTEXT_BG_CANVAS_COLOR) != const.MTEXT_BG_COLOR:
            return background  # bit 2 set: canvas / window colour
        if dxf.hasattr("bg_fill_true_color"):
            rgb = dxf.bg_fill_true_color
            return background if rgb == WHITE else f"#{rgb:06x}"
        aci = dxf.get("bg_fill_color", 7)
        if aci in (7, 255) or aci in (const.BYLAYER, const.BYBLOCK):
            return background
        return self.ctx.resolve_aci_color(aci, properties.layer)

    def draw_mtext_entity(self, entity, properties) -> None:
        dxf = entity.dxf
        bg_fill = dxf.get("bg_fill", 0)
        if not bg_fill & const.MTEXT_BG_CANVAS_COLOR:
            super().draw_mtext_entity(entity, properties)
            return
        box = _mtext_box(entity)
        if box is not None:
            mask = copy.copy(properties)
            mask.color = self._mask_color(entity, properties)
            mask.filling = Filling()
            self.pipeline.draw_filled_polygon(box, mask)
        dxf.bg_fill = bg_fill & ~const.MTEXT_BG_CANVAS_COLOR  # ezdxf would draw its own box
        try:
            super().draw_mtext_entity(entity, properties)
        finally:
            dxf.bg_fill = bg_fill


def _mtext_box(mtext) -> Optional[list[Vec2]]:
    from ezdxf.tools.text_size import mtext_size
    try:
        size = mtext_size(mtext)
    except Exception:
        return None
    dxf = mtext.dxf
    w = max(dxf.get("width", 0) or 0, size.total_width)
    h = size.total_height
    if w <= 0 or h <= 0:
        return None
    attach = dxf.get("attachment_point", 1)
    x0 = {0: 0.0, 1: -w / 2, 2: -w}[(attach - 1) % 3]
    y0 = {0: -h, 1: -h / 2, 2: 0.0}[(attach - 1) // 3]
    pad = dxf.char_height * (dxf.get("box_fill_scale", 1.5) - 1)
    corners = [(x0 - pad, y0 - pad), (x0 + w + pad, y0 - pad), (x0 + w + pad, y0 + h + pad),
               (x0 - pad, y0 + h + pad)]
    return [Vec2(p) for p in mtext.ucs().points_to_wcs(corners)]


# ---------- rendering ----------

def layout_names(doc: Drawing) -> list[str]:
    return [n for n in doc.layouts.names_in_taborder() if n.lower() != "model"]


def find_layout(doc: Drawing, name: Optional[str]):
    if name is None or name.lower() in ("model", "model space", "modelspace"):
        return doc.modelspace()
    for n in doc.layouts.names():
        if n.lower() == name.lower():
            return doc.layouts.get(n)
    raise ValueError(f"No layout '{name}'. Layouts: {', '.join(layout_names(doc)) or 'none'}")


def _paper_region(layout) -> Optional[Bounds]:
    try:
        lo, hi = layout.get_paper_limits()
    except Exception:
        return None
    if hi.x - lo.x <= 0 or hi.y - lo.y <= 0:
        return None
    return (lo.x, lo.y, hi.x, hi.y)


def render(doc: Drawing, out: Path | BinaryIO, *, layout: Optional[str] = None,
           window: Optional[list[float]] = None, width_px: int = 1600, dark: bool = False,
           document_dir: Optional[Path] = None) -> Preview:
    start = time.perf_counter()
    target = find_layout(doc, layout)
    is_model = target.is_modelspace
    space = "model space" if is_model else f"layout '{target.name}'"
    culler = Culler(doc)
    window_given = window is not None
    if window_given:
        if len(window) != 4 or not (window[0] < window[2] and window[1] < window[3]):
            raise ValueError("window must be [xmin, ymin, xmax, ymax] with xmin < xmax and ymin < ymax")
        region: Optional[Bounds] = tuple(float(v) for v in window)  # type: ignore[assignment]
    elif not is_model:
        region = _paper_region(target) or culler.extents(target)
    else:
        region = culler.extents(target)
    if region is None:
        region = (0.0, 0.0, 1.0, 1.0)
    xmin, ymin, xmax, ymax = region
    w, h = max(xmax - xmin, 1e-9), max(ymax - ymin, 1e-9)
    if not window_given:  # a small margin around extents or the sheet
        xmin, ymin, xmax, ymax = xmin - 0.02 * w, ymin - 0.02 * h, xmax + 0.02 * w, ymax + 0.02 * h
        w, h = xmax - xmin, ymax - ymin
    ratio = min(max(h / w, MIN_HEIGHT_RATIO), MAX_HEIGHT_RATIO)
    width_px = max(100, int(width_px))
    height_px = max(50, int(round(width_px * ratio)))
    ratio = height_px / width_px
    # grow the short side so the picture keeps a 1:1 scale
    if h / w < ratio:
        extra = (w * ratio - h) / 2
        ymin, ymax = ymin - extra, ymax + extra
    elif h / w > ratio:
        extra = (h / ratio - w) / 2
        xmin, xmax = xmin - extra, xmax + extra
    view: Bounds = (xmin, ymin, xmax, ymax)

    fig = Figure(figsize=(width_px / 100, height_px / 100), dpi=100)
    ax = fig.add_axes((0, 0, 1, 1))
    backend = BatchingBackend(ax, pixel=(xmax - xmin) / width_px)
    config = Configuration(
        background_policy=BackgroundPolicy.BLACK if dark else BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
    )
    ctx = RenderContext(doc)
    if document_dir is not None:
        ctx.document_dir = document_dir
    frontend = PreviewFrontend(ctx, backend, config, culler)
    frontend.draw_layout(target, filter_func=lambda e: culler.keep(e, view))
    ax.set_aspect("auto")  # the view already has the image's aspect (1:1 scale)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    fig.savefig(out, format="png", dpi=100, facecolor=ax.get_facecolor())
    result = Preview(out, (region[0], region[1], region[2], region[3]), space,
                     time.perf_counter() - start, culler.drawn, culler.culled, culler.hidden)
    rw, rh = region[2] - region[0], region[3] - region[1]
    if not window_given and rw > 0 and rh > 0 and max(rw / rh, rh / rw) > EXTREME_ASPECT:
        result.extreme_aspect = True
        result.notes.append(
            f"The {space} extents are {rw:.4g} x {rh:.4g} ({max(rw / rh, rh / rw):.0f}:1), "
            f"so detail is small in one image.")
    if result.drawn == 0:
        result.notes.append("Nothing visible in this area.")
    return result


def model_extents(doc: Drawing) -> Optional[Bounds]:
    """Extents of the visible model-space entities, from the cheap bounds (text exact)."""
    return Culler(doc).extents(doc.modelspace())
