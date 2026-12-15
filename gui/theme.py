"""HeyMelody / ColorOS (COUI) design tokens - light and dark - applied without an app-wide
stylesheet.

Performance note: a global Qt stylesheet makes *every* widget go through QStyleSheetStyle when it
is polished (~2-10 ms each), which stalled page builds and animations. Instead:
  * labels get their font + colours from TEXT_STYLES via ``style_label`` (palette, no QSS),
  * cards / sheets / dividers paint themselves (widgets.py),
  * only buttons, sliders, the text field, scrollbars and menus get a small per-widget stylesheet.

Values from docs/ui-design-tokens.md (theme MelodyCommonAppThemeHeyBlue).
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
    page_bg: str
    card_bg: str
    card_pressed: str
    accent: str
    label_primary: str
    label_secondary: str
    label_tertiary: str
    divider: str
    switch_off: str
    mode_selected: str
    mode_unselected: str
    mode_icon_selected: str
    mode_icon_unselected: str
    charging: str = "#00BD13"
    low_battery: str = "#EC3E50"
    danger: str = "#FF3B30"
    sheet_bg: str = "#FFFFFFFF"
    scrim: str = "#66000000"

    def c(self, name: str) -> QColor:
        return argb(getattr(self, name))

    @property
    def icon_tint(self) -> str:
        return "#FFFFFF" if self.dark else "#000000"


LIGHT = Theme(
    dark=False, page_bg="#F0F1F2", card_bg="#FFFFFF", card_pressed="#E6E6E6", accent="#0A7FFB",
    label_primary="#E6000000", label_secondary="#8A000000", label_tertiary="#42000000",
    divider="#1F000000", switch_off="#29000000", mode_selected="#0080FF", mode_unselected="#14000000",
    mode_icon_selected="#FFFFFF", mode_icon_unselected="#D9000000", sheet_bg="#FFFFFFFF",
)
DARK = Theme(
    dark=True, page_bg="#000000", card_bg="#1A1A1A", card_pressed="#2E2E2E", accent="#0A7FFB",
    label_primary="#E6FFFFFF", label_secondary="#8AFFFFFF", label_tertiary="#4DFFFFFF",
    divider="#33FFFFFF", switch_off="#40FFFFFF", mode_selected="#1A8CFF", mode_unselected="#26FFFFFF",
    mode_icon_selected="#FFFFFF", mode_icon_unselected="#D9FFFFFF", sheet_bg="#FF262626", scrim="#99000000",
)

FONT_FAMILY = "Segoe UI Variable Text"

# text style name -> (pixel size, weight, colour token)
TEXT_STYLES = {
    "deviceName": (28, QFont.DemiBold, "label_primary"),
    "categoryTitle": (12, QFont.Medium, "label_secondary"),
    "rowTitle": (16, QFont.Medium, "label_primary"),
    "rowTitleDanger": (16, QFont.Medium, "danger"),
    "rowSummary": (13, QFont.Normal, "label_secondary"),
    "rowStatus": (14, QFont.Normal, "label_secondary"),
    "rowStatusBlue": (14, QFont.Normal, "accent"),
    "battery": (12, QFont.DemiBold, "label_primary"),
    "statusGrey": (12, QFont.DemiBold, "label_secondary"),
    "pageTitle": (20, QFont.DemiBold, "label_primary"),
    "bigTitle": (24, QFont.DemiBold, "label_primary"),
    "hint": (13, QFont.Normal, "label_secondary"),
    "sheetTitle": (17, QFont.DemiBold, "label_primary"),
    "groupTitle": (15, QFont.DemiBold, "label_primary"),
    "toast": (13, QFont.Normal, "#FFFFFF"),
}


def font(px: int, weight=QFont.Normal) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def style_label(lbl: QWidget, style: str) -> None:
    t = current()
    px, weight, token = TEXT_STYLES.get(style, TEXT_STYLES["rowTitle"])
    lbl.setFont(font(px, weight))
    color = argb(token) if token.startswith("#") else t.c(token)
    pal = lbl.palette()
    pal.setColor(QPalette.Active, QPalette.WindowText, color)
    pal.setColor(QPalette.Inactive, QPalette.WindowText, color)
    pal.setColor(QPalette.Disabled, QPalette.WindowText, t.c("label_tertiary"))
    lbl.setPalette(pal)


# ----------------------------------------------------------------------------- per-widget QSS
def qss_button(kind: str) -> str:
    t = current()
    base = "border: none; font-size: 16px; font-weight: 500; min-height: 44px; padding: 0 28px; border-radius: 22px;"
    if kind == "primary":
        return (f"QPushButton {{ background: {t.accent}; color: white; {base} }}"
                f"QPushButton:pressed {{ background: {QColor(t.accent).darker(115).name()}; }}"
                f"QPushButton:disabled {{ background: {css(t.mode_unselected)}; color: {css(t.label_tertiary)}; }}")
    if kind == "danger":
        return f"QPushButton {{ background: {t.danger}; color: white; {base} }}"
    if kind == "secondary":
        return (f"QPushButton {{ background: {css(t.mode_unselected)}; color: {css(t.label_primary)}; {base} }}"
                f"QPushButton:pressed {{ background: {css(t.divider)}; }}")
    if kind == "text":
        return (f"QPushButton {{ background: transparent; border: none; color: {t.accent}; font-size: 14px;"
                f" font-weight: 500; padding: 4px 8px; }}")
    # icon
    return (f"QPushButton {{ background: transparent; border: none; border-radius: 18px; }}"
            f"QPushButton:hover {{ background: {css(t.mode_unselected)}; }}")


def qss_slider() -> str:
    t = current()
    return (f"QSlider::groove:horizontal {{ height: 4px; background: {css(t.switch_off)}; border-radius: 2px; }}"
            f"QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}"
            f"QSlider::handle:horizontal {{ background: white; border: 1px solid {css(t.divider)}; width: 20px;"
            f" height: 20px; margin: -9px 0; border-radius: 10px; }}"
            f"QSlider::groove:vertical {{ width: 4px; background: {css(t.switch_off)}; border-radius: 2px; }}"
            f"QSlider::add-page:vertical {{ background: {t.accent}; border-radius: 2px; }}"
            f"QSlider::handle:vertical {{ background: white; border: 1px solid {css(t.divider)}; width: 20px;"
            f" height: 20px; margin: 0 -9px; border-radius: 10px; }}")


def qss_lineedit() -> str:
    t = current()
    return (f"QLineEdit {{ background: {css(t.mode_unselected)}; color: {css(t.label_primary)}; border: none;"
            f" border-radius: 12px; padding: 10px 12px; font-size: 15px; selection-background-color: {t.accent}; }}")


def qss_scrollbar() -> str:
    t = current()
    return (f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}"
            f"QScrollBar::handle:vertical {{ background: {css(t.label_tertiary)}; border-radius: 3px; min-height: 30px; }}"
            f"QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page"
            f" {{ height: 0; background: none; }}")


def qss_menu() -> str:
    t = current()
    return (f"QMenu {{ background: {css(t.sheet_bg)}; border: 1px solid {css(t.divider)}; border-radius: 12px;"
            f" padding: 6px; }}"
            f"QMenu::item {{ padding: 8px 22px; border-radius: 8px; color: {css(t.label_primary)}; }}"
            f"QMenu::item:selected {{ background: {css(t.mode_unselected)}; }}")


def apply_app(app: QApplication) -> None:
    """Application palette + default font (no global stylesheet)."""
    t = current()
    app.setStyleSheet("")
    app.setFont(font(14))
    pal = app.palette()
    for group in (QPalette.Active, QPalette.Inactive):
        pal.setColor(group, QPalette.Window, t.c("page_bg"))
        pal.setColor(group, QPalette.WindowText, t.c("label_primary"))
        pal.setColor(group, QPalette.Base, t.c("card_bg"))
        pal.setColor(group, QPalette.Text, t.c("label_primary"))
        pal.setColor(group, QPalette.Button, t.c("card_bg"))
        pal.setColor(group, QPalette.ButtonText, t.c("label_primary"))
        pal.setColor(group, QPalette.Highlight, QColor(t.accent))
        pal.setColor(group, QPalette.ToolTipBase, t.c("sheet_bg"))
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
