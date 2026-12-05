<div align="center">

<img src="assets/logo.svg" alt="DXF Drafter logo" width="96" height="96">

# DXF Drafter

**Describe a drawing in plain English. Your AI assistant draws it in AutoCAD.**

An open-source [MCP](https://modelcontextprotocol.io) server that lets Claude, Cursor and other AI
clients create and edit 2D drawings and 3D models (DXF and DWG), check their own work with
previews, and open the result in AutoCAD on Windows or Mac.

[![CI](https://github.com/kirpajeet12/autocad-mcp/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/kirpajeet12/autocad-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/)
[![MCP server](https://img.shields.io/badge/MCP-server-8A2BE2.svg)](https://modelcontextprotocol.io)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS-lightgrey.svg)](#requirements)
[![Claude plugin](https://img.shields.io/badge/Claude%20Code-plugin-D97757.svg)](#quick-start)

<img src="docs/images/demo.gif" alt="DXF Drafter demo: Claude draws a floor plan, then models a 3-storey building in 3D and measures its concrete volume" width="880">

[Quick start](#quick-start) ·
[Features](#features) ·
[Tools](docs/tools.md) ·
[Installation](docs/installation.md) ·
[FAQ](#faq) ·
[Contributing](CONTRIBUTING.md)

</div>

---

## Features

- **2D drafting:** layers, lines, polylines, arcs, circles, text, dimensions, hatches and blocks.
- **3D modelling:** boxes, cylinders, cones, spheres, extrusions and revolves, as editable meshes
  or real AutoCAD 3DSOLIDs. `measure_3d` reports volume, surface area and bounding box.
- **The assistant checks its own work:** `preview` (plan) and `preview_3d` (shaded) return a PNG
  the assistant looks at before it opens the drawing for you.
- **Opens in AutoCAD:** on Windows (AutoCAD or AutoCAD LT) and on Mac, with one tool call.
- **DWG files:** open DWGs and save new DWG revisions with the free ODA File Converter.
- **Your originals are safe:** opening a drawing makes a working copy, and nothing is ever
  overwritten. See [How it works](docs/how-it-works.md).
- **Local and private:** runs on your own computer. No cloud service, no account, no API key,
  no telemetry. See [PRIVACY.md](PRIVACY.md).

<p align="center">
  <img src="docs/images/floor-plan.png" alt="A floor plan drawn by Claude" width="49%">
  <img src="docs/images/3d-preview.png" alt="A 3D office model with its concrete volume" width="49%">
</p>

## Quick start

You need [uv](https://docs.astral.sh/uv/) (it installs Python for you):

```bash
# macOS
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### Claude Code (plugin, recommended)

```
/plugin marketplace add kirpajeet12/autocad-mcp
/plugin install dxf-drafter@kirpajeet-cad
```

The plugin bundles the server and three skills (`cad-drafting`, `cad-3d-modeling`,
`cad-drawing-revision`) that teach Claude a good drafting workflow.

### Claude Desktop, Cursor, Grok or any MCP client

```bash
git clone https://github.com/kirpajeet12/autocad-mcp.git ~/autocad-mcp
cd ~/autocad-mcp && uv sync
```

Then add the server to your client. For Claude Desktop, put this in
`claude_desktop_config.json` (use full paths; find `uv` with `which uv` or `where.exe uv`):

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

### Claude on the web or mobile (hosted, no install)

A hosted version runs in the cloud and draws without AutoCAD: it keeps each drawing on the server
for 72 hours and gives you a DXF download link. It is available as a custom connector, and its
Claude directory listing is in review. See [docs/hosted.md](docs/hosted.md).

Step-by-step setup for every client, Windows paths and all settings are in
**[docs/installation.md](docs/installation.md)**.

### Try it

> Draw a 4000 x 3000 mm room with a 900 mm door opening on the bottom wall, add dimensions,
> show me a preview, then open it in AutoCAD.

> Model a two-storey 12 x 8 m house with 3 m floors, 200 mm slabs and four 300 mm columns,
> tell me the concrete volume, and open it in AutoCAD in 3D.

## Requirements

| | |
| --- | --- |
| OS | Windows 10/11 or macOS (Linux works for drawing and previews, without AutoCAD) |
| Python | 3.12 or newer, installed by uv if missing |
| AutoCAD | AutoCAD or AutoCAD LT for Windows, or AutoCAD for Mac. Only needed for `open_in_autocad` |
| DWG support | Optional: the free [ODA File Converter](docs/dwg.md#install-the-oda-file-converter) |
| AI client | Claude Code, Claude Desktop, Cursor, Grok or any MCP client |

## Tools

| Area | Tools |
| --- | --- |
| Files | `new_drawing`, `open_drawing`, `list_drawings`, `drawing_info`, `save_as`, `save_as_dwg` |
| 2D drawing | `add_layer`, `add_entities`, `list_entities`, `delete_entities`, `transform_entities`, `set_entity_props`, `create_block`, `insert_block` |
| 3D modelling | `add_3d_shapes`, `measure_3d`, `set_view` |
| Checking | `preview`, `preview_3d` |
| AutoCAD | `open_in_autocad` |

Arguments, every shape type and worked examples are in **[docs/tools.md](docs/tools.md)**.
Read-only tools are marked `readOnlyHint` and tools that change existing content are marked
`destructiveHint`, so your client can ask before running them.

## Configuration

| Variable | Default | What it does |
| --- | --- | --- |
| `AUTOCAD_MCP_DIR` | `~/AutoCAD-Claude` | Folder where drawings are saved and listed |
| `AUTOCAD_APP` | `AutoCAD 2027` | Which AutoCAD to open files with (app name on Mac; `acad.exe` path, install folder or version name on Windows) |
| `AUTOCAD_STARTUP_WAIT` | `20` | Seconds to wait for AutoCAD to start |
| `ODAFC_PATH` | found automatically | ODA File Converter location, for DWG files |

Details: [docs/installation.md#configuration](docs/installation.md#configuration).

## Documentation

| Guide | What's in it |
| --- | --- |
| [Installation](docs/installation.md) | Claude Code, Claude Desktop, Cursor and Grok setup on Windows and macOS, plus all settings |
| [Tools reference](docs/tools.md) | Every tool, the 2D and 3D shape formats, and examples |
| [DWG files](docs/dwg.md) | Installing the ODA File Converter, the DWG workflow, checking a real DWG |
| [Hosted version](docs/hosted.md) | The remote connector: its tools, running and deploying it, settings |
| [How it works](docs/how-it-works.md) | Working copies, what is never overwritten, and current limits |
| [Publishing](docs/publishing.md) | For maintainers: listing the plugin in marketplaces |
| [Changelog](CHANGELOG.md) | What changed in each version |

## FAQ

**Does it control AutoCAD live?**
No. The server writes a DXF (or DWG) file and opens it in AutoCAD. If the drawing is already open,
close it and open it again (or run `REOPEN`) to see the latest changes. This keeps it working with
every AutoCAD version, including AutoCAD for Mac and AutoCAD LT, which have no automation API.

**Do I need AutoCAD?**
Only to open the result. Drawing, editing, previews and 3D measurements all work without it, so
you can also use the DXF in any CAD app that reads DXF.

**Will it change my existing drawings?**
No. Opening a DXF or DWG makes a working copy in the drawings folder, and saving always writes a
new file. See [How it works](docs/how-it-works.md#your-original-files-are-never-changed).

**Does my drawing leave my computer?**
Not with the local server: it makes no network requests and collects nothing. The hosted
version stores the drawings you make on its server for 72 hours and nothing else. Tool results, including preview
images, go to your AI client as part of your conversation, under that client's own privacy terms.

**Can it read DWG files?**
Yes, with the free ODA File Converter installed. Without it, save the DWG as DXF in AutoCAD first.
See [docs/dwg.md](docs/dwg.md).

**Which AI clients work?**
Any client that supports MCP over stdio. The installation guide covers Claude Code, Claude
Desktop, Cursor and Grok.

**Something isn't working.**
Run `uv run --directory ~/autocad-mcp autocad-mcp` to check the server starts, then
[open an issue](https://github.com/kirpajeet12/autocad-mcp/issues/new/choose) with your OS,
AutoCAD version and client.

## Contributing

Contributions are welcome, from bug reports and new shape types to docs fixes. Read
[CONTRIBUTING.md](CONTRIBUTING.md) to set up a dev environment and run the tests, and follow our
[Code of Conduct](CODE_OF_CONDUCT.md). To report a security problem privately, see
[SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © Kirpajeet Singh Gill

AutoCAD is a registered trademark of Autodesk, Inc. This project is not affiliated with or
endorsed by Autodesk. The ODA File Converter is a product of the Open Design Alliance.
