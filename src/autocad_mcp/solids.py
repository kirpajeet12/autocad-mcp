"""3D modelling helpers: build meshes and solids from simple specs, render a shaded
3D preview, and measure volume / surface area.

Shapes are built as ezdxf MeshBuilder meshes and written either as a MESH entity
(editable SubD mesh in AutoCAD) or as a 3DSOLID (ACIS body, which AutoCAD can
UNION / SUBTRACT / SLICE). Everything here is pure Python, so it works the same on
Windows, macOS and Linux.
"""

from __future__ import annotations

import io
import math
from typing import Any

from ezdxf.math import Matrix44, Vec3
from ezdxf.render import MeshBuilder, MeshTransformer, forms

SHAPES = ("box", "cylinder", "cone", "sphere", "torus", "extrude", "revolve", "pyramid")
SOLID_KINDS = {"MESH", "3DSOLID", "POLYFACE", "POLYLINE", "3DFACE", "BODY", "REGION", "SURFACE"}

# Standard AutoCAD view directions (from the target towards the viewer).
VIEWS: dict[str, tuple[float, float, float]] = {
    "top": (0, 0, 1),
    "bottom": (0, 0, -1),
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "se_iso": (1, -1, 1),
    "sw_iso": (-1, -1, 1),
    "ne_iso": (1, 1, 1),
    "nw_iso": (-1, 1, 1),
}
VIEWS["iso"] = VIEWS["se_iso"]


class ShapeError(ValueError):
    pass


def _v3(p, name: str = "point") -> Vec3:
    try:
        if len(p) == 2:
            return Vec3(float(p[0]), float(p[1]), 0.0)
        return Vec3(float(p[0]), float(p[1]), float(p[2]))
    except (TypeError, ValueError, IndexError) as exc:
        raise ShapeError(f"{name} must be [x, y] or [x, y, z], got {p!r}") from exc


def _pos(spec: dict, key: str, value: float) -> float:
    try:
        v = float(spec[key]) if key in spec else value
    except (TypeError, ValueError) as exc:
        raise ShapeError(f"{key} must be a number") from exc
    if v <= 0:
        raise ShapeError(f"{key} must be greater than 0")
    return v


def _segments(spec: dict, default: int = 32) -> int:
    n = int(spec.get("segments", default))
    if not 3 <= n <= 256:
        raise ShapeError("segments must be between 3 and 256")
    return n


def _rotation(spec: dict) -> Matrix44:
    """Optional rotation [rx, ry, rz] in degrees, applied about the shape's own origin."""
    r = spec.get("rotation")
    if not r:
        return Matrix44()
    if isinstance(r, (int, float)):
        r = [0, 0, r]
    rx, ry, rz = (math.radians(float(a)) for a in (list(r) + [0, 0, 0])[:3])
    return Matrix44.x_rotate(rx) @ Matrix44.y_rotate(ry) @ Matrix44.z_rotate(rz)


