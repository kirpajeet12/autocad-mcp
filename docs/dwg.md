# Working with DWG files

[Back to the README](../README.md)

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

Get the code (or update an existing clone with `git -C ~/autocad-mcp pull`):

```bash
git clone https://github.com/kirpajeet12/autocad-mcp ~/autocad-mcp
```

Then run it on a drawing:

```bash
uv run --directory ~/autocad-mcp python scripts/dwg_check.py "/path/to/drawing.dwg"
```

On Windows (PowerShell), use `$HOME\autocad-mcp` instead of `~/autocad-mcp`. A result of
`nothing` under "What the round trip changed" means the counts matched; still open the new
revision in AutoCAD to check how it looks.
