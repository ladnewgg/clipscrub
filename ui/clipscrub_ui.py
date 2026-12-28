#!/usr/bin/python3
"""The clipscrub window: a small sheet of glass that stays above the others.

    clipscrub-ui            show the window
    clipscrub-ui --clean    clean what is on the clipboard now
    clipscrub-ui --toggle   switch auto mode
    clipscrub-ui --hidden   start in the tray

There is one per session: starting it again passes the request to the first one.
"""
import getpass
import json
import math
import os
import sys

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QFontDatabase, QFontMetrics, QGuiApplication, QIcon, QKeySequence,
                           QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout,
                               QLineEdit, QMenu, QPushButton, QScrollArea, QSlider, QSystemTrayIcon, QVBoxLayout,
                               QWidget)

from desktop import NOTHING, UNDO_SECONDS, animations_enabled, find_program, make_desktop, settings_dir

WIDTH, MARGIN, PAD = 272, 10, 10
INNER = WIDTH - 2 * PAD
MIN_OPACITY = 20
DEFAULTS = {"x": None, "y": None, "opacity": 85}

# Blood's own colours: the near-black, red and greys of blood-lang.org. Red is kept for the main button,
# what is switched on or removed, and where you are typing.
INK, SOFT, DIM, PROBLEM, BRIGHT = "#f2f2f2", "#cccccc", "#a6a6a6", "#ffb8b0", "#ff4258"
SHEET, RED = "#0a0a0a", "#dc1f3a"
GLASS = {  # surfaces, which all take the opacity setting
    "plate": "#1c1c1c", "field": "#050505", "field_line": "#686868",
    "red": RED, "red_hover": "#c41a32", "red_down": "#a5152a", "red_off": "#4b1a26",
    "grey": "#3a3a3a", "grey_hover": "#4d4d4d", "grey_down": "#5c5c5c", "grey_off": "#262626",
}
# The drips under the main button: where along it (0 to 1), how thick and how long, in pixels.
DRIPS = ((0.09, 2.5, 7), (0.17, 3.5, 13), (0.23, 2, 5), (0.66, 2, 6), (0.80, 3, 9), (0.88, 4, 14), (0.94, 2, 5))
# The drops that fall from them when something was removed: which drip, delay and radius.
FALLS = ((1, 0.00, 3.6), (5, 0.07, 4.0), (4, 0.16, 2.8), (0, 0.22, 2.6), (5, 0.30, 2.6))
FALL_SECONDS = 0.5
FALL_TOTAL = max(delay for _, delay, _ in FALLS) + FALL_SECONDS


class Glass:
    """The opacity setting, in percent, and the surface colours that follow it."""
    opacity = DEFAULTS["opacity"]

    @classmethod
    def colour(cls, name):
        colour = QColor(GLASS[name])
        # A little denser than the sheet, so that text stays readable on thin glass.
        colour.setAlphaF((cls.opacity / 100) ** 0.5)
        return colour

    @classmethod
    def css(cls, name):
        c = cls.colour(name)
        return f"rgba({c.red()}, {c.green()}, {c.blue()}, {c.alpha()})"


def style_sheet():
    g = Glass.css
    return f"""
    #plate {{ background: {g("plate")}; border-radius: 8px; }}
    QScrollArea, #list {{ background: transparent; border: none; }}
    QLineEdit {{
        background: {g("field")}; color: {INK}; border: 1px solid {g("field_line")}; border-radius: 7px;
        padding: 5px 8px; selection-background-color: {RED}; selection-color: #ffffff;
        placeholder-text-color: {DIM};
    }}
    QLineEdit:focus {{ border-color: {BRIGHT}; }}
    QSlider {{ background: transparent; min-height: 20px; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {g("grey_down")}; }}
    QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {INK}; }}
    QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px; background: {INK}; }}
    QSlider::handle:horizontal:focus {{ background: {BRIGHT}; }}
    QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: #8a8a8a; border-radius: 3px; min-height: 20px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QMenu {{ background: #1c1c1c; color: {INK}; border: 1px solid #3a3a3a; padding: 4px; }}
    QMenu::item {{ padding: 5px 22px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {RED}; }}
    QToolTip {{ background: #1c1c1c; color: {INK}; border: 1px solid #3a3a3a; }}
    """


# Drawing

