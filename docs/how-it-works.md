# How it works

[Back to the README](../README.md)

1. The assistant creates a `.dxf` file, or opens an existing DXF or DWG as a working copy, in the
   drawings folder (`~/AutoCAD-Claude` by default, which is `C:\Users\YOUR_NAME\AutoCAD-Claude`
   on Windows).
2. It adds layers and shapes (lines, circles, text, dimensions, hatches, blocks...) and 3D
   shapes (boxes, cylinders, extrusions, revolves...).
3. Every edit saves the working DXF automatically.
4. It calls `preview` (plan) or `preview_3d` (shaded 3D view) to get a PNG and look at it.
5. It calls `open_in_autocad` to open the file in AutoCAD.

### Your original files are never changed

- **Opening a drawing makes a working copy.** `open_drawing` on a DXF or DWG reads the file and
  edits a new working DXF in the drawings folder, e.g. `P:/Projects/1234/E-101.dxf` becomes
  `~/AutoCAD-Claude/E-101.dxf` (or `E-101 (2).dxf` if that name is taken). The original is never
  written; previews are returned as images and never saved to disk. `drawing_info` shows it
  as `Source DXF: ... (read-only)` or `Source DWG: ...`.
- **The server's own files are edited in place.** A DXF the server wrote (with `new_drawing`,
  `save_as` or as a working copy) is marked with a custom drawing property `autocad-mcp`
  (visible in AutoCAD under DWGPROPS > Custom). Reopening such a file *inside the drawings folder*
  continues editing it. Any other DXF, including one you copied into the drawings folder yourself
  or a marked file elsewhere, is treated as an original and gets a working copy. DWG exports
  don't carry the property.
- **Nothing is overwritten.** `new_drawing`, `save_as` and `save_as_dwg` always write a new file;
  if the name exists they add ` (2)`, ` (3)`... and say so.

## Limits

- Works with **DXF** files; **DWG** files need the ODA File Converter (see [DWG files](dwg.md)).
  Objects that ezdxf doesn't support (for example some proxy objects from AutoCAD verticals) may
  not survive a DWG round-trip, so check the new revision in AutoCAD.
- Not live: the server edits the file and AutoCAD shows it when opened. If the drawing is already
  open in AutoCAD, close that tab and open it again (or run `REOPEN`) to see the latest changes.
  On Windows, a file that is open in another program may be locked; the server then reports that
  it can't save and suggests closing the file or using `save_as`.
- When AutoCAD isn't running, the first `open_in_autocad` call starts it and waits about 20
  seconds (`AUTOCAD_STARTUP_WAIT`). On Mac, AutoCAD is started first and the file is opened after
  the wait. On Windows, the file is passed to `acad.exe` at startup.
- On Windows, if AutoCAD is already running and `.dxf` files open in AutoCAD by default, the file
  opens in the running AutoCAD. Otherwise a new AutoCAD window (session) is started.
- File names with characters that Windows doesn't allow (`< > : " | ? *`) are saved with `_`
  instead, so drawings can be shared between Windows and Mac.
- `open_in_autocad` works on Windows and macOS only. On Linux it returns the path of the saved DXF.
- One drawing is open at a time per server session.
- 3D shapes are polygon meshes or faceted ACIS solids built by ezdxf. `measure_3d` and
  `preview_3d` read the solids this server writes; 3DSOLIDs made in AutoCAD (true curved
  surfaces, stored in a binary format) are listed but can't be measured or shaded.

## What it runs and accesses

- **Files:** reads and writes `.dxf` (and, with the ODA File Converter, `.dwg`) files in the
  drawings folder, and reads the files you ask it to open. It creates the drawings folder if
  missing. Previews are rendered in memory and never saved.
- **Programs:** `open_in_autocad` checks whether AutoCAD is running (`pgrep` on macOS,
  `tasklist` on Windows) and opens the file in AutoCAD (`open -a` on macOS; `acad.exe` or the
  Windows file association on Windows). DWG conversion runs the ODA File Converter. Nothing else
  is launched.
- **Network:** the server makes no network requests. Only `uv` contacts PyPI to install the
  pinned dependencies.

See also [PRIVACY.md](../PRIVACY.md).
