"""Hosted (remote) version of the DXF Drafter MCP server.

Runs over Streamable HTTP so it can be added to Claude as a remote connector.
Unlike the local server, it has no access to the user's Mac: drawings live on the
server, each identified by a random drawing_id, and the user downloads the finished
DXF from a link that `export_dxf` returns.

Environment:
  PORT              port to listen on (default 8000)
  PUBLIC_URL        public https base URL, used to build download links
  DXF_DATA_DIR      where drawings are stored (default /tmp/dxf-drafter)
  DXF_TTL_HOURS     drawings older than this are deleted (default 72)
  DXF_S3_BUCKET     store drawings in this S3 bucket (expiry via a lifecycle rule)
  BLOB_READ_WRITE_TOKEN  store drawings in Vercel Blob
"""

from __future__ import annotations

import io
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path

import ezdxf
from ezdxf import bbox
from ezdxf.document import Drawing
from mcp.server.apps import Apps
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import CallToolResult, TextContent
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from . import UNITS, _add_one, _ann, _color, _describe, _xy

DATA_DIR = Path(os.environ.get("DXF_DATA_DIR") or "/tmp/dxf-drafter")
TTL_SECONDS = float(os.environ.get("DXF_TTL_HOURS") or 72) * 3600
PUBLIC_URL = (os.environ.get("PUBLIC_URL")
              or (f"https://{os.environ['VERCEL_PROJECT_PRODUCTION_URL']}"
                  if os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") else "")).rstrip("/")
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_ENTITIES_PER_CALL = 2000
MAX_DRAWING_BYTES = 20 * 1024 * 1024
MAX_DRAWINGS = int(os.environ.get("DXF_MAX_DRAWINGS") or 5000)
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_lock = threading.Lock()  # serialises read-modify-write within one process

# ---------- Linea view (MCP App) ----------
# `open_in_linea_view` shows the drawing in Linea, a full 2D CAD editor, right inside the
# chat (MCP Apps: a ui:// HTML resource the host renders in a sandboxed iframe). The page
# is Linea's single-file build (linea-mcp-app.html), copied next to this module by
# deploy/aws/build.sh; it is not kept in this repository. Without it the tool still works
# and the view says the editor isn't bundled.
LINEA_VIEW_URI = "ui://dxf-drafter/linea-view-v1.html"
_LINEA_VIEW_FILE = Path(os.environ.get("LINEA_VIEW_HTML") or Path(__file__).with_name("linea_view.html"))
_FALLBACK_VIEW = """<!doctype html><meta charset="utf-8"><body style="font:14px system-ui;padding:16px">
The Linea editor is not bundled with this server build. Use preview for an image of the
drawing, or export_dxf to download it.</body>"""
linea_view_available = _LINEA_VIEW_FILE.is_file()
apps = Apps()
apps.add_html_resource(
    LINEA_VIEW_URI,
    _LINEA_VIEW_FILE.read_text("utf-8") if linea_view_available else _FALLBACK_VIEW,
    name="linea-view",
    title="Linea drawing editor",
    description="Linea 2D CAD editor showing a DXF Drafter drawing, editable in the chat.",
    prefers_border=True,
)

mcp_extensions = [apps]

_VIEW_META = {"ui": {"resourceUri": LINEA_VIEW_URI}, "ui/resourceUri": LINEA_VIEW_URI}


@apps.tool(resource_uri=LINEA_VIEW_URI, name="open_in_linea_view",
           meta={"ui/resourceUri": LINEA_VIEW_URI},
           **_ann("Open in Linea (live editor)", read_only=True))
def open_in_linea_view(drawing_id: str) -> CallToolResult:
    """Show a drawing in Linea, a full 2D CAD editor, live inside the chat. The user can
    pan, zoom, measure, draw and edit there, then press "Save to chat" to write their
    changes back to the same drawing_id. Use this when the user wants to see, check or
    edit the drawing themselves."""
    doc = _load(drawing_id)
    text = (f"Opened drawing {drawing_id} in the Linea editor in the chat "
            f"({len(doc.modelspace())} entities). The user can edit it there and press "
            "Save to chat; read it again with list_entities or preview before changing it.")
    if not linea_view_available:
        text += " (This server build has no Linea editor bundled, so the view shows a notice.)"
    return CallToolResult(content=[TextContent(type="text", text=text)],
                          structured_content={"drawing_id": drawing_id}, _meta=_VIEW_META)


@apps.tool(resource_uri=LINEA_VIEW_URI, visibility=["app"], name="linea_view_get_dxf",
           **_ann("Load drawing into the Linea view", read_only=True))
def linea_view_get_dxf(drawing_id: str) -> CallToolResult:
    """Used by the Linea view: returns the drawing's DXF text."""
    _check_id(drawing_id)
    data = _store_impl.read(drawing_id)
    if data is None:
        raise ToolError(f"No drawing with id {drawing_id}. It may have expired.")
    dxf = data.decode("utf-8", errors="replace")
    return CallToolResult(content=[TextContent(type="text", text=f"DXF for {drawing_id}, {len(data)} bytes")],
                          structured_content={"drawing_id": drawing_id, "file_name": f"{drawing_id[:8]}.dxf", "dxf": dxf})


@apps.tool(resource_uri=LINEA_VIEW_URI, visibility=["app"], name="linea_view_save_dxf",
           **_ann("Save edits from the Linea view", destructive=True, idempotent=True))
def linea_view_save_dxf(drawing_id: str, dxf_text: str) -> str:
    """Used by the Linea view: replaces the drawing with the user's edited DXF."""
    _check_id(drawing_id)
    if len(dxf_text.encode("utf-8", errors="replace")) > MAX_IMPORT_BYTES:
        raise ToolError("The edited drawing is larger than 5 MB, so it was not saved.")
    try:
        doc = ezdxf.read(io.StringIO(dxf_text))
    except ezdxf.DXFError as exc:
        raise ToolError(f"Could not read the edited drawing: {exc}") from exc
    with _lock:
        _load(drawing_id)  # must already exist: the view can't create drawings
        _store(drawing_id, doc)
    return f"Saved the user's edits to drawing {drawing_id} ({len(doc.modelspace())} entities)."


mcp = MCPServer(
    "dxf-drafter",
    extensions=mcp_extensions,
    instructions=(
        "Draw 2D CAD drawings (DXF, opens in AutoCAD and other CAD apps). Workflow: "
        "new_drawing (returns a drawing_id) -> add_layer -> add_entities (batch many shapes "
        "in one call) -> preview (look at the PNG to check your work) -> export_dxf (gives "
        "the user a download link). Pass the drawing_id to every tool. Coordinates are in "
        "the drawing's units. Shapes are identified by their handle (hex string). "
        "Drawings are deleted from the server after a few days. To let the user see and "
        "edit a drawing themselves, call open_in_linea_view: it opens the drawing in the "
        "Linea editor inside the chat; after they save there, read it again with "
        "list_entities or preview before changing it."
    ),
)


# ---------- storage ----------
# Drawings are stored as DXF bytes, on local disk or, when BLOB_READ_WRITE_TOKEN is set
# (Vercel), in a private Vercel Blob store so every serverless instance sees them.

class _DiskStore:
    def _p(self, drawing_id: str) -> Path:
        return DATA_DIR / f"{drawing_id}.dxf"

    def read(self, drawing_id: str) -> bytes | None:
        p = self._p(drawing_id)
        return p.read_bytes() if p.exists() else None

    def write(self, drawing_id: str, data: bytes) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self._p(drawing_id).with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(self._p(drawing_id))

    def cleanup_and_count(self) -> int:
        if not DATA_DIR.exists():
            return 0
        cutoff, n = time.time() - TTL_SECONDS, 0
        for p in DATA_DIR.glob("*.dxf"):
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
            else:
                n += 1
        return n


class _BlobStore:
    PREFIX = "drawings/"

    def read(self, drawing_id: str) -> bytes | None:
        from vercel.blob import BlobNotFoundError
        from vercel.blob.sync import get_blob
        try:
            res = get_blob(f"{self.PREFIX}{drawing_id}.dxf", access="private")
        except BlobNotFoundError:
            return None
        body = res.body
        return body if isinstance(body, (bytes, bytearray)) else body.read()

    def write(self, drawing_id: str, data: bytes) -> None:
        from vercel.blob.sync import put_blob
        put_blob(f"{self.PREFIX}{drawing_id}.dxf", data, access="private",
                 content_type="application/dxf", allow_overwrite=True)

    def cleanup_and_count(self) -> int:
        from datetime import datetime, timezone
        from vercel.blob.sync import delete_blob, query_blobs
        cutoff = time.time() - TTL_SECONDS
        old, n = [], 0
        for b in query_blobs(prefix=self.PREFIX):
            ts = b.uploaded_at
            if isinstance(ts, str):
                ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if ts.replace(tzinfo=ts.tzinfo or timezone.utc).timestamp() < cutoff:
                old.append(b.url)
            else:
                n += 1
        if old:
            delete_blob(old)
        return n


class _S3Store:
    """Amazon S3 (set DXF_S3_BUCKET). Expiry is left to the bucket's lifecycle rule on
    the drawings/ prefix, so cleanup here only counts nothing."""
    PREFIX = "drawings/"

    def __init__(self, bucket: str) -> None:
        import boto3  # available in the AWS Lambda Python runtime
        self.bucket = bucket
        self.s3 = boto3.client("s3")

    def read(self, drawing_id: str) -> bytes | None:
        try:
            obj = self.s3.get_object(Bucket=self.bucket, Key=f"{self.PREFIX}{drawing_id}.dxf")
        except self.s3.exceptions.NoSuchKey:
            return None
        return obj["Body"].read()

    def write(self, drawing_id: str, data: bytes) -> None:
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.PREFIX}{drawing_id}.dxf",
                           Body=data, ContentType="application/dxf")

    def cleanup_and_count(self) -> int:
        return 0