def drop_path(path, x, y, r):
    """A drop whose round part is centred on x, y; its tip is two radii above."""
    path.moveTo(x, y - 2 * r)
    path.arcTo(QRectF(x - r, y - r, 2 * r, 2 * r), 30, -240)
    path.closeSubpath()


def drip_path(path, x, y, r, length):
    """Blood running down from an edge at height y, wide at the edge and round at the end."""
    end = y + length - r
    neck = min(y + r, end)
    path.moveTo(x - 2.4 * r, y)
    path.cubicTo(x - r, y, x - r, y + 1, x - r, neck)
    path.lineTo(x - r, end)
    path.arcTo(QRectF(x - r, end - r, 2 * r, 2 * r), 180, 180)
    path.lineTo(x + r, neck)
    path.cubicTo(x + r, y + 1, x + r, y, x + 2.4 * r, y)
    path.closeSubpath()


def drop_icon(colour=RED):
    icon = QIcon()
    for size in (16, 22, 32, 64, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        drop_path(path, size / 2, size * 0.64, size * 0.31)
        painter.fillPath(path, QColor(colour))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def paint_text(painter, rect, flags, text, colour):
    """Text with a soft shadow, which keeps it readable over white when the glass is thin."""
    painter.setPen(QColor(0, 0, 0, 70))
    for dx, dy in ((0, 1), (1, 1), (-1, 1), (0, 2), (1, 0), (-1, 0)):
        painter.drawText(rect.translated(dx, dy), flags, text)
    painter.setPen(QColor(colour))
    painter.drawText(rect, flags, text)


def paint_icon(painter, name, centre, colour):
    """Line icons in one weight, on a 16 pixel grid."""
    path = QPainterPath()

    def line(*points):
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
    if name == "close":
        line((4, 4), (12, 12))
        line((12, 4), (4, 12))
    elif name == "trash":
        line((2.5, 4.5), (13.5, 4.5))
        line((6, 4.5), (6, 2.5), (10, 2.5), (10, 4.5))
        line((4, 4.5), (4.6, 13.5), (11.4, 13.5), (12, 4.5))
        line((6.8, 7), (6.8, 11))
        line((9.2, 7), (9.2, 11))
    elif name == "settings":
        for y, knob in ((4, 10.5), (8, 5.5), (12, 10.5)):
            line((2, y), (knob - 1.8, y))
            line((knob + 1.8, y), (14, y))
            path.addEllipse(QPointF(knob, y), 1.8, 1.8)
    path.translate(centre.x() - 8, centre.y() - 8)
    for dy, c in ((1, QColor(0, 0, 0, 150)), (0, QColor(colour))):
        painter.setPen(QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path.translated(0, dy))


# Widgets

class Label(QLabel):
    """A label with a shadow. With `width` it wraps to that many pixels, otherwise it is cut short with a tooltip."""

    def __init__(self, text="", colour=INK, bold=False, mono=False, width=0):
        super().__init__()
        self.colour, self.wrap = colour, width
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont) if mono else self.font()
        if mono:
            font.setPointSizeF(self.font().pointSizeF())
        font.setBold(bold)
        self.setFont(font)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)

    def setText(self, text):
        super().setText(text)
        self.setAccessibleName(text)
        if self.wrap:
            box = QFontMetrics(self.font()).boundingRect(QRect(0, 0, self.wrap, 10_000), self.flags(), text)
            self.setFixedSize(self.wrap, box.height() + 2)
        self.updateGeometry()

    def flags(self):
        wrap = Qt.TextFlag.TextWordWrap if self.wrap else 0
        return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) | int(wrap)

    def sizeHint(self):
        metrics = QFontMetrics(self.font())
        return self.size() if self.wrap else QSize(metrics.horizontalAdvance(self.text()) + 2, metrics.height() + 1)

    def minimumSizeHint(self):
        return self.size() if self.wrap else QSize(10, self.sizeHint().height())

    def paintEvent(self, _event):
        text = self.text()
        if not self.wrap:
            text = QFontMetrics(self.font()).elidedText(text, Qt.TextElideMode.ElideRight, self.width())
            self.setToolTip(self.text() if text != self.text() else "")
        paint_text(QPainter(self), self.rect(), self.flags(), text, self.colour)


