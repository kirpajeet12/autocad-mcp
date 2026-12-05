"""Time preview on a generated 8-sheet plan set (~100k entities, like a real plumbing set):
the previous preview (ezdxf's matplotlib backend, all of model space) against the current
one for model space, one layout and one window, plus open_drawing and drawing_info.

    uv run python scripts/bench_preview.py [--entities 100000] [--skip-old]
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))


def old_preview(doc, out: Path, width_px: int = 1600) -> None:
    """The preview tool before layout/window support, unchanged."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    fig = plt.figure(figsize=(width_px / 100, width_px / 100 * 0.7), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace())
    fig.savefig(out, dpi=100)
    plt.close(fig)


def timed(label: str, fn):
    start = time.perf_counter()
    result = fn()
    print(f"{label:<44} {time.perf_counter() - start:6.1f} s", flush=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--entities", type=int, default=100_000)
    parser.add_argument("--skip-old", action="store_true", help="skip the slow previous preview")
    args = parser.parse_args()

    from drawings import plan_set

    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AUTOCAD_MCP_DIR"] = str(Path(tmp) / "drawings")
        import autocad_mcp as server

        src = timed(f"generate {args.entities} entities, 8 sheets",
                    lambda: plan_set(Path(tmp) / "client", sheets=8, entities=args.entities))
        timed("open_drawing (read, relink, write working copy)",
              lambda: server.open_drawing(str(src)))
        timed("drawing_info", server.drawing_info)
        timed("one edit (add_entities + save)",
              lambda: server.add_entities([{"type": "circle", "center": [5, 5], "radius": 1}]))
        if not args.skip_old:
            timed("previous preview, model space", lambda: old_preview(server._doc, Path(tmp) / "old.png"))
        for label, kwargs in (("preview, model space", {}),
                              ("preview, dark background", {"dark": True}),
                              ("preview, layout='PL-03'", {"layout": "PL-03"}),
                              ("preview, window=[0, 0, 36, 24]", {"window": [0, 0, 36, 24]})):
            note, _ = timed(label, lambda: server.preview(**kwargs))
            print("    " + note.splitlines()[0])


if __name__ == "__main__":
    main()