def build_mesh(spec: dict) -> MeshTransformer:
    """MeshBuilder for one 3D shape spec. Units are drawing units, angles in degrees.

    box:      origin [x,y,z] (min corner), size [dx,dy,dz]
    cylinder: center [x,y,z] (centre of the base), radius, height, segments
    cone:     center, radius (base), top_radius (0 = pointed), height, segments
    sphere:   center, radius, segments
    torus:    center, radius (major), tube_radius, segments
    pyramid:  center (base centre), size [dx,dy] or radius+sides, height
    extrude:  points [[x,y],...] closed profile, height, elevation (z of the base),
              direction [x,y,z] (optional; default straight up)
    revolve:  points [[r,z],...] profile in the XZ plane (r >= 0), center, angle (360)
    Optional: rotation [rx,ry,rz] degrees about the shape's base point.
    """
    t = str(spec.get("type", "")).lower()
    rot = _rotation(spec)
    if t == "box":
        dx, dy, dz = (_v3(spec.get("size", [1, 1, 1]), "size"))
        if min(dx, dy, dz) <= 0:
            raise ShapeError("box size values must all be greater than 0")
        origin = _v3(spec.get("origin", [0, 0, 0]), "origin")
        m = MeshTransformer.from_builder(forms.cube(center=False))
        m.scale(dx, dy, dz)
        m.transform(rot)
        m.translate(origin)
        return m
    if t in ("cylinder", "cone"):
        r = _pos(spec, "radius", 1)
        h = _pos(spec, "height", 1)
        n = _segments(spec)
        c = _v3(spec.get("center", [0, 0, 0]), "center")
        if t == "cylinder":
            m = forms.cylinder(count=n, radius=r, top_radius=None, top_center=(0, 0, h), caps=True)
        else:
            top = float(spec.get("top_radius", 0))
            if top < 0:
                raise ShapeError("top_radius must be 0 or more")
            if top > 0:
                m = forms.cylinder(count=n, radius=r, top_radius=top, top_center=(0, 0, h), caps=True)
            else:
                m = forms.cone(count=n, radius=r, apex=(0, 0, h), caps=True)
        m = MeshTransformer.from_builder(m)
        m.transform(rot)
        m.translate(c)
        return m
    if t == "sphere":
        r = _pos(spec, "radius", 1)
        n = _segments(spec, 24)
        m = MeshTransformer.from_builder(
            forms.sphere(count=n, stacks=max(4, n // 2), radius=r, quads=True))
        m.translate(_v3(spec.get("center", [0, 0, 0]), "center"))
        return m
    if t == "torus":
        r = _pos(spec, "radius", 2)
        tr = _pos(spec, "tube_radius", 0.5)
        if tr >= r:
            raise ShapeError("tube_radius must be smaller than radius")
        n = _segments(spec)
        m = MeshTransformer.from_builder(
            forms.torus(major_count=n, minor_count=max(8, n // 2), major_radius=r, minor_radius=tr))
        m.transform(rot)
        m.translate(_v3(spec.get("center", [0, 0, 0]), "center"))
        return m
    if t == "pyramid":
        h = _pos(spec, "height", 1)
        c = _v3(spec.get("center", [0, 0, 0]), "center")
        if "size" in spec:
            sx, sy = float(spec["size"][0]), float(spec["size"][1])
            if sx <= 0 or sy <= 0:
                raise ShapeError("pyramid size values must be greater than 0")
            base = [Vec3(-sx / 2, -sy / 2), Vec3(sx / 2, -sy / 2), Vec3(sx / 2, sy / 2),
                    Vec3(-sx / 2, sy / 2)]
        else:
            sides = int(spec.get("sides", 4))
            if sides < 3:
                raise ShapeError("sides must be 3 or more")
            base = list(forms.ngon(sides, radius=_pos(spec, "radius", 1)))
        m = MeshTransformer()
        m.add_face(list(reversed(base)))  # base faces down
        apex = Vec3(0, 0, h)
        for a, b in zip(base, base[1:] + base[:1]):
            m.add_face([a, b, apex])
        m = MeshTransformer.from_builder(m.optimize_vertices())
        m.transform(rot)
        m.translate(c)
        return m
    if t == "extrude":
        pts = [_v3(p, "points item") for p in spec.get("points", [])]
        if len(pts) < 3:
            raise ShapeError("extrude needs a closed profile of at least 3 points")
        if pts[0].isclose(pts[-1]):
            pts = pts[:-1]
        elev = float(spec.get("elevation", 0))
        pts = [Vec3(p.x, p.y, elev) for p in pts]
        if "direction" in spec:
            d = _v3(spec["direction"], "direction")
        else:
            d = Vec3(0, 0, _pos(spec, "height", 1))
        if d.is_null:
            raise ShapeError("extrude height/direction must not be zero")
        # counter-clockwise profile so faces point outwards when extruding up
        area2 = sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1]))
        if (area2 < 0) == (d.z >= 0):
            pts.reverse()
        m = MeshTransformer.from_builder(
            forms.extrude(pts, [Vec3(), d], close=True, caps=True))
        if spec.get("rotation"):
            base = pts[0]
            m.translate(-base)
            m.transform(rot)
            m.translate(base)
        return m
    if t == "revolve":
        prof = [(float(p[0]), float(p[1])) for p in spec.get("points", [])]
        if len(prof) < 2:
            raise ShapeError("revolve needs a profile of at least 2 [r, z] points")
        if any(r < 0 for r, _ in prof):
            raise ShapeError("revolve profile radii (first value) must be >= 0")
        angle = float(spec.get("angle", 360))
        if not 0 < angle <= 360:
            raise ShapeError("angle must be between 0 and 360")
        n = _segments(spec)
        profile = [Vec3(r, 0, z) for r, z in prof]
        m = MeshTransformer.from_builder(forms.rotation_form(
            count=n, profile=profile, angle=math.radians(angle), axis=(0, 0, 1)
        ).optimize_vertices(precision=9))
        _drop_degenerate_faces(m)
        m.transform(rot)
        m.translate(_v3(spec.get("center", [0, 0, 0]), "center"))
        return m
    raise ShapeError(f"Unknown 3D shape '{t}'. Use one of: {', '.join(SHAPES)}")


def _drop_degenerate_faces(m: MeshBuilder) -> None:
    """Remove repeated vertex indices (faces touching the axis of a revolve) and faces
    that end up with fewer than 3 distinct vertices."""
    faces = []
    for f in m.faces:
        out: list[int] = []
        for i in f:
            if not out or out[-1] != i:
                out.append(i)
        if len(out) > 1 and out[0] == out[-1]:
            out.pop()
        if len(set(out)) >= 3:
            faces.append(out)
    m.faces = faces


def add_shape(layout, spec: dict, dxfattribs: dict):
    """Add a 3D shape to `layout`; returns the new entity. spec["as"] = "mesh" (default)
    or "solid" (3DSOLID, faceted ACIS body)."""
    mesh = build_mesh(spec)
    kind = str(spec.get("as", "mesh")).lower()
    if kind == "solid":
        try:
            return mesh.render_3dsolid(layout, dxfattribs=dxfattribs)
        except Exception as exc:  # ACIS export only works for closed, manifold meshes
            raise ShapeError(f"Could not make a 3DSOLID from this shape ({exc}); "
                             "use as='mesh' instead") from exc
    if kind != "mesh":
        raise ShapeError("as must be 'mesh' or 'solid'")
    return mesh.render_mesh(layout, dxfattribs=dxfattribs)


def entity_meshes(entities) -> list[MeshBuilder]:
    """Triangle/quad meshes for every 3D surface entity (MESH, POLYFACE, 3DFACE, 3DSOLID)."""
    from ezdxf import disassemble

    out: list[MeshBuilder] = []
    others = []
    for e in entities:
        if e.dxftype() == "3DSOLID":
            out.extend(solid_meshes(e))
        else:
            others.append(e)
    for prim in disassemble.to_primitives(disassemble.recursive_decompose(others)):
        if prim.mesh is not None and len(prim.mesh.vertices):
            out.append(prim.mesh)
    return out


def solid_meshes(entity) -> list[MeshBuilder]:
    from ezdxf.acis import api as acis

    try:
        return [m for b in acis.load_dxf(entity) for m in acis.mesh_from_body(b)]
    except Exception:
        return []  # bodies from other ACIS writers (true curved surfaces) aren't readable


def entity_paths(entities) -> list[list[Vec3]]:
    """Polylines (3D points) for every curve-like entity, for wireframe drawing."""
    from ezdxf import disassemble

    lines = []
    for prim in disassemble.to_primitives(disassemble.recursive_decompose(
            e for e in entities if e.dxftype() not in ("3DSOLID", "MESH", "POLYFACE", "3DFACE"))):
        if prim.mesh is not None:
            continue
        pts = list(prim.vertices())
        if len(pts) >= 2:
            lines.append(pts)
    return lines


def measure(entity) -> dict[str, Any]:
    """Bounding box, and for closed meshes volume and surface area."""
    meshes = entity_meshes([entity])
    d: dict[str, Any] = {"handle": entity.dxf.handle, "type": entity.dxftype()}
    if not meshes:
        return d | {"note": "not a 3D surface or solid"}
    m = MeshBuilder()
    for part in meshes:
        m.add_mesh(mesh=part)
    bb = m.bbox()
    d["bbox_min"] = [round(v, 4) for v in bb.extmin]
    d["bbox_max"] = [round(v, 4) for v in bb.extmax]
    d["size"] = [round(v, 4) for v in bb.size]
    diag = MeshTransformer.from_builder(m).diagnose()
    d["faces"] = diag.n_faces
    d["surface_area"] = round(float(diag.surface_area()), 4)
    if diag.is_closed_surface:
        d["volume"] = round(abs(float(diag.volume())), 4)
    else:
        d["note"] = "open surface: volume is not defined"
    return d


def render_png(entities, view: str | tuple = "iso", width_px: int = 1200,
               dark: bool = False, title: str | None = None) -> bytes:
    """Shaded 3D render (matplotlib mplot3d) of the given model-space entities."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection

    from ezdxf import colors as dxfcolors

    if isinstance(view, str):
        if view.lower() not in VIEWS:
            raise ShapeError(f"Unknown view '{view}'. Use one of: {', '.join(VIEWS)}")
        dx, dy, dz = VIEWS[view.lower()]
    else:
        dx, dy, dz = view
    azim = math.degrees(math.atan2(dy, dx))
    elev = math.degrees(math.atan2(dz, math.hypot(dx, dy)))

    bg = "#1e1e1e" if dark else "white"
    fg = "white" if dark else "black"
    fig = plt.figure(figsize=(width_px / 100, width_px / 100 * 0.75), dpi=100, facecolor=bg)
    ax = fig.add_subplot(projection="3d", facecolor=bg)
    light = Vec3(0.4, -0.6, 1).normalize()
    pts_all: list[Vec3] = []

    def rgb(e) -> tuple[float, float, float]:
        aci = e.dxf.get("color", 256)
        if aci in (0, 256):
            layer = e.doc.layers.get(e.dxf.layer) if e.doc else None
            aci = layer.color if layer is not None else 7
        if aci == 7:
            return (0.85, 0.85, 0.85) if dark else (0.55, 0.6, 0.68)
        r, g, b = dxfcolors.aci2rgb(abs(aci))
        return (r / 255, g / 255, b / 255)

    for e in entities:
        base = rgb(e)
        for mesh in entity_meshes([e]):
            polys, shades = [], []
            for face in mesh.faces_as_vertices():
                if len(face) < 3:
                    continue
                polys.append([tuple(v) for v in face])
                pts_all.extend(face)
                try:
                    from ezdxf.math import safe_normal_vector
                    n = safe_normal_vector(face)
                    k = 0.45 + 0.55 * abs(n.dot(light))
                except Exception:
                    k = 0.8
                shades.append((base[0] * k, base[1] * k, base[2] * k, 1.0))
            if polys:
                ax.add_collection3d(Poly3DCollection(
                    polys, facecolors=shades, edgecolors=(0, 0, 0, 0.15), linewidths=0.3))
        for line in entity_paths([e]):
            pts_all.extend(line)
            ax.add_collection3d(Line3DCollection(
                [[tuple(a), tuple(b)] for a, b in zip(line, line[1:])], colors=[base],
                linewidths=1.0))

    if pts_all:
        xs, ys, zs = zip(*((p.x, p.y, p.z) for p in pts_all))
        lo = Vec3(min(xs), min(ys), min(zs))
        hi = Vec3(max(xs), max(ys), max(zs))
        span = max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z, 1e-9) / 2
        mid = (lo + hi) / 2
        ax.set_xlim(mid.x - span, mid.x + span)
        ax.set_ylim(mid.y - span, mid.y + span)
        ax.set_zlim(mid.z - span, mid.z + span)
        ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.label.set_color(fg)
        axis.set_tick_params(colors=fg, labelsize=7)
        axis.set_pane_color((0, 0, 0, 0))
    ax.set_xlabel("X")
    ax.set_ylabel("Y")
    ax.set_zlabel("Z")
    if title:
        ax.set_title(title, color=fg)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=bg)
    plt.close(fig)
    return buf.getvalue()


def apply_view(doc, view: str) -> None:
    """Make AutoCAD open model space looking from `view` (e.g. se_iso)."""
    if view.lower() not in VIEWS:
        raise ShapeError(f"Unknown view '{view}'. Use one of: {', '.join(VIEWS)}")
    vp = doc.viewports.get("*Active")
    vports = vp if isinstance(vp, list) else [vp]
    for v in vports:
        if v is None:
            continue
        v.dxf.direction = VIEWS[view.lower()]
        msp = doc.modelspace()
        meshes = entity_meshes(msp)
        pts = [p for m in meshes for p in m.vertices]
        if pts:
            lo = Vec3(min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))
            hi = Vec3(max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))
            v.dxf.target = (lo + hi) / 2
            v.dxf.center = (0, 0)
            v.dxf.height = max((hi - lo).magnitude, 1e-6) * 1.1
