"""What the window needs from the system: the clipboard, auto mode, the undo and starting at login.

On Linux the `clipscrub` program does all of that itself, through X11, and `LinuxDesktop` only calls
it. On Windows and macOS `QtDesktop` does the clipboard work in this process and asks the program
what to remove, through pipes. Clipboard text is never written to a file, an argument or a log.
"""
import ctypes
import ctypes.util
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QSettings, QTimer, Signal
from PySide6.QtGui import QGuiApplication

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
LIMIT = 8_000_000  # the same as in clipboard.blood
UNDO_SECONDS = 10
LOGIN_ID = "io.github.clipscrub"
NOTHING = "No secrets found"


def find_program():
    """The program inside the packaged app, beside this file, freshly built, or on PATH."""
    name = "clipscrub.exe" if WINDOWS else "clipscrub"
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for path in (here / name, here.parent / "build" / name):
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    local = Path.home() / ".local/bin" / name
    return shutil.which(name) or str(local)


def settings_dir():
    """The folder that main.blood uses."""
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "clipscrub"
    if WINDOWS and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "clipscrub"
    return Path.home() / ".config/clipscrub"


# Small questions to the operating system

def objc(receiver, selector, *args, result=ctypes.c_void_p):
    """Send one Objective-C message; every argument is a pointer."""
    lib = objc.lib = getattr(objc, "lib", None) or ctypes.CDLL(ctypes.util.find_library("objc"))
    lib.objc_getClass.restype = lib.sel_registerName.restype = ctypes.c_void_p
    lib.objc_getClass.argtypes = lib.sel_registerName.argtypes = [ctypes.c_char_p]
    if isinstance(receiver, str):
        receiver = lib.objc_getClass(receiver.encode())
    send = ctypes.CFUNCTYPE(result, ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_void_p] * len(args))
    return send(("objc_msgSend", lib))(receiver, lib.sel_registerName(selector.encode()), *args)


def clipboard_serial():
    """A number that changes with every copy, read without looking at the contents; None if there is none."""
    if WINDOWS:
        return ctypes.windll.user32.GetClipboardSequenceNumber()
    if MAC:
        return objc(objc("NSPasteboard", "generalPasteboard"), "changeCount", result=ctypes.c_long)
    return None


def from_password_manager(mime):
    if WINDOWS:
        user32 = ctypes.windll.user32
        names = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
        return any(user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW(n)) for n in names)
    if MAC:
        types = objc(objc("NSPasteboard", "generalPasteboard"), "types")
        for name in (b"org.nspasteboard.ConcealedType", b"org.nspasteboard.TransientType"):
            text = objc("NSString", "stringWithUTF8String:", ctypes.cast(ctypes.c_char_p(name), ctypes.c_void_p))
            if types and objc(types, "containsObject:", text, result=ctypes.c_bool):
                return True
        return False
    return mime.hasFormat("x-kde-passwordManagerHint")


def animations_enabled():
    if WINDOWS:
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        return bool(on.value)
    if MAC:
        workspace = objc("NSWorkspace", "sharedWorkspace")
        return not objc(workspace, "accessibilityDisplayShouldReduceMotion", result=ctypes.c_bool)
    try:
        asked = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
                               capture_output=True, text=True, timeout=1)
        return asked.stdout.strip() != "false"
    except (OSError, subprocess.TimeoutExpired):
        return True


