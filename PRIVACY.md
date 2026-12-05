# Privacy Policy

_Last updated: 5 December 2026_

DXF Drafter / AutoCAD MCP (the `autocad-mcp` server and its Claude and Cursor plugins) runs
entirely on your own computer (Windows or macOS).

## Data collection

The plugin collects no personal data, analytics, telemetry or usage statistics. It has no
accounts and asks for no API keys.

## Usage and storage

The server reads:

- DXF and DWG drawings that you or your AI assistant open. Originals are only read: the
  server edits a working copy in your drawings folder (`~/AutoCAD-Claude` by default, or
  the folder you set).
- Files linked from an opened drawing (raster images, PDF/DWF/DGN underlays, xrefs), to
  report whether they exist and to draw images in previews. They are never changed or copied.
- Font file names in your system and AutoCAD font folders, to report whether a drawing's
  fonts are installed.

The server writes only new files: working copies and drawings you create or save, in your
drawings folder or at a path you give it. It never overwrites an existing file. Preview images
are rendered in memory and returned to your AI client; they are not saved to disk.

DWG files are read and written with the ODA File Converter, a separate free program from the
Open Design Alliance that you install yourself. The server runs it locally on temporary copies
in your system's temporary folder, which are deleted afterwards.

`open_in_autocad` asks the operating system to open the current drawing in AutoCAD (with the
`open` command on macOS, or by starting `acad.exe` on Windows). AutoCAD's own handling of the
file is covered by Autodesk's privacy policy.

## Third-party sharing

The server makes no network requests and sends no data to the author or to any third party.
The drawing details and preview images that tools return go to your AI client (Claude, Cursor,
Grok or another MCP client) as part of your conversation, and are handled under that client's
privacy terms (for Claude, see https://www.anthropic.com/legal/privacy).

Installing the plugin uses `uv` to download its open-source Python dependencies from PyPI,
pinned by `uv.lock` (and, if Python 3.12 or newer isn't installed, a Python build).

## Data retention

Drawings stay on your computer until you delete them. The plugin keeps no other data.

## Contact

Questions or concerns: open an issue at https://github.com/kirpajeet12/autocad-mcp/issues
