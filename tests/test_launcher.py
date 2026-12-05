"""Platform branches of open_in_autocad, driven entirely by fakes so they run on any OS."""

from __future__ import annotations

import subprocess
from pathlib import PurePosixPath, PureWindowsPath

import pytest

from autocad_mcp import launcher
from autocad_mcp.launcher import System

PF = r"C:\Program Files"
ACAD_2026 = PF + r"\Autodesk\AutoCAD 2026\acad.exe"
ACAD_2027 = PF + r"\Autodesk\AutoCAD 2027\acad.exe"
LT_2027 = PF + r"\Autodesk\AutoCAD LT 2027\acadlt.exe"
DXF = PureWindowsPath(r"C:\Users\eng\AutoCAD-Claude\room 1.dxf")
LAUNCHER = r"C:\Program Files\Common Files\Autodesk Shared\AcShellExtension\AcLauncher.exe"


class Fake:
    """Records every OS call; behaviour is configured per test."""

    def __init__(self, platform: str, files=(), running=(), handler=None,
                 startfile_error: OSError | None = None, has_startfile: bool | None = None,
                 mac_running=False, mac_open_rc=0, which=None, breakaway_denied=False):
        self.files = set(files)
        self.running = set(running)
        self.handler = handler
        self.startfile_error = startfile_error
        self.mac_running = mac_running
        self.mac_open_rc = mac_open_rc
        self.which_map = which or {}
        self.breakaway_denied = breakaway_denied
        self.runs: list[list[str]] = []
        self.popens: list[tuple[list[str], dict]] = []
        self.started: list[str] = []
        self.sleeps: list[float] = []
        self.handler_exts: list[str] = []
        if has_startfile is None:
            has_startfile = platform == "win32"
        self.system = System(
            platform=platform,
            environ={"ProgramFiles": PF, "ProgramW6432": PF,
                     "ProgramFiles(x86)": r"C:\Program Files (x86)"},
            which=lambda name: self.which_map.get(name),
            run=self.run,
            popen=self.popen,
            startfile=self.startfile if has_startfile else None,
            sleep=self.sleeps.append,
            is_file=lambda p: p in self.files,
            glob=self.glob,
            file_handler=self.file_handler,
        )

    def run(self, argv, **kw):
        assert isinstance(argv, list) and "shell" not in kw
        self.runs.append(argv)
        if argv[0] == "tasklist":
            image = argv[2].split(" eq ")[1]
            out = (f'"{image}","4242","Console","1","1,234,567 K"\n' if image in self.running
                   else "INFO: No tasks are running which match the specified criteria.\n")
            return subprocess.CompletedProcess(argv, 0, out, "")
        if argv[0] == "pgrep":
            return subprocess.CompletedProcess(argv, 0 if self.mac_running else 1, b"", b"")
        if argv[0] == "open":
            if self.mac_open_rc == 0:
                self.mac_running = True
            err = "" if self.mac_open_rc == 0 else "Unable to find application named 'AutoCAD 2027'"
            return subprocess.CompletedProcess(argv, self.mac_open_rc, "", err)
        raise AssertionError(f"unexpected command {argv}")

    def popen(self, argv, **kw):
        assert isinstance(argv, list) and "shell" not in kw
        if self.breakaway_denied and kw["creationflags"] & launcher._CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError(5, "Access is denied")
        self.popens.append((argv, kw))
        self.running.add(argv[0].rsplit("\\", 1)[-1])
        return object()

    def file_handler(self, ext):
        self.handler_exts.append(ext)
        return self.handler

    def startfile(self, path):
        if self.startfile_error:
            raise self.startfile_error
        self.started.append(path)

    def glob(self, pattern):
        prefix, _, exe = pattern.partition("AutoCAD*")
        return [f for f in self.files if f.startswith(prefix) and f.endswith(exe)]

    def open(self, app="AutoCAD 2027", wait=20, path=DXF):
        return launcher.open_in_autocad(path, app, startup_wait=wait, system=self.system)


# ---------- macOS ----------

