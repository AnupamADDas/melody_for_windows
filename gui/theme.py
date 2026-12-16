"""Apple-style design tokens (iOS system colours, inset-grouped lists) for light and dark mode.

Typography follows Apple's "Details of UI Typography": the platform system font with optical
sizes (Segoe UI Variable Display / Text / Small on Windows), size-specific tracking (negative
for large titles, ~0 for body, slightly positive for small text) and weight-based hierarchy.

No app-wide Qt stylesheet (performance): labels get font + palette from TEXT_STYLES, surfaces
paint themselves, only sliders / text fields / scrollbars / menus get tiny per-widget QSS.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QWidget


def argb(hex_argb: str) -> QColor:
    """'#AARRGGBB' or '#RRGGBB' -> QColor."""
    h = hex_argb.lstrip("#")
    if len(h) == 8:
        return QColor(int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16), int(h[:2], 16))
    return QColor("#" + h)


def css(c: QColor | str) -> str:
    c = argb(c) if isinstance(c, str) else c
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


@dataclass(frozen=True)
class Theme:
    dark: bool
    page_bg: str          # systemGroupedBackground
    card_bg: str          # secondarySystemGroupedBackground (cells)
    card_pressed: str     # cell highlight
    elevated_bg: str      # sheets / alerts
    label_primary: str
    label_secondary: str
    label_tertiary: str
    separator: str
    fill: str             # tertiarySystemFill (segmented track, buttons, text fields)
    thumb: str            # segmented-control thumb
    accent: str           # systemBlue
    green: str            # systemGreen (switch on, charging)
    danger: str           # systemRed
    nav_material: str     # translucent bar tint over the blurred backdrop
    scrim: str
    chevron: str          # tertiary chevron colour
    sheet_bg: str = "#F2F2F7"     # grouped background inside sheets
    sheet_cell: str = "#FFFFFF"   # cells inside sheets

    def c(self, name: str) -> QColor:
        return argb(getattr(self, name))

    @property
    def icon_tint(self) -> str:
        return "#FFFFFF" if self.dark else "#000000"

    # aliases used by shared widgets
    @property
    def mode_selected(self) -> str:
        return self.accent

    @property
    def divider(self) -> str:
        return self.separator

    @property
    def low_battery(self) -> str:
        return self.danger


LIGHT = Theme(
    dark=False, page_bg="#F2F2F7", card_bg="#FFFFFF", card_pressed="#E5E5EA", elevated_bg="#FFFFFF",
    label_primary="#FF000000", label_secondary="#993C3C43", label_tertiary="#4D3C3C43",
    separator="#4A3C3C43", fill="#1F767680", thumb="#FFFFFF", accent="#007AFF", green="#34C759",
    danger="#FF3B30", nav_material="#D9F2F2F7", scrim="#66000000", chevron="#4D3C3C43",
)
DARK = Theme(
    dark=True, page_bg="#000000", card_bg="#1C1C1E", card_pressed="#3A3A3C", elevated_bg="#1C1C1E",
    label_primary="#FFFFFFFF", label_secondary="#99EBEBF5", label_tertiary="#4DEBEBF5",
    separator="#99545458", fill="#3D767680", thumb="#636366", accent="#0A84FF", green="#30D158",
    danger="#FF453A", nav_material="#CC161618", scrim="#80000000", chevron="#4DEBEBF5",
    sheet_bg="#1C1C1E", sheet_cell="#2C2C2E",
)

# Text styles: name -> (px size, weight, colour token, letter spacing px)
TEXT_STYLES = {
    "largeTitle": (34, QFont.Bold, "label_primary", -0.6),
    "deviceName": (28, QFont.Bold, "label_primary", -0.5),
    "title2": (22, QFont.Bold, "label_primary", -0.3),
    "navTitle": (17, QFont.DemiBold, "label_primary", -0.2),
    "rowTitle": (17, QFont.Normal, "label_primary", -0.2),
    "rowTitleDanger": (17, QFont.Normal, "danger", -0.2),
    "rowTitleAccent": (17, QFont.Normal, "accent", -0.2),
    "rowStatus": (17, QFont.Normal, "label_secondary", -0.2),
    "rowStatusBlue": (17, QFont.Normal, "accent", -0.2),
    "rowSummary": (15, QFont.Normal, "label_secondary", -0.1),
    "categoryTitle": (13, QFont.Normal, "label_secondary", 0.0),
    "footer": (13, QFont.Normal, "label_secondary", 0.0),
    "hint": (15, QFont.Normal, "label_secondary", -0.1),
    "segment": (12, QFont.Medium, "label_primary", 0.1),
    "battery": (15, QFont.DemiBold, "label_primary", -0.1),
    "batteryCaption": (12, QFont.Normal, "label_secondary", 0.1),
    "statusGrey": (15, QFont.Normal, "label_secondary", -0.1),
    "sheetTitle": (17, QFont.DemiBold, "label_primary", -0.2),
    "alertTitle": (17, QFont.DemiBold, "label_primary", -0.2),
    "alertMessage": (13, QFont.Normal, "label_primary", 0.0),
    "bigTitle": (28, QFont.Bold, "label_primary", -0.5),
    "groupTitle": (20, QFont.Bold, "label_primary", -0.3),
    "pageTitle": (17, QFont.DemiBold, "label_primary", -0.2),
    "back": (17, QFont.Normal, "accent", -0.2),
    "button": (17, QFont.DemiBold, "#FFFFFF", -0.2),
    "toast": (15, QFont.Medium, "label_primary", -0.1),
}


def _family(px: int) -> str:
    # Segoe UI Variable ships optical sizes - pick the cut designed for the size
    if px >= 20:
        return "Segoe UI Variable Display"
    if px <= 12:
        return "Segoe UI Variable Small"
    return "Segoe UI Variable Text"


def font(px: int, weight=QFont.Normal, tracking: float = 0.0) -> QFont:
    f = QFont(_family(px))
    f.setPixelSize(px)
    f.setWeight(weight)
    if tracking:
        f.setLetterSpacing(QFont.AbsoluteSpacing, tracking)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def text_font(style: str) -> QFont:
    px, weight, _token, tracking = TEXT_STYLES.get(style, TEXT_STYLES["rowTitle"])
    return font(px, weight, tracking)


def text_color(style: str) -> QColor:
    token = TEXT_STYLES.get(style, TEXT_STYLES["rowTitle"])[2]
    return argb(token) if token.startswith("#") else current().c(token)


def style_label(lbl: QWidget, style: str) -> None:
    t = current()
    lbl.setFont(text_font(style))
    color = text_color(style)
    pal = lbl.palette()
    pal.setColor(QPalette.Active, QPalette.WindowText, color)
    pal.setColor(QPalette.Inactive, QPalette.WindowText, color)
    pal.setColor(QPalette.Disabled, QPalette.WindowText, t.c("label_tertiary"))
    lbl.setPalette(pal)


# ----------------------------------------------------------------------------- per-widget QSS
def qss_slider() -> str:
    t = current()
    return (f"QSlider::groove:horizontal {{ height: 4px; background: {css(t.fill)}; border-radius: 2px; }}"
            f"QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}"
            f"QSlider::handle:horizontal {{ background: white; border: 0.5px solid {css('#26000000')};"
            f" width: 26px; height: 26px; margin: -11px 0; border-radius: 13px; }}"
            f"QSlider::groove:vertical {{ width: 4px; background: {css(t.fill)}; border-radius: 2px; }}"
            f"QSlider::add-page:vertical {{ background: {t.accent}; border-radius: 2px; }}"
            f"QSlider::handle:vertical {{ background: white; border: 0.5px solid {css('#26000000')};"
            f" width: 26px; height: 26px; margin: 0 -11px; border-radius: 13px; }}")


def qss_lineedit() -> str:
    t = current()
    return (f"QLineEdit {{ background: {css(t.card_bg)}; color: {css(t.label_primary)}; border: none;"
            f" border-radius: 10px; padding: 11px 14px; font-size: 17px; font-family: 'Segoe UI Variable Text';"
            f" selection-background-color: {t.accent}; }}")


def qss_scrollbar() -> str:
    t = current()
    return (f"QScrollBar:vertical {{ background: transparent; width: 7px; margin: 3px 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {css(t.label_tertiary)}; border-radius: 2px; min-height: 36px; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page"
            f" {{ height: 0; background: none; }}")


def qss_menu() -> str:
    t = current()
    return (f"QMenu {{ background: {css(t.elevated_bg)}; border: 0.5px solid {css(t.separator)}; border-radius: 12px;"
            f" padding: 6px; font-family: 'Segoe UI Variable Text'; font-size: 14px; }}"
            f"QMenu::item {{ padding: 7px 22px; border-radius: 7px; color: {css(t.label_primary)}; }}"
            f"QMenu::item:selected {{ background: {t.accent}; color: white; }}"
            f"QMenu::separator {{ height: 0.5px; background: {css(t.separator)}; margin: 5px 8px; }}")


def apply_app(app: QApplication) -> None:
    """Application palette + default font (no global stylesheet)."""
    t = current()
    app.setStyleSheet("")
    app.setFont(font(15))
    pal = app.palette()
    for group in (QPalette.Active, QPalette.Inactive):
        pal.setColor(group, QPalette.Window, t.c("page_bg"))
        pal.setColor(group, QPalette.WindowText, t.c("label_primary"))
        pal.setColor(group, QPalette.Base, t.c("card_bg"))
        pal.setColor(group, QPalette.Text, t.c("label_primary"))
        pal.setColor(group, QPalette.Button, t.c("card_bg"))
        pal.setColor(group, QPalette.ButtonText, t.c("label_primary"))
        pal.setColor(group, QPalette.Highlight, QColor(t.accent))
        pal.setColor(group, QPalette.ToolTipBase, t.c("elevated_bg"))
        pal.setColor(group, QPalette.ToolTipText, t.c("label_primary"))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, t.c("label_tertiary"))
    pal.setColor(QPalette.Disabled, QPalette.Text, t.c("label_tertiary"))
    app.setPalette(pal)


# ----------------------------------------------------------------------------- manager
class ThemeManager(QObject):
    """Follows the Windows light/dark setting live."""
    changed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        try:
            QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self._apply())
        except AttributeError:  # Qt < 6.5
            pass
        self.theme = self._resolve()

    @staticmethod
    def _resolve() -> Theme:
        try:
            dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except AttributeError:
            dark = False
        return DARK if dark else LIGHT

    def force(self, dark: bool) -> None:
        """Pin light/dark (used by the screenshot tests)."""
        self.theme = DARK if dark else LIGHT
        self.changed.emit(self.theme)

    def _apply(self) -> None:
        t = self._resolve()
        if t is not self.theme:
            self.theme = t
            self.changed.emit(t)


manager: ThemeManager | None = None


def current() -> Theme:
    return manager.theme if manager else LIGHT
