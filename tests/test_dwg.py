"""DWG support: converter discovery (mocked per OS), never-overwrite rules, and an
optional real round-trip that runs only when the ODA File Converter is installed."""

from __future__ import annotations

import os
import re
import shutil
import sys
import time
from pathlib import Path

import ezdxf
import pytest

import autocad_mcp as server
from autocad_mcp import dwg
from autocad_mcp.launcher import System
from mcp.server.mcpserver.exceptions import ToolError

PF = r"C:\Program Files"
WIN_ENV = {"ProgramFiles": PF, "ProgramW6432": PF, "ProgramFiles(x86)": r"C:\Program Files (x86)"}
MAC_APP = "/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter"
_REAL_EZDXF_OPTION = dwg._ezdxf_option


def fake(platform, files=(), environ=None, which=None):
    files = set(files)

    def glob(pattern):
        prefix, _, exe = pattern.partition("ODAFileConverter*")
        return [f for f in files if f.startswith(prefix) and f.endswith(exe)]

    return System(platform=platform, environ=environ if environ is not None else {},
                  which=lambda n: (which or {}).get(n), is_file=lambda p: p in files,
                  glob=glob)


@pytest.fixture(autouse=True)
def no_ezdxf_option(monkeypatch):
    monkeypatch.setattr(dwg, "_ezdxf_option", lambda platform: "")


@pytest.fixture
def restore_ezdxf_options():
    saved = {k: ezdxf.options.get("odafc-addon", k) for k in ("win_exec_path", "unix_exec_path")}
    yield
    for k, v in saved.items():
        ezdxf.options.set("odafc-addon", k, v)


# ---------- discovery: Windows ----------

def test_win_odafc_path_env_file_wins():
    exe = r"D:\Tools\ODA\ODAFileConverter.exe"
    newest = PF + r"\ODA\ODAFileConverter 27.10.0\ODAFileConverter.exe"
    s = fake("win32", {exe, newest}, {**WIN_ENV, "ODAFC_PATH": f'"{exe}"'})
    assert dwg.find_odafc(s) == exe


def test_win_odafc_path_env_folder():
    folder = r"D:\Tools\ODA"
    s = fake("win32", {folder + r"\ODAFileConverter.exe"}, {**WIN_ENV, "ODAFC_PATH": folder})
    assert dwg.find_odafc(s) == folder + r"\ODAFileConverter.exe"


def test_win_ezdxf_option_used_before_program_files(monkeypatch):
    configured = r"E:\oda\ODAFileConverter.exe"
    monkeypatch.setattr(dwg, "_ezdxf_option", lambda platform: configured)
    s = fake("win32", {configured, PF + r"\ODA\ODAFileConverter 27.10.0\ODAFileConverter.exe"}, WIN_ENV)
    assert dwg.find_odafc(s) == configured


def test_win_program_files_newest_version_first():
    versions = ["ODAFileConverter 25.12.0", "ODAFileConverter 26.10.0", "ODAFileConverter 26.4.0"]
    files = {PF + rf"\ODA\{v}\ODAFileConverter.exe" for v in versions}
    s = fake("win32", files, WIN_ENV)
    assert dwg.find_odafc(s) == PF + r"\ODA\ODAFileConverter 26.10.0\ODAFileConverter.exe"


def test_win_missing_env_path_falls_back_to_install():
    inst = PF + r"\ODA\ODAFileConverter 27.10.0\ODAFileConverter.exe"
    s = fake("win32", {inst}, {**WIN_ENV, "ODAFC_PATH": r"D:\gone\ODAFileConverter.exe"})
    assert dwg.find_odafc(s) == inst


def test_win_path_fallback_and_not_found():
    on_path = r"C:\bin\ODAFileConverter.exe"
    assert dwg.find_odafc(fake("win32", (), WIN_ENV, {"ODAFileConverter": on_path})) == on_path
    assert dwg.find_odafc(fake("win32", (), WIN_ENV)) is None


# ---------- discovery: macOS ----------

def test_mac_applications_bundle():
    assert dwg.find_odafc(fake("darwin", {MAC_APP}, {"HOME": "/Users/eng"})) == MAC_APP


def test_mac_user_applications_bundle():
    user_app = "/Users/eng/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter"
    assert dwg.find_odafc(fake("darwin", {user_app}, {"HOME": "/Users/eng"})) == user_app


def test_mac_odafc_path_app_bundle():
    bundle = "/Volumes/Tools/ODAFileConverter.app"
    exe = bundle + "/Contents/MacOS/ODAFileConverter"
    s = fake("darwin", {exe, MAC_APP}, {"ODAFC_PATH": bundle})
    assert dwg.find_odafc(s) == exe


def test_mac_not_found():
    assert dwg.find_odafc(fake("darwin", (), {"HOME": "/Users/eng"})) is None


