# Privacy Policy

_Last updated: 5 December 2026_

DXF Drafter (the `autocad-mcp` server and its Claude plugin) runs entirely on your own Mac.

## Data collection

The plugin collects no personal data, analytics, telemetry or usage statistics. It has no
accounts and asks for no API keys.

## Usage and storage

The server reads and writes only:

- DXF drawing files that you or Claude create or open, saved in your drawings folder
  (`~/AutoCAD-Claude` by default, or the folder you set), or at a path you give it.
- Nothing else. Preview images are rendered in memory and returned to Claude; they are not
  saved to disk.

`open_in_autocad` asks macOS to open the current drawing in AutoCAD for Mac, using the
`open` command. AutoCAD's own handling of the file is covered by Autodesk's privacy policy.

## Third-party sharing

The server makes no network requests and sends no data to the author or to any third party.
The drawing details and preview images that tools return go to Claude, your AI client, as
part of your conversation, and are handled under that client's privacy terms (for Claude, see
https://www.anthropic.com/legal/privacy).

Installing the plugin uses `uv` to download its open-source Python dependencies from PyPI,
pinned by `uv.lock`.

## Data retention

Drawings stay on your Mac until you delete them. The plugin keeps no other data.

## Contact

Questions or concerns: open an issue at https://github.com/kirpajeet12/autocad-mcp/issues