class KeyboardFocus:
    """Shows the focus ring only when the keyboard brought the focus here."""
    ring = False

    def focusInEvent(self, event):
        self.ring = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                                       Qt.FocusReason.ShortcutFocusReason)
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        self.ring = False
        super().focusOutEvent(event)
        self.update()

    def paint_ring(self, painter, radius):
        if self.ring:
            painter.setPen(QPen(QColor(INK), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), radius, radius)


class Button(KeyboardFocus, QPushButton):
    def __init__(self, text="", icon="", name="", primary=False, checkable=False):
        super().__init__(text)
        self.symbol, self.primary = icon, primary
        self.setCheckable(checkable)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        if primary:
            font = self.font()
            font.setBold(True)
            self.setFont(font)
        if name:
            self.setToolTip(name)
            self.setAccessibleName(name)
        if icon:
            self.setFixedSize(28, 28)
        else:
            self.setMinimumHeight(40 if primary else 32)

    def sizeHint(self):
        return self.size() if self.symbol else QSize(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 26,
                                                     self.minimumHeight())

    def surface(self):
        """The colour of the button right now, or None when it has none."""
        shade = "red" if self.primary else "grey"
        if not self.isEnabled():
            return Glass.colour(shade + "_off")
        if self.isDown():
            return Glass.colour(shade + "_down")
        if self.underMouse():
            return Glass.colour("grey" if self.symbol else shade + "_hover")
        return Glass.colour(shade) if not self.symbol or self.isChecked() else None

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if surface := self.surface():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(surface)
            painter.drawRoundedRect(self.rect(), 7, 7)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.symbol:
            paint_icon(painter, self.symbol, QRectF(self.rect()).center(), INK)
        else:
            paint_text(painter, self.rect(), int(Qt.AlignmentFlag.AlignCenter), self.text(),
                       INK if self.isEnabled() else DIM)
        self.paint_ring(painter, 7)


class Switch(KeyboardFocus, QAbstractButton):
    def __init__(self, name):
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setFixedSize(44, 22)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(Glass.colour("red" if self.isChecked() else "grey_down"))
        painter.drawRoundedRect(self.rect(), 11, 11)
        painter.setBrush(QColor(INK))
        painter.drawEllipse(QRectF(25 if self.isChecked() else 3, 3, 16, 16))
        self.paint_ring(painter, 11)


class Removed(QWidget):
    """One kind of secret that was removed, behind a redaction bar that wipes in."""

    def __init__(self, kind, animate):
        super().__init__()
        self.kind, self.drawn = kind, 1.0
        self.setAccessibleName(kind)
        font = self.font()
        font.setBold(True)
        self.setFont(font)
        metrics = QFontMetrics(font)
        self.setFixedSize(min(INNER, metrics.horizontalAdvance(kind) + 16), metrics.height() + 6)
        if animate:
            self.wipe = QVariantAnimation(self, duration=240, startValue=0.0, endValue=1.0)
            self.wipe.valueChanged.connect(self.step)
            self.wipe.start()

    def step(self, value):
        self.drawn = 1 - (1 - value) ** 4
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(QRectF(0, 0, self.width() * self.drawn, self.height()), QColor(BRIGHT))
        painter.setPen(QColor(SHEET))
        text = QFontMetrics(self.font()).elidedText(self.kind, Qt.TextElideMode.ElideRight, self.width() - 14)
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), text)