def start_at_login(on):
    """Auto mode lives in this app on Windows and macOS, so the packaged app starts with the session."""
    if not getattr(sys, "frozen", False):
        return
    if WINDOWS:
        run = QSettings(r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run", QSettings.Format.NativeFormat)
        if on:
            run.setValue("clipscrub", f'"{sys.executable}" --hidden')
        else:
            run.remove("clipscrub")
    elif MAC:
        agent = Path.home() / "Library/LaunchAgents" / f"{LOGIN_ID}.plist"
        if on:
            agent.parent.mkdir(parents=True, exist_ok=True)
            agent.write_bytes(plistlib.dumps(
                {"Label": LOGIN_ID, "ProgramArguments": [sys.executable, "--hidden"], "RunAtLoad": True}))
        else:
            agent.unlink(missing_ok=True)


class Desktop(QObject):
    """What both kinds share. `kinds` is what was removed, or None with a `message` instead."""
    cleaned = Signal(object, str, bool)  # kinds, message, whether the message is a problem
    auto_changed = Signal(bool)
    rules_changed = Signal()
    undoes = False  # whether the window offers the undo

    def __init__(self, program):
        super().__init__()
        self.program = program
        self.processes = set()
        self.seen = {}
        settings_dir().mkdir(parents=True, exist_ok=True)
        self.watcher = QFileSystemWatcher([str(settings_dir())], self)
        self.watcher.directoryChanged.connect(self.look)
        self.watcher.fileChanged.connect(self.look)
        self.look()

    def look(self, *_):
        """Follow the panel button and the command line, which change the same files."""
        for name, tell in (("auto", self.refresh), ("rules", self.rules_changed.emit)):
            path = settings_dir() / name
            try:
                now = (path.stat().st_mtime_ns, path.stat().st_size)
                self.watcher.addPath(str(path))
            except OSError:
                now = None
            if name in self.seen and self.seen[name] != now:
                tell()
            self.seen[name] = now

    def run(self, args, done, text=None):
        """Run `clipscrub ARGS` without blocking, then call `done(ok, output, errors)`."""
        process = QProcess(self)
        self.processes.add(process)

        def end(ok, out, err):
            if process in self.processes:
                self.processes.discard(process)
                process.deleteLater()
                done(ok, out, err.strip().removeprefix("clipscrub: "))

        def finished(code, status):
            ok = code == 0 and status == QProcess.ExitStatus.NormalExit
            err = bytes(process.readAllStandardError()).decode("utf-8", "replace")
            end(ok, bytes(process.readAllStandardOutput()), err or ("" if ok else "clipscrub stopped unexpectedly"))

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                end(False, b"", "The clipscrub program is missing. Install clipscrub again.")

        process.finished.connect(finished)
        process.errorOccurred.connect(failed)
        process.start(self.program, args)
        if text is not None:
            process.write(text)
        process.closeWriteChannel()

    def stop(self):
        for process in list(self.processes):
            self.processes.discard(process)
            process.kill()
            process.waitForFinished(500)


class LinuxDesktop(Desktop):
    """The program cleans, watches and notifies; this passes requests on."""

    def __init__(self, program):
        super().__init__(program)
        self.auto = False
        self.switching = False

    def clean(self):
        def done(ok, out, err):
            text = out.decode("utf-8", "replace").strip()
            if ok and text.startswith("removed: "):
                self.cleaned.emit(text.removeprefix("removed: ").split(", "), "", False)
            else:
                self.cleaned.emit(None, text[:1].upper() + text[1:] if ok else err, not ok)
        self.run(["clean"], done)

    def refresh(self):
        def done(ok, out, _err):
            if ok and not self.switching:
                self.auto = out.strip() == b"auto"
                self.auto_changed.emit(self.auto)
        self.run(["status"], done)

    def set_auto(self, on):
        # The watcher takes a moment to start; then show what is true, not what was asked for.
        def settle():
            self.switching = False
            self.refresh()

        def done(ok, _out, err):
            if not ok:
                self.cleaned.emit(None, err, True)
            QTimer.singleShot(600, settle)
        self.switching = True
        self.run(["on" if on else "off"], done)


class QtDesktop(Desktop):
    """The clipboard through Qt, for systems where the program cannot reach it."""
    undoes = True

    def __init__(self, program):
        self.auto = False
        super().__init__(program)
        self.clipboard = QGuiApplication.clipboard()
        self.original = None  # what Undo puts back; in memory only, and only while it is offered
        self.restored = None  # an undone text, which auto mode must leave alone
        self.forget_timer = QTimer(self, singleShot=True, interval=UNDO_SECONDS * 1000)
        self.forget_timer.timeout.connect(self.forget)
        self.restored_timer = QTimer(self, singleShot=True, interval=1500)
        self.restored_timer.timeout.connect(lambda: setattr(self, "restored", None))
        self.debounce = QTimer(self, singleShot=True, interval=40)
        self.debounce.timeout.connect(self.changed)
        if MAC:  # it does not announce copies made in other apps
            self.serial = clipboard_serial()
            self.poll = QTimer(self, interval=300)
            self.poll.timeout.connect(self.check_serial)
        else:
            self.clipboard.dataChanged.connect(self.debounce.start)
        self.refresh()

    def refresh(self):
        try:
            self.auto = (settings_dir() / "auto").read_text().strip() == "on"
        except OSError:
            self.auto = False
        if MAC and hasattr(self, "poll"):
            if not self.auto:
                self.poll.stop()
            elif not self.poll.isActive():  # a later reread must not skip a copy made just before it
                self.serial = clipboard_serial()
                self.poll.start()
        self.auto_changed.emit(self.auto)

    def set_auto(self, on):
        try:
            (settings_dir() / "auto").write_text("on\n" if on else "off\n")
            start_at_login(on)
        except OSError as e:
            self.cleaned.emit(None, f"Auto mode could not be saved: {e.strerror}", True)
        self.refresh()

    def check_serial(self):
        now = clipboard_serial()
        if now != self.serial:
            self.serial = now
            self.changed()

    def changed(self):
        if self.restored is not None and self.clipboard.text() != self.restored:
            self.restored = None  # something else came after the undo
        if self.auto:
            self.examine(by_hand=False)

    def clean(self):
        self.examine(by_hand=True)

    def examine(self, by_hand):
        def skip(why):
            if by_hand:
                self.cleaned.emit(None, why, False)

        serial = clipboard_serial()
        mime = self.clipboard.mimeData()
        if mime and from_password_manager(mime):
            return skip("Copied by a password manager, which clears it itself")
        if not mime or mime.hasUrls() or not mime.text():  # Qt gives no mime data at all when it is empty
            return skip("There is no text on the clipboard")
        text = mime.text()
        if not by_hand and text == self.restored:
            return None
        data = text.encode("utf-8", "replace")
        if len(data) > LIMIT:
            return skip("The clipboard text is too large to check")

        def done(ok, out, err):
            if not ok:
                self.cleaned.emit(None, err, True)
            elif not err.startswith("removed: "):
                skip(NOTHING)
                if by_hand:
                    self.original = None
            elif clipboard_serial() == serial and self.clipboard.text() == text:  # else a newer copy came first
                self.clipboard.setText(out.decode("utf-8", "replace"))
                self.original = text
                self.forget_timer.start()
                self.cleaned.emit(err.removeprefix("removed: ").split(", "), "", False)
            elif by_hand:
                self.examine(by_hand=True)
        self.run(["filter", "--report"] + ([] if by_hand else ["--known"]), done, data)
        return None

    def undo(self):
        if self.original is not None:
            self.restored = self.original
            self.restored_timer.start()
            self.clipboard.setText(self.original)
            self.forget()

    def clear(self):
        self.clipboard.clear()

    def forget(self):
        self.forget_timer.stop()
        self.original = None


def make_desktop(program):
    kind = os.environ.get("CLIPSCRUB_DESKTOP") or ("cli" if sys.platform.startswith("linux") else "qt")
    return (LinuxDesktop if kind == "cli" else QtDesktop)(program)
