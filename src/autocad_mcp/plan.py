"""Plan helpers shared by the local and hosted servers.

cut_opening: when a door or window block goes into a wall, trim the wall lines under
it and close the cut ends with jamb lines, so the opening is real geometry and not a
block drawn on top of a solid wall.

find_text_clashes: a measured check that complements the PNG preview. The preview
only shows what Claude happens to notice; this lists every text or dimension value
whose box is crossed by a line, or that overlaps another piece of text.
"""

from __future__ import annotations

import math
from typing import Iterable

from ezdxf import bbox, disassemble
from ezdxf.document import Drawing
from ezdxf.math import Vec2

_PARALLEL = math.radians(0.5)  # walls within half a degree of the door count as parallel
_EPS = 1e-6


# ---------- wall openings ----------

def block_span(doc: Drawing, name: str) -> tuple[float, float]:
    """Extent of a block along its own x-axis, relative to its base point."""
    blk = doc.blocks[name]
    ext = bbox.extents(blk, fast=True)
    if not ext.has_data:
        raise ValueError(f"Block '{name}' is empty, so its opening width is unknown. "
                         "Pass opening_width.")
    base = Vec2(blk.block.dxf.base_point)
    return ext.extmin.x - base.x, ext.extmax.x - base.x


def cut_opening(doc: Drawing, insert, opening_width: float | None = None,
                wall_thickness: float | None = None) -> dict:
    """Trim wall lines under a block reference along its x-axis and add jambs.

    The opening runs along the block's own x-axis: by default it spans the block's
    width, or opening_width from the insertion point when given. Wall lines are LINEs
    and straight LWPOLYLINE segments parallel to that axis whose distance from the
    insertion point is at most wall_thickness (default: half the opening width, which
    reaches both faces of a wall whose door is placed on either face or the centre).
    """
    msp = doc.modelspace()
    scale = abs(insert.dxf.xscale)
    if opening_width is not None:
        if opening_width <= 0:
            raise ValueError("opening_width must be positive")
        a, b = 0.0, float(opening_width)
    else:
        lo, hi = block_span(doc, insert.dxf.name)
        a, b = lo * scale, hi * scale
    if b - a <= _EPS:
        raise ValueError("The opening has no width along the block's x-axis.")
    depth = float(wall_thickness) if wall_thickness is not None else (b - a) / 2
    rot = math.radians(insert.dxf.rotation)
    u = Vec2(math.cos(rot), math.sin(rot))
    n = Vec2(-u.y, u.x)
    p = Vec2(insert.dxf.insert)

    def wall_hit(s, e) -> bool:
        d = Vec2(e) - Vec2(s)
        if d.magnitude < _EPS or abs(math.sin(d.angle - u.angle)) > math.sin(_PARALLEL):
            return False
        off = n.dot(Vec2(s) - p)
        s0, s1 = sorted((u.dot(Vec2(s) - p), u.dot(Vec2(e) - p)))
        return abs(off) <= depth + _EPS and s0 < b - _EPS and s1 > a + _EPS

    # Polylines (a wall drawn as one rectangle) are split into lines only when they need cutting.
    lines = []
    for e in list(msp.query("LINE LWPOLYLINE")):
        if e.dxftype() == "LINE":
            if wall_hit(e.dxf.start, e.dxf.end):
                lines.append(e)
            continue
        pts = e.get_points("xyb")
        segs = list(zip(pts, pts[1:] + (pts[:1] if e.closed else [])))
        if any(abs(q[2]) < _EPS and wall_hit(q[:2], r[:2]) for q, r in segs):
            if any(abs(q[2]) > _EPS for q in pts):
                continue  # don't flatten arcs in a curved wall; leave it untouched
            for ve in e.explode():
                if ve.dxftype() == "LINE" and wall_hit(ve.dxf.start, ve.dxf.end):
                    lines.append(ve)

    cut = []  # (offset, layer, kept_before, kept_after)
    for line in lines:
        s, e = Vec2(line.dxf.start), Vec2(line.dxf.end)
        off = n.dot(s - p)
        s0, s1 = sorted((u.dot(s - p), u.dot(e - p)))
        at = lambda t: p + u * t + n * off  # noqa: E731
        before, after = s0 < a - _EPS, s1 > b + _EPS
        attribs = line.dxfattribs(drop={"handle", "owner", "start", "end"})
        if before:
            line.dxf.start, line.dxf.end = at(s0), at(a)
        if after:
            if before:
                msp.add_line(at(b), at(s1), dxfattribs=attribs)
            else:
                line.dxf.start, line.dxf.end = at(b), at(s1)
        if not (before or after):
            msp.delete_entity(line)
        cut.append((off, attribs.get("layer", "0"), before, after))

    jambs = 0
    if len({round(c[0], 6) for c in cut}) >= 2:
        lo, hi = min(cut, key=lambda c: c[0]), max(cut, key=lambda c: c[0])
        # A jamb only where both wall faces carry on past that side of the opening.
        for t, keep in ((a, 2), (b, 3)):
            if lo[keep] and hi[keep]:
                msp.add_line(p + u * t + n * lo[0], p + u * t + n * hi[0],
                             dxfattribs={"layer": lo[1]})
                jambs += 1
    return {"wall_lines_cut": len(cut), "jambs_added": jambs, "opening_width": round(b - a, 6)}


