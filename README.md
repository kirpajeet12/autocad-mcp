# AutoCAD MCP / DXF Drafter (Windows and macOS)

An MCP server that lets an AI assistant (Cursor, Claude Code, Claude Desktop, Grok, or any MCP
client) draw in **AutoCAD on Windows or Mac**. The assistant builds and edits DXF drawings with
[ezdxf](https://ezdxf.mozman.at/), renders PNG previews so it can check its own work, and opens
the result in AutoCAD. With the free ODA File Converter installed it also opens **DWG** files and
saves new DWG revisions (see [DWG files](#dwg-files)).

It runs locally. No cloud service and no API keys are needed. The same repository is a **Cursor
plugin** (`autocad-mcp`, [below](#install-in-cursor-plugin)) and a **Claude plugin**
(`dxf-drafter`, [below](#install-as-a-claude-plugin)); both run the same server.

It runs locally on your computer. No cloud service and no API keys are needed.

## How it works

1. The assistant creates a `.dxf` file, or opens an existing DXF or DWG as a working copy, in the
   drawings folder (`~/AutoCAD-Claude` by default, which is `C:\Users\YOUR_NAME\AutoCAD-Claude`
   on Windows).
2. It adds layers and shapes (lines, circles, text, dimensions, hatches, blocks...).
3. Every edit saves the working DXF automatically.
4. It calls `preview` to get a PNG of the drawing and look at it.
5. It calls `open_in_autocad` to open the file in AutoCAD.

### Your original files are never changed

- **Opening a drawing makes a working copy.** `open_drawing` on a DXF or DWG reads the file and
  edits a new working DXF in the drawings folder, e.g. `P:/Projects/1234/E-101.dxf` becomes
  `~/AutoCAD-Claude/E-101.dxf` (or `E-101 (2).dxf` if that name is taken). The original is never
  written; previews are rendered in memory and never saved. `drawing_info` shows it
  as `Source DXF: ... (read-only)` or `Source DWG: ...`.
- **The server's own files are edited in place.** A DXF the server wrote (with `new_drawing`,
  `save_as` or as a working copy) is marked with a custom drawing property `autocad-mcp`
  (visible in AutoCAD under DWGPROPS > Custom). Reopening such a file *inside the drawings folder*
  continues editing it. Any other DXF, including one you copied into the drawings folder yourself
  or a marked file elsewhere, is treated as an original and gets a working copy. DWG exports
  don't carry the property.
- **Nothing is overwritten.** `new_drawing`, `save_as` and `save_as_dwg` always write a new file;
  if the name exists they add ` (2)`, ` (3)`... and say so.
- **Linked files stay where they are.** Raster images, PDF/DWF/DGN underlays and xrefs are usually
  stored relative to the drawing (`images/plan.png`). They are looked up the way AutoCAD does,
  first at the stored path relative to the *original* drawing's folder, then by file name in that
  folder. In the working copy, and in every DXF or DWG saved from it, their paths are rewritten to
  absolute paths of the original files, e.g. `P:/Projects/1234/images/plan.png`. Nothing is
  copied, and the images are never written. `open_drawing`, `drawing_info`, `save_as` and
  `save_as_dwg` list each one as found or missing. A revision handed to someone else therefore
  points at your project folder: send it with the project, or re-path the images in AutoCAD.

## Requirements

- Windows 10/11 or macOS
- Python 3.12 or newer (uv can install it for you)
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- AutoCAD (or AutoCAD LT) for Windows, or AutoCAD for Mac. AutoCAD is only needed for
  `open_in_autocad`; drawing and previewing work without it (also on Linux).
- An MCP client, such as Cursor, Claude Code, Claude Desktop or Grok
- Optional, for DWG files: the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)

## Install in Cursor (plugin)

The repo is a Cursor plugin: it bundles the MCP server (`mcp.json`) and a
`cad-drawing-revision` skill that walks the assistant through revising a drawing safely.

**Before installing**, install [uv](https://docs.astral.sh/uv/) (step 1 of [Install manually](#install-manually)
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

## Install as a Claude plugin

The repo is also a Claude plugin, **dxf-drafter** (`.claude-plugin/plugin.json` and `.mcp.json`).
It bundles the same MCP server and both skills: `cad-drafting` (a drawing workflow) and
`cad-drawing-revision` (revising an existing drawing safely).

1. Install [uv](https://docs.astral.sh/uv/) so the `uv` command is on your PATH (step 1 of
   [Install manually](#install-manually): `curl -LsSf https://astral.sh/uv/install.sh | sh` or
   `brew install uv` on macOS, `winget install --id=astral-sh.uv -e` on Windows). For DWG files,
   also install the [ODA File Converter](#install-the-oda-file-converter).
2. Add the plugin, either from the Claude plugin directory once it is listed, or in
   Claude Code right now:

   ```
   /plugin install dxf-drafter --marketplace kirpajeet12/autocad-mcp
   ```
3. When asked, set the drawings folder and the AutoCAD to use. The defaults are
   `~/AutoCAD-Claude` and `AutoCAD 2027`. On macOS give the app name (for example
   `AutoCAD 2026`); on Windows give a folder name under `Program Files\Autodesk` or the full
   path of `acad.exe`, or keep the default to use the newest installed AutoCAD (see
   [`AUTOCAD_APP`](#autocad_app)).

The plugin starts the server with
`uv run --frozen --directory ${CLAUDE_PLUGIN_ROOT} autocad-mcp`. On first start, uv
downloads the Python dependencies pinned in `uv.lock` (ezdxf, matplotlib, mcp) from PyPI.
The server shows up as `dxf-drafter`; remove any manual `autocad` entry so you don't run two
copies.

## Install manually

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
| `new_drawing(name, units="mm")` | Create a new DXF (AutoCAD 2018 format). Units: mm, cm, m, in, ft, unitless. Never overwrites: an existing name gets ` (2)`, ` (3)`... |
| `open_drawing(path)` | Open a DXF or DWG as a working DXF copy (the original is never changed; see [above](#your-original-files-are-never-changed)) |
| `list_drawings()` | List DXF and DWG files in the drawings folder |
| `drawing_info()` | Path, units, layers (ACI or true colour, off/frozen), model-space entity counts and extents, layout tabs (entities and viewports), text styles and whether their fonts are on this computer, linked images and xrefs (found/missing), proxy objects |
| `add_layer(name, color, linetype, lineweight)` | Create or update a layer |
| `add_entities(entities)` | Add many shapes in one call (see below) |
| `list_entities(layer, entity_type, limit)` | List shapes with their geometry and handles |
| `delete_entities(handles)` | Delete shapes by handle |
| `transform_entities(handles, ...)` | Move, rotate, scale or copy shapes |
| `set_entity_props(handles, ...)` | Change layer, color or other properties |
| `create_block(name, entities, base_point)` | Define a reusable block |
| `insert_block(name, position, rotation, scale)` | Place a block in the drawing |
| `preview(width_px=1600, dark=False, layout=None, window=None)` | Render model space, a layout tab or a zoomed window to a PNG (200 to 4000 px wide) and return it; nothing is written to disk (see [below](#previews-of-sheet-sets-and-large-drawings)) |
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

### Previews of sheet sets and large drawings

`preview()` shows all of model space. A sheet set drawn side by side in model space then comes
out as a thin strip, so the result says when the extents are wider (or taller) than 4:1 or the
drawing has several layout tabs, and lists the tabs. Two options narrow it down:

- `layout="PL-03"` renders that paper-space tab as it plots: the sheet, its title block, and
  what each viewport shows of model space. Layout names are not case-sensitive.
- `window=[xmin, ymin, xmax, ymax]` zooms in on an area, in drawing units (in paper units
  together with `layout`).

Only entities that cross the window or a viewport are drawn, and frozen or off layers are
skipped. The result text gives the area, the time, and how many entities were drawn and
skipped. Background masks show in the drawing background colour (white, or black with
`dark=True`): wipeouts, and MTEXT masks set to "use background" or to ACI 7 / true-colour white.
ACI 7 lines and fills are black on white and white on black, the way AutoCAD plots them, and
true-colour white stays white.

Timings on a generated 8-sheet plumbing set of 100,000 entities (`scripts/bench_preview.py` on a Linux
cloud VM; times vary by about a second between runs):

| | Time |
| --- | --- |
| Previous `preview()` (all of model space) | 52 s |
| `preview()` (all of model space) | 6 s |
| `preview(layout="PL-03")` (one sheet, 12,500 entities in its viewport) | 2.5 s |
| `preview(window=[0, 0, 36, 24])` | 2.2 s |
| `open_drawing` / one edit / `drawing_info` | 7.5 s / 3.2 s / 0.7 s |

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
- **macOS:** pick arm64 for Apple silicon or x64 for Intel. The download is usually a `.dmg`:
  open it and drag `ODAFileConverter.app` to the Applications folder in your home folder
  (`~/Applications`; create it if it doesn't exist). That needs no administrator password. Dragging
  it to the main `/Applications` folder also works, but macOS may ask for an administrator
  password. If
  you got a `.pkg` instead, run it (it installs to `/Applications` and asks for an administrator
  password; CI installs it this way). The server looks for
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
straight back as a new DWG, reopens that, and compares the two: layouts with their entity types and
viewports, layers and their colours, xrefs, linked images and underlays (found or missing next to
the original), text style fonts (found or missing on this computer), hatch patterns, block
attributes, text, units, and proxy objects from AutoCAD MEP and other verticals. It then lists
missing linked files and fonts. Everything happens in a temporary folder, and it checks the original's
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
- Previews are a check, not a plot. Xrefs are listed but not loaded, so they don't appear.
  Fonts that aren't on this computer (often AutoCAD's SHX fonts) are replaced by a similar font;
  `drawing_info` lists them. Plot style tables (CTB/STB), dimension text background fills and
  hatch background colours are not applied.
- The ODA File Converter leaves out xrefs that are defined but never inserted when it writes a
  DWG; `dwg_check.py` reports this as a change in the xrefs.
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

## Development

```bash
uv sync
uv run pytest                          # unit tests (AutoCAD and OS calls are mocked)
uv run python scripts/smoke_stdio.py   # start the server over stdio and call its tools
uv run python scripts/smoke_plugin.py  # launch the Cursor and Claude plugins from copied folders
uv run python scripts/bench_preview.py # time preview on a generated 100k-entity sheet set
```

`tests/drawings.py` generates the plan sets the preview and `drawing_info` tests use: sheets side
by side in model space with one layout and viewport each, wipeouts and masks over red lines (checked
by pixel colour), images under `images/` relative to the drawing, a missing font, and found and
missing xrefs.

`tests/test_plugin.py` checks the Cursor plugin manifest, `mcp.json`, logo and skills against the
Cursor plugin rules, and that the Claude plugin's `.mcp.json` launches the same server, both
manifests and `pyproject.toml` have one version, and the license fields match `LICENSE`.

The real DWG round-trip test runs only when the ODA File Converter is installed and is skipped
otherwise. CI runs everything on Ubuntu, Windows and macOS (`.github/workflows/ci.yml`); the `dwg`
job downloads and installs the ODA File Converter on each runner (set the repository variable
`SKIP_ODA_CI=true` to turn it off).

## Publishing the plugins

For the repository owner:

1. Merge the work into the default branch (`master`) of the public repo
   <https://github.com/kirpajeet12/autocad-mcp>.
2. Run `uv run pytest` and test the plugins locally on Windows and macOS (see
   [Test it locally](#test-it-locally-before-it-is-listed) and
   [Install as a Claude plugin](#install-as-a-claude-plugin)).
3. Cursor: submit the repository URL at <https://cursor.com/marketplace/publish>. The Cursor team
   reviews submissions. Claude: submit `dxf-drafter` to the Claude plugin directory.
4. For updates, raise `version` in `pyproject.toml`, `.cursor-plugin/plugin.json` and
   `.claude-plugin/plugin.json` (a test checks they match) and push to the default branch.

## What it runs and accesses

- **Files:** reads DXF and DWG files you open (never writing them), and the images, underlays
  and xrefs they link to (to check they exist and to draw images in previews). Writes only new
  files: working copies and the drawings you create or save, in the drawings folder or at a path
  you give `new_drawing`, `save_as` or `save_as_dwg`. It creates the drawings folder if missing.
  It looks up font file names in the system and AutoCAD font folders for `drawing_info`.
- **Programs:** `open_in_autocad` runs `pgrep` and `open -a "<AutoCAD app>"` on macOS, or
  `tasklist` and `acad.exe` (or the program Windows uses for `.dxf` files) on Windows. DWG tools
  run the ODA File Converter on temporary copies (with Xvfb on Linux). Nothing else is launched.
- **Network:** the server makes no network requests. Only `uv` contacts PyPI to install the
  pinned dependencies (and downloads Python 3.12 if it isn't installed).

Tools carry MCP annotations: read-only tools (`list_drawings`, `drawing_info`, `list_entities`,
`preview`) are marked `readOnlyHint`, and tools that change or remove existing content in the
working drawing (`delete_entities`, `transform_entities`, `set_entity_props`) are marked
`destructiveHint`. `new_drawing`, `open_drawing`, `save_as` and `save_as_dwg` only ever write
new files, so they are not destructive.

## Privacy Policy

The server runs only on your computer. It collects no personal data, analytics or telemetry, has
no accounts, and sends nothing to the author or any third party. Drawings stay in your drawings
folder until you delete them. Tool results, including preview images, go to your AI client as
part of your conversation. Full policy: [PRIVACY.md](PRIVACY.md).

## Support

Report bugs and ask questions at https://github.com/kirpajeet12/autocad-mcp/issues.

## License

MIT. See [LICENSE](LICENSE). The ODA File Converter is not part of this project and has its own
terms (see [DWG files](#dwg-files)).

## Trademarks

AutoCAD is a registered trademark of Autodesk, Inc. This project is not affiliated with or
endorsed by Autodesk. The ODA File Converter is a product of the Open Design Alliance.
