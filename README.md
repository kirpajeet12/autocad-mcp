# AutoCAD MCP (macOS)

A local MCP server that lets Claude draw in AutoCAD for Mac. Claude builds DXF files with
ezdxf, previews them as PNG, and opens them in AutoCAD 2027.

Registered in Claude Code (user scope):

    claude mcp add autocad --scope user -- uv run --directory ~/autocad-mcp autocad-mcp

Drawings are saved to `~/AutoCAD-Claude` (override with `AUTOCAD_MCP_DIR`).

## Tools
new_drawing, open_drawing, list_drawings, drawing_info, add_layer, add_entities (line, circle,
arc, polyline, rectangle, text, mtext, dimension, hatch, point), list_entities, delete_entities,
transform_entities (move/rotate/scale/copy), set_entity_props, create_block, insert_block,
preview (PNG), open_in_autocad, save_as.

## Limits
- Works on DXF files. For a DWG, save it as DXF in AutoCAD first.
- Not live: Claude edits the file and AutoCAD reloads it (close the tab and reopen it, or run REOPEN).
