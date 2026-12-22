"""Writes app.ico for the build."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from floating_lyrics import icon

app = QApplication([])
assert icon().pixmap(64, 64).save("app.ico"), "could not write app.ico"
