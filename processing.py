"""Verwerk een vergadering in een eigen procesgroep, buiten de Qt-threads."""
import json
import os
import signal
import sys
import tempfile

from PySide6 import QtCore as C

import app


def confirm_upload(offer):
    print("OFFER " + json.dumps(offer), flush=True)
    choice = sys.stdin.readline().strip()
    if choice not in ("online", "local"):
        raise RuntimeError("Geen toestemming ontvangen.")
    return choice == "online"


def worker(args):
    # This runs on the main thread of the child, never in the GUI thread pool.
    try:
        confirm = confirm_upload if os.getenv("VERGADERVERSLAGEN_ONLINE") == "1" else None
        if os.getenv("VERGADERVERSLAGEN_UPDATE") == "1":
            app.update_existing(int(args[0]), args[1] or None)
        else:
            app.process(int(args[0]), args[1] or None, confirm)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, RuntimeError) else (
            "Controleer de verbinding, de opname en de vrije schijfruimte.")
        print("FOUT " + json.dumps(reason), flush=True)
        return 1
    return 0


class Processing(C.QObject):
    update = C.Signal(str, str, object)
    done = C.Signal(object)
    offer = C.Signal(object)
    online = False
    refresh_existing = False

    def __init__(self, parent):
        super().__init__(parent)
        self.child = C.QProcess(self)
        self.child.setUnixProcessParameters(C.QProcess.UnixProcessFlag.CreateNewSession)
        self.child.setStandardErrorFile(C.QProcess.nullDevice())
        self.child.readyReadStandardOutput.connect(self.read_updates)
        self.child.errorOccurred.connect(self.error)
        self.child.finished.connect(self.finished)
        self.child.started.connect(self.started)
        self.kill_timer = C.QTimer(self)
        self.kill_timer.setSingleShot(True)
        self.kill_timer.timeout.connect(self.force_stop)
        self.temp = None
        self.stopping = False
        self.reason = None

    def start(self, mid, model):
        self.stopping = False
        self.reason = None
        self.group = 0
        self.temp = tempfile.TemporaryDirectory(prefix="vergaderverslagen-", ignore_cleanup_errors=True)
        env = C.QProcessEnvironment.systemEnvironment()
        env.insert("TMPDIR", self.temp.name)
        env.insert("VERGADERVERSLAGEN_PROGRESS", "1")
        env.insert("OPENBLAS_NUM_THREADS", "1")
        env.insert("VERGADERVERSLAGEN_ONLINE", "1" if self.online else "0")
        env.insert("VERGADERVERSLAGEN_UPDATE", "1" if self.refresh_existing else "0")
        self.child.setProcessEnvironment(env)
        args = [] if app.FROZEN else [sys.argv[0]]
        self.child.start(sys.executable, args + ["--verwerk", str(mid), model or ""])

    def read_updates(self):
        while self.child.canReadLine():
            line = bytes(self.child.readLine()).decode("utf-8", "replace")
            if self.stopping:
                continue
            if line.startswith(app.PROGRESS_PREFIX):
                self.update.emit(*json.loads(line.removeprefix(app.PROGRESS_PREFIX)))
            elif line.startswith("OFFER "):
                self.offer.emit(json.loads(line[6:]))
            elif line.startswith("FOUT "):
                self.reason = json.loads(line[5:])

    def started(self):
        self.group = self.child.processId()
        if self.stopping:
            self.stop()

    def stop(self):
        if self.temp is None:
            return
        self.stopping = True
        if self.child.state() == C.QProcess.Starting:
            return  # started() will retry once we have a process group.
        if self.child.state() == C.QProcess.NotRunning:
            self.finished(0, C.QProcess.NormalExit)
            return
        self.kill_timer.start(1500)
        if not self.signal_group(self.group, signal.SIGTERM):
            self.child.terminate()

    @staticmethod
    def signal_group(pid, sig):
        if pid > 1:
            try:
                os.killpg(pid, sig)
                return True
            except OSError:
                # macOS can return EPERM as the last member exits, or ESRCH
                # once the group is gone. Never block GUI cleanup on either.
                pass
        return False

    def force_stop(self):
        if not self.stopping or self.temp is None:
            return
        if self.child.state() == C.QProcess.NotRunning:
            self.finished(0, C.QProcess.NormalExit)
        elif not self.signal_group(self.group, signal.SIGKILL):
            self.child.kill()

    def error(self, code):
        if code == C.QProcess.FailedToStart:
            self.reason = "Het verwerkingsproces kon niet starten."
            self.finished(1, C.QProcess.CrashExit)

    def finished(self, code, status):
        if self.temp is None:
            return
        self.kill_timer.stop()
        temp, self.temp = self.temp, None
        self.read_updates()
        # A terminated worker can leave an FFmpeg or Codex child behind.
        if self.stopping or status == C.QProcess.CrashExit:
            self.signal_group(self.group, signal.SIGKILL)
        self.group = 0
        try:
            temp.cleanup()
        except OSError:
            # Even a locked temporary file must not leave the window busy.
            pass
        if self.stopping:
            self.done.emit("stopped")
        elif code or status == C.QProcess.CrashExit:
            self.done.emit(RuntimeError(self.reason or "Het verwerkingsproces is onverwacht gestopt."))
        else:
            self.done.emit("finished")