# ---------- discovery: Linux ----------

def test_linux_path():
    s = fake("linux", (), {}, {"ODAFileConverter": "/usr/bin/ODAFileConverter"})
    assert dwg.find_odafc(s) == "/usr/bin/ODAFileConverter"


def test_linux_odafc_path_appimage():
    img = "/opt/ODAFileConverter_QT6_lnxX64_11dll.AppImage"
    s = fake("linux", {img}, {"ODAFC_PATH": img}, {"ODAFileConverter": "/usr/bin/ODAFileConverter"})
    assert dwg.find_odafc(s) == img


def test_linux_not_found():
    assert dwg.find_odafc(fake("linux")) is None


# ---------- configure ----------

@pytest.mark.parametrize("platform, key, path, environ, which", [
    ("win32", "win_exec_path", PF + r"\ODA\ODAFileConverter 27.10.0\ODAFileConverter.exe", WIN_ENV, {}),
    ("darwin", "unix_exec_path", MAC_APP, {"HOME": "/Users/eng"}, {}),
    ("linux", "unix_exec_path", "/usr/bin/ODAFileConverter", {},
     {"ODAFileConverter": "/usr/bin/ODAFileConverter", "Xvfb": "/usr/bin/Xvfb"}),
])
def test_configure_sets_ezdxf_option(restore_ezdxf_options, platform, key, path, environ, which):
    s = fake(platform, {path}, environ, which)
    assert dwg.configure(s) == path
    assert ezdxf.options.get("odafc-addon", key) == path


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_configure_not_installed_message(platform):
    with pytest.raises(dwg.DWGUnavailable) as exc:
        dwg.configure(fake(platform, (), WIN_ENV if platform == "win32" else {}))
    msg = str(exc.value)
    assert dwg.ODA_URL in msg and "Save As > DXF" in msg and "ODAFC_PATH" in msg


def test_configure_linux_replaces_ezdxf_fixed_wait_display(restore_ezdxf_options, monkeypatch):
    from ezdxf.addons import odafc
    monkeypatch.setattr(odafc, "_linux_dummy_display", odafc._linux_dummy_display)
    which = {"ODAFileConverter": "/usr/bin/ODAFileConverter", "Xvfb": "/usr/bin/Xvfb"}
    dwg.configure(fake("linux", (), {}, which))
    assert odafc._linux_dummy_display is dwg.xvfb_display


@pytest.mark.skipif(not (sys.platform.startswith("linux") and shutil.which("Xvfb")),
                    reason="needs Xvfb on Linux")
def test_xvfb_display_is_ready_and_cleaned_up():
    with dwg.xvfb_display() as display:
        assert re.fullmatch(r":\d+", display)
        socket = Path(f"/tmp/.X11-unix/X{display[1:]}")
        assert socket.exists()
    for _ in range(50):
        if not socket.exists():
            break
        time.sleep(0.1)
    assert not socket.exists()


def test_configure_linux_needs_xvfb_or_display(restore_ezdxf_options):
    which = {"ODAFileConverter": "/usr/bin/ODAFileConverter"}
    with pytest.raises(dwg.DWGUnavailable, match="Xvfb"):
        dwg.configure(fake("linux", (), {}, which))
    assert dwg.configure(fake("linux", (), {"DISPLAY": ":0"}, which)) == "/usr/bin/ODAFileConverter"


# ---------- versions ----------

@pytest.mark.parametrize("given, expected", [
    ("R2018", "R2018"), ("r2013", "R2013"), ("ACAD2010", "R2010"), ("AC1032", "R2018"),
    ("2007", "R2007"), ("14", "R14"), ("2024", "R2018"), ("AutoCAD 2016", "R2013"),
    ("2011", "R2010"), ("R2005", "R2004"),
])
def test_normalize_version(given, expected):
    assert dwg.normalize_version(given) == expected


@pytest.mark.parametrize("bad", ["R11", "foo", "1999"])
def test_normalize_version_rejects(bad):
    with pytest.raises(ValueError, match="Unsupported DWG version"):
        dwg.normalize_version(bad)


def test_detect_version(tmp_path):
    (tmp_path / "a.dwg").write_bytes(b"AC1027" + b"\0" * 20)
    (tmp_path / "b.dwg").write_bytes(b"AC1099" + b"\0" * 20)
    (tmp_path / "c.dwg").write_bytes(b"hello world")
    assert dwg.detect_version(tmp_path / "a.dwg") == "R2013"
    assert dwg.detect_version(tmp_path / "b.dwg") == "AC1099"
    with pytest.raises(ValueError, match="not a DWG"):
        dwg.detect_version(tmp_path / "c.dwg")


# ---------- never overwrite ----------

