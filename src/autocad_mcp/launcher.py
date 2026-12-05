"""Open a saved DXF in AutoCAD on macOS or Windows, or in Linea.

All OS access goes through a `System` object so every platform branch can be
exercised with fakes on any OS. Commands are always argument lists (no shell).
"""

from __future__ import annotations

import base64
import glob as _glob
import json
import ntpath
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

WINDOWS_EXES = ("acad.exe", "acadlt.exe")
# Executables that mean "the file association already opens AutoCAD".
_AUTOCAD_HANDLERS = {"acad.exe", "acadlt.exe", "aclauncher.exe"}
_YEAR = re.compile(r"AutoCAD(?: LT)? (\d{4})", re.IGNORECASE)

_DETACHED_PROCESS = 0x00000008
_CREATE_NEW_PROCESS_GROUP = 0x00000200
# MCP clients may run the server in a kill-on-close job object; without breakaway,
# AutoCAD would be killed when the client exits.
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _windows_file_handler(ext: str) -> str | None:
    """Executable Windows uses to open files with extension `ext`, e.g. ".dxf"
    (honours the user's per-user choice)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(2048)
        size = ctypes.c_ulong(len(buf))
        assocstr_executable = 2
        hr = ctypes.windll.shlwapi.AssocQueryStringW(  # type: ignore[attr-defined]
            0, assocstr_executable, ext, "open", buf, ctypes.byref(size))
        return buf.value if hr == 0 and buf.value else None
    except Exception:
        return None


@dataclass
class System:
    platform: str = field(default_factory=lambda: sys.platform)
    environ: Mapping[str, str] = field(default_factory=lambda: os.environ)
    which: Callable[[str], str | None] = shutil.which
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run
    popen: Callable[..., object] = subprocess.Popen
    startfile: Callable[[str], None] | None = field(
        default_factory=lambda: getattr(os, "startfile", None))
    sleep: Callable[[float], None] = time.sleep
    is_file: Callable[[str], bool] = os.path.isfile
    glob: Callable[[str], list[str]] = _glob.glob
    file_handler: Callable[[str], str | None] = _windows_file_handler
    urlopen: Callable[..., object] = urllib.request.urlopen
    read_bytes: Callable[[str], bytes] = lambda p: Path(p).read_bytes()


def open_in_autocad(path: Path, app: str, startup_wait: float = 20,
                    system: System | None = None) -> str:
    s = system or System()
    if s.platform == "darwin":
        return _open_mac(path, app, startup_wait, s)
    if s.platform == "win32":
        return _open_windows(path, app, startup_wait, s)
    return (f"open_in_autocad works on macOS and Windows only (this system is "
            f"'{s.platform}'). The drawing is saved at {path}; open it in AutoCAD "
            f"on a Mac or Windows machine.")


# ---------- macOS ----------

def _open_mac(path: Path, app: str, wait: float, s: System) -> str:
    running = s.run(["pgrep", "-f", f"{app}.app/Contents/MacOS"],
                    capture_output=True).returncode == 0
    if not running:  # a cold launch drops the file, so start AutoCAD first and wait
        r = s.run(["open", "-a", app], capture_output=True, text=True)
        if r.returncode != 0:
            return (f"Could not start '{app}': {r.stderr.strip() or 'app not found'}. "
                    f"Set AUTOCAD_APP to your AutoCAD app name (e.g. 'AutoCAD 2026'). "
                    f"The drawing is saved at {path}.")
        s.sleep(wait)
    r = s.run(["open", "-a", app, str(path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "Failed to launch AutoCAD")
    return f"Opened {path} in {app}"


# ---------- Windows ----------

def _looks_like_path(app: str) -> bool:
    return "\\" in app or "/" in app or app.lower().endswith(".exe")


def _program_files(env: Mapping[str, str]) -> list[str]:
    roots: list[str] = []
    for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        v = env.get(key)
        if v and v.lower() not in (r.lower() for r in roots):
            roots.append(v)
    return roots or [r"C:\Program Files"]


def _rank(exe: str) -> tuple[int, bool]:
    m = _YEAR.search(ntpath.basename(ntpath.dirname(exe)))
    return (int(m.group(1)) if m else 0, ntpath.basename(exe).lower() == "acad.exe")


def find_autocad_windows(app: str, s: System) -> str | None:
    """Locate acad.exe: AUTOCAD_APP as a path, then as an install folder name under
    Program Files\\Autodesk, then the newest installed AutoCAD, then PATH."""
    if app and _looks_like_path(app):
        if s.is_file(app):
            return app
        for exe in WINDOWS_EXES:  # AUTOCAD_APP may point at the install folder
            if s.is_file(cand := ntpath.join(app, exe)):
                return cand
    roots = _program_files(s.environ)
    if app and not _looks_like_path(app):
        for root in roots:
            for exe in WINDOWS_EXES:
                if s.is_file(cand := ntpath.join(root, "Autodesk", app, exe)):
                    return cand
    found = [f for root in roots for exe in WINDOWS_EXES
             for f in s.glob(ntpath.join(root, "Autodesk", "AutoCAD*", exe))]
    if found:
        return max(found, key=_rank)
    return s.which("acad")


def _is_running_windows(image: str, s: System) -> bool:
    try:
        r = s.run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/FO", "CSV", "/NH"],
                  capture_output=True, text=True)
    except OSError:
        return False
    return f'"{image.lower()}"' in (r.stdout or "").lower()


def _spawn(argv: list[str], s: System) -> None:
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
              stderr=subprocess.DEVNULL, close_fds=True)
    flags = _DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP
    try:
        s.popen(argv, creationflags=flags | _CREATE_BREAKAWAY_FROM_JOB, **kw)
    except PermissionError:  # the job object does not allow breakaway
        s.popen(argv, creationflags=flags, **kw)


def _open_windows(path: Path, app: str, wait: float, s: System) -> str:
    target = str(path)
    acad = find_autocad_windows(app, s)
    ext = path.suffix.lower() or ".dxf"
    handler = s.file_handler(ext)
    handler_name = ntpath.basename(handler).lower() if handler else ""
    handler_is_acad = handler_name in _AUTOCAD_HANDLERS
    # With no app registered for the extension, Windows reports OpenWith.exe (the "choose an app" dialog).
    no_association = handler_name == "openwith.exe"

    if acad is None:
        hint = (r"Set AUTOCAD_APP to the full path of acad.exe (e.g. "
                r"C:\Program Files\Autodesk\AutoCAD 2026\acad.exe).")
        if no_association:
            return (f"AutoCAD was not found and no app is set to open {ext} files. {hint} "
                    f"The drawing is saved at {path}.")
        if s.startfile is not None:
            try:
                s.startfile(target)
            except OSError as exc:
                return (f"AutoCAD was not found and no app is set to open {ext} files "
                        f"({exc}). {hint} The drawing is saved at {path}.")
            used = "AutoCAD" if handler_is_acad else (handler or f"the default {ext} app")
            return (f"AutoCAD was not found in the usual install folders; opened {path} "
                    f"with {used} via the Windows file association. {hint}")
        return f"AutoCAD was not found. {hint} The drawing is saved at {path}."

    if _is_running_windows(ntpath.basename(acad), s):
        if handler_is_acad and s.startfile is not None:
            try:
                s.startfile(target)  # AutoCAD's launcher hands the file to the running session
                return f"Opened {path} in the running AutoCAD ({acad})"
            except OSError:
                pass
        try:
            _spawn([acad, target], s)
        except OSError as exc:
            return f"Could not launch {acad}: {exc}. The drawing is saved at {path}."
        return (f"Opened {path} in a new AutoCAD session ({acad}). To reuse the running "
                f"session instead, make AutoCAD the default app for {ext} files.")

    try:
        _spawn([acad, target], s)
    except OSError as exc:
        return f"Could not launch {acad}: {exc}. The drawing is saved at {path}."
    s.sleep(wait)
    if not _is_running_windows(ntpath.basename(acad), s):
        return (f"Started {acad} with {path}, but AutoCAD is not running after "
                f"{wait:g}s; it may have failed to start. The drawing is saved at {path}.")
    return f"Started AutoCAD ({acad}) and opened {path}"


# ---------- Linea, the open-source CAD app ----------
# 1. The Linea bridge (the MCP server that ships with Linea) listens on 127.0.0.1:5179
#    and opens the drawing in the Linea tab, starting the browser if needed.
# 2. Otherwise the Linea desktop app is launched with the file.

LINEA_URL = "http://127.0.0.1:5179"


def _linea_bridge(path: Path, url: str, s: System) -> str | None:
    """Send the drawing to a running Linea bridge. None when no bridge answers."""
    headers = {"x-linea": "1", "content-type": "application/json"}
    try:
        with s.urlopen(urllib.request.Request(url + "/api/status", headers=headers),
                       timeout=1.5) as r:
            if json.loads(r.read() or b"{}").get("app") != "linea":
                return None
    except Exception:
        return None
    data = s.read_bytes(str(path))
    body = {"name": path.name}
    if path.suffix.lower() == ".dwg":
        body["dwg_b64"] = base64.b64encode(data).decode()
    else:
        body["dxf"] = data.decode("utf-8", errors="replace")
    req = urllib.request.Request(url + "/api/open", data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    try:
        with s.urlopen(req, timeout=150) as r:
            res = json.loads(r.read() or b"{}")
    except Exception as exc:  # HTTPError carries the bridge's JSON error
        detail = getattr(exc, "read", lambda: b"")()
        try:
            msg = json.loads(detail).get("error") or str(exc)
        except Exception:
            msg = str(exc)
        return f"The Linea bridge could not open {path.name}: {msg}. The drawing is saved at {path}."
    return (f"Opened {path} in Linea ({res.get('objects', '?')} objects, "
            f"{res.get('layers', '?')} layers)")


def _find_linea_windows(app: str, s: System) -> str | None:
    if app and _looks_like_path(app) and s.is_file(app):
        return app
    roots = [s.environ.get("LOCALAPPDATA", ""), *_program_files(s.environ)]
    for root in filter(None, roots):
        for rel in (r"Linea\linea.exe", r"Linea\Linea.exe", r"Programs\Linea\linea.exe"):
            if s.is_file(cand := ntpath.join(root, rel)):
                return cand
    return s.which("linea")


def open_in_linea(path: Path, app: str = "Linea", url: str = LINEA_URL,
                  system: System | None = None) -> str:
    s = system or System()
    done = _linea_bridge(path, url.rstrip("/"), s)
    if done:
        return done
    if s.platform == "darwin":
        r = s.run(["open", "-a", app, str(path)], capture_output=True, text=True)
        if r.returncode == 0:
            return f"Opened {path} in the Linea app"
    elif s.platform == "win32":
        exe = _find_linea_windows(app, s)
        if exe:
            try:
                _spawn([exe, str(path)], s)
                return f"Opened {path} in the Linea app ({exe})"
            except OSError:
                pass
    elif exe := s.which("linea"):
        s.popen([exe, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
        return f"Opened {path} in the Linea app ({exe})"
    return (f"Linea isn't running and the Linea app wasn't found. Start Linea (the desktop "
            f"app, or the Linea MCP bridge, which serves it at {url}) and try again, or open "
            f"the file yourself. The drawing is saved at {path}.")