if os.environ.get("DXF_S3_BUCKET"):
    _store_impl = _S3Store(os.environ["DXF_S3_BUCKET"])
elif os.environ.get("BLOB_READ_WRITE_TOKEN"):
    _store_impl = _BlobStore()
else:
    _store_impl = _DiskStore()


def _check_id(drawing_id: str) -> None:
    if not _ID_RE.match(drawing_id or ""):
        raise ToolError("drawing_id should be the 32-character id that new_drawing returned.")


def _read_doc(data: bytes) -> Drawing:
    import tempfile
    # delete=False + unlink: Windows can't reopen a NamedTemporaryFile while it is open.
    with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as f:
        f.write(data)
    try:
        return ezdxf.readfile(f.name)
    finally:
        os.unlink(f.name)


def _load(drawing_id: str) -> Drawing:
    _check_id(drawing_id)
    data = _store_impl.read(drawing_id)
    if data is None:
        raise ToolError(f"No drawing with id {drawing_id}. It may have expired; "
                        "start again with new_drawing or import_dxf.")
    return _read_doc(data)


def _store(drawing_id: str, doc: Drawing) -> None:
    from ezdxf import zoom
    if len(doc.modelspace()):
        zoom.extents(doc.modelspace(), factor=1.1)
    buf = io.StringIO()
    doc.write(buf)
    data = buf.getvalue().encode(doc.output_encoding, errors="replace")
    if len(data) > MAX_DRAWING_BYTES:
        raise ToolError("The drawing would be larger than 20 MB, so the change was not saved.")
    _store_impl.write(drawing_id, data)