def test_unique_path(tmp_path):
    p = tmp_path / "room.dwg"
    assert dwg.unique_path(p) == p
    p.write_bytes(b"x")
    assert dwg.unique_path(p) == tmp_path / "room (2).dwg"
    (tmp_path / "room (2).dwg").write_bytes(b"x")
    assert dwg.unique_path(p) == tmp_path / "room (3).dwg"
    assert dwg.unique_path(tmp_path / "room (2).dwg") == tmp_path / "room (3).dwg"


def test_unique_path_ignores_case(tmp_path):
    (tmp_path / "ROOM.DWG").write_bytes(b"x")
    assert dwg.unique_path(tmp_path / "room.dwg") == tmp_path / "room (2).dwg"


def test_export_refuses_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(dwg, "configure", lambda s=None: "oda")
    target = tmp_path / "x.dwg"
    target.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        dwg.export_dwg(ezdxf.new(), target, "R2018")
    assert target.read_bytes() == b"keep"


# ---------- server tools with a mocked converter ----------

@pytest.fixture
def drawings(tmp_path, monkeypatch):
    d = tmp_path / "drawings"
    d.mkdir()
    monkeypatch.setattr(server, "DRAWINGS_DIR", d)
    server._set_current(None, None)
    monkeypatch.setattr(server, "_doc", None)
    return d


@pytest.fixture
def mock_oda(monkeypatch):
    calls = {"read": [], "export": []}

    def read_dwg(src, s=None):
        calls["read"].append(src)
        doc = ezdxf.new("R2013")
        doc.modelspace().add_line((0, 0), (10, 0))
        return doc, "R2013"

    def export_dwg(doc, target, version, s=None):
        assert not target.exists()
        calls["export"].append((target, version))
        target.write_bytes(b"DWG " + version.encode())

    monkeypatch.setattr(dwg, "read_dwg", read_dwg)
    monkeypatch.setattr(dwg, "export_dwg", export_dwg)
    return calls


def test_open_dwg_records_source_and_keeps_existing_dxf(drawings, mock_oda, tmp_path):
    src = tmp_path / "site" / "Plan.dwg"
    src.parent.mkdir()
    src.write_bytes(b"AC1027 original")
    (drawings / "Plan.dxf").write_text("someone else's work")
    msg = server.open_drawing(str(src))
    assert "R2013" in msg and "not changed" in msg
    assert server._source == src.resolve() and server._source_version == "R2013"
    assert server._path == drawings / "Plan (2).dxf" and server._path.exists()
    assert (drawings / "Plan.dxf").read_text() == "someone else's work"
    assert src.read_bytes() == b"AC1027 original"
    assert "Source DWG" in server.drawing_info()


def test_save_as_dwg_defaults_to_source_version_and_never_overwrites(drawings, mock_oda):
    src = drawings / "Plan.dwg"
    src.write_bytes(b"source")
    server.open_drawing("Plan.dwg")
    m1 = server.save_as_dwg("Plan")  # same name as the source DWG
    m2 = server.save_as_dwg("Plan")
    m3 = server.save_as_dwg("Plan rev B", version="2010")
    assert [t for t, _ in mock_oda["export"]] == [drawings / "Plan (2).dwg", drawings / "Plan (3).dwg",
                                                   drawings / "Plan rev B.dwg"]
    assert [v for _, v in mock_oda["export"]] == ["R2013", "R2013", "R2010"]
    assert src.read_bytes() == b"source"
    assert "was not overwritten" in m1 and "was not changed" in m1
    assert "Plan (3).dwg" in m2 and "R2010" in m3
    assert server._path == drawings / "Plan.dxf"  # working DXF stays current


def test_save_as_dwg_new_drawing_defaults_to_r2018(drawings, mock_oda):
    msg = server.new_drawing("bracket.dwg")
    assert "save_as_dwg" in msg and server._path == drawings / "bracket.dxf"
    server.save_as_dwg("bracket")
    assert mock_oda["export"] == [(drawings / "bracket.dwg", "R2018")]


def test_save_as_with_dwg_name_exports(drawings, mock_oda):
    server.new_drawing("a")
    msg = server.save_as("Plan: v2.dwg")
    assert mock_oda["export"][0][0] == drawings / "Plan_ v2.dwg"
    assert "Saved new DWG" in msg and server._path == drawings / "a.dxf"


def test_save_as_dwg_bad_version(drawings, mock_oda):
    server.new_drawing("a")
    with pytest.raises(ToolError, match="Unsupported DWG version"):
        server.save_as_dwg("a", version="R11")


