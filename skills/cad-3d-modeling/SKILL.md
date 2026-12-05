---
name: cad-3d-modeling
description: Use when the user asks for a 3D model, solid, massing model, extrusion, part, enclosure, furniture or any CAD object with height, or to view a drawing in 3D or isometric in AutoCAD on Windows or Mac.
---

# 3D modelling with DXF Drafter

The server builds 3D shapes as MESH entities (default) or 3DSOLID bodies, renders shaded
3D previews so you can check your work, and makes AutoCAD open the model in an isometric view.

## Workflow

1. `new_drawing` with the right units (`mm` for parts and furniture, `m` for buildings).
2. One layer per part or material with `add_layer` (`WALLS`, `SLAB`, `BASE`, `BOLTS`...),
   each with its own colour so the preview reads clearly.
3. Build the model in as few `add_3d_shapes` calls as possible. Pick the primitive that
   matches how the object is made:
   - `box` for slabs, plates, walls, tables, cabinets (origin = min corner, size [dx,dy,dz]).
   - `extrude` for anything with a plan outline: building footprints, L-brackets, rooms.
     Draw the outline counter-clockwise; set `elevation` for upper floors.
   - `cylinder` / `cone` (with `top_radius` for a frustum) for columns, pipes, bolts, legs.
   - `revolve` for turned parts: shafts, bottles, vases, knobs. The profile is [r, z] pairs.
   - `sphere`, `torus`, `pyramid` for the rest; `line3d`, `polyline3d`, `face3d` for wires
     and single faces.
   Use `as: "solid"` when the user will do booleans (UNION, SUBTRACT) or needs a solid in
   AutoCAD; otherwise keep the default mesh.
4. Call `preview_3d` (default `iso`) and look at it. Check from a second view (`front`,
   `top`, `nw_iso`) when parts may overlap or float. Fix with `transform_entities`
   (`dz`, `rotate_axis` x/y/z), `set_entity_props` or `delete_entities`, then preview again.
5. `measure_3d` gives volume, surface area and bounding box: use it to answer "how much
   concrete/material" questions and to confirm sizes.
6. `set_view("se_iso")` so AutoCAD opens on a 3D view, then `open_in_autocad`. Offer
   `save_as_dwg` if they need a DWG. In AutoCAD, `VSCURRENT` → Realistic shades the model.

## Conventions

- Z is up. Put the model on z = 0 with the origin at the lower-left corner of the footprint.
- Keep 2D annotation (text, dimensions) on its own layer at z = 0 so plan views stay clean.
- Use 16-32 `segments` for small round parts and 48-64 for large visible curves.
