# Privacy Policy

_Last updated: 11 December 2026_

DXF Drafter comes in two forms: a local plugin (the `autocad-mcp` server) that runs entirely
on your own computer (Windows or Mac), and a hosted connector that runs on a server. The
sections below cover the local plugin; the hosted connector has its own section at the end.

## Data collection

The plugin collects no personal data, analytics, telemetry or usage statistics. It has no
accounts and asks for no API keys.

## Usage and storage

The server reads and writes only:

- DXF drawing files that you or Claude create, saved in your drawings folder
  (`~/AutoCAD-Claude` by default, or the folder you set), or at a path you give it.
- DXF and DWG files you ask it to open. These are only read: edits go to a working copy
  in the drawings folder. DWG files are converted by the ODA File Converter, if you have
  installed it, which runs locally.
- Nothing else. Preview images are rendered in memory and returned to Claude; they are not
  saved to disk.

`open_in_autocad` asks your operating system to open the current drawing in AutoCAD
(the `open` command on Mac, or `acad.exe` / the Windows file association on Windows). AutoCAD's own handling of the file is covered by Autodesk's privacy policy.

## Third-party sharing

The server makes no network requests and sends no data to the author or to any third party.
The drawing details and preview images that tools return go to Claude, your AI client, as
part of your conversation, and are handled under that client's privacy terms (for Claude, see
https://www.anthropic.com/legal/privacy).

Installing the plugin uses `uv` to download its open-source Python dependencies from PyPI,
pinned by `uv.lock`.

## Data retention

Drawings stay on your computer until you delete them. The plugin keeps no other data.

## Hosted connector

- **What it stores:** the drawings you create or import, as DXF files, each under a random
  id. No accounts, names, emails, IP-based profiles or conversation text are stored.
- **Logs:** standard web server request logs (time, path, status code) used only to keep
  the service running. They are not shared or sold.
- **Retention:** drawings are deleted automatically after 72 hours. Download links stop
  working when the drawing is deleted.
- **AI client:** the hosted connector is used from an AI assistant such as Claude, ChatGPT
  or Grok. The tool results (drawing details, preview images and download links) go to that
  assistant as part of your conversation and are handled under its own privacy terms.
- **Sharing:** nothing is shared with third parties, apart from the hosting provider that
  runs the server (Amazon Web Services). Anyone who has a drawing's download link can download that drawing, so
  only share links you mean to share.

## Contact

Questions or concerns: open an issue at https://github.com/kirpajeet12/autocad-mcp/issues
