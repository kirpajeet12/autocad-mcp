# Installation and setup

[Back to the README](../README.md)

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
[ODA File Converter](dwg.md#install-the-oda-file-converter).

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
