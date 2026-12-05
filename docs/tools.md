# Tools reference

[Back to the README](../README.md)

## Tools

| Tool | What it does |
| --- | --- |
| `new_drawing(name, units="mm")` | Create a new DXF (AutoCAD 2018 format). Units: mm, cm, m, in, ft, unitless. Never overwrites |
| `open_drawing(path)` | Open a DXF or DWG as a working DXF copy (the original is never changed; see [How it works](how-it-works.md#your-original-files-are-never-changed)) |
| `list_drawings()` | List DXF and DWG files in the drawings folder |
| `drawing_info()` | Path, units, layers, entity counts and extents of the current drawing |
| `add_layer(name, color, linetype, lineweight)` | Create or update a layer |
| `add_entities(entities)` | Add many shapes in one call (see below) |
| `list_entities(layer, entity_type, limit)` | List shapes with their geometry and handles |
| `delete_entities(handles)` | Delete shapes by handle |
| `transform_entities(handles, ...)` | Move (`dx`, `dy`, `dz`), rotate (about z, x or y), scale or copy shapes |
| `set_entity_props(handles, ...)` | Change layer, color or other properties |
| `create_block(name, entities, base_point)` | Define a reusable block |
| `insert_block(name, position, rotation, scale)` | Place a block in the drawing |
| `preview(width_px=1600, dark=False)` | Render the drawing (plan view) to a PNG and return it |
| `add_3d_shapes(shapes)` | Add 3D shapes in one call: box, cylinder, cone, sphere, torus, pyramid, extrude, revolve, line3d, polyline3d, face3d (see [3D models](#3d-models)) |
| `preview_3d(view="iso", width_px=1200, dark=False, layer=None)` | Shaded 3D render from an iso, top, front, side... view |
| `measure_3d(handles=None)` | Volume, surface area and bounding box of 3D shapes |
| `set_view(view="se_iso")` | Make AutoCAD open the drawing in an isometric (or other) view |
| `open_in_autocad()` | Save and open the drawing in AutoCAD (Windows or Mac) |
| `save_as(name)` | Save as a new DXF and make that the current file; never overwrites (a `.dwg` name works like `save_as_dwg`) |
| `save_as_dwg(name, version=None)` | Write the drawing as a new DWG file; never overwrites (see below) |

### Shapes for `add_entities`

Each item is an object with a `type` and its fields. `layer`, `color` and `linetype` are optional
on all of them.

- `line`: `start [x,y]`, `end [x,y]`
- `circle`: `center`, `radius`
- `arc`: `center`, `radius`, `start_angle`, `end_angle` (degrees, counter-clockwise)
- `polyline`: `points [[x,y], ...]`, `closed`
- `rectangle`: `corner [x,y]` (lower-left), `width`, `height`
- `text`: `text`, `position`, `height`, `rotation`
- `mtext`: `text` (use `\P` for a new line), `position` (top-left), `height`, `width`
- `dimension`: `p1`, `p2` (measured points), `base` (where the dimension line goes), `angle`
  (0 horizontal, 90 vertical; leave out to align with p1 to p2), `text_height` (optional)
- `hatch`: `points` (closed boundary), `pattern` (`SOLID`, `ANSI31`, ...), `scale`
- `point`: `position`

Colors can be AutoCAD color numbers (1 red, 2 yellow, 3 green, 4 cyan, 5 blue, 6 magenta,
7 white/black, 8 gray) or names like `"red"`.

## Example usage

Ask your assistant in plain English:

> Draw a 4000 x 3000 mm room with a 900 mm door opening on the bottom wall, add dimensions,
> show me a preview, then open it in AutoCAD.

Behind the scenes it calls the tools like this:

```json
new_drawing   {"name": "room", "units": "mm"}
add_layer     {"name": "WALLS", "color": 7, "lineweight": 50}
add_layer     {"name": "DIMS", "color": "cyan"}
add_entities  {"entities": [
  {"type": "polyline", "points": [[900,0],[4000,0],[4000,3000],[0,3000],[0,0]], "layer": "WALLS"},
  {"type": "arc", "center": [0,0], "radius": 900, "start_angle": 0, "end_angle": 90, "layer": "WALLS"},
  {"type": "dimension", "p1": [0,0], "p2": [4000,0], "base": [0,-500], "angle": 0, "layer": "DIMS"},
  {"type": "dimension", "p1": [4000,0], "p2": [4000,3000], "base": [4500,0], "angle": 90, "layer": "DIMS"},
  {"type": "text", "text": "ROOM 101", "position": [1600,1500], "height": 200}
]}
preview         {}
open_in_autocad {}
```

The file is saved as `~/AutoCAD-Claude/room.dxf`.

## 3D models

`add_3d_shapes` adds 3D shapes. Points are `[x, y, z]`, Z is up. Each shape is a **MESH**
(default; smooth/editable in AutoCAD) or, with `"as": "solid"`, a **3DSOLID** that AutoCAD can
`UNION`, `SUBTRACT` and `SLICE`. Solids are faceted (polygon) bodies, so curved shapes have flat
facets; raise `segments` for smoother curves.

- `box`: `origin [x,y,z]` (min corner), `size [dx,dy,dz]`
- `cylinder`: `center` (centre of the base), `radius`, `height`, `segments` (32)
- `cone`: `center`, `radius`, `height`, `top_radius` (0 = pointed, > 0 = frustum)
- `sphere`: `center`, `radius`, `segments`
- `torus`: `center`, `radius`, `tube_radius`
- `pyramid`: `center` (base centre), `size [dx,dy]` (or `radius` + `sides`), `height`
- `extrude`: `points [[x,y],...]` (closed outline), `height`, `elevation`; or `direction [dx,dy,dz]`
- `revolve`: `points [[r,z],...]` half-profile around the Z axis, `center`, `angle` (360)
- `line3d` (`start`, `end`), `polyline3d` (`points`, `closed`), `face3d` (3 or 4 `points`)

Optional: `rotation [rx,ry,rz]` (degrees, about the shape's base point), `layer`, `color`.

> Model a two-storey 12 x 8 m house with 3 m floors, 200 mm slabs and four 300 mm columns,
> tell me the concrete volume, and open it in AutoCAD in 3D.

```json
new_drawing    {"name": "house", "units": "m"}
add_layer      {"name": "SLAB", "color": 8}
add_layer      {"name": "COLUMNS", "color": "red"}
add_3d_shapes  {"shapes": [
  {"type": "box", "origin": [0,0,0], "size": [12,8,0.2], "layer": "SLAB", "as": "solid"},
  {"type": "box", "origin": [0,0,3], "size": [12,8,0.2], "layer": "SLAB", "as": "solid"},
  {"type": "cylinder", "center": [0.5,0.5,0.2], "radius": 0.15, "height": 2.8, "layer": "COLUMNS"},
  {"type": "cylinder", "center": [11.5,0.5,0.2], "radius": 0.15, "height": 2.8, "layer": "COLUMNS"},
  {"type": "cylinder", "center": [0.5,7.5,0.2], "radius": 0.15, "height": 2.8, "layer": "COLUMNS"},
  {"type": "cylinder", "center": [11.5,7.5,0.2], "radius": 0.15, "height": 2.8, "layer": "COLUMNS"}
]}
preview_3d     {"view": "iso"}
measure_3d     {}
set_view       {"view": "se_iso"}
open_in_autocad {}
```

In AutoCAD, run `VSCURRENT` and pick *Realistic* or *Shaded* to see the faces shaded.