def _new_id() -> str:
    if _store_impl.cleanup_and_count() >= MAX_DRAWINGS:
        raise ToolError("The server is holding too many drawings right now. Try again later.")
    return uuid.uuid4().hex


def _entities(doc: Drawing, handles: list[str]) -> tuple[list, list[str]]:
    msp = doc.modelspace()
    found, missing = [], []
    for h in handles:
        e = doc.entitydb.get(str(h).upper())
        if e is not None and e.is_alive and e in msp:
            found.append(e)
        else:
            missing.append(h)
    if not found:
        raise ToolError(f"No shapes found for handles {missing}. "
                        "Use list_entities to see valid handles.")
    return found, missing


def _note(missing: list[str]) -> str:
    return f" Not found: {missing}" if missing else ""


def _info(drawing_id: str, doc: Drawing) -> str:
    msp = doc.modelspace()
    counts: dict[str, int] = {}
    for e in msp:
        counts[e.dxftype()] = counts.get(e.dxftype(), 0) + 1
    ext = bbox.extents(msp)
    units = {v: k for k, v in UNITS.items()}.get(doc.header.get("$INSUNITS", 0), "?")
    layers = [f"{l.dxf.name} (color {l.color})" for l in doc.layers]
    extents = (f"[{ext.extmin.x:.3f}, {ext.extmin.y:.3f}] to [{ext.extmax.x:.3f}, {ext.extmax.y:.3f}]"
               if ext.has_data else "empty")
    return (f"drawing_id: {drawing_id}\nUnits: {units}\nLayers: {', '.join(layers)}\n"
            f"Entities: {counts or 'none'}\nExtents: {extents}")