class Mark(QWidget):
    """The drop beside the name."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(12, 18)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        drop_path(path, 6, 12, 5.5)
        painter.fillPath(path, QColor(RED))


class BloodLayer(QWidget):
    """The drips and the falling drops, over everything else; the mouse goes through it."""

    def __init__(self, window):
        super().__init__(window)
        self.window_ = window
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clock = QVariantAnimation(self, duration=int(FALL_TOTAL * 1000), startValue=0.0, endValue=FALL_TOTAL)
        self.clock.valueChanged.connect(lambda _: self.update())
        self.clock.finished.connect(self.update)

    def falling(self):
        return self.clock.state() == QVariantAnimation.State.Running

    def fall(self):
        self.clock.stop()
        self.clock.start()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        button = self.window_.clean_button
        corner = button.mapTo(self.window_, button.rect().topLeft())
        edge = corner.y() + button.height()
        drips = QPainterPath()
        for at, r, length in DRIPS:
            drip_path(drips, corner.x() + at * button.width(), edge, r, length)
        painter.fillPath(drips, button.surface())
        if not self.falling():
            return
        result = self.window_.result
        floor = result.mapTo(self.window_, result.rect().topLeft()).y() + 8
        for index, delay, radius in FALLS:
            t = (self.clock.currentValue() - delay) / FALL_SECONDS
            if 0 <= t < 1:
                at, _, length = DRIPS[index]
                top = edge + length
                colour = QColor(RED)
                colour.setAlphaF(min(1.0, (1 - t) * 5))
                path = QPainterPath()
                drop_path(path, corner.x() + at * button.width(), top + (floor - top) * t * t, radius)
                painter.fillPath(path, colour)


def set_busy(widget, busy):
    """Disable `widget` for a moment without the focus wandering off to the next one."""
    if busy:
        widget.had_focus = widget.hasFocus()
        widget.clearFocus()
    widget.setEnabled(not busy)
    if not busy and getattr(widget, "had_focus", False):
        widget.had_focus = False
        widget.setFocus(Qt.FocusReason.OtherFocusReason)


def lay(layout, *items, margins=(0, 0, 0, 0), spacing=0):
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    for item in items:
        layout.addLayout(item) if isinstance(item, QLayout) else layout.addWidget(item)
    return layout


def plate(layout, *items, margins=(PAD, 8, PAD, 8), spacing=0):
    frame = QFrame(objectName="plate")
    frame.setFixedWidth(WIDTH)
    lay(layout, *items, margins=margins, spacing=spacing)
    frame.setLayout(layout)
    return frame


# Settings

def load_settings():
    settings = dict(DEFAULTS)
    try:
        saved = json.loads((settings_dir() / "ui.json").read_text(encoding="utf-8"))
        settings.update({k: int(saved[k]) for k in DEFAULTS if saved.get(k) is not None})
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        pass  # missing or damaged: start from the defaults
    settings["opacity"] = min(100, max(MIN_OPACITY, settings["opacity"]))
    return settings


def save_settings(settings):
    path = settings_dir() / "ui.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")
        new.write_text(json.dumps(settings), encoding="utf-8")
        os.replace(new, path)
    except OSError as e:
        print(f"clipscrub-ui: {path}: {e.strerror}", file=sys.stderr)


def parse_rules(text):
    """`clipscrub rules` prints one `state<TAB>name<TAB>pattern` per line; a pattern may hold tabs."""
    lines = (line.removesuffix("\r") for line in text.split("\n"))
    return [tuple(line.split("\t", 2)) for line in lines if line.count("\t") >= 2]


class Window(QWidget):
    closed = Signal()

    def __init__(self, desktop):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.desktop = desktop
        self.settings = load_settings()
        self.rules = None
        self.animate = animations_enabled()
        self.setWindowTitle("clipscrub")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.save_timer = QTimer(self, singleShot=True, interval=400)
        self.save_timer.timeout.connect(self.save_now)
        self.result_timer = QTimer(self, singleShot=True, interval=UNDO_SECONDS * 1000)

        lay(QVBoxLayout(self), self.build_bar(), self.build_clean(), self.build_auto(), self.build_result(),
            self.build_settings(), margins=(MARGIN,) * 4, spacing=8)
        self.layout().setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.result_timer.timeout.connect(self.result.hide)
        self.result.hide()
        self.settings_box.hide()
        self.blood = BloodLayer(self)
        self.tint()

        for keys in ("Ctrl+W", "Ctrl+Q"):
            QShortcut(QKeySequence(keys), self, self.close)
        QShortcut(QKeySequence("Escape"), self, lambda: self.settings_button.setChecked(False))
        desktop.cleaned.connect(self.show_cleaned)
        desktop.auto_changed.connect(self.show_auto)
        desktop.rules_changed.connect(self.refresh_rules)
        self.place()
        desktop.refresh()
        self.refresh_rules()
        self.clean_button.setFocus()

    # Layout

    def build_bar(self):
        self.settings_button = Button(icon="settings", name="Settings", checkable=True)
        self.settings_button.toggled.connect(lambda on: self.settings_box.setVisible(on))
        close = Button(icon="close", name="Close")
        close.clicked.connect(self.close)
        bar = plate(QHBoxLayout(), Mark(), Label("clipscrub", bold=True), self.settings_button, close,
                    margins=(PAD, 2, 2, 2), spacing=6)
        bar.layout().setStretch(1, 1)
        return bar

    def build_clean(self):
        self.clean_button = Button("Clean clipboard", primary=True)
        self.clean_button.setFixedWidth(WIDTH)
        self.clean_button.clicked.connect(self.clean)
        return lay(QVBoxLayout(), self.clean_button, margins=(0, 0, 0, 8))

    def build_auto(self):
        self.auto = Switch("Clean every copy")
        self.auto.clicked.connect(self.auto_clicked)
        row = plate(QHBoxLayout(), Label("Clean every copy"), self.auto, spacing=8)
        row.layout().setStretch(0, 1)
        return row

    def build_result(self):
        self.result = plate(QVBoxLayout(), spacing=4)
        return self.result

    def build_settings(self):
        self.opacity = QSlider(Qt.Orientation.Horizontal, minimum=MIN_OPACITY, maximum=100, singleStep=5,
                               value=self.settings["opacity"], accessibleName="Opacity")
        self.opacity.valueChanged.connect(self.opacity_changed)

        self.rule_list = QWidget(objectName="list")
        lay(QVBoxLayout(self.rule_list), spacing=4)
        self.rule_scroll = QScrollArea(horizontalScrollBarPolicy=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rule_scroll.viewport().setAutoFillBackground(False)
        self.rule_scroll.setWidget(self.rule_list)
        self.rule_scroll.setFixedWidth(INNER)
        self.rule_scroll.hide()

        self.rule_name = QLineEdit(placeholderText="ticket", maxLength=40, accessibleName="Pattern name")
        self.rule_pattern = QLineEdit(placeholderText="ACME-[0-9]+", accessibleName="Regex")
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSizeF(self.font().pointSizeF())
        self.rule_pattern.setFont(mono)
        self.rule_add = Button("Add pattern")
        self.rule_add.setEnabled(False)
        self.rule_add.clicked.connect(self.add_rule)
        fields = lay(QGridLayout(), spacing=6)
        for row, (name, entry) in enumerate((("Name", self.rule_name), ("Regex", self.rule_pattern))):
            fields.addWidget(Label(name), row, 0)
            fields.addWidget(entry, row, 1)
            entry.textChanged.connect(self.rule_edited)
            entry.returnPressed.connect(self.add_rule)
        self.rule_problem = Label(colour=PROBLEM, width=INNER)
        self.rule_problem.hide()

        self.settings_box = QWidget()
        lay(QVBoxLayout(self.settings_box),
            plate(QVBoxLayout(), Label("Opacity", bold=True), self.opacity, spacing=2),
            plate(QVBoxLayout(), Label("Your patterns", bold=True), self.rule_scroll, fields, self.rule_problem,
                  self.rule_add, spacing=6), spacing=8)
        return self.settings_box

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        sheet = QColor(SHEET)
        sheet.setAlphaF(Glass.opacity / 100)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sheet)
        painter.drawRoundedRect(self.rect(), 14, 14)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.blood.setGeometry(self.rect())
        self.blood.raise_()

    # Place and opacity

    def place(self):
        x, y = self.settings["x"], self.settings["y"]
        size = self.sizeHint()
        screen = None if x is None or y is None else QGuiApplication.screenAt(QRect(x, y, 40, 40).center())
        if screen:
            area = screen.availableGeometry()
            x = max(area.left(), min(x, area.right() - size.width()))
            y = max(area.top(), min(y, area.bottom() - size.height()))
        else:  # the first time, or the screen it was on is gone
            area = QGuiApplication.primaryScreen().availableGeometry()
            x, y = area.right() - size.width() - 24, area.top() + 24
        self.move(x, y)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def moveEvent(self, event):
        super().moveEvent(event)
        if self.isVisible() and (self.x(), self.y()) != (self.settings["x"], self.settings["y"]):
            self.settings.update(x=self.x(), y=self.y())
            self.save_timer.start()

    def opacity_changed(self, value):
        self.settings["opacity"] = value
        self.save_timer.start()
        self.tint()

    def tint(self):
        """Give the sheet, the buttons and the fields the same opacity; text always stays solid."""
        Glass.opacity = self.settings["opacity"]
        self.setStyleSheet(style_sheet())
        self.update()

    def save_now(self):
        self.save_timer.stop()
        save_settings(self.settings)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.desktop.refresh()

    def closeEvent(self, event):
        self.save_now()
        event.accept()
        self.closed.emit()

    # Cleaning

    def clean(self):
        set_busy(self.clean_button, True)
        self.desktop.clean()

    def show_cleaned(self, kinds, message, problem):
        set_busy(self.clean_button, False)
        if kinds:
            items = [Removed(kind, self.animate) for kind in kinds]
            action = ("Undo", self.desktop.undo) if self.desktop.undoes else None
        else:
            items = [Label(message, colour=PROBLEM if problem else INK, width=INNER)]
            action = ("Clear it anyway", self.desktop.clear) if self.desktop.undoes and message == NOTHING else None
        self.show_result(items, action, keep=problem)
        if kinds and self.animate:
            self.blood.fall()

    def show_result(self, items, action=None, keep=False):
        layout = self.result.layout()
        while layout.count():
            old = layout.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for item in items:
            layout.addWidget(item)
        self.action = None
        if action:
            self.action = Button(action[0])
            self.action.clicked.connect(lambda: (self.result.hide(), action[1]()))
            layout.addWidget(self.action)
        self.result.show()
        self.result_timer.stop() if keep else self.result_timer.start()

    # Auto mode

    def show_auto(self, on):
        set_busy(self.auto, False)
        self.auto.setChecked(on)

    def auto_clicked(self, on):
        set_busy(self.auto, True)
        self.desktop.set_auto(on)

    # Your own patterns

    def refresh_rules(self):
        def done(ok, out, err):
            if ok:
                self.show_rules(parse_rules(out.decode("utf-8", "replace")))
            else:
                self.show_rule_problem(err)
        self.desktop.run(["rules"], done)

    def show_rules(self, rules):
        if rules == self.rules:
            return
        self.rules = rules
        layout = self.rule_list.layout()
        while layout.count():
            old = layout.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for rule in rules:
            row = self.rule_row(rule)
            layout.addWidget(row)
            row.show()  # a row that is not shown yet would count as empty below
        layout.activate()
        height = self.rule_list.sizeHint().height()
        self.rule_list.setFixedSize(INNER, height)
        self.rule_scroll.setFixedHeight(min(180, height))
        self.rule_scroll.setVisible(bool(rules))

    def rule_row(self, rule):
        state, name, pattern = rule
        texts = lay(QVBoxLayout(), Label(name), Label(pattern, colour=SOFT, mono=True))
        if state != "ok":
            texts.addWidget(Label(f"Not used: {state}", colour=PROBLEM, width=INNER - 42))
        remove = Button(icon="trash", name=f"Remove {name}")
        remove.clicked.connect(lambda: self.remove_rule(remove, rule))
        row = QWidget()
        lay(QHBoxLayout(row), texts, remove, margins=(0, 0, 8, 0), spacing=6).setStretch(0, 1)
        return row

    def rule_edited(self, *_):
        self.rule_problem.hide()
        self.rule_add.setEnabled(bool(self.rule_name.text().strip() and self.rule_pattern.text()))

    def add_rule(self):
        if not self.rule_add.isEnabled():
            return

        def done(ok, _out, err):
            if ok:
                self.rule_name.clear()
                self.rule_pattern.clear()
                self.rule_name.setFocus()
                self.refresh_rules()
            else:
                self.rule_edited()
                self.show_rule_problem(err)
                self.rule_pattern.setFocus()
        self.rule_add.setEnabled(False)
        self.desktop.run(["rules", "add", self.rule_name.text(), self.rule_pattern.text()], done)

    def remove_rule(self, button, rule):
        """The program removes by number, so look the number up again: the file may have changed."""
        button.setEnabled(False)

        def removed(ok, _out, err):
            if not ok:
                self.show_rule_problem(err)
            self.rules = None  # redraw even when the list is unchanged
            self.refresh_rules()

        def listed(ok, out, err):
            rules = parse_rules(out.decode("utf-8", "replace")) if ok else []
            if rule in rules:
                self.desktop.run(["rules", "remove", str(rules.index(rule) + 1)], removed)
            else:
                removed(ok, out, err)
        self.desktop.run(["rules"], listed)

    def show_rule_problem(self, text):
        self.rule_problem.setText(text)
        self.rule_problem.show()


class Tray(QSystemTrayIcon):
    """The way back to the window, and auto mode's home where the program has no watcher of its own."""

    def __init__(self, window, desktop, leave):
        super().__init__(drop_icon("#8a8a8a"))
        self.window, self.desktop = window, desktop
        self.menu = QMenu()
        self.menu.setStyleSheet(style_sheet())
        self.auto = QAction("Clean every copy", self.menu, checkable=True)
        self.auto.triggered.connect(desktop.set_auto)
        self.menu.addAction("Show clipscrub", window.present)
        self.menu.addAction("Clean clipboard", desktop.clean)
        self.menu.addAction(self.auto)
        self.menu.addSeparator()
        self.menu.addAction("Quit", leave)
        self.setContextMenu(self.menu)
        self.activated.connect(self.clicked)
        self.messageClicked.connect(self.message_clicked)
        desktop.auto_changed.connect(self.show_auto)
        desktop.cleaned.connect(self.tell)
        self.show_auto(desktop.auto)

    def clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger and sys.platform != "darwin":
            self.window.present()

    def show_auto(self, on):
        self.auto.setChecked(on)
        self.setIcon(drop_icon(RED if on else "#8a8a8a"))
        self.setToolTip("clipscrub: every copy is cleaned" if on else "clipscrub")

    def tell(self, kinds, message, _problem):
        """Only when the window cannot show it, and never what the secret was."""
        if self.window.isVisible() or not self.desktop.undoes:
            return
        if kinds:
            self.showMessage("Secrets removed from the clipboard", ", ".join(kinds) + "\nClick here to undo",
                             self.icon(), UNDO_SECONDS * 1000)
        else:
            self.showMessage("clipscrub", message, self.icon(), 4000)

    def message_clicked(self):
        if self.desktop.undoes:
            self.desktop.undo()


