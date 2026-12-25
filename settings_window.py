"""The settings window. Every change shows on the lyrics straight away."""
from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFontComboBox,
                               QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QTabWidget, QVBoxLayout, QWidget)

from settings import LIMITS


class SettingsWindow(QDialog):
    changed = Signal(str, object)  # setting name, new value
    reset = Signal()
    recentre = Signal()
    autostart = Signal(bool)

    def __init__(self, settings, starts_with_windows, default_font):
        super().__init__()
        self.s = settings
        self._default_font = default_font
        self._refresh = []  # one function per control, to show the current value
        self.controls = {}
        self.setWindowTitle("Floating Lyrics settings")
        self.setMinimumWidth(460)

        text = QFormLayout()
        self._font(text)
        self._slider(text, "Size", "size", " px")
        self._checks(text, "Style", ("bold", "Bold"), ("italic", "Italic"))
        self._choice(text, "Alignment", "align",
                     (("Left", "left"), ("Centre", "center"), ("Right", "right")))
        self._colour(text, "Colour", "color")
        self._colour(text, "Outline colour", "outline_color")
        self._slider(text, "Outline thickness", "outline", "%")
        self._checks(text, "Next line", ("next", "Show the next line"))
        self._slider(text, "Next line size", "next_size", "%")
        self._colour(text, "Next line colour", "next_color")

        back = QFormLayout()
        self._colour(back, "Colour", "bg_color")
        self._slider(back, "Transparency", "transparency", "%")
        self._slider(back, "Rounded corners", "corners", " px")
        self._checks(back, "When locked", ("panel", "Keep the background"))

        window = QFormLayout()
        self._slider(window, "Width", "width", "%")
        self._checks(window, "Lock", ("locked", "Let clicks pass through the lyrics"))
        self._checks(window, "Buttons", ("buttons", "Show when pointing at the lyrics"))
        place = QPushButton("Move to bottom centre")
        place.clicked.connect(self.recentre)
        window.addRow("Place", place)
        start = QCheckBox("Start with Windows", checked=starts_with_windows)
        start.toggled.connect(self.autostart)
        window.addRow("Startup", start)

        self.tabs = QTabWidget()
        for name, form in (("Text", text), ("Background", back), ("Window", window)):
            form.setHorizontalSpacing(20)
            form.setVerticalSpacing(12)
            form.setContentsMargins(16, 16, 16, 16)
            page = QWidget()
            page.setLayout(form)
            self.tabs.addTab(page, name)

        reset = QPushButton("Reset the look", autoDefault=False)
        reset.setToolTip("Puts everything back to the original look. Your song timings, "
                         "lock and window position stay as they are.")
        reset.clicked.connect(self.reset)
        close = QPushButton("Close", default=True)
        close.clicked.connect(self.close)
        foot = QHBoxLayout()
        foot.addWidget(reset)
        foot.addStretch()
        foot.addWidget(close)
        box = QVBoxLayout(self)
        box.addWidget(self.tabs)
        box.addLayout(foot)
        self.refresh()

    def refresh(self):
        """Show the current settings, for when they were changed somewhere else."""
        for show in self._refresh:
            show()

    def _add(self, name, widget, show):
        self.controls[name] = widget

        def quietly():
            with QSignalBlocker(widget):
                show()
        self._refresh.append(quietly)

    def _slider(self, form, label, name, unit):
        low, high = LIMITS[name]
        slider = QSlider(Qt.Horizontal, minimum=low, maximum=high)
        slider.setAccessibleName(label)
        value = QLabel()
        value.setMinimumWidth(44)
        value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row = QHBoxLayout()
        row.addWidget(slider)
        row.addWidget(value)
        form.addRow(label, row)

        def show():
            slider.setValue(self.s[name])
            value.setText(f"{self.s[name]}{unit}")
        slider.valueChanged.connect(lambda v: self.changed.emit(name, v))
        self._add(name, slider, show)

    def _checks(self, form, label, *items):
        row = QHBoxLayout()
        for name, text in items:
            box = QCheckBox(text)
            box.toggled.connect(lambda on, name=name: self.changed.emit(name, on))
            self._add(name, box, lambda box=box, name=name: box.setChecked(self.s[name]))
            row.addWidget(box)
        row.addStretch()
        form.addRow(label, row)

    def _choice(self, form, label, name, items):
        combo = QComboBox()
        for text, value in items:
            combo.addItem(text, value)
        combo.currentIndexChanged.connect(lambda i: self.changed.emit(name, combo.itemData(i)))
        self._add(name, combo, lambda: combo.setCurrentIndex(combo.findData(self.s[name])))
        form.addRow(label, combo)

    def _font(self, form):
        combo = QFontComboBox(editable=False)
        combo.currentFontChanged.connect(lambda f: self.changed.emit("font", f.family()))
        self._add("font", combo,
                  lambda: combo.setCurrentFont(QFont(self.s["font"] or self._default_font)))
        form.addRow("Font", combo)

    def _colour(self, form, label, name):
        button = QPushButton(autoDefault=False)
        button.setIconSize(QSize(28, 16))

        def show():
            swatch = QPixmap(28, 16)
            swatch.fill(QColor(self.s[name]))
            button.setIcon(QIcon(swatch))
            button.setText(self.s[name])
            button.setAccessibleName(f"{label} {self.s[name]}")
        button.clicked.connect(lambda: self._pick(name, label))
        self._add(name, button, show)
        form.addRow(label, button)

    def _pick(self, name, label):
        before = self.s[name]
        picker = QColorDialog(QColor(before), self)
        picker.setWindowTitle(label)
        picker.currentColorChanged.connect(lambda c: self.changed.emit(name, c.name()))
        if not picker.exec():
            self.changed.emit(name, before)
