"""Render Android VectorDrawable XML (the original HeyMelody icons) in Qt via SVG.

Icons are copied from the decompiled APK into assets/drawable by tools/extract_assets.py.
"""
from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from typing import Optional

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

A = "{http://schemas.android.com/apk/res/android}"
_BASE = getattr(sys, "_MEIPASS", os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DRAWABLE_DIRS = [os.path.join(_BASE, "assets", "drawable-night"), os.path.join(_BASE, "assets", "drawable")]


def _color(value: Optional[str], tint: Optional[str]) -> tuple[Optional[str], float]:
    """Android colour -> (svg colour, opacity). Theme refs (?attr/@color) take the tint."""
    if not value:
        return None, 1.0
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if len(h) == 4:
            h = "".join(c * 2 for c in h)
        if len(h) == 8:
            return "#" + h[2:], int(h[:2], 16) / 255.0
        return "#" + h[:6], 1.0
    if value.startswith("@") and ("on_color" in value or value.endswith("white")):
        return "#FFFFFF", 1.0  # e.g. @color/coui_color_label_on_color (content on an accent fill)
    return (tint or "#000000"), 1.0


def vector_to_svg(xml_text: str, tint: Optional[str] = None, force_tint: bool = False) -> str:
    tint_alpha = 1.0
    if tint:
        tint, tint_alpha = _color(tint, None)
    root = ET.fromstring(xml_text)
    vw = float(root.get(A + "viewportWidth", "24"))
    vh = float(root.get(A + "viewportHeight", "24"))
    alpha = float(root.get(A + "alpha", "1"))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw:g} {vh:g}" opacity="{alpha:g}">']
    clip_id = [0]

    def emit(node, indent=1):
        opened = 0
        for ch in node:
            tag = ch.tag.split("}")[-1]
            if tag == "group":
                tx, ty = float(ch.get(A + "translateX", 0)), float(ch.get(A + "translateY", 0))
                sx, sy = float(ch.get(A + "scaleX", 1)), float(ch.get(A + "scaleY", 1))
                rot = float(ch.get(A + "rotation", 0))
                px, py = float(ch.get(A + "pivotX", 0)), float(ch.get(A + "pivotY", 0))
                tf = (f"translate({tx + px:g} {ty + py:g}) rotate({rot:g}) scale({sx:g} {sy:g}) "
                      f"translate({-px:g} {-py:g})")
                out.append(f'<g transform="{tf}">')
                emit(ch, indent + 1)
                out.append("</g>")
            elif tag == "clip-path":
                clip_id[0] += 1
                cid = f"c{clip_id[0]}"
                out.append(f'<clipPath id="{cid}"><path d="{ch.get(A + "pathData", "")}"/></clipPath><g clip-path="url(#{cid})">')
                opened += 1  # clip applies to following siblings in the same group
            elif tag == "path":
                d = ch.get(A + "pathData", "")
                fill_raw = ch.get(A + "fillColor")
                stroke_raw = ch.get(A + "strokeColor")
                fill, fa = _color(fill_raw, tint)
                stroke, sa = _color(stroke_raw, tint)
                if fill_raw and not fill_raw.startswith("#") and fill != "#FFFFFF":
                    fa *= tint_alpha
                if stroke_raw and not stroke_raw.startswith("#") and stroke != "#FFFFFF":
                    sa *= tint_alpha
                if force_tint and tint:
                    if fill:
                        fill, fa = tint, fa * tint_alpha if fill_raw.startswith("#") else fa
                    if stroke:
                        stroke, sa = tint, sa * tint_alpha if stroke_raw.startswith("#") else sa
                fa *= float(ch.get(A + "fillAlpha", 1))
                sa *= float(ch.get(A + "strokeAlpha", 1))
                rule = "evenodd" if ch.get(A + "fillType", "").lower() == "evenodd" else "nonzero"
                attrs = [f'd="{d}"', f'fill="{fill or "none"}"', f'fill-opacity="{fa:g}"', f'fill-rule="{rule}"']
                if stroke:
                    attrs += [f'stroke="{stroke}"', f'stroke-opacity="{sa:g}"',
                              f'stroke-width="{ch.get(A + "strokeWidth", "1")}"',
                              f'stroke-linecap="{ch.get(A + "strokeLineCap", "butt")}"',
                              f'stroke-linejoin="{ch.get(A + "strokeLineJoin", "miter")}"']
                out.append("<path " + " ".join(attrs) + "/>")
        out.extend("</g>" for _ in range(opened))

    emit(root)
    out.append("</svg>")
    return "".join(out)


def find_drawable(name: str, dark: bool = False) -> Optional[str]:
    dirs = DRAWABLE_DIRS if dark else DRAWABLE_DIRS[1:]
    for d in dirs:
        p = os.path.join(d, name + ".xml")
        if os.path.isfile(p):
            return p
    return None


@lru_cache(maxsize=512)
def drawable_pixmap(name: str, size: int, tint: Optional[str] = None, force_tint: bool = False,
                    dark: bool = False, dpr: float = 2.0) -> QPixmap:
    path = find_drawable(name, dark)
    px = int(size * dpr)
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    if path:
        with open(path, encoding="utf-8") as fh:
            svg = vector_to_svg(fh.read(), tint, force_tint)
        r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        r.render(p, QRectF(0, 0, px, px))
        p.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def drawable_icon(name: str, size: int = 24, tint: Optional[str] = None, force_tint: bool = False,
                  dark: bool = False) -> QIcon:
    return QIcon(drawable_pixmap(name, size, tint, force_tint, dark))


def has_drawable(name: str) -> bool:
    return find_drawable(name) is not None