# ---------- tools ----------

@mcp.tool(**_ann("New drawing"))
def new_drawing(units: str = "mm") -> str:
    """Create a new empty drawing (DXF, AutoCAD 2018 format) and return its drawing_id.
    units: mm, cm, m, in, ft, or unitless."""
    if units not in UNITS:
        raise ToolError(f"Unknown units '{units}'. Use one of: {', '.join(UNITS)}")
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = UNITS[units]
    doc.header["$MEASUREMENT"] = 0 if units in ("in", "ft") else 1
    drawing_id = _new_id()
    _store(drawing_id, doc)
    return f"Created drawing_id {drawing_id} ({units})"


@mcp.tool(**_ann("Import DXF"))
def import_dxf(dxf_text: str) -> str:
    """Import an existing drawing from the text of a DXF file (ASCII DXF, up to 5 MB)
    and return its drawing_id. For a DWG file, save it as DXF in your CAD app first."""
    data = dxf_text.encode("utf-8", errors="replace")
    if len(data) > MAX_IMPORT_BYTES:
        raise ToolError("DXF is larger than 5 MB.")
    try:
        doc = ezdxf.read(io.StringIO(dxf_text))
    except ezdxf.DXFError as exc:
        raise ToolError(f"Could not read that text as DXF: {exc}") from exc
    drawing_id = _new_id()
    _store(drawing_id, doc)
    return _info(drawing_id, doc)


@mcp.tool(**_ann("Drawing info", read_only=True))
def drawing_info(drawing_id: str) -> str:
    """Summary of a drawing: units, layers, entity counts, extents."""
    return _info(drawing_id, _load(drawing_id))


@mcp.tool(**_ann("Add or update layer", idempotent=True))
def add_layer(drawing_id: str, name: str, color: int | str = 7, linetype: str = "Continuous",
              lineweight: int = -3) -> str:
    """Create or update a layer. color: ACI number (1 red, 2 yellow, 3 green, 4 cyan,
    5 blue, 6 magenta, 7 white/black, 8 gray) or a name. linetype: Continuous, DASHED,
    CENTER, HIDDEN, PHANTOM, DOT... lineweight in 1/100 mm (e.g. 50 = 0.50mm), -3 default."""
    with _lock:
        doc = _load(drawing_id)
        layer = doc.layers.get(name) if name in doc.layers else doc.layers.add(name)
        layer.color = _color(color)
        if linetype not in doc.linetypes:
            raise ToolError(f"Unknown linetype '{linetype}'.")
        layer.dxf.linetype = linetype
        layer.dxf.lineweight = lineweight
        _store(drawing_id, doc)
    return f"Layer '{name}' ready"


