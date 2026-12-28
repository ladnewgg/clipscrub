#!/usr/bin/python3
"""Drive the real window against the real program.

    tests/ui_test.py [cli|qt] [--screen] [--shots FOLDER]

`cli` is the Linux way, where the program does the clipboard work; it uses the SECONDARY selection
and a stand-in for notify-send. `qt` is the Windows and macOS way, where the window does it. The
default is what this system uses. Settings are always temporary.

On Linux nothing shows and the real clipboard is not touched, unless `--screen` is given. On Windows
and macOS the real clipboard is used, and is empty afterwards.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINUX, WINDOWS = sys.platform.startswith("linux"), sys.platform == "win32"
args = sys.argv[1:]
shots = Path(args[args.index("--shots") + 1]) if "--shots" in args else None
kind = next((a for a in args if a in ("cli", "qt")), "cli" if LINUX else "qt")
cli_mode = kind == "cli"
offscreen = LINUX and "--screen" not in args
program = str(ROOT / "build" / ("clipscrub.exe" if WINDOWS else "clipscrub"))
SECRET, CLEAN = "DB_PASSWORD=hunter2!", "DB_PASSWORD=[REDACTED:password]"

tmp = Path(tempfile.mkdtemp())
for name in ("bin", "run", "config"):
    (tmp / name).mkdir()
(tmp / "bin/notify-send").write_text("#!/bin/sh\n")
(tmp / "bin/notify-send").chmod(0o755)
os.environ.update(CLIPSCRUB_SELECTION="SECONDARY", CLIPSCRUB_DESKTOP=kind, XDG_CONFIG_HOME=str(tmp / "config"),
                  PATH=f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}")
if LINUX:
    os.environ["XDG_RUNTIME_DIR"] = str(tmp / "run")
if offscreen:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
config = tmp / "config/clipscrub"

sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "ui"))
import clipscrub_ui as ui  # noqa: E402
from PySide6.QtCore import QMimeData, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QRegion  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

qt = QApplication([])
qt.setQuitOnLastWindowClosed(False)
qt.setStyle("Fusion")
fails = 0


def check(name, got, want=True):
    global fails
    print(f"ok   {name}" if got == want else f"FAIL {name}: got {got!r}, want {want!r}", flush=True)
    fails += got != want


def spin(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        qt.sendPostedEvents(None, 0)
        time.sleep(0.01)


def until(condition, seconds=6):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        spin(0.03)
    return bool(condition())


def cli(*words):
    return subprocess.run([program, *words], capture_output=True, text=True).stdout.strip()


def copy(text):
    """Copy from another process, except off screen, where the clipboard lives in this one."""
    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if cli_mode:
        subprocess.run(["xclip", "-selection", "secondary", "-i"], input=text, text=True, check=True, **quiet)
    elif offscreen:
        QGuiApplication.clipboard().setText(text)
    elif LINUX:
        subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=text, text=True, check=True, **quiet)
    else:
        subprocess.run(["clip"] if WINDOWS else ["pbcopy"], input=text, text=True, check=True, **quiet)


def paste():
    if offscreen and not cli_mode:
        return QGuiApplication.clipboard().text()
    command = (["timeout", "3", "xclip", "-selection", "secondary" if cli_mode else "clipboard", "-o"] if LINUX else
               ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"] if WINDOWS else ["pbpaste"])
    # This process may own the clipboard, so it has to keep answering meanwhile.
    running = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    until(lambda: running.poll() is not None, 15)
    return running.communicate()[0].rstrip("\r\n")


def pasted(want):
    """Wait until pasting gives `want`; answers what it gave last."""
    end = time.monotonic() + 8
    while (got := paste()) != want and time.monotonic() < end:
        spin(0.1)
    return got


def texts(widget):
    """What a person reads in `widget`, from top to bottom."""
    found = [w for w in widget.findChildren(QLabel) + widget.findChildren(ui.Removed) if not w.isHidden()]
    found.sort(key=lambda w: w.mapTo(widget, QPoint(0, 0)).y())
    return [w.text() if isinstance(w, QLabel) else w.kind for w in found]


def status():
    if cli_mode:
        return cli("status")
    return "auto" if (config / "auto").exists() and (config / "auto").read_text().strip() == "on" else "manual"


def set_auto_elsewhere(on):
    if cli_mode:
        cli("on" if on else "off")
    else:
        (config / "auto").write_text("on\n" if on else "off\n")


def picture(window):
    image = QImage(window.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    window.render(image, QPoint(), QRegion(), window.RenderFlag.DrawChildren)
    return image


def alpha(window, widget):
    """How solid the window is just inside the left edge of `widget`, from 0 to 1."""
    at = widget.mapTo(window, QPoint(4, widget.height() // 2))
    return picture(window).pixelColor(at).alphaF()


def shot(window, name):
    if not shots:
        return
    glass = picture(window)
    image = QImage((window.width() + 40) * 2, window.height() + 40, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    for i, shade in enumerate(("#ffffff", "#1e1e1e")):
        painter.fillRect(i * (window.width() + 40), 0, window.width() + 40, image.height(), QColor(shade))
        painter.drawImage(i * (window.width() + 40) + 20, 20, glass)
    painter.end()
    shots.mkdir(parents=True, exist_ok=True)
    image.save(str(shots / f"{kind}-{name}.png"))


def start():
    app = ui.App(program, listen=False)
    app.present()
    spin(0.6)
    return app, app.window


def test_cleaning(w):
    copy(SECRET)
    spin(0.3)
    w.clean_button.click()
    check("clean shows what was removed", until(lambda: texts(w.result) == ["password"]))
    check("drops fall", w.blood.falling(), w.animate)
    spin(0.25)
    shot(w, "2-falling")
    check("and stop", until(lambda: not w.blood.falling()))
    check("clean cleans", pasted(CLEAN), CLEAN)
    check("the button comes back", w.clean_button.isEnabled())
    check("with the focus, and no ring", (w.clean_button.hasFocus(), w.auto.ring), (True, False))
    shot(w, "3-removed")
    if not cli_mode:
        w.action.click()
        check("undo restores", pasted(SECRET), SECRET)
    copy("nothing here")
    spin(0.3)
    w.clean_button.click()
    check("clean says when there is nothing", until(lambda: texts(w.result) == ["No secrets found"]))
    if not cli_mode:
        w.action.click()
        check("clear anyway", pasted(""), "")
        w.clean_button.click()
        check("an empty clipboard is explained", until(lambda: texts(w.result) == ["There is no text on the clipboard"]))


def test_auto(w, desktop):
    w.auto.click()
    check("the switch turns auto on", until(lambda: status() == "auto"))
    until(lambda: w.auto.isEnabled())
    copy(SECRET)
    check("auto cleans", pasted(CLEAN), CLEAN)
    if not cli_mode:
        copy(SECRET)
        desktop.refresh()  # as when the system reports the settings file late
        check("rereading the settings misses no copy", pasted(CLEAN), CLEAN)
    copy("Tr0ub4dor&3")
    spin(1)
    check("auto does not guess", paste(), "Tr0ub4dor&3")
    if not cli_mode:
        copy(SECRET)
        check("auto offers the undo", until(lambda: desktop.original == SECRET))
        w.action.click()
        spin(1)
        check("undo survives auto", paste(), SECRET)
        copy("something else")
        spin(0.3)
        copy(SECRET)
        check("auto works after undo", pasted(CLEAN), CLEAN)
        desktop.forget_timer.setInterval(100)
        copy("again " + SECRET)
        until(lambda: desktop.original is not None)
        check("the original is forgotten", until(lambda: desktop.original is None))
        unusual = "naïve ☃ 𝄞\nPASSWORD=hunter2!\n\tend"
        QGuiApplication.clipboard().setText(unusual)
        want = unusual.replace("hunter2!", "[REDACTED:password]")
        check("other text is kept as it was", until(lambda: QGuiApplication.clipboard().text() == want))
        if offscreen:
            marked = QMimeData()
            marked.setText(SECRET)
            marked.setData("x-kde-passwordManagerHint", b"secret")
            QGuiApplication.clipboard().setMimeData(marked)
            spin(0.6)
            check("password managers are left alone", paste(), SECRET)
    check("the switch stays on", w.auto.isChecked())
    set_auto_elsewhere(False)
    check("the switch follows changes from elsewhere", until(lambda: not w.auto.isChecked()))
    copy(SECRET)
    spin(1)
    check("off leaves it", paste(), SECRET)
    set_auto_elsewhere(True)
    check("and back", until(w.auto.isChecked))


def test_rules(w):
    w.settings_button.click()
    check("the settings open", w.settings_box.isVisible())
    check("add waits for both fields", w.rule_add.isEnabled(), False)
    w.rule_name.setText("ticket")
    w.rule_pattern.setText("([")
    w.rule_add.click()
    check("a bad pattern is explained", until(lambda: "unclosed" in w.rule_problem.text()))
    check("and kept for fixing", w.rule_pattern.text(), "([")
    spin(0.1)
    shot(w, "4-bad-pattern")
    w.rule_pattern.setText("ACME-[0-9]+")
    check("editing hides the problem", w.rule_problem.isVisible(), False)
    w.rule_add.click()
    check("a pattern is added", until(lambda: texts(w.rule_list) == ["ticket", "ACME-[0-9]+"]))
    check("the fields are emptied", w.rule_name.text() + w.rule_pattern.text(), "")
    cli("rules", "add", "badge", "B[0-9]{6}")
    check("the list follows the command line", until(lambda: "badge" in texts(w.rule_list)))
    rows = w.rule_list.layout()
    check("the list can be seen", w.rule_scroll.isVisible() and w.rule_scroll.height() > 60 and rows.count() == 2)
    with (config / "rules").open("a", newline="\n") as f:
        f.write("broken = ([\n")
    check("a broken line is flagged", until(lambda: any(t.startswith("Not used") for t in texts(w.rule_list))))
    surfaces = {"main button": w.clean_button, "add button": w.rule_add, "field": w.rule_name}
    w.opacity.setValue(100)
    check("full opacity is solid", {n for n, s in surfaces.items() if alpha(w, s) < 0.99}, set())
    w.opacity.setValue(30)
    check("buttons and fields fade with the glass", {n for n, s in surfaces.items() if alpha(w, s) > 0.95}, set())
    spin(0.1)
    shot(w, "5-settings")
    w.rule_list.layout().itemAt(0).widget().findChild(ui.Button).click()
    check("a pattern is removed", until(lambda: "ticket" not in texts(w.rule_list)))
    check("and only that one", "badge" in cli("rules") and "ticket" not in cli("rules"))


def main():
    app, w = start()
    check("starts in manual", w.auto.isChecked(), False)
    check("settings start closed", w.settings_box.isVisible(), False)
    shot(w, "1-start")
    test_cleaning(w)
    test_auto(w, app.desktop)
    test_rules(w)

    w.move(300, 160)
    spin(0.7)
    place = (w.x(), w.y())
    w.close()
    spin(0.2)
    saved = json.loads((config / "ui.json").read_text())
    check("the place and opacity are saved", saved, {"x": place[0], "y": place[1], "opacity": 30})
    check("auto outlives the window", status(), "auto")
    app.leave()

    app, w = start()
    check("the place comes back", (w.x(), w.y()), place)
    check("the opacity comes back", w.opacity.value(), 30)
    check("the switch starts right", w.auto.isChecked())
    w.auto.click()
    check("the switch turns auto off", until(lambda: status() == "manual"))
    until(lambda: w.auto.isEnabled())
    copy("some text")
    spin(0.3)
    app.desktop.program = str(tmp / "gone")
    w.clean_button.click()
    check("a missing program is explained", until(lambda: "Install clipscrub again" in "".join(texts(w.result))))
    w.close()
    app.leave()

    (config / "ui.json").write_text('{"x": 99999, "y": -5000, "opacity": "?"}')
    app, w = start()
    check("damaged settings still open", w.opacity.value(), 85)
    check("on a screen that exists", QGuiApplication.screenAt(w.geometry().center()) is not None)
    w.close()
    app.leave()
    check("no secret on disk", any(b"hunter2" in p.read_bytes() for p in tmp.rglob("*") if p.is_file()), False)


try:
    main()
finally:
    try:
        os.kill(int((tmp / "run/clipscrub/pid").read_text()), signal.SIGTERM)
    except (OSError, ValueError):
        pass
    copy("")
    shutil.rmtree(tmp, ignore_errors=True)
print("all passed" if not fails else f"{fails} failed", flush=True)
sys.exit(bool(fails))
