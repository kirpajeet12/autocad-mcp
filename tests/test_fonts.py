"""Preview text must render as glyphs even on hosts with no system fonts (AWS Lambda)."""

from __future__ import annotations

import logging

import ezdxf
import pytest
from ezdxf.fonts import fonts

from autocad_mcp import fonts as lf


@pytest.fixture
def no_system_fonts(monkeypatch):
    """Empty ezdxf's font cache, as on a host with no fonts, and restore it afterwards."""
    fm = fonts.font_manager
    saved = fm.dumps()
    fm.clear()
    monkeypatch.setattr(lf, "_done", False)
    yield fm
    fm.clear()
    fm.loads(saved)


def _render(doc):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    fig = plt.figure(figsize=(4, 3))
    ax = fig.add_axes([0, 0, 1, 1])
    Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(doc.modelspace())
    plt.close(fig)


def _drawing():
    doc = ezdxf.new(setup=True)
    msp = doc.modelspace()
    msp.add_text("ROOM 101", height=2.5).set_placement((0, 0))
    msp.add_mtext("Kitchen\\P3.2 x 4.0", dxfattribs={"char_height": 2}).set_location((0, 10))
    msp.add_linear_dim(base=(0, -5), p1=(0, -2), p2=(30, -2)).render()
    return doc


def test_no_fonts_means_boxes(no_system_fonts, caplog):
    # Guards the test itself: without the fix ezdxf really has nothing to draw with.
    with caplog.at_level(logging.WARNING, logger="ezdxf"):
        _render(_drawing())
    assert "no fonts available" in caplog.text


def test_ensure_fonts_uses_matplotlib_dejavu(no_system_fonts, caplog):
    lf.ensure_fonts()
    fm = no_system_fonts
    assert fm.has_font(fm.fallback_font_name())
    with caplog.at_level(logging.WARNING, logger="ezdxf"):
        _render(_drawing())
    assert "no fonts available" not in caplog.text


def test_ensure_fonts_keeps_system_fonts(monkeypatch):
    fm = fonts.font_manager
    before = len(fm._font_cache)
    monkeypatch.setattr(lf, "_done", False)
    lf.ensure_fonts()
    assert len(fm._font_cache) >= before