class App:
    """The window, the tray icon when there is a place for one, and requests from later starts."""

    def __init__(self, program=None, listen=True):
        self.desktop = make_desktop(program or find_program())
        self.window = Window(self.desktop)
        self.window.present = self.present
        # The Xfce panel button already does what the tray icon would.
        panel = (settings_dir() / "panel").exists() and not self.desktop.undoes
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable() and not panel:
            self.tray = Tray(self.window, self.desktop, self.leave)
            self.tray.show()
        self.window.closed.connect(self.window_closed)
        self.server = None
        if listen:
            QLocalServer.removeServer(server_name())
            self.server = QLocalServer()
            self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            self.server.newConnection.connect(self.asked)
            self.server.listen(server_name())

    def asked(self):
        socket = self.server.nextPendingConnection()

        def read():
            self.do(bytes(socket.readAll()).decode("ascii", "replace"))
            socket.disconnectFromServer()
        socket.readyRead.connect(read)
        if socket.bytesAvailable():
            read()

    def do(self, request):
        if request == "--clean":
            self.desktop.clean()
        elif request == "--toggle":
            self.desktop.set_auto(not self.desktop.auto)
        if request == "--show" or not self.tray:  # without a tray icon, a hidden window could not be found again
            self.present()

    def present(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def window_closed(self):
        if not self.tray:
            self.leave()

    def leave(self):
        self.window.save_now()
        self.desktop.stop()
        if self.tray:
            self.tray.hide()
        if self.server:
            self.server.close()
        QApplication.quit()


def server_name():
    return f"clipscrub-ui-{getpass.getuser()}"


def pass_on(request):
    """Hand the request to the clipscrub that is already running, if there is one."""
    socket = QLocalSocket()
    socket.connectToServer(server_name())
    if not socket.waitForConnected(300):
        return False
    socket.write(request.encode())
    socket.waitForBytesWritten(500)
    socket.waitForDisconnected(500)
    return True


def main():
    request = sys.argv[1] if len(sys.argv) > 1 else "--show"
    if request not in ("--show", "--clean", "--toggle", "--hidden"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("clipscrub")
    qt.setDesktopFileName("clipscrub")
    qt.setQuitOnLastWindowClosed(False)
    qt.setStyle("Fusion")  # the same base everywhere, so the style sheet looks the same
    qt.setWindowIcon(drop_icon())
    if pass_on(request):
        return 0
    app = App()
    app.do(request)
    return qt.exec()


if __name__ == "__main__":
    sys.exit(main())