@mcp.tool(**_ann("Add shapes"))
def add_entities(drawing_id: str, entities: list[dict]) -> str:
    """Add many entities in one call. Each item is a dict with "type" plus fields:
    - line: start [x,y], end [x,y]
    - circle: center, radius
    - arc: center, radius, start_angle, end_angle (degrees, counter-clockwise)
    - polyline: points [[x,y],...], closed (bool)
    - rectangle: corner [x,y] (lower-left), width, height
    - text: text, position, height, rotation
    - mtext: text (use \\P for new line), position (top-left), height, width
    - dimension: p1, p2 (measured points), base (point the dimension line passes
      through), angle (0 horizontal, 90 vertical; omit to align with p1->p2),
      text_height (optional)
    - hatch: points (closed boundary), pattern (SOLID, ANSI31, ...), scale
    - point: position
    Optional on all: layer, color, linetype.
    Returns the handles of the created entities."""
    if len(entities) > MAX_ENTITIES_PER_CALL:
        raise ToolError(f"At most {MAX_ENTITIES_PER_CALL} entities per call.")
    with _lock:
        doc = _load(drawing_id)
        msp = doc.modelspace()
        handles, errors = [], []
        for i, spec in enumerate(entities):
            try:
                handles.append(_add_one(msp, spec).dxf.handle)
            except Exception as exc:
                errors.append(f"#{i} ({spec.get('type')}): {exc}")
        _store(drawing_id, doc)
    out = f"Added {len(handles)} entities: {handles}"
    return out + (f"\nErrors: {errors}" if errors else "")


@mcp.tool(**_ann("List shapes", read_only=True))
def list_entities(drawing_id: str, layer: str | None = None, entity_type: str | None = None,
                  limit: int = 200) -> list[dict]:
    """List entities in model space with their geometry. Filter by layer and/or type
    (LINE, CIRCLE, ARC, LWPOLYLINE, TEXT, MTEXT, INSERT, DIMENSION, HATCH)."""
    out = []
    for e in _load(drawing_id).modelspace():
        if layer and e.dxf.layer != layer:
            continue
        if entity_type and e.dxftype() != entity_type.upper():
            continue
        out.append(_describe(e))
        if len(out) >= min(limit, 1000):
            break
    return out


@mcp.tool(**_ann("Delete shapes", destructive=True, idempotent=True))
def delete_entities(drawing_id: str, handles: list[str]) -> str:
    """Delete entities by handle."""
    with _lock:
        doc = _load(drawing_id)
        found, missing = _entities(doc, handles)
        for e in found:
            doc.modelspace().delete_entity(e)
        _store(drawing_id, doc)
    return f"Deleted {len(found)} of {len(handles)}." + _note(missing)


@mcp.tool(**_ann("Move, rotate, scale or copy shapes", destructive=True))
def transform_entities(drawing_id: str, handles: list[str], dx: float = 0, dy: float = 0,
                       rotate_deg: float = 0, scale: float = 1,
                       base: list[float] | None = None, copy: bool = False) -> str:
    """Move / rotate / scale entities (around `base`, default origin). With copy=True
    the originals stay and transformed copies are added. Returns resulting handles."""
    from ezdxf.math import Matrix44
    bx, by = (base or [0, 0])[:2]
    m = (Matrix44.translate(-bx, -by, 0) @ Matrix44.scale(scale) @
         Matrix44.z_rotate(math.radians(rotate_deg)) @ Matrix44.translate(bx + dx, by + dy, 0))
    with _lock:
        doc = _load(drawing_id)
        msp = doc.modelspace()
        found, missing = _entities(doc, handles)
        result = []
        for e in found:
            if copy:
                e = e.copy()
                msp.add_entity(e)
            e.transform(m)
            result.append(e.dxf.handle)
        _store(drawing_id, doc)
    return f"Transformed: {result}" + _note(missing)


@mcp.tool(**_ann("Change shape properties", destructive=True, idempotent=True))
def set_entity_props(drawing_id: str, handles: list[str], layer: str | None = None,
                     color: int | str | None = None, text: str | None = None) -> str:
    """Change layer, color, or text content of entities."""
    with _lock:
        doc = _load(drawing_id)
        found, missing = _entities(doc, handles)
        for e in found:
            if layer:
                e.dxf.layer = layer
            if color is not None:
                e.dxf.color = _color(color)
            if text is not None and e.dxftype() == "TEXT":
                e.dxf.text = text
            elif text is not None and e.dxftype() == "MTEXT":
                e.text = text
        _store(drawing_id, doc)
    return f"Updated {len(found)} entities." + _note(missing)