# ---------- text clashes ----------

def _text_items(doc: Drawing) -> Iterable[tuple[str, str, object, set]]:
    """(handle, label, text entity, handles to ignore) for model-space text and dim values."""
    for e in doc.modelspace().query("TEXT MTEXT DIMENSION"):
        h = e.dxf.handle
        if e.dxftype() == "DIMENSION":
            for v in e.virtual_entities():
                if v.dxftype() in ("TEXT", "MTEXT"):
                    label = v.plain_text() if v.dxftype() == "MTEXT" else v.dxf.text
                    yield h, f"dimension {label}", v, {h}
        else:
            label = e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
            if label.strip():
                yield h, label, e, {h}


def _box(entity, shrink: float) -> list[Vec2] | None:
    """The text's oriented box (4 corners), shrunk so text that only touches isn't flagged."""
    vs = [Vec2(v) for v in disassemble.make_primitive(entity).vertices()][:4]
    if len(vs) < 4:
        return None
    c = sum(vs, Vec2()) / 4
    out = []
    for v in vs:
        d = v - c
        out.append(c + d.normalize(max(d.magnitude - shrink, 0)) if d.magnitude > shrink else c)
    return out


def _segments(doc: Drawing) -> Iterable[tuple[str, Vec2, Vec2]]:
    """(owner handle, start, end) for every drawn line, curve and block line in model space."""
    def flat(e, owner, depth=0):
        t = e.dxftype()
        if t in ("TEXT", "MTEXT", "HATCH", "POINT", "SOLID", "ATTRIB", "ATTDEF"):
            return
        if t in ("INSERT", "DIMENSION"):
            if depth < 4:
                for v in e.virtual_entities():
                    yield from flat(v, owner, depth + 1)
            return
        try:
            prim = disassemble.make_primitive(e)
        except Exception:  # noqa: BLE001 - an entity we can't flatten just isn't checked
            return
        if prim.path is None:
            return
        pts = [Vec2(v) for v in prim.path.flattening(0.01 * max(1.0, _size(e)))]
        for q, r in zip(pts, pts[1:]):
            if (r - q).magnitude > _EPS:
                yield owner, q, r

    for e in doc.modelspace():
        yield from flat(e, e.dxf.handle)


def _size(e) -> float:
    ext = bbox.extents([e], fast=True)
    return max(ext.size.x, ext.size.y) / 100 if ext.has_data else 1.0


def _sat(a: list[Vec2], b: list[Vec2]) -> bool:
    """Separating-axis test for convex shapes; a 2-point shape is a segment."""
    for poly in (a, b):
        k = len(poly)
        for i in range(k if k > 2 else 1):
            edge = poly[(i + 1) % k] - poly[i]
            axis = Vec2(-edge.y, edge.x)
            pa = [axis.dot(v) for v in a]
            pb = [axis.dot(v) for v in b]
            if max(pa) <= min(pb) or max(pb) <= min(pa):
                return False
    return True


def find_text_clashes(doc: Drawing, limit: int = 50) -> list[dict]:
    """Text or dimension values crossed by a line, or overlapping other text."""
    from .fonts import ensure_fonts

    ensure_fonts()
    texts = []
    for h, label, ent, ignore in _text_items(doc):
        height = ent.dxf.char_height if ent.dxftype() == "MTEXT" else ent.dxf.height
        box = _box(ent, shrink=0.1 * float(height or 1))
        if box:
            texts.append((h, label, box, ignore))
    if not texts:
        return []
    segs = list(_segments(doc))
    issues: list[dict] = []
    for h, label, box, ignore in texts:
        xs, ys = [v.x for v in box], [v.y for v in box]
        seen = set()
        for owner, q, r in segs:
            if owner in ignore or owner in seen:
                continue
            if max(q.x, r.x) < min(xs) or min(q.x, r.x) > max(xs) or \
               max(q.y, r.y) < min(ys) or min(q.y, r.y) > max(ys):
                continue
            if _sat([q, r], box):
                seen.add(owner)
                c = sum(box, Vec2()) / 4
                issues.append({"issue": "text crosses a line", "text": label, "text_handle": h,
                               "line_handle": owner, "at": [round(c.x, 3), round(c.y, 3)]})
                if len(issues) >= limit:
                    return issues
    for i, (h1, l1, b1, _) in enumerate(texts):
        for h2, l2, b2, _ in texts[i + 1:]:
            if h1 != h2 and _sat(b1, b2):
                c = sum(b1, Vec2()) / 4
                issues.append({"issue": "text overlaps text", "text": l1, "text_handle": h1,
                               "other_text": l2, "other_handle": h2,
                               "at": [round(c.x, 3), round(c.y, 3)]})
                if len(issues) >= limit:
                    return issues
    return issues
