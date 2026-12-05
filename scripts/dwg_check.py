"""Check what a real DWG loses in the AutoCAD connector's round trip, without changing it.

    uv run --directory <autocad-mcp folder> python scripts/dwg_check.py "<drawing.dwg>"

Opens the DWG through the connector (the same way Cursor does), saves it straight back as a new DWG,
reopens that, and compares the two readings: layouts, entity types per layout, layers, xrefs,
hatches, block attributes, text, units, and objects the converter can't read (proxy objects from
AutoCAD MEP and other verticals). The original's SHA-256 is checked before and after. Everything
stays in a temporary folder on this computer.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

import ezdxf
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

CONNECTOR_DIR = Path(__file__).resolve().parents[1]  # the autocad-mcp checkout this script is in


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reading(dxf: Path) -> dict:
    doc = ezdxf.readfile(dxf)
    out: dict = {"layouts": sorted(doc.layouts.names())}
    for name in out["layouts"]:
        out[f"entities in {name}"] = dict(sorted(Counter(e.dxftype() for e in doc.layouts.get(name)).items()))
    msp = doc.modelspace()
    out["layers"] = sorted(layer.dxf.name for layer in doc.layers)
    out["xrefs"] = sorted(b.name for b in doc.blocks if b.block.is_xref)
    out["blocks"] = len([b for b in doc.blocks if not b.name.startswith("*")])
    out["hatch patterns"] = dict(Counter(h.dxf.pattern_name for h in msp.query("HATCH")))
    out["block attributes"] = sum(len(i.attribs) for i in msp.query("INSERT"))
    out["text and mtext"] = len(msp.query("TEXT MTEXT"))
    out["units ($INSUNITS)"] = doc.header.get("$INSUNITS")
    out["proxy or unsupported objects"] = len([e for e in doc.entitydb.values() if e.dxftype().startswith(("ACAD_PROXY", "AEC", "MAP"))])
    return out


async def session(steps: list[tuple[str, dict]], work: Path) -> tuple[list[str], str | None]:
    params = StdioServerParameters(
        command="uv", args=["run", "--quiet", "--directory", str(CONNECTOR_DIR), "autocad-mcp"],
        env={**os.environ, "AUTOCAD_MCP_DIR": str(work)},
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        out = []
        for tool, args in steps:
            res = await s.call_tool(tool, args)
            text = " ".join(c.text for c in res.content if getattr(c, "type", "") == "text")
            if res.is_error:
                return out, f"{tool} failed: {text}"
            if tool == "open_drawing" and not text.startswith("Read DWG"):
                return out, text  # e.g. the ODA File Converter is not installed
            out.append(text)
        return out, None


def run(steps: list[tuple[str, dict]], work: Path) -> list[str]:
    # exit outside the session: a SystemExit inside it surfaces as an ExceptionGroup traceback
    out, error = asyncio.run(session(steps, work))
    if error:
        raise SystemExit(error)
    return out


def working_file(info: str) -> Path:
    return Path(next(line for line in info.splitlines() if line.startswith("File: "))[6:])


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].lower().endswith(".dwg"):
        raise SystemExit(__doc__)
    original = Path(sys.argv[1]).expanduser().resolve()
    if not original.is_file():
        raise SystemExit(f"File not found: {original}")
    before_hash = sha256(original)
    with tempfile.TemporaryDirectory(prefix="dwg-check-") as tmp:
        work = Path(tmp)
        first = run([("open_drawing", {"path": str(original)}), ("drawing_info", {}),
                                 ("save_as_dwg", {"name": "roundtrip.dwg"})], work)
        second = run([("open_drawing", {"path": str(work / "roundtrip.dwg")}),
                                  ("drawing_info", {})], work)
        from_original = working_file(first[1])
        from_roundtrip = working_file(second[1])
        a, b = reading(from_original), reading(from_roundtrip)

        print(f"Drawing: {original.name}")
        print(first[1])
        print("\nWhat the round trip changed (original DWG -> connector -> new DWG):")
        changed = False
        for key in a:
            if a[key] != b[key]:
                changed = True
                print(f"  CHANGED {key}\n    before: {a[key]}\n    after:  {b[key]}")
        if not changed:
            print("  nothing")
        if a["proxy or unsupported objects"]:
            print(f"\nWarning: {a['proxy or unsupported objects']} proxy or vertical-product objects (e.g. AutoCAD MEP). "
                  "They may show as plain geometry or be lost; check them in AutoCAD.")
        if a["xrefs"]:
            print(f"\nXrefs referenced (not loaded by the connector): {', '.join(a['xrefs'])}")
    unchanged = sha256(original) == before_hash
    print(f"\nOriginal file unchanged: {'yes' if unchanged else 'NO'} (SHA-256 {before_hash[:16]}...)")
    if not unchanged:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