def test_mac_cold_start_launches_app_waits_then_opens_file():
    f = Fake("darwin")
    msg = f.open(path=PurePosixPath("/Users/eng/AutoCAD-Claude/room.dxf"))
    assert f.runs == [
        ["pgrep", "-f", "AutoCAD 2027.app/Contents/MacOS"],
        ["open", "-a", "AutoCAD 2027"],
        ["open", "-a", "AutoCAD 2027", "/Users/eng/AutoCAD-Claude/room.dxf"],
    ]
    assert f.sleeps == [20]
    assert msg == "Opened /Users/eng/AutoCAD-Claude/room.dxf in AutoCAD 2027"


def test_mac_already_running_opens_file_without_waiting():
    f = Fake("darwin", mac_running=True)
    f.open(app="AutoCAD 2026", path=PurePosixPath("/tmp/a.dxf"))
    assert f.runs == [["pgrep", "-f", "AutoCAD 2026.app/Contents/MacOS"],
                      ["open", "-a", "AutoCAD 2026", "/tmp/a.dxf"]]
    assert f.sleeps == []


def test_mac_app_missing_returns_message_with_path():
    f = Fake("darwin", mac_open_rc=1)
    msg = f.open(path=PurePosixPath("/tmp/a.dxf"))
    assert "Could not start 'AutoCAD 2027'" in msg and "/tmp/a.dxf" in msg
    assert f.sleeps == []


# ---------- Windows ----------

def test_win_autocad_app_full_path_is_used():
    custom = r"D:\Apps\Autodesk\AutoCAD 2025\acad.exe"
    f = Fake("win32", files={custom, ACAD_2027})
    msg = f.open(app=custom)
    assert f.popens[0][0] == [custom, str(DXF)]
    assert custom in msg


def test_win_autocad_app_folder_is_used():
    folder = r"D:\Apps\AutoCAD 2025"
    f = Fake("win32", files={folder + r"\acad.exe", ACAD_2027})
    f.open(app=folder)
    assert f.popens[0][0][0] == folder + r"\acad.exe"


def test_win_autocad_app_missing_path_falls_back_to_autodetect():
    f = Fake("win32", files={ACAD_2026})
    f.open(app=r"D:\nope\acad.exe")
    assert f.popens[0][0][0] == ACAD_2026


def test_win_autocad_app_name_selects_that_version():
    f = Fake("win32", files={ACAD_2026, ACAD_2027})
    f.open(app="AutoCAD 2026")
    assert f.popens[0][0][0] == ACAD_2026


def test_win_autodetect_prefers_newest_and_full_over_lt():
    f = Fake("win32", files={ACAD_2026, ACAD_2027, LT_2027})
    f.open(app="AutoCAD 2099")  # the named version is not installed
    assert f.popens[0][0][0] == ACAD_2027


def test_win_autodetect_finds_lt_only_install():
    f = Fake("win32", files={LT_2027})
    f.open()
    assert f.popens[0][0][0] == LT_2027
    assert any(r[0] == "tasklist" and "IMAGENAME eq acadlt.exe" in r for r in f.runs)


def test_win_acad_on_path_is_last_resort():
    on_path = r"E:\cad\acad.exe"
    f = Fake("win32", which={"acad": on_path})
    f.open()
    assert f.popens[0][0][0] == on_path


def test_win_cold_start_spawns_detached_waits_and_confirms():
    f = Fake("win32", files={ACAD_2027})
    msg = f.open(wait=15)
    argv, kw = f.popens[0]
    assert argv == [ACAD_2027, str(DXF)]
    assert kw["stdin"] is kw["stdout"] is kw["stderr"] is subprocess.DEVNULL
    assert kw["creationflags"] & launcher._DETACHED_PROCESS
    assert kw["creationflags"] & launcher._CREATE_BREAKAWAY_FROM_JOB
    assert f.sleeps == [15]
    assert f.started == []
    assert msg == f"Started AutoCAD ({ACAD_2027}) and opened {DXF}"
    assert f.runs.count(["tasklist", "/FI", "IMAGENAME eq acad.exe", "/FO", "CSV", "/NH"]) == 2


