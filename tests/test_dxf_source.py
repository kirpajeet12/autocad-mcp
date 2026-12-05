"""An opened DXF is a read-only source, like a DWG: only working copies and new files are written."""

from __future__ import annotations

import ast
import hashlib

import ezdxf
import pytest

import autocad_mcp as server
from autocad_mcp import dwg
from mcp.server.mcpserver.exceptions import ToolError


@pytest.fixture
def drawings(tmp_path, monkeypatch):
    d = tmp_path / "drawings"
    d.mkdir()
    monkeypatch.setattr(server, "DRAWINGS_DIR", d)
    server._set_current(None, None)
    return d


@pytest.fixture
def project(tmp_path):
    """A project folder outside the drawings folder, e.g. a shared drive."""
    p = tmp_path / "project"
    p.mkdir()
    return p


@pytest.fixture
def mock_export(monkeypatch):
    exports = []

    def export_dwg(doc, target, version, s=None):
        assert not target.exists()
        exports.append((target, version, doc.header.custom_vars.has_tag(server._MARKER)))
        target.write_bytes(b"DWG " + version.encode())

    monkeypatch.setattr(dwg, "export_dwg", export_dwg)
    return exports


def make_dxf(path, version="R2018"):
    doc = ezdxf.new(version)
    doc.modelspace().add_line((0, 0), (100, 50))
    doc.saveas(path)
    return path


def snapshot(folder):
    return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in folder.iterdir()}


def test_reported_bug_save_as_dwg_does_not_rewrite_source(drawings, project, mock_export):
    src = make_dxf(project / "E-101-base.dxf")
    before = snapshot(project)
    server.open_drawing(str(src))
    server.save_as_dwg("E-101.dwg")
    assert snapshot(project) == before
    assert mock_export[0][0] == drawings / "E-101.dwg"


def test_source_dxf_unchanged_after_every_tool(drawings, project, mock_export, monkeypatch):
    monkeypatch.setattr(server.launcher, "open_in_autocad", lambda path, app, startup_wait: "ok")
    src = make_dxf(project / "E-101-base.dxf")
    before = snapshot(project)

    msg = server.open_drawing(str(src))
    assert "read-only" in msg and "is not changed" in msg
    work = drawings / "E-101-base.dxf"
    assert server._path == work and work.is_file()

    server.add_layer("NEW", color="red")
    added = server.add_entities([{"type": "circle", "center": [0, 0], "radius": 5, "layer": "NEW"},
                                 {"type": "line", "start": [0, 0], "end": [1, 1]}])
    handles = ast.literal_eval(added.split(":", 1)[1].strip())
    server.transform_entities(handles[:1], dx=10)
    server.set_entity_props(handles[:1], color="blue")
    server.delete_entities(handles[1:])
    server.create_block("TAG", [{"type": "circle", "center": [0, 0], "radius": 1}])
    server.insert_block("TAG", [5, 5])
    server.preview(width_px=200)
    server.open_in_autocad()
    server.save_as_dwg("E-101")
    server.save_as("E-101 rev A")
    server.add_entities([{"type": "point", "position": [2, 2]}])
    server.save_as_dwg("E-101 rev A.dwg")

    assert snapshot(project) == before  # no write next to the source
    assert server._source == src.resolve()
    assert sorted(p.name for p in drawings.iterdir()) == [
        "E-101 rev A.dwg", "E-101 rev A.dxf", "E-101-base.dxf", "E-101.dwg"]  # previews stay in memory
    assert len(ezdxf.readfile(work).modelspace()) > 1


def test_save_as_to_source_path_writes_a_new_file(drawings, project, mock_export):
    src = make_dxf(project / "E-101-base.dxf")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    server.open_drawing(str(src))
    msg = server.save_as(str(src))
    assert server._path == project / "E-101-base (2).dxf"
    assert "already exists, so it was not overwritten" in msg
    msg = server.save_as_dwg(str(project / "E-101-base"))
    assert mock_export[-1][0] == project / "E-101-base.dwg"
    assert hashlib.sha256(src.read_bytes()).hexdigest() == digest


def test_save_refuses_to_write_the_source(drawings, project):
    src = make_dxf(project / "a.dxf")
    server.open_drawing(str(src))
    server._path = src
    with pytest.raises(ToolError, match="Refusing to write the source file"):
        server.add_entities([{"type": "point", "position": [0, 0]}])