@mcp.tool(**_ann("Define block"))
def create_block(drawing_id: str, name: str, entities: list[dict],
                 base_point: list[float] | None = None) -> str:
    """Define a reusable block (e.g. a door, bolt, symbol) from entity specs (same format
    as add_entities, coordinates relative to base_point). Place it with insert_block."""
    with _lock:
        doc = _load(drawing_id)
        if name in doc.blocks:
            raise ToolError(f"Block '{name}' already exists. Pick another name or insert it.")
        blk = doc.blocks.new(name=name, base_point=tuple((base_point or [0, 0])[:2]))
        for spec in entities:
            _add_one(blk, spec)
        _store(drawing_id, doc)
    return f"Block '{name}' defined with {len(entities)} entities"


@mcp.tool(**_ann("Insert block"))
def insert_block(drawing_id: str, name: str, position: list[float], rotation: float = 0,
                 scale: float = 1, layer: str = "0") -> str:
    """Insert a block reference."""
    with _lock:
        doc = _load(drawing_id)
        if name not in doc.blocks:
            raise ToolError(f"No block named '{name}'. Define it with create_block first.")
        ref = doc.modelspace().add_blockref(name, _xy(position), dxfattribs={
            "rotation": rotation, "xscale": scale, "yscale": scale, "layer": layer})
        _store(drawing_id, doc)
    return f"Inserted '{name}' handle {ref.dxf.handle}"


@mcp.tool(**_ann("Preview drawing", read_only=True))
def preview(drawing_id: str, width_px: int = 1600, dark: bool = False) -> Image:
    """Render a drawing to a PNG image and return it, so you can check it visually."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    if not 200 <= width_px <= 4000:
        raise ToolError("width_px must be between 200 and 4000")
    doc = _load(drawing_id)
    fig = plt.figure(figsize=(width_px / 100, width_px / 100 * 0.7), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    cfg = Configuration(
        background_policy=BackgroundPolicy.BLACK if dark else BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace())
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100)
    plt.close(fig)
    return Image(data=buf.getvalue(), format="png")


@mcp.tool(**_ann("Get DXF download link", read_only=True))
def export_dxf(drawing_id: str, file_name: str = "drawing") -> str:
    """Give the user a link to download the drawing as a .dxf file, which opens in
    AutoCAD, BricsCAD, LibreCAD, DraftSight and other CAD apps. The link works until the
    drawing expires."""
    _load(drawing_id)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", file_name).strip("-.") or "drawing"
    if not safe.lower().endswith(".dxf"):
        safe += ".dxf"
    if not PUBLIC_URL:
        raise ToolError("This server has no PUBLIC_URL set, so it can't make download links.")
    return f"Download: {PUBLIC_URL}/files/{drawing_id}/{safe}"


# ---------- HTTP routes ----------

@mcp.custom_route("/files/{drawing_id}/{file_name}", methods=["GET"])
async def download(request: Request) -> Response:
    drawing_id = request.path_params["drawing_id"]
    if not _ID_RE.match(drawing_id):
        return PlainTextResponse("Not found", status_code=404)
    data = _store_impl.read(drawing_id)
    if data is None:
        return PlainTextResponse("This drawing has expired.", status_code=404)
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", request.path_params["file_name"]) or "drawing.dxf"
    return Response(data, media_type="application/dxf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> Response:
    return JSONResponse({"ok": True})


_HTTP_OPTIONS = dict(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

# ASGI app, used by Vercel ([tool.vercel] entrypoint) and any ASGI server.
app = mcp.streamable_http_app(host="0.0.0.0", **_HTTP_OPTIONS)


def main() -> None:
    mcp.run("streamable-http", host="0.0.0.0", port=int(os.environ.get("PORT") or 8000),
            **_HTTP_OPTIONS)


if __name__ == "__main__":
    main()
