"""open_in_linea: Linea bridge first, then the Linea desktop app; all OS access faked."""

from __future__ import annotations

import base64
import json
import subprocess
from pathlib import PurePosixPath as Path, PureWindowsPath

from autocad_mcp import launcher
from autocad_mcp.launcher import System


class Resp:
    def __init__(self, body: dict):
        self.body = json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make(platform="darwin", bridge=True, open_rc=0, files=(), which=None, content=b"0\nEOF\n"):
    calls = {"requests": [], "runs": [], "popens": []}

    def urlopen(req, timeout=None):
        if not bridge:
            raise OSError("connection refused")
        calls["requests"].append((req.full_url, req.get_method(), dict(req.header_items()),
                                  req.data and json.loads(req.data)))
        if req.full_url.endswith("/api/status"):
            return Resp({"app": "linea", "connected": True})
        return Resp({"ok": True, "objects": 42, "layers": 9})

    def run(argv, **kw):
        calls["runs"].append(argv)
        return subprocess.CompletedProcess(argv, open_rc, "", "" if open_rc == 0 else "no app")

    def popen(argv, **kw):
        calls["popens"].append(argv)

    s = System(platform=platform, environ={"LOCALAPPDATA": r"C:\Users\eng\AppData\Local"},
               which=lambda n: (which or {}).get(n), run=run, popen=popen,
               is_file=lambda p: p in files, urlopen=urlopen, read_bytes=lambda p: content)
    return s, calls


def test_bridge_gets_dxf_text():
    s, c = make()
    msg = launcher.open_in_linea(Path("/d/plan.dxf"), system=s)
    assert "Opened /d/plan.dxf in Linea (42 objects, 9 layers)" == msg
    url, method, headers, body = c["requests"][1]
    assert url == "http://127.0.0.1:5179/api/open" and method == "POST"
    assert headers.get("X-linea") == "1"
    assert body == {"name": "plan.dxf", "dxf": "0\nEOF\n"}
    assert c["runs"] == []  # no app launch when the bridge took it


def test_bridge_gets_dwg_as_base64():
    s, c = make(content=b"AC1032\x00\x01")
    launcher.open_in_linea(Path("/d/part.dwg"), system=s)
    body = c["requests"][1][3]
    assert base64.b64decode(body["dwg_b64"]) == b"AC1032\x00\x01" and "dxf" not in body


def test_mac_falls_back_to_desktop_app():
    s, c = make(bridge=False)
    msg = launcher.open_in_linea(Path("/d/plan.dxf"), system=s)
    assert c["runs"] == [["open", "-a", "Linea", "/d/plan.dxf"]]
    assert msg == "Opened /d/plan.dxf in the Linea app"


def test_mac_without_linea_explains():
    s, _ = make(bridge=False, open_rc=1)
    msg = launcher.open_in_linea(Path("/d/plan.dxf"), system=s)
    assert "wasn't found" in msg and "/d/plan.dxf" in msg


def test_windows_finds_per_user_install():
    exe = r"C:\Users\eng\AppData\Local\Linea\Linea.exe"
    s, c = make(platform="win32", bridge=False, files={exe})
    target = PureWindowsPath(r"C:\Users\eng\AutoCAD-Claude\plan.dxf")
    msg = launcher.open_in_linea(target, system=s)
    assert c["popens"] == [[exe, str(target)]] and exe in msg


def test_linux_uses_linea_on_path():
    s, c = make(platform="linux", bridge=False, which={"linea": "/usr/bin/linea"})
    launcher.open_in_linea(Path("/d/plan.dxf"), system=s)
    assert c["popens"] == [["/usr/bin/linea", "/d/plan.dxf"]]


def test_custom_bridge_url():
    s, c = make()
    launcher.open_in_linea(Path("/d/plan.dxf"), url="http://127.0.0.1:6000/", system=s)
    assert c["requests"][0][0] == "http://127.0.0.1:6000/api/status"
