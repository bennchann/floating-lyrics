import os
import sys
from pathlib import Path

if sys.platform != "win32":  # on Windows, test with the real windows and fonts
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
