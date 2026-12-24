"""Verwerk een vergadering in een eigen procesgroep, buiten de Qt-threads."""
import json
import os
import signal
import sys
import tempfile

from PySide6 import QtCore as C

import app


def worker(args):
    # This runs on the main thread of the child, never in the GUI thread pool.
    try:
        app.process(int(args[0]), args[1] or None)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, RuntimeError) else (
            "Controleer de verbinding, de opname en de vrije schijfruimte.")
        print("FOUT " + json.dumps(reason), flush=True)
        return 1
    return 0


class Processing(C.QObject):
    update = C.Signal(str, str, object)
    done = C.Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.child = C.QProcess(self)
        self.child.setUnixProcessParameters(C.QProcess.UnixProcessFlag.CreateNewSession)
        self.child.setStandardErrorFile(C.QProcess.nullDevice())
        self.child.readyReadStandardOutput.connect(self.read_updates)
        self.child.errorOccurred.connect(self.error)
        self.child.finished.connect(self.finished)
        self.child.started.connect(self.started)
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
            elif line.startswith("FOUT "):
                self.reason = json.loads(line[5:])

    def started(self):
        self.group = self.child.processId()
        if self.stopping:
            self.stop()

    def stop(self):
        self.stopping = True
        if self.child.state() != C.QProcess.Running:
            return
        pid = self.child.processId()
        self.signal_group(pid, signal.SIGTERM)
        C.QTimer.singleShot(1500, lambda: self.force_stop(pid))

    @staticmethod
    def signal_group(pid, sig):
        if pid > 1:
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                pass

    def force_stop(self, pid):
        if self.stopping and self.child.processId() == pid:
            self.signal_group(pid, signal.SIGKILL)

    def error(self, code):
        if code == C.QProcess.FailedToStart:
            self.reason = "Het verwerkingsproces kon niet starten."
            self.finished(1, C.QProcess.CrashExit)

    def finished(self, code, status):
        self.read_updates()
        # A terminated worker can leave an FFmpeg or Codex child behind.
        if self.stopping or status == C.QProcess.CrashExit:
            self.signal_group(self.group, signal.SIGKILL)
        if self.temp is not None:
            self.temp.cleanup()
            self.temp = None
        if self.stopping:
            self.done.emit("stopped")
        elif code or status == C.QProcess.CrashExit:
            self.done.emit(RuntimeError(self.reason or "Het verwerkingsproces is onverwacht gestopt."))
        else:
            self.done.emit("finished")
