# The app for Windows (a folder with clipscrub.exe) and macOS (clipscrub.app), with the Blood program inside.
# Build that first: blood build -o build/clipscrub
import os
import sys

root = os.path.dirname(SPECPATH)
sys.path.insert(0, os.path.join(root, "ui"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtGui import QGuiApplication
from clipscrub_ui import drop_icon

mac, windows = sys.platform == "darwin", sys.platform == "win32"
qt = QGuiApplication([])
icon = os.path.join(root, "build", "clipscrub.icns" if mac else "clipscrub.ico")
if not drop_icon().pixmap(256, 256).save(icon):
    raise SystemExit("could not write " + icon)

program = os.path.join(root, "build", "clipscrub.exe" if windows else "clipscrub")
a = Analysis([os.path.join(root, "ui", "clipscrub_ui.py")], pathex=[os.path.join(root, "ui")], binaries=[(program, ".")],
             excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="clipscrub-window", console=False, icon=icon)
files = COLLECT(exe, a.binaries, a.datas, name="clipscrub")
if mac:
    # LSUIElement: it lives in the menu bar, not in the Dock.
    app = BUNDLE(files, name="clipscrub.app", icon=icon, bundle_identifier="io.github.clipscrub",
                 info_plist={"LSUIElement": True, "NSHighResolutionCapable": True})
