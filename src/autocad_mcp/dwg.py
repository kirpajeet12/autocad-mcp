"""DWG support through the free ODA File Converter (ezdxf.addons.odafc).

Source DWGs are never written: they are copied to a temporary folder before
conversion, and exports always go to a file name that does not exist yet.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import select
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import count
from pathlib import Path

import ezdxf
from ezdxf.document import Drawing

from autocad_mcp.launcher import System

ODA_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"
MAC_APP_EXE = "ODAFileConverter.app/Contents/MacOS/ODAFileConverter"
DEFAULT_VERSION = "R2018"

# DWG header magic -> release name used by ezdxf/odafc
RELEASES = {"AC1009": "R12", "AC1012": "R13", "AC1014": "R14", "AC1015": "R2000",
            "AC1018": "R2004", "AC1021": "R2007", "AC1024": "R2010", "AC1027": "R2013",
            "AC1032": "R2018"}
VERSIONS = tuple(RELEASES.values())
# First AutoCAD release year that writes each DWG format, so "AutoCAD 2024" -> R2018.
_YEAR_FORMATS = ((2018, "R2018"), (2013, "R2013"), (2010, "R2010"), (2007, "R2007"),
                 (2004, "R2004"), (2000, "R2000"))


class DWGUnavailable(Exception):
    """DWG conversion is not possible; str(exc) is a message for the user."""


def not_installed_message() -> str:
    return ("DWG files need the free ODA File Converter, which was not found. Install it from "
            f"{ODA_URL} (or set ODAFC_PATH to the ODAFileConverter program). Alternative: in "
            "AutoCAD use File > Save As > DXF and open the .dxf instead.")


def _ezdxf_option(platform: str) -> str:
    key = "win_exec_path" if platform == "win32" else "unix_exec_path"
    return ezdxf.options.get("odafc-addon", key).strip().strip('"')


def _oda_version(exe: str) -> tuple[int, ...]:
    m = re.search(r"(\d+(?:\.\d+)*)", ntpath.basename(ntpath.dirname(exe)))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def find_odafc(s: System) -> str | None:
    """ODAFC_PATH, then the ezdxf odafc option, then the standard install location
    for the OS, then ODAFileConverter on PATH."""
    win = s.platform == "win32"
    join = ntpath.join if win else posixpath.join
    exe = "ODAFileConverter.exe" if win else "ODAFileConverter"
    candidates = []
    env = (s.environ.get("ODAFC_PATH") or "").strip().strip('"')
    if env:  # the program, its folder, or (macOS) the .app bundle
        candidates += [env, join(env, exe), join(env, "Contents", "MacOS", exe)]
    if opt := _ezdxf_option(s.platform):
        candidates.append(opt)
    for c in candidates:
        if s.is_file(c):
            return c
    if win:
        roots = [s.environ.get(k) for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")]
        roots = list(dict.fromkeys(r for r in roots if r)) or [r"C:\Program Files"]
        found = [f for r in roots for f in s.glob(ntpath.join(r, "ODA", "ODAFileConverter*", exe))]
        if found:
            return max(found, key=_oda_version)
    elif s.platform == "darwin":
        home = s.environ.get("HOME", "")
        for c in ("/Applications/" + MAC_APP_EXE,
                  posixpath.join(home, "Applications", MAC_APP_EXE) if home else ""):
            if c and s.is_file(c):
                return c
    return s.which("ODAFileConverter")


def configure(s: System | None = None) -> str:
    """Point ezdxf's odafc addon at the converter; raise DWGUnavailable if it can't run."""
    s = s or System()
    path = find_odafc(s)
    if path is None:
        raise DWGUnavailable(not_installed_message())
    if s.platform.startswith("linux") and not s.which("Xvfb") and not s.environ.get("DISPLAY"):
        raise DWGUnavailable(
            f"ODA File Converter is installed ({path}) but needs a display on Linux. Install "
            "Xvfb (e.g. sudo apt install xvfb) so it can run headless, or run the server in a "
            "desktop session.")
    ezdxf.options.set("odafc-addon",
                      "win_exec_path" if s.platform == "win32" else "unix_exec_path", path)
    if s.platform.startswith("linux"):
        from ezdxf.addons import odafc
        # ezdxf starts Xvfb and waits a fixed 0.1 s, so on a busy machine the converter
        # can start before the display is ready and abort; wait for Xvfb to report ready.
        odafc._linux_dummy_display = xvfb_display
    return path


@contextmanager
def xvfb_display(timeout: float = 15) -> Iterator[str]:
    """X display for the converter: a private Xvfb (ready before yielding), else $DISPLAY."""
    if not shutil.which("Xvfb"):
        yield os.environ.get("DISPLAY", "")
        return
    read_fd, write_fd = os.pipe()
    proc = subprocess.Popen(
        ["Xvfb", "-displayfd", str(write_fd), "-screen", "0", "800x600x24", "-nolisten", "tcp"],
        pass_fds=(write_fd,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    os.close(write_fd)
    try:
        number = b""
        # Xvfb writes the display number once it accepts connections
        while not number.endswith(b"\n"):
            ready, _, _ = select.select([read_fd], [], [], timeout)
            chunk = os.read(read_fd, 16) if ready else b""
            if not chunk:
                raise DWGUnavailable("Xvfb did not start, so the ODA File Converter can't run.")
            number += chunk
        yield f":{number.decode().strip()}"
    finally:
        os.close(read_fd)
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def normalize_version(version: str) -> str:
    """Accept R2013, ACAD2013, AC1027, 2013, or an AutoCAD year such as 2024."""
    v = str(version).strip().upper().removeprefix("AUTOCAD").strip()
    v = RELEASES.get(v, v)
    if v.startswith("ACAD"):
        v = "R" + v[4:]
    if v.isdigit():
        v = "R" + v
    if v in VERSIONS:
        return v
    if v[1:].isdigit() and int(v[1:]) >= 2000:
        return next(fmt for year, fmt in _YEAR_FORMATS if int(v[1:]) >= year)
    raise ValueError(f"Unsupported DWG version '{version}'. Use one of: {', '.join(VERSIONS)} "
                     f"(R2018 is read by AutoCAD 2018 and newer).")


def detect_version(path: Path) -> str:
    """Release name (e.g. R2018) from the DWG header."""
    with open(path, "rb") as fp:
        magic = fp.read(6).decode("ascii", errors="replace")
    if magic in RELEASES:
        return RELEASES[magic]
    if magic.startswith("AC10"):  # a newer format than ezdxf knows; read it as R2018
        return magic
    raise ValueError(f"{path} is not a DWG file (or uses an unsupported, very old format).")


def read_dwg(src: Path, s: System | None = None) -> tuple[Drawing, str]:
    """Convert a DWG into an in-memory drawing. Returns (drawing, source version)."""
    from ezdxf.addons import odafc

    configure(s)
    version = detect_version(src)
    with tempfile.TemporaryDirectory(prefix="autocad_mcp_") as tmp:
        copy = Path(tmp) / "source.dwg"
        shutil.copyfile(src, copy)
        try:
            doc = odafc.readfile(copy, version=None if version in VERSIONS else DEFAULT_VERSION)
        except odafc.ODAFCError as exc:
            raise DWGUnavailable(f"ODA File Converter could not read {src}: {exc}") from exc
    doc.filename = None
    return doc, version


def export_dwg(doc: Drawing, target: Path, version: str, s: System | None = None) -> None:
    """Write `doc` as a new DWG file; refuses to replace an existing file."""
    from ezdxf.addons import odafc

    configure(s)
    if target.exists():
        raise FileExistsError(f"{target} already exists")
    try:
        odafc.export_dwg(doc, target, version=normalize_version(version), replace=False)
    except odafc.ODAFCError as exc:
        raise DWGUnavailable(f"ODA File Converter could not write {target}: {exc}") from exc
    if not target.exists():
        raise DWGUnavailable(f"ODA File Converter reported success but {target} was not created.")


_NUMBERED = re.compile(r"^(.*) \((\d+)\)$")


def _taken(p: Path) -> bool:
    if p.exists():
        return True
    # also treat names differing only in case as taken, so files can move to Windows/macOS
    try:
        return any(q.name.lower() == p.name.lower() for q in p.parent.iterdir())
    except OSError:
        return False


def unique_path(p: Path) -> Path:
    """`p` if free, else 'name (2).ext', 'name (3).ext', ..."""
    if not _taken(p):
        return p
    m = _NUMBERED.match(p.stem)
    base, start = (m.group(1), int(m.group(2)) + 1) if m else (p.stem, 2)
    for n in count(start):
        cand = p.with_name(f"{base} ({n}){p.suffix}")
        if not _taken(cand):
            return cand
    raise AssertionError("unreachable")