def test_working_copy_gets_a_new_name_if_taken(drawings, project):
    (drawings / "Plan.dxf").write_text("someone else's work")
    (drawings / "Plan (2).dxf").write_text("more work")
    src = make_dxf(project / "Plan.dxf")
    server.open_drawing(str(src))
    assert server._path == drawings / "Plan (3).dxf"
    assert (drawings / "Plan.dxf").read_text() == "someone else's work"
    assert (drawings / "Plan (2).dxf").read_text() == "more work"


def test_working_copy_name_is_sanitized(drawings, project):
    src = make_dxf(project / "CON.dxf")
    server.open_drawing(str(src))
    assert server._path == drawings / "_CON.dxf"


def test_drawing_info_shows_read_only_source(drawings, project):
    src = make_dxf(project / "E-101-base.dxf", version="R2013")
    server.open_drawing(str(src))
    info = server.drawing_info()
    assert f"File: {drawings / 'E-101-base.dxf'}" in info
    assert f"Source DXF: {src.resolve()} (R2013, read-only)" in info


def test_save_as_dwg_defaults_to_source_dxf_version(drawings, project, mock_export):
    server.open_drawing(str(make_dxf(project / "old.dxf", version="R2010")))
    server.save_as_dwg("old")
    assert mock_export[0][:2] == (drawings / "old.dwg", "R2010")


def test_dwg_export_omits_working_copy_marker(drawings, mock_export):
    server.new_drawing("a")
    server.save_as_dwg("a")
    assert mock_export[0][2] is False
    assert server._doc.header.custom_vars.get(server._MARKER) == server._MARKER_VALUE


def test_own_working_file_is_edited_in_place(drawings):
    server.new_drawing("room")
    server.open_drawing("room")
    assert server._path == drawings / "room.dxf" and server._source is None
    server.add_entities([{"type": "point", "position": [1, 1]}])
    assert len(ezdxf.readfile(drawings / "room.dxf").modelspace()) == 1
    assert "Source" not in server.drawing_info()


def test_working_copy_reopened_in_place(drawings, project):
    server.open_drawing(str(make_dxf(project / "E-101-base.dxf")))
    server._set_current(None, None)
    server.open_drawing("E-101-base")
    assert server._path == drawings / "E-101-base.dxf" and server._source is None


def test_own_working_file_in_subfolder_is_edited_in_place(drawings):
    server.new_drawing("site/plan")
    server.open_drawing(str(drawings / "site" / "plan.dxf"))
    assert server._path == drawings / "site" / "plan.dxf" and server._source is None


def test_unmarked_dxf_in_drawings_folder_is_a_source(drawings):
    src = make_dxf(drawings / "from-client.dxf")
    before = snapshot(drawings)
    server.open_drawing("from-client")
    assert server._path == drawings / "from-client (2).dxf"
    assert server._source == src.resolve()
    server.add_entities([{"type": "point", "position": [0, 0]}])
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before["from-client.dxf"][0]


def test_own_file_outside_drawings_folder_is_a_source(drawings, project):
    server.new_drawing(str(project / "mine"))
    server._set_current(None, None)
    server.open_drawing(str(project / "mine.dxf"))
    assert server._path == drawings / "mine.dxf" and server._source == (project / "mine.dxf").resolve()


def test_new_drawing_never_overwrites(drawings, project):
    (project / "E-101.dxf").write_text("existing")
    msg = server.new_drawing(str(project / "E-101"))
    assert server._path == project / "E-101 (2).dxf" and "not overwritten" in msg
    assert (project / "E-101.dxf").read_text() == "existing"


def test_save_as_never_overwrites(drawings):
    server.new_drawing("a")
    server.new_drawing("b")
    server.add_entities([{"type": "point", "position": [0, 0]}])
    msg = server.save_as("a")
    assert server._path == drawings / "a (2).dxf" and "not overwritten" in msg
    assert len(ezdxf.readfile(drawings / "a.dxf").modelspace()) == 0


def test_open_missing_dxf(drawings):
    with pytest.raises(ToolError, match="File not found"):
        server.open_drawing("nope")
