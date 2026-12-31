"""Turn the app's line icons into a small font, which draws as sharply and reliably as text.

Run after changing an icon:
uv run --with fonttools --with skia-pathops python scripts/build_icons.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

FONT = Path(__file__).parents[1] / "src/therapai/desktop/qml/fonts/TherapAIIcons.ttf"
WEIGHT = 1.8
# Drawn on a 24 by 24 grid. Each icon's letter is what Icon.qml types to show it.
ICONS = {
    "a": "M20 11.6a7.6 7.6 0 0 1-11.2 6.7L4.6 19.6l1.3-4.2A7.6 7.6 0 1 1 20 11.6Z",
    "b": "M12 19.8S4.3 15.3 4.3 9.7A4.2 4.2 0 0 1 12 7.3A4.2 4.2 0 0 1 19.7 9.7C19.7 15.3 12 19.8 12 19.8Z",
    "c": "M12 7.6V12.2L15 14M12 3.7A8.3 8.3 0 1 0 12 20.3A8.3 8.3 0 1 0 12 3.7Z",
    "d": "M4 8H11.2M16.8 8H20M4 16H7.2M12.8 16H20M14 5.2A2.8 2.8 0 1 0 14 10.8A2.8 2.8 0 1 0 14 5.2Z"
         "M10 13.2A2.8 2.8 0 1 0 10 18.8A2.8 2.8 0 1 0 10 13.2Z",
    "e": "M12 3.5A2.9 2.9 0 0 0 9.1 6.4V11.3A2.9 2.9 0 0 0 14.9 11.3V6.4A2.9 2.9 0 0 0 12 3.5Z"
         "M5.7 11.2A6.3 6.3 0 0 0 18.3 11.2M12 17.5V20.7",
    "f": "M12 19V5.3M6 11.2L12 5.2L18 11.2",
    "g": "M8.5 7H15.5A1.5 1.5 0 0 1 17 8.5V15.5A1.5 1.5 0 0 1 15.5 17H8.5A1.5 1.5 0 0 1 7 15.5V8.5A1.5 1.5 0 0 1 8.5 7Z",
    "h": "M4 10.5V13.5M8 7.5V16.5M12 4.5V19.5M16 7.5V16.5M20 10.5V13.5",
    "i": "M6 11.6V12.4M12 11.6V12.4M18 11.6V12.4",
    "j": "M7 10L12 15L17 10",
}


def outline(path: str, name: str) -> Any:
    import pathops  # type: ignore[reportMissingImports]
    from fontTools.misc.transform import Transform  # type: ignore[reportMissingImports]
    from fontTools.pens.cu2quPen import Cu2QuPen  # type: ignore[reportMissingImports]
    from fontTools.pens.transformPen import TransformPen  # type: ignore[reportMissingImports]
    from fontTools.pens.ttGlyphPen import TTGlyphPen  # type: ignore[reportMissingImports]
    from fontTools.svgLib.path import parse_path  # type: ignore[reportMissingImports]

    line = pathops.Path()
    parse_path(path, line.getPen(glyphSet=None))
    weight = WEIGHT * (1.6 if name == "i" else 1)
    line.stroke(weight, pathops.LineCap.ROUND_CAP, pathops.LineJoin.ROUND_JOIN, 4)
    line.convertConicsToQuads()
    line.simplify(fix_winding=True)
    glyph = TTGlyphPen(None)
    # The grid's y axis points down and a font's points up.
    scale = 1000 / 24
    line.draw(TransformPen(Cu2QuPen(glyph, 1.0), Transform(scale, 0, 0, -scale, 0, 1000)))
    return glyph.glyph()


def main() -> None:
    from fontTools.fontBuilder import FontBuilder  # type: ignore[reportMissingImports]
    from fontTools.pens.ttGlyphPen import TTGlyphPen  # type: ignore[reportMissingImports]

    names = [".notdef", *ICONS]
    font = FontBuilder(1000, isTTF=True)
    font.setupGlyphOrder(names)
    font.setupCharacterMap({ord(name): name for name in ICONS})
    drawn = {".notdef": TTGlyphPen(None).glyph()}
    drawn |= {name: outline(path, name) for name, path in ICONS.items()}
    font.setupGlyf(drawn)
    # The second number is where the drawing starts. A wrong one moves the icon sideways.
    font.setupHorizontalMetrics({name: (1000, getattr(drawn[name], "xMin", 0)) for name in names})
    font.setupHorizontalHeader(ascent=1000, descent=0)
    font.setupNameTable({"familyName": "TherapAI Icons", "styleName": "Regular"})
    font.setupOS2(sTypoAscender=1000, sTypoDescender=0, usWinAscent=1000, usWinDescent=0)
    font.setupPost()
    font.save(FONT)
    print(f"{FONT.name}: {FONT.stat().st_size} bytes")


if __name__ == "__main__":
    main()