def test_win_cold_start_retries_without_breakaway_when_denied():
    f = Fake("win32", files={ACAD_2027}, breakaway_denied=True)
    f.open()
    assert len(f.popens) == 1
    assert not f.popens[0][1]["creationflags"] & launcher._CREATE_BREAKAWAY_FROM_JOB


def test_win_cold_start_reports_when_autocad_dies():
    f = Fake("win32", files={ACAD_2027})
    f.system.popen = lambda argv, **kw: object()  # starts, but never shows in tasklist
    msg = f.open(wait=5)
    assert "not running after 5s" in msg and str(DXF) in msg


def test_win_running_with_autocad_association_reuses_session():
    f = Fake("win32", files={ACAD_2027}, running={"acad.exe"}, handler=LAUNCHER)
    msg = f.open()
    assert f.started == [str(DXF)]
    assert f.popens == [] and f.sleeps == []
    assert "running AutoCAD" in msg


def test_win_running_without_autocad_association_starts_new_session():
    f = Fake("win32", files={ACAD_2027}, running={"acad.exe"},
             handler=r"C:\Windows\System32\notepad.exe")
    msg = f.open()
    assert f.started == []
    assert f.popens[0][0] == [ACAD_2027, str(DXF)]
    assert f.sleeps == []
    assert "new AutoCAD session" in msg


def test_win_not_found_falls_back_to_startfile():
    viewer = r"C:\Program Files\Autodesk\DWG TrueView 2026 - English\dwgviewr.exe"
    f = Fake("win32", handler=viewer)
    msg = f.open()
    assert f.started == [str(DXF)]
    assert f.popens == []
    assert "file association" in msg and viewer in msg and str(DXF) in msg


def test_win_not_found_and_no_association_returns_message():
    f = Fake("win32", startfile_error=OSError(1155, "No application is associated"))
    msg = f.open()
    assert "AutoCAD was not found" in msg and "AUTOCAD_APP" in msg and str(DXF) in msg


def test_win_not_found_with_open_with_dialog_handler_does_not_pop_dialog():
    f = Fake("win32", handler=r"C:\Windows\system32\OpenWith.exe")
    msg = f.open()
    assert f.started == []
    assert "no app is set to open .dxf files" in msg and str(DXF) in msg


def test_win_association_is_checked_for_the_files_extension():
    f = Fake("win32", files={ACAD_2027}, running={"acad.exe"}, handler=LAUNCHER)
    dwg = PureWindowsPath(r"C:\Users\eng\AutoCAD-Claude\Plan rev B.dwg")
    f.open(path=dwg)
    assert f.handler_exts == [".dwg"]
    assert f.started == [str(dwg)]


def test_win_not_found_without_startfile_returns_message():
    f = Fake("win32", has_startfile=False)
    msg = f.open()
    assert "AutoCAD was not found" in msg and str(DXF) in msg


def test_win_launch_error_returns_message():
    f = Fake("win32", files={ACAD_2027})

    def boom(argv, **kw):
        raise FileNotFoundError(2, "The system cannot find the file specified")
    f.system.popen = boom
    msg = f.open()
    assert "Could not launch" in msg and str(DXF) in msg


def test_win_user_strings_are_single_arguments():
    weird = PureWindowsPath(r'C:\d\a & del x" | calc.dxf')
    f = Fake("win32", files={ACAD_2027})
    f.open(path=weird)
    assert f.popens[0][0] == [ACAD_2027, str(weird)]


# ---------- other platforms ----------

@pytest.mark.parametrize("plat", ["linux", "freebsd14"])
def test_unsupported_platform_returns_path_without_running_anything(plat):
    f = Fake(plat)
    msg = f.open(path=PurePosixPath("/home/eng/AutoCAD-Claude/room.dxf"))
    assert "macOS and Windows only" in msg and "/home/eng/AutoCAD-Claude/room.dxf" in msg
    assert f.runs == [] and f.popens == [] and f.started == []


def test_default_system_matches_host():
    import os
    import sys
    s = System()
    assert s.platform == sys.platform
    assert (s.startfile is not None) == hasattr(os, "startfile")
