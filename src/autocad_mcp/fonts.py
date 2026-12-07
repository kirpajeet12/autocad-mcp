"""Make sure ezdxf has a font to draw text with.

ezdxf draws TEXT, MTEXT and dimension values from TrueType fonts it finds in the
system font folders. Minimal Linux hosts such as AWS Lambda have no fonts at all, and
then ezdxf draws every piece of text as an empty box. matplotlib always ships the
DejaVu fonts inside its own package, so when ezdxf finds nothing we point it there.
"""

from __future__ import annotations

import threading
from pathlib import Path

_lock = threading.Lock()
_done = False


def ensure_fonts() -> None:
    global _done
    if _done:
        return
    with _lock:
        if _done:
            return
        from ezdxf.fonts import fonts

        fm = fonts.font_manager
        if not fm.has_font(fm.fallback_font_name()):
            import matplotlib

            ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
            # build() adds to the cache; it doesn't clear what the system already has.
            fm.build([str(ttf)], support_dirs=False)
            fm.add_synonyms(fonts.FONT_SYNONYMS, reverse=True)
            # The failed lookup above remembered a fallback name that doesn't exist,
            # and font matches may be cached as "not found": forget both.
            fm._fallback_font_name = ""
            fm._match_cache.clear()
        _done = True
