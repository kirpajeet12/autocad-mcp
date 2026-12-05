# DXF Drafter for AutoCAD on Mac (autocad-mcp)

An MCP server that lets an AI assistant (Claude Code, Claude Desktop, or any MCP client) draw in
**AutoCAD for Mac**. The assistant builds and edits DXF drawings with [ezdxf](https://ezdxf.mozman.at/),
renders PNG previews so it can check its own work, and opens the result in AutoCAD.

It runs locally on your Mac. No cloud service and no API keys are needed.

## How it works

1. The assistant creates or opens a `.dxf` file (saved in `~/AutoCAD-Claude` by default).
2. It adds layers and shapes (lines, circles, text, dimensions, hatches, blocks...).
3. Every edit saves the DXF automatically.
4. It calls `preview` to get a PNG of the drawing and look at it.
5. It calls `open_in_autocad` to open the file in AutoCAD for Mac.

## Requirements

- macOS
- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- AutoCAD for Mac (default app name: `AutoCAD 2027`). AutoCAD is only needed for `open_in_autocad`;
  drawing and previewing work without it.
- An MCP client, such as Claude Code or Claude Desktop

## Install as a Claude plugin (recommended)

This repository is a Claude plugin. It bundles the MCP server and a `cad-drafting` skill
that teaches Claude a good drawing workflow.

1. Install [uv](https://docs.astral.sh/uv/) so the `uv` command is on your PATH:
   `curl -LsSf https://astral.sh/uv/install.sh | sh` (or `brew install uv`).
2. Add the plugin, either from the Claude plugin directory once it is listed, or in
   Claude Code right now:

   ```
   /plugin install dxf-drafter --marketplace kirpajeet12/autocad-mcp
   ```
3. When asked, set the drawings folder and your AutoCAD app name (for example
   `AutoCAD 2026`). The defaults are `~/AutoCAD-Claude` and `AutoCAD 2027`.

The plugin starts the server with
`uv run --frozen --directory ${CLAUDE_PLUGIN_ROOT} autocad-mcp`. On first start, uv
downloads the Python dependencies pinned in `uv.lock` (ezdxf, matplotlib, mcp) from PyPI.

## Install manually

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

### Claude Code

```bash
claude mcp add autocad --scope user -- uv run --directory ~/autocad-mcp autocad-mcp
```

Then run `claude mcp list` to confirm `autocad` is connected.

### Claude Desktop (or another MCP client)

Add this to your client's MCP config (for Claude Desktop:
`~/Library/Application Support/Claude/claude_desktop_config.json`). Use the full path to your
home folder and to `uv` (find it with `which uv`):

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
| `AUTOCAD_MCP_DIR` | `~/AutoCAD-Claude` | Folder where drawings are saved and listed |
| `AUTOCAD_APP` | `AutoCAD 2027` | Name of the AutoCAD app to open files with (e.g. `AutoCAD 2026`) |

Example:

```json
"env": { "AUTOCAD_MCP_DIR": "/Users/YOUR_NAME/Drawings", "AUTOCAD_APP": "AutoCAD 2026" }
```

## Tools

| Tool | What it does |
| --- | --- |
| `new_drawing(name, units="mm", overwrite=False)` | Create a new DXF (AutoCAD 2018 format). Units: mm, cm, m, in, ft, unitless. Refuses to replace an existing file unless `overwrite` is true |
| `open_drawing(path)` | Open an existing DXF and make it current |
| `list_drawings()` | List DXF files in the drawings folder |
| `drawing_info()` | Path, units, layers, entity counts and extents of the current drawing |
| `add_layer(name, color, linetype, lineweight)` | Create or update a layer |
| `add_entities(entities)` | Add many shapes in one call (see below) |
| `list_entities(layer, entity_type, limit)` | List shapes with their geometry and handles |
| `delete_entities(handles)` | Delete shapes by handle |
| `transform_entities(handles, ...)` | Move, rotate, scale or copy shapes |
| `set_entity_props(handles, ...)` | Change layer, color or other properties |
| `create_block(name, entities, base_point)` | Define a reusable block |
| `insert_block(name, position, rotation, scale)` | Place a block in the drawing |
| `preview(width_px=1600, dark=False)` | Render the drawing to a PNG (200 to 4000 px wide) and return it. Nothing is written to disk |
| `open_in_autocad()` | Save and open the drawing in AutoCAD for Mac |
| `save_as(name)` | Save under a new name and make that the current file |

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

## Limits

- Works with **DXF** files. For a DWG, open it in AutoCAD and use File > Save As > DXF first.
- Not live: the server edits the file and AutoCAD shows it when opened. If the drawing is already
  open in AutoCAD, close that tab and open it again (or run `REOPEN`) to see the latest changes.
- The first `open_in_autocad` call starts AutoCAD and waits about 20 seconds before opening the file.
- One drawing is open at a time per server session.

## Hosted version (remote connector)

`src/autocad_mcp/hosted.py` is a version of the server that runs online over Streamable
HTTP, so it can be added to Claude (web, desktop or mobile) as a custom connector. It can't
reach your Mac, so instead of saving to a folder and opening AutoCAD it keeps each drawing on
the server under a random `drawing_id` and gives you a download link from `export_dxf`.
Drawings are deleted after 72 hours.

Tools: `new_drawing`, `import_dxf`, `drawing_info`, `add_layer`, `add_entities`,
`list_entities`, `delete_entities`, `transform_entities`, `set_entity_props`, `create_block`,
`insert_block`, `preview`, `export_dxf`. Every tool except `new_drawing` and `import_dxf`
takes the `drawing_id`.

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
| `DXF_S3_BUCKET` | none | Store drawings in this S3 bucket (under `drawings/`) instead of on disk; expire them with a bucket lifecycle rule |

### Public instance

A public instance runs on AWS Lambda (Lambda Web Adapter + S3) at
`https://c7ivznzb5iq6lejm3js3faga2a0bfsoj.lambda-url.us-east-1.on.aws/mcp`. Add that URL in Claude under
Settings > Connectors > Add custom connector. No sign-in is needed. To deploy your own, run
`deploy/aws/build.sh` and follow the notes at the top of it.

## What it runs and accesses

- **Files:** reads and writes `.dxf` files in the drawings folder, or at a path you give
  `open_drawing`, `new_drawing` or `save_as`. It creates the drawings folder if missing.
- **Programs:** `open_in_autocad` runs macOS `pgrep` to see whether AutoCAD is running and
  `open -a "<AutoCAD app>"` to open the file. Nothing else is launched.
- **Network:** the server makes no network requests. Only `uv` contacts PyPI to install the
  pinned dependencies.

Tools are annotated for Claude: read-only tools (`list_drawings`, `drawing_info`,
`list_entities`, `open_drawing`, `preview`) are marked `readOnlyHint`, and tools that change
or remove existing content (`new_drawing`, `delete_entities`, `transform_entities`,
`set_entity_props`, `save_as`) are marked `destructiveHint`.

## Privacy Policy

The local plugin runs only on your Mac. It collects no personal data, analytics or telemetry, has
no accounts, and sends nothing to the author or any third party. Drawings stay in your
drawings folder until you delete them. Tool results, including preview images, go to your AI
client as part of your conversation. The hosted version stores the drawings you make on its
server for 72 hours and nothing else. Full policy: [PRIVACY.md](PRIVACY.md).

## Support

Report bugs and ask questions at https://github.com/kirpajeet12/autocad-mcp/issues.

## License

MIT. See [LICENSE](LICENSE). AutoCAD is a trademark of Autodesk, Inc. This project is not
affiliated with or endorsed by Autodesk.
