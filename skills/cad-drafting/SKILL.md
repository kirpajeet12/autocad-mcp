---
name: cad-drafting
description: Use when the user asks to draw, sketch or edit a 2D CAD drawing, floor plan, part outline, DXF or DWG file, or to open a drawing in AutoCAD on Windows or macOS.
---

# CAD drafting with DXF Drafter

Use the AutoCAD drawing tools (MCP server `dxf-drafter` in the Claude plugin, `autocad` in
the Cursor plugin) to build the drawing, check it, then hand it to AutoCAD.

## Workflow

1. Start a file with `new_drawing` (pick units that match the request, usually `mm`), or
   `open_drawing` to edit an existing DXF or DWG (it edits a working copy; the original is
   never changed). Nothing is ever overwritten: if the name exists, `new_drawing`,
   `save_as` and `save_as_dwg` add " (2)", " (3)"... Tell the user the file name they return.
   To revise an existing drawing, follow the `cad-drawing-revision` skill.
2. Create layers first with `add_layer`, one per kind of geometry, for example `WALLS`,
   `DOORS`, `DIMS`, `TEXT`. Give walls a heavier lineweight (50) than dimensions.
3. Add geometry in as few `add_entities` calls as possible. Batch every shape of a step
   into one call. Read the returned errors and fix any item that failed.
4. For anything repeated (doors, windows, bolts, furniture), define it once with
   `create_block` and place copies with `insert_block`.
5. Call `preview` and look at the image (use `window=[xmin, ymin, xmax, ymax]` to zoom
   in on part of a large drawing). Check proportions, overlaps, missing dimensions
   and text that is too small or too large for the drawing size. Fix problems with
   `list_entities`, `transform_entities`, `set_entity_props` or `delete_entities`, then
   preview again.
6. When the drawing looks right, call `open_in_autocad` if the user wants it in AutoCAD
   (Windows or macOS), or `save_as_dwg` if they need a DWG. Tell the user the file path.

## Drafting conventions

- Put the origin at the lower-left corner of the main object.
- Text height around 1/40 of the drawing's largest dimension reads well.
- Place dimension lines outside the object, offset by about 1/8 of its size.
- Use `rectangle` for simple rooms and plates, `polyline` with `closed: true` for
  outlines, and `arc` for door swings.
- Ask before deleting shapes the user did not create in this conversation.
