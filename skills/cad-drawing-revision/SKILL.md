---
name: cad-drawing-revision
description: Safely revise an existing DXF or DWG drawing with the AutoCAD MCP tools - open a working copy, check units and layers, edit, preview, and save a new revision without overwriting anything. Use when asked to change, mark up, extend or fix an existing CAD drawing, or to create a drawing that must follow an existing one.
---

# CAD drawing revision

Use the AutoCAD drawing tools (MCP server `autocad` in the Cursor plugin, `dxf-drafter` in the
Claude plugin). The server keeps one drawing open at a time and auto-saves
the working DXF after every edit.

## 1. Open a working copy, never the original

- Call `open_drawing("<path>")` for a DXF or DWG. The server reads it into a working DXF in the
  drawings folder and never modifies the original; `drawing_info()` lists it as the read-only
  source. Tell the user the working copy's path from the reply.
- For a DWG, if it reports that the ODA File Converter is missing, tell the user and suggest
  File > Save As > DXF in AutoCAD.
- Only DXFs the server itself wrote in the drawings folder are reopened in place (no "Source"
  line in `drawing_info()`), so you can continue earlier work.
- Use `list_drawings()` when the user does not give a path.

## 2. Understand the drawing before editing

- Call `drawing_info()` and note the **units**, **layers**, entity counts and extents. Work in
  the drawing's units (a 900 mm door is `900` in a mm drawing, `0.9` in a m drawing).
- Note the **layout tabs**, and tell the user about **missing** linked images, xrefs or fonts
  that `drawing_info()` lists. Linked files keep pointing at the originals; never copy them.
- Call `preview()` and look at the image so you know what is already there. For a sheet set
  (several layout tabs, or the result says the extents are very wide), preview the sheet you
  are working on with `preview(layout="<tab>")`, or zoom in with
  `preview(window=[xmin, ymin, xmax, ymax])`.
- Use `list_entities(layer=..., entity_type=...)` to find exact coordinates and handles of the
  objects you will change or align to.

## 3. Edit

- Put new geometry on an appropriate existing layer; create a layer with `add_layer` only when
  none fits, following the drawing's naming style.
- Batch new shapes in one `add_entities` call. Use `transform_entities` with `copy=true` to
  repeat elements, and `set_entity_props` to change layer, colour or text.
- Delete only entities you identified by handle and that the user asked to remove.

## 4. Check

- Call `preview()` after each meaningful change, with a `window` around the change in large
  drawings, and compare it with the request: positions, sizes, dimensions and text. Fix
  problems before continuing.
- Call `drawing_info()` to confirm entity counts and extents look right.

## 5. Save a new revision

- DWG: `save_as_dwg("<name> rev B")`. Leave `version` unset to keep the source DWG's version,
  or pass one the user needs (e.g. `R2013`).
- DXF: `save_as("<name> rev B")`.
- Never overwrite: the server adds " (2)", " (3)"... when a name exists. Report the exact file
  name it returns, plus the working DXF path.

## 6. Hand over

- Offer `open_in_autocad()`; it opens the new DWG if nothing changed since it was saved.
- Summarise what changed (layers, entities added or removed) and where the files are.