def test_open_in_autocad_prefers_unchanged_dwg(drawings, mock_oda, monkeypatch):
    opened = []
    monkeypatch.setattr(server.launcher, "open_in_autocad",
                        lambda path, app, startup_wait: opened.append(path) or "ok")
    server.new_drawing("a")
    server.save_as_dwg("a")
    server.open_in_autocad()
    server.open_in_autocad()
    server.add_entities([{"type": "point", "position": [1, 1]}])
    server.open_in_autocad()
    assert opened == [drawings / "a.dwg", drawings / "a.dwg", drawings / "a.dxf"]


def test_dwg_tools_without_oda_return_message(drawings, tmp_path, monkeypatch):
    def missing(s=None):
        raise dwg.DWGUnavailable(dwg.not_installed_message())
    monkeypatch.setattr(dwg, "configure", missing)
    src = tmp_path / "x.dwg"
    src.write_bytes(b"AC1032")
    msg = server.open_drawing(str(src))
    assert dwg.ODA_URL in msg and server._doc is None
    server.new_drawing("a")
    msg = server.save_as_dwg("a")
    assert dwg.ODA_URL in msg and not (drawings / "a.dwg").exists()


def test_list_drawings_includes_dwg(drawings):
    (drawings / "A.DWG").write_bytes(b"x")
    (drawings / "b.dxf").write_text("x")
    assert server.list_drawings() == [str(drawings / "A.DWG"), str(drawings / "b.dxf")]


# ---------- real ODA File Converter (optional) ----------

def _oda_skip_reason() -> str | None:
    try:
        dwg.configure()
    except dwg.DWGUnavailable as exc:
        return f"ODA File Converter not usable here: {exc}"
    return None


_ODA_SKIP = _oda_skip_reason()
# CI jobs that install the converter set REQUIRE_ODA=1 so a broken install fails instead of skipping.
real_oda = pytest.mark.skipif(_ODA_SKIP is not None and not os.environ.get("REQUIRE_ODA"),
                              reason=str(_ODA_SKIP))


@pytest.fixture
def real_option(monkeypatch):
    monkeypatch.setattr(dwg, "_ezdxf_option", _REAL_EZDXF_OPTION)


@real_oda
def test_real_round_trip(drawings, real_option):
    if _ODA_SKIP:
        pytest.fail(_ODA_SKIP)
    server.new_drawing("roundtrip")
    server.add_entities([
        {"type": "line", "start": [0, 0], "end": [1234.5, 678.25]},
        {"type": "circle", "center": [100, 200], "radius": 42.5},
        {"type": "polyline", "points": [[0, 0], [50, 0], [50, 30]], "closed": True},
        {"type": "text", "text": "VOLTAS", "position": [10, 20], "height": 5},
    ])
    assert "Saved new DWG" in server.save_as_dwg("roundtrip", version="R2013")
    out = drawings / "roundtrip.dwg"
    assert ezdxf.lldxf.validator.dwg_version(str(out)) == "AC1027"
    before = out.read_bytes()

    msg = server.open_drawing(str(out))
    assert "R2013" in msg
    msp = server._doc.modelspace()
    types = sorted(e.dxftype() for e in msp)
    assert types == ["CIRCLE", "LINE", "LWPOLYLINE", "TEXT"]
    line = msp.query("LINE")[0]
    assert line.dxf.end.isclose((1234.5, 678.25, 0), abs_tol=1e-9)
    circle = msp.query("CIRCLE")[0]
    assert circle.dxf.center.isclose((100, 200, 0)) and circle.dxf.radius == pytest.approx(42.5)
    assert list(msp.query("LWPOLYLINE")[0].get_points("xy")) == [(0, 0), (50, 0), (50, 30)]
    assert msp.query("TEXT")[0].dxf.text == "VOLTAS"

    server.add_entities([{"type": "circle", "center": [0, 0], "radius": 1}])
    server.save_as_dwg("roundtrip")
    assert out.read_bytes() == before  # the source DWG was not touched
    assert (drawings / "roundtrip (2).dwg").exists()


@real_oda
def test_real_dxf_source_untouched_and_dwg_unmarked(drawings, real_option, tmp_path):
    if _ODA_SKIP:
        pytest.fail(_ODA_SKIP)
    src = tmp_path / "project" / "E-101-base.dxf"
    src.parent.mkdir()
    doc = ezdxf.new("R2013")
    doc.modelspace().add_line((0, 0), (10, 5))
    doc.saveas(src)
    before = src.read_bytes()

    server.open_drawing(str(src))
    server.add_entities([{"type": "circle", "center": [0, 0], "radius": 3}])
    assert "R2013" in server.save_as_dwg("E-101.dwg")
    assert src.read_bytes() == before
    assert sorted(p.name for p in src.parent.iterdir()) == ["E-101-base.dxf"]

    back, version = dwg.read_dwg(drawings / "E-101.dwg")
    assert version == "R2013" and len(back.modelspace()) == 2
    assert not back.header.custom_vars.has_tag(server._MARKER)
