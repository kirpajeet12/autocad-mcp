# DXF Drafter: AutoCAD MCP for Windows and macOS, 2D and 3D

An MCP server that lets an AI assistant (Claude Code, Claude Desktop, Cursor, Grok, or any MCP
client) draw in **AutoCAD on Windows or Mac**. The assistant builds and edits 2D drawings and
**3D models** (meshes and 3D solids) as DXF files with [ezdxf](https://ezdxf.mozman.at/), renders
plan and shaded 3D previews so it can check its own work, and opens the result in AutoCAD. With the free ODA File Converter installed it also opens **DWG** files and
saves new DWG revisions (see [DWG files](#dwg-files)).

It runs locally on your computer. No cloud service and no API keys are needed.

## How it works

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

## Requirements

- Windows 10/11 or macOS
- Python 3.12 or newer (uv can install it for you)
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- AutoCAD (or AutoCAD LT) for Windows, or AutoCAD for Mac. AutoCAD is only needed for
  `open_in_autocad`; drawing and previewing work without it (also on Linux).
- An MCP client, such as Cursor, Claude Code, Claude Desktop or Grok
- Optional, for DWG files: the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)

## Install as a Claude plugin

This repository is also a Claude plugin (`dxf-drafter`). It bundles the MCP server and the
`cad-drafting`, `cad-3d-modeling` and `cad-drawing-revision` skills.

1. Install [uv](https://docs.astral.sh/uv/): on Windows
   `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` (or
   `winget install --id=astral-sh.uv -e`); on Mac `curl -LsSf https://astral.sh/uv/install.sh | sh`.
2. In Claude Code:

   ```
   /plugin marketplace add kirpajeet12/autocad-mcp
   /plugin install dxf-drafter@kirpajeet-cad
   ```
3. When asked, set the drawings folder and your AutoCAD version (for example `AutoCAD 2026`).
   On Windows the newest installed AutoCAD is used if that name isn't found.

The plugin starts the server with
`uv run --frozen --directory ${CLAUDE_PLUGIN_ROOT} autocad-mcp`. On first start, uv downloads
the Python dependencies pinned in `uv.lock` (ezdxf, matplotlib, mcp) from PyPI.

## Install in Cursor (plugin)

The repo is a Cursor plugin: it bundles the MCP server (`mcp.json`) and a
`cad-drawing-revision` skill that walks the assistant through revising a drawing safely.

**Before installing**, install [uv](https://docs.astral.sh/uv/) (step 1 of [Install](#install)
below); the plugin runs the server with `uv`. For DWG files, also install the
[ODA File Converter](#install-the-oda-file-converter).

### From the Cursor Marketplace

Once the plugin is listed, find **autocad-mcp** in the [Cursor Marketplace](https://cursor.com/marketplace)
and install it. The first start downloads Python 3.12 (if needed) and the dependencies into the
plugin folder (about 60 MB to download, about 200 MB unpacked), which can take a minute on a
slow connection.
If the server shows as failed the first time, wait and reload the window.

### Test it locally before it is listed

Clone the repo into Cursor's local plugin folder, then restart Cursor (or run
**Developer: Reload Window**).

macOS:

```bash
mkdir -p ~/.cursor/plugins/local
git clone https://github.com/kirpajeet12/autocad-mcp.git ~/.cursor/plugins/local/autocad-mcp
```

Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.cursor\plugins\local" | Out-Null
git clone https://github.com/kirpajeet12/autocad-mcp.git "$env:USERPROFILE\.cursor\plugins\local\autocad-mcp"
```

Add `--branch <branch-name>` to `git clone` to try an unmerged branch. The server shows up as
`plugin-autocad-mcp-autocad`. Remove any manual `autocad` entry from your `mcp.json` so you don't
run two copies.

### Plugin settings

The plugin declares no plugin variables. Cursor's plugin variables are set once per team in the
dashboard, but the AutoCAD path, the ODA File Converter path and the drawings folder differ per
machine (and between Windows and macOS). So they stay ordinary environment variables, and the
defaults usually need no setup: AutoCAD and the ODA File Converter are found in their standard
install folders, and drawings go to `~/AutoCAD-Claude`.

To override them on one machine, set user environment variables
([Configuration](#configuration) lists them) and restart Cursor:

- Windows: `setx AUTOCAD_APP "C:\Program Files\Autodesk\AutoCAD 2026\acad.exe"` (likewise
  `ODAFC_PATH`, `AUTOCAD_MCP_DIR`).
- macOS: add `export AUTOCAD_APP="AutoCAD 2026"` to `~/.zshrc` (Cursor reads your shell
  environment when it starts), or run `launchctl setenv AUTOCAD_APP "AutoCAD 2026"` for the
  current login session.

If a setting isn't picked up, use the manual Cursor setup below with an `env` block instead of
the plugin.

## Install

### Windows (PowerShell)

```powershell
# 1. Install uv if you don't have it (or: winget install --id=astral-sh.uv -e)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# Close and reopen PowerShell so `uv` is on PATH, then check:
uv --version

# 2. Download this repo
git clone https://github.com/kirpajeet12/autocad-mcp.git $HOME\autocad-mcp
cd $HOME\autocad-mcp

# 3. Install the dependencies (downloads Python 3.12 if needed)
uv sync
```

Check that it starts (it waits for an MCP client on stdin; press Ctrl+C to stop):

```powershell
uv run --directory $HOME\autocad-mcp autocad-mcp
```

### macOS

```bash
# 1. Install uv if you don't have it
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Download this repo
git clone https://github.com/kirpajeet12/autocad-mcp.git ~/autocad-mcp
cd ~/autocad-mcp

# 3. Install the dependencies
uv sync
```

Check that it starts (it waits for an MCP client on stdin; press Ctrl+C to stop):

```bash
uv run --directory ~/autocad-mcp autocad-mcp
```

## Connect it to your AI client

In the examples below, replace `YOUR_NAME` with your user name. On Windows the repo path is
`C:\Users\YOUR_NAME\autocad-mcp` (in JSON, write each `\` as `\\`); on macOS it is
`/Users/YOUR_NAME/autocad-mcp`.

### Cursor (manual setup, without the plugin)

Add the server to `.cursor/mcp.json` in your project (or to `~/.cursor/mcp.json`, which is
`C:\Users\YOUR_NAME\.cursor\mcp.json` on Windows, to use it in every project).

Windows:

```json
{
  "mcpServers": {
    "autocad": {
      "command": "uv",
      "args": ["run", "--directory", "C:\\Users\\YOUR_NAME\\autocad-mcp", "autocad-mcp"],
      "env": { "AUTOCAD_APP": "C:\\Program Files\\Autodesk\\AutoCAD 2026\\acad.exe" }
    }
  }
}
```

macOS:

```json
{
  "mcpServers": {
    "autocad": {
      "command": "uv",
      "args": ["run", "--directory", "/Users/YOUR_NAME/autocad-mcp", "autocad-mcp"],
      "env": { "AUTOCAD_APP": "AutoCAD 2027" }
    }
  }
}
```

The `env` block is optional (see [Configuration](#configuration)). If Cursor can't find `uv`, use
its full path: run `where.exe uv` (Windows, usually `C:\Users\YOUR_NAME\.local\bin\uv.exe`) or
`which uv` (macOS, usually `/Users/YOUR_NAME/.local/bin/uv`). Then open Cursor Settings > MCP and
check that `autocad` shows a green dot.

### Claude Code

Windows (PowerShell):

```powershell
claude mcp add autocad --scope user -- uv run --directory C:\Users\YOUR_NAME\autocad-mcp autocad-mcp
```

macOS:

```bash
claude mcp add autocad --scope user -- uv run --directory ~/autocad-mcp autocad-mcp
```

Add settings with `-e`, for example `-e AUTOCAD_APP="C:\Program Files\Autodesk\AutoCAD 2026\acad.exe"`
(put `-e` before `--`). Then run `claude mcp list` to confirm `autocad` is connected.

### Grok

Windows (PowerShell):

```powershell
grok mcp add autocad -- uv run --directory C:\Users\YOUR_NAME\autocad-mcp autocad-mcp
```

macOS:

```bash
grok mcp add autocad -- uv run --directory ~/autocad-mcp autocad-mcp
```

Add settings with `-e KEY=value` before `--` (one `-e` per variable). Use `grok mcp list` to see it
and `grok mcp doctor autocad` to check that it connects. Pass `--scope project` to save it in the
project's `.grok/config.toml` instead of `~/.grok/config.toml`.

### Claude Desktop (or another MCP client)

Add this to your client's MCP config. For Claude Desktop the file is
`%APPDATA%\Claude\claude_desktop_config.json` on Windows and
`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS. Use full paths to
`uv` and to the repo (find `uv` with `where.exe uv` or `which uv`):

Windows:

```json
{
  "mcpServers": {
    "autocad": {
      "command": "C:\\Users\\YOUR_NAME\\.local\\bin\\uv.exe",
      "args": ["run", "--directory", "C:\\Users\\YOUR_NAME\\autocad-mcp", "autocad-mcp"]
    }
  }
}
```

macOS:

```json
{
  "mcpServers": {
    "autocad": {
      "command": "/Users/YOUR_NAME/.local/bin/uv",
      "args": ["run", "--directory", "/Users/YOUR_NAME/autocad-mcp", "autocad-mcp"]
    }
  }
}
```

Restart the client after editing the config.

## Configuration

Set these environment variables (for example in the `env` block of your MCP config) to change
the defaults:

| Variable | Default | What it does |
| --- | --- | --- |
| `AUTOCAD_MCP_DIR` | `~/AutoCAD-Claude` | Folder where drawings are saved and listed. `~` and environment variables such as `%USERPROFILE%` are expanded |
| `AUTOCAD_APP` | `AutoCAD 2027` | Which AutoCAD to open files with (see below) |
| `AUTOCAD_STARTUP_WAIT` | `20` | Seconds to wait after starting AutoCAD when it was not already running |
| `ODAFC_PATH` | found automatically | ODA File Converter program (or its folder, or on macOS the `.app`), for DWG files |

### `AUTOCAD_APP`

**macOS:** the name of the AutoCAD app in `/Applications`, for example `AutoCAD 2026`.

```json
"env": { "AUTOCAD_MCP_DIR": "/Users/YOUR_NAME/Drawings", "AUTOCAD_APP": "AutoCAD 2026" }
```

**Windows:** any of these:

- the full path to `acad.exe` (or `acadlt.exe` for AutoCAD LT), e.g.
  `C:\Program Files\Autodesk\AutoCAD 2026\acad.exe`
- the AutoCAD install folder, e.g. `D:\Autodesk\AutoCAD 2026`
- the folder name under `C:\Program Files\Autodesk`, e.g. `AutoCAD 2026` or `AutoCAD LT 2026`

```json
"env": {
  "AUTOCAD_MCP_DIR": "D:\\Projects\\Drawings",
  "AUTOCAD_APP": "C:\\Program Files\\Autodesk\\AutoCAD 2026\\acad.exe"
}
```

If `AUTOCAD_APP` is not set or doesn't match an installed AutoCAD, the server picks the newest
AutoCAD in `Program Files\Autodesk` (full AutoCAD before AutoCAD LT of the same year), then
`acad.exe` on `PATH`. If none is found, it opens the file with whatever app Windows uses for
`.dxf` files, and tells the assistant where the file was saved.

## Tools

| Tool | What it does |
| --- | --- |
| `new_drawing(name, units="mm")` | Create a new DXF (AutoCAD 2018 format). Units: mm, cm, m, in, ft, unitless. Never overwrites |
| `open_drawing(path)` | Open a DXF or DWG as a working DXF copy (the original is never changed; see [above](#your-original-files-are-never-changed)) |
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

## DWG files

AutoCAD's own format, DWG, is closed, so the server converts DWG files with the free
**ODA File Converter** from the Open Design Alliance, through ezdxf's
[odafc add-on](https://ezdxf.mozman.at/docs/addons/odafc.html). Everything else works without it.

**License:** the ODA File Converter is free to download, but it is ODA's software under ODA's
terms, not part of this project. Review ODA's terms (or ask ODA) before using it for company work.

### Install the ODA File Converter

Download it from <https://www.opendesign.com/guestfiles/oda_file_converter>, then:

- **Windows:** run the `.msi`. It installs to `C:\Program Files\ODA\ODAFileConverter <version>\`,
  which the server finds by itself (newest version first).
- **macOS:** run the `.pkg` (or open the `.dmg` and drag the app to Applications); pick arm64 for
  Apple silicon or x64 for Intel. The server looks for
  `/Applications/ODAFileConverter.app` and `~/Applications/ODAFileConverter.app`. The converter
  may briefly show its window while it works.
- **Linux:** install the `.deb` (e.g. `sudo apt install ./ODAFileConverter_*.deb`) or `.rpm` so
  `ODAFileConverter` is on `PATH`, plus **Xvfb** so it can run without opening a window
  (`sudo apt install xvfb`). On Ubuntu it also needs `libopengl0 libegl1 libxkbcommon-x11-0`.

If it is installed somewhere else (or you use the Linux AppImage), set `ODAFC_PATH` to the program:

```json
"env": { "ODAFC_PATH": "D:\\Tools\\ODA\\ODAFileConverter.exe" }
```

```json
"env": { "ODAFC_PATH": "/Applications/ODAFileConverter.app" }
```

If the converter isn't found, the DWG tools say so and give the download link. Without it you
can still work with DWGs by saving them as DXF in AutoCAD (File > Save As > DXF).

### Workflow

1. **Open the DWG:** `open_drawing("P:/Projects/1234/Plant room.dwg")`. The DWG is copied and
   converted; the assistant edits a working copy `Plant room.dxf` in the drawings folder. The
   original DWG is never modified. `drawing_info` shows the source DWG and its version. A DXF
   works the same way (`open_drawing("P:/Projects/1234/E-101.dxf")`), without the converter.
2. **Preview** it to check the drawing came in correctly.
3. **Edit** the copy (`add_entities`, `transform_entities`...). Each edit saves the working DXF.
4. **Save a new DWG revision:** `save_as_dwg("Plant room rev B")`. It is written to the drawings
   folder in the same DWG version as the source (R2018 for new drawings), or the version you ask
   for, e.g. `version="R2013"` for older AutoCAD (an AutoCAD year such as `2024` also works).
   It never overwrites a file: if `Plant room rev B.dwg` exists, it writes
   `Plant room rev B (2).dwg`, and so on.
5. **Open in AutoCAD:** `open_in_autocad()` opens the new DWG (or the working DXF if you edited
   after saving the DWG).

### Check a real DWG

`scripts/dwg_check.py` shows what one of your drawings would lose in the connector's round trip,
before you rely on it. It starts the connector the same way Cursor does, opens the DWG, saves it
straight back as a new DWG, reopens that, and compares the two: layouts, entity types per layout,
layers, xrefs, hatch patterns, block attributes, text, units, and proxy objects from AutoCAD MEP
and other verticals. Everything happens in a temporary folder, and it checks the original's
SHA-256 before and after (it exits with an error if the file changed). It needs uv and the
[ODA File Converter](#install-the-oda-file-converter).

Get this branch:

```bash
git clone --branch cursor/windows-autocad-support-5001 https://github.com/kirpajeet12/autocad-mcp ~/autocad-mcp
```

If you already cloned the repo there, update it instead:

```bash
git -C ~/autocad-mcp fetch origin
git -C ~/autocad-mcp switch cursor/windows-autocad-support-5001
git -C ~/autocad-mcp pull
```

Then run it on a drawing:

```bash
uv run --directory ~/autocad-mcp python scripts/dwg_check.py "/path/to/drawing.dwg"
```

On Windows (PowerShell), use `$HOME\autocad-mcp` instead of `~/autocad-mcp`. A result of
`nothing` under "What the round trip changed" means the counts matched; still open the new
revision in AutoCAD to check how it looks.

## Limits

- Works with **DXF** files; **DWG** files need the ODA File Converter (see [DWG files](#dwg-files)).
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

## Hosted version (remote connector)

`src/autocad_mcp/hosted.py` is a version of the server that runs online over Streamable
HTTP, so it can be added to Claude (web, desktop or mobile) as a custom connector. It can't
reach your computer, so instead of saving to a folder and opening AutoCAD it keeps each drawing on
the server under a random `drawing_id` and gives you a download link from `export_dxf`.
Drawings are deleted after 72 hours.

Tools: `new_drawing`, `import_dxf`, `drawing_info`, `add_layer`, `add_entities`,
`list_entities`, `delete_entities`, `transform_entities`, `set_entity_props`, `create_block`,
`insert_block`, `preview`, `export_dxf`, `open_in_linea_view`. Every tool except `new_drawing`
and `import_dxf` takes the `drawing_id`.

### Edit live in the chat (Linea view)

`open_in_linea_view` is an [MCP App](https://github.com/modelcontextprotocol/ext-apps): in
clients that support MCP Apps (Claude on web and desktop), the drawing opens inside the
chat in Linea, a full 2D CAD editor. You can pan, zoom, measure, draw and edit, then press
**Save to chat**: the edits are written back to the same `drawing_id` and Claude is told
what changed. Two helper tools (`linea_view_get_dxf`, `linea_view_save_dxf`) are marked
app-only, so only the view calls them. Clients without MCP Apps get a text reply instead.

The editor page is Linea's single-file build (`linea-mcp-app.html`), which is not kept in
this repository. Bundle it at deploy time with `LINEA_VIEW=/path/to/linea-mcp-app.html
deploy/aws/build.sh`, or point `LINEA_VIEW_HTML` at it when running locally. Without it the
view shows a short notice.

Run it:

```bash
uv sync
PUBLIC_URL=https://your-host.example.com uv run dxf-drafter-hosted
# or
docker build -t dxf-drafter . && docker run -p 8000:8000 -e PUBLIC_URL=https://your-host.example.com dxf-drafter
```

The MCP endpoint is `/mcp`, downloads are served from `/files/<drawing_id>/<name>.dxf`, and
`/health` returns `{"ok": true}`.

| Variable | Default | What it does |
| --- | --- | --- |
| `PUBLIC_URL` | none | Public https base URL, used in download links |
| `PORT` | `8000` | Port to listen on |
| `DXF_DATA_DIR` | `/tmp/dxf-drafter` | Where drawings are stored |
| `DXF_TTL_HOURS` | `72` | Drawings older than this are deleted |
| `DXF_MAX_DRAWINGS` | `5000` | Most drawings stored at once |
| `LINEA_VIEW_HTML` | `linea_view.html` next to `hosted.py` | Linea editor page for `open_in_linea_view` |
| `DXF_S3_BUCKET` | none | Store drawings in this S3 bucket (under `drawings/`) instead of on disk; expire them with a bucket lifecycle rule |

### Hosted instance

A hosted instance runs on AWS Lambda (Lambda Web Adapter + S3). It is available as a custom
connector (in Claude: Settings > Connectors > Add custom connector), and its Claude directory
listing is in review. No sign-in is needed. To deploy your own, run `deploy/aws/build.sh` and
follow the notes at the top of it.

## Development

```bash
uv sync
uv run pytest                          # unit tests (AutoCAD and OS calls are mocked)
uv run python scripts/smoke_stdio.py   # start the server over stdio and call its tools
uv run python scripts/smoke_plugin.py  # launch it from a copied plugin folder like Cursor does
```

`tests/test_plugin.py` checks the plugin manifest, `mcp.json`, logo and skills against the Cursor
plugin rules. `tests/test_3d.py` builds every 3D shape, checks volumes against the formulas,
reads the DXF back, and renders the 3D preview.

The real DWG round-trip test runs only when the ODA File Converter is installed and is skipped
otherwise. CI runs everything on Ubuntu, Windows and macOS (`.github/workflows/ci.yml`); the `dwg`
job downloads and installs the ODA File Converter on each runner (set the repository variable
`SKIP_ODA_CI=true` to turn it off).

## Publishing to the Cursor Marketplace

For the repository owner:

1. Merge the work into the default branch (`master`) of the public repo
   <https://github.com/kirpajeet12/autocad-mcp>.
2. Choose a license: add a `LICENSE` file and a matching `"license"` field (for example `"MIT"`)
   to `.cursor-plugin/plugin.json`. Without a license, others have no right to use the code.
3. Run `uv run pytest` and test the plugin locally on Windows and macOS (see
   [Test it locally](#test-it-locally-before-it-is-listed)).
4. Submit the repository URL at <https://cursor.com/marketplace/publish>. The Cursor team reviews
   submissions.
5. For updates, raise `version` in both `pyproject.toml` and `.cursor-plugin/plugin.json` (a test
   checks they match) and push to the default branch.

## Trademarks

AutoCAD is a registered trademark of Autodesk, Inc. This project is not affiliated with or
endorsed by Autodesk. The ODA File Converter is a product of the Open Design Alliance.
