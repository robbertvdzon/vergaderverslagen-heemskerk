"""Raadsmap • lokaal vergaderarchief voor macOS."""
import json
import logging
import subprocess
import sys
import multiprocessing
import tempfile
from datetime import datetime, timedelta, date
from pathlib import Path

from filelock import FileLock, Timeout
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

import app
from documents import DOCUMENTS, folder, pdfs, import_previous, complete_pdfs

MONTHS = "jan feb mrt apr mei jun jul aug sep okt nov dec".split()
STYLE = """
QWidget {color:#183549; font:14px 'Helvetica Neue';}
QMainWindow, #body, QScrollArea, #list {background:#f3f6f7; border:0}
QLabel {background:transparent}
#head {background:#123548; border-radius:16px}
#head QLabel {color:white}
#head #eyebrow {color:#8ce0cb;font-size:12px;font-weight:700;letter-spacing:2px}
#head #title {font-size:29px;font-weight:700}
#head #sub {color:#d0e4ea}
#card {background:white;border:1px solid #dfe7ea;border-radius:13px}
#name {font-size:17px;font-weight:600}
#date {color:#007361;font-weight:700}
#muted {color:#496271}
#day {font-size:23px;font-weight:700;color:#006d61;background:#e4f4ef;border-radius:10px}
#status {background:#edf1f4;color:#415b6c;border-radius:10px;padding:5px 10px;font-size:12px;font-weight:600}
#ready {background:#dcf4ea;color:#08634b;border-radius:10px;padding:5px 10px;font-size:12px;font-weight:600}
QPushButton {background:white;border:1px solid #ccd9df;border-radius:8px;padding:7px 12px;color:#183549;font-weight:500}
QPushButton:hover {background:#e5f4f0;border-color:#76b9ad}
QPushButton:pressed {background:#c9e6df}
QPushButton:disabled {background:#e8eef0;color:#6b808d;border-color:#e8eef0}
QPushButton#primary {background:#007566;color:white;border:1px solid #007566;font-weight:600}
QPushButton#primary:hover {background:#00574c}
QPushButton#primary:disabled {background:#718c92;border-color:#718c92}
QPushButton#link {background:#eef8f6;border:0;color:#006b5d}
QPushButton#link:hover {background:#d9efe9}
QPushButton:focus {border:2px solid #51b8ab}
QCheckBox {spacing:6px}
QScrollArea {border:0}
"""


def label(text, name="", wrap=False):
    w = W.QLabel()
    w.setTextFormat(C.Qt.PlainText)
    w.setText(str(text))
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, fn, name=""):
    w = W.QPushButton(text)
    w.setObjectName(name)
    w.clicked.connect(lambda: fn())
    w.setCursor(C.Qt.PointingHandCursor)
    return w


def row(parent=None):
    line = W.QHBoxLayout(parent)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(9)
    return line


def open_path(path):
    if not G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path))):
        W.QMessageBox.warning(None, "Openen mislukt", f"Controleer het bestand in {path.parent}.")


def fmt(day):
    return f"{day.day} {MONTHS[day.month-1]} {day.year}"


def login_ok():
    result = subprocess.run([app.CODEX, "login", "status"], capture_output=True, timeout=120)
    return result.returncode == 0 and b"using chatgpt" in (result.stdout + result.stderr).lower()


class Events(C.QObject):
    result = C.Signal(object, object)
    progress = C.Signal(str)


class Job(C.QRunnable):
    def __init__(self, events, fn, callback):
        super().__init__()
        self.events, self.fn, self.callback = events, fn, callback

    def run(self):
        try:
            value = self.fn()
        except Exception as error:
            value = error
        self.events.result.emit(self.callback, value)


class Progress(logging.Handler):
    def __init__(self, events):
        super().__init__()
        self.events = events

    def emit(self, record):
        if record.name == "root":
            self.events.progress.emit(record.getMessage())


def status(files, recorded):
    if DOCUMENTS.keys() <= files.keys():
        return "Verwerkt"
    if files:
        return "Deels verwerkt"
    if recorded is None:
        return "Opname controleren"
    return "Te verwerken" if recorded else "Geen opname"


class Window(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Raadsmap · Heemskerk")
        self.resize(1020, 750)
        self.setMinimumSize(820, 550)
        self.events = Events()
        self.events.result.connect(self.dispatch)
        self.pool = C.QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.busy = self.loading = self.signing_in = False
        self.signed_in = False
        self.resume_mid = None
        self.weeks = 2
        self.active = None
        self.recorded = {}
        self.queue = []
        self.pending = set()
        self.cache = app.DATA / ".kalender.json"
        try:
            self.entries = {e["mid"]: e for e in json.loads(self.cache.read_text())}
        except (OSError, ValueError, KeyError, TypeError):
            self.entries = {}
        body = W.QWidget()
        body.setObjectName("body")
        self.setCentralWidget(body)
        layout = W.QVBoxLayout(body)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(14)
        banner = W.QFrame()
        banner.setObjectName("head")
        top = row(banner)
        top.setContentsMargins(23, 18, 22, 18)
        title = W.QVBoxLayout()
        title.addWidget(label("RAADSMAP    /    HEEMSKERK", "eyebrow"))
        title.addWidget(label("Vergaderingen", "title"))
        self.period = label("", "sub")
        title.addWidget(self.period)
        top.addLayout(title, 1)
        self.login = button("ChatGPT controleren…", self.signin)
        self.login.setEnabled(False)
        top.addWidget(self.login)
        top.addWidget(button("Archiefmap", lambda: open_path(app.DATA)))
        layout.addWidget(banner)
        controls = row()
        self.older = button("←  2 weken eerder", lambda: self.shift(2))
        self.newer = button("2 weken later  →", lambda: self.shift(-2))
        self.today_btn = button("Vandaag", lambda: self.shift(0))
        self.refresh_btn = button("Vernieuwen", self.refresh)
        for b in (self.older, self.newer, self.today_btn):
            controls.addWidget(b)
        controls.addStretch()
        self.count = label("", "muted")
        controls.addWidget(self.count)
        controls.addWidget(self.refresh_btn)
        layout.addLayout(controls)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)
        self.info = label("", "muted", True)
        self.events.progress.connect(self.info.setText)
        self.logger = Progress(self.events)
        logging.getLogger().addHandler(self.logger)
        logging.getLogger().setLevel(logging.INFO)
        layout.addWidget(self.info)
        bottom = row()
        self.auto = W.QCheckBox("Nieuwe opnamen automatisch verwerken")
        self.auto.setChecked((app.DATA / ".automatisch").is_file())
        self.auto.toggled.connect(self.toggle_auto)
        bottom.addWidget(self.auto)
        bottom.addStretch()
        bottom.addWidget(label("Audio blijft lokaal  ·  Transcript naar ChatGPT", "muted"))
        bottom.addWidget(button("Uitleg", self.explain))
        layout.addLayout(bottom)
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(900000)
        self.refresh()
        self.submit(login_ok, self.set_login)

    @C.Slot(object, object)
    def dispatch(self, callback, value):
        callback(value)

    def submit(self, fn, callback):
        self.pool.start(Job(self.events, fn, callback))

    def explain(self):
        W.QMessageBox.information(self, "Over Raadsmap",
            "Raadsmap toont openbare vergaderingen van Heemskerk. Kies ‘2 weken eerder’ om "
            "steeds meer vergaderingen te laten zien. Alleen bij een openbare opname kan de verwerking starten.\n\n"
            "Whisper zet de audio op deze Mac om in tekst. Voor de samenvatting en het verslag gaat "
            "het transcript via Codex naar je eigen ChatGPT-account. Je gebruikslimiet geldt. "
            "Controleer belangrijke feiten in de opname.\n\n"
            "Automatisch verwerken controleert elk kwartier de laatste twee weken zolang de app open is. "
            "Verder terugbladeren start geen oudere verwerkingen.\n\n"
            f"Documenten staan per vergadernummer in {app.DATA}.")

    def toggle_auto(self, enabled):
        path = app.DATA / ".automatisch"
        if enabled:
            path.touch()
            self.enqueue_recent()
        else:
            path.unlink(missing_ok=True)
            self.queue.clear()

    def set_login(self, value):
        self.signing_in = False
        self.signed_in = value is True
        self.login.setText("ChatGPT verbonden" if self.signed_in else "Inloggen met ChatGPT")
        self.login.setEnabled(True)
        self.draw()
        resume, self.resume_mid = self.resume_mid, None
        if self.signed_in:
            if resume:
                self.process(resume)
            self.enqueue_recent()
        elif isinstance(value, Exception):
            self.info.setText("Aanmelden is niet gelukt. Probeer het opnieuw via de inlogknop.")

    def signin(self):
        if self.signed_in:
            self.submit(login_ok, self.set_login)
            self.explain()
            return
        self.signing_in = True
        self.login.setEnabled(False)
        self.login.setText("Wacht op browser…")

        def sign():
            subprocess.run([app.CODEX, "login", "-c", 'forced_login_method="chatgpt"'],
                           capture_output=True, timeout=240, check=True)
            return login_ok()

        self.submit(sign, self.set_login)

    def shift(self, n):
        self.weeks = max(2, self.weeks+n) if n else 2
        self.refresh()

    def refresh(self):
        if self.loading:
            return
        self.today = datetime.now(app.TZ).date()
        self.start = self.today - timedelta(weeks=self.weeks)
        self.period.setText(fmt(self.start) + "   —   " + fmt(self.today))
        self.loading = True
        self.recorded.clear()
        self.queue.clear()
        for b in (self.older, self.newer, self.today_btn, self.refresh_btn):
            b.setEnabled(False)
        self.draw()
        self.submit(lambda: list(app.calendar(self.today, self.start)), self.loaded)

    def visible_entries(self):
        return sorted((e for e in self.entries.values()
                       if self.start.isoformat() <= e["day"] <= self.today.isoformat()),
                      key=lambda x: (x["day"], x["time"]), reverse=True)

    def loaded(self, result):
        self.loading = False
        self.older.setEnabled(True)
        self.newer.setEnabled(self.weeks > 2)
        self.today_btn.setEnabled(self.weeks > 2)
        self.refresh_btn.setEnabled(True)
        if isinstance(result, Exception):
            self.info.setText("Kalender niet bereikbaar. Opgeslagen vergaderingen blijven beschikbaar. Kies Vernieuwen.")
            self.draw()
            return
        if not self.busy:
            self.info.setText("Openbare agenda van Heemskerk  ·  Bijgewerkt om " + datetime.now().strftime("%H:%M"))
        for e in self.visible_entries():
            self.entries.pop(e["mid"], None)
        self.entries.update((e["mid"], e) for e in result)
        app.save(self.cache, json.dumps(list(self.entries.values())))
        self.draw()
        for e in self.visible_entries():
            mid = e["mid"]
            if mid in self.pending or DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys():
                continue
            self.pending.add(mid)
            self.submit(lambda m=mid: bool(app.recording(m)[1]),
                        lambda available, m=mid: self.received(m, available))

    def received(self, mid, available):
        self.pending.discard(mid)
        self.recorded[mid] = available if isinstance(available, bool) else None
        self.draw()
        self.enqueue_recent()

    def enqueue_recent(self):
        if not self.auto.isChecked() or not self.signed_in:
            return
        cutoff = (self.today-timedelta(weeks=2)).isoformat()
        for e in self.visible_entries():
            mid = e["mid"]
            if (e["day"] >= cutoff and self.recorded.get(mid) and mid != self.active
                    and mid not in self.queue and not DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys()):
                self.queue.append(mid)
        self.next_job()

    def next_job(self):
        if self.queue and not self.busy:
            self.process(self.queue.pop(0))

    def process(self, mid):
        if self.busy or self.signing_in:
            return
        if not self.signed_in:
            self.resume_mid = mid
            self.signin()
            return
        self.busy = True
        self.active = mid
        self.info.setText("Verwerking starten…")
        self.draw()
        self.submit(lambda: app.process(mid), self.finished)

    def finished(self, result):
        mid = self.active
        self.active = None
        self.busy = False
        if isinstance(result, Exception):
            self.recorded[mid] = None
            reason = str(result) if isinstance(result, RuntimeError) else "Controleer de verbinding, opname en vrije schijfruimte."
            self.info.setText(f"Verwerking {mid} onderbroken. {reason} Je kunt het opnieuw proberen.")
            self.submit(login_ok, self.set_login)
        elif DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys():
            self.info.setText(f"Gereed  ·  De drie pdf’s staan in {folder(app.DATA, mid)}")
        else:
            self.recorded[mid] = False
            self.info.setText("Er is nog geen openbare opname beschikbaar.")
        self.draw()
        self.next_job()

    def draw(self):
        old = self.scroll.verticalScrollBar().value()
        container = W.QWidget()
        container.setObjectName("list")
        cards = W.QVBoxLayout(container)
        cards.setContentsMargins(0, 0, 6, 0)
        cards.setSpacing(11)
        entries = self.visible_entries()
        self.count.setText("Ophalen…" if self.loading else ("1 vergadering" if len(entries) == 1 else f"{len(entries)} vergaderingen"))
        if not entries:
            cards.addStretch()
            empty = label("Agenda ophalen…" if self.loading else
                          "Geen openbare vergaderingen in deze periode.\nKies ‘2 weken eerder’ om verder terug te kijken.", "name")
            empty.setAlignment(C.Qt.AlignCenter)
            cards.addWidget(empty)
        for entry in entries:
            cards.addWidget(self.card(entry))
        cards.addStretch()
        self.scroll.setWidget(container)
        self.scroll.verticalScrollBar().setValue(old)

    def card(self, entry):
        mid = entry["mid"]
        day = date.fromisoformat(entry["day"])
        frame = W.QFrame()
        frame.setObjectName("card")
        block = row(frame)
        block.setContentsMargins(17, 15, 17, 15)
        block.setSpacing(16)
        tile = label(f"{day.day:02}", "day")
        tile.setFixedSize(56, 56)
        tile.setAlignment(C.Qt.AlignCenter)
        block.addWidget(tile)
        content = W.QVBoxLayout()
        block.addLayout(content, 1)
        content.setSpacing(8)
        line = row()
        line.addWidget(label(f"{fmt(day)}   ·   {entry['time']} uur", "date"))
        line.addStretch()
        files = pdfs(app.DATA, mid)
        state = status(files, self.recorded.get(mid))
        complete = state == "Verwerkt"
        if mid == self.active:
            state = "Bezig…"
        elif mid in self.queue:
            state = "In wachtrij"
        elif mid in self.pending:
            state = "Opname controleren…"
        elif mid in self.recorded and self.recorded[mid] is None:
            state = "Opnieuw proberen"
        line.addWidget(label(state, "ready" if complete else "status"))
        content.addLayout(line)
        content.addWidget(label(entry["title"], "name", True))
        actions = row()
        actions.addWidget(button("Bron ↗", lambda: G.QDesktopServices.openUrl(
            C.QUrl(f"https://heemskerk.raadsinformatie.nl/vergadering/{mid}"))))
        for key, path in files.items():
            b = button(DOCUMENTS.get(key, "PRO") + " ↗", lambda p=path: open_path(p), "link")
            b.setToolTip(f"Open pdf • {path.name}")
            actions.addWidget(b)
        actions.addStretch()
        if folder(app.DATA, mid).is_dir():
            actions.addWidget(button("Map", lambda: open_path(folder(app.DATA, mid))))
        if not complete and (self.recorded.get(mid) is not False or files):
            run = button("Aanvullen" if files else "Verwerken", lambda: self.process(mid), "primary")
            run.setEnabled(not self.busy and mid not in self.pending and not self.signing_in)
            actions.addWidget(run)
        content.addLayout(actions)
        return frame

    def closeEvent(self, event):
        if self.busy or self.signing_in:
            W.QMessageBox.information(self, "Raadsmap is bezig", "Wacht tot de verwerking of aanmelding is afgerond.")
            event.ignore()
        else:
            event.accept()


def selftest():
    """Controleer de meegeleverde onderdelen zonder login of ChatGPT-verbruik."""
    import platform
    from documents import render
    print(platform.machine(), flush=True)
    subprocess.run([app.CODEX, "--version"], check=True)
    event, videos = app.recording(1444348)
    if not event or not videos:
        raise RuntimeError("Geen proefopname beschikbaar")
    with tempfile.TemporaryDirectory() as name:
        path = Path(name)
        audio = path / "test.wav"
        subprocess.run([app.FFMPEG, "-v", "error", "-nostdin", "-protocol_whitelist",
                        "https,tls,tcp,crypto", "-i", app.stream(videos[0]),
                        "-t", "25", "-vn", "-ar", "16000", "-ac", "1", str(audio)],
                       check=True, timeout=120)
        lines = app.recognize(audio)
        src = path / "proef.txt"
        src.write_text("Test\n" + "\n".join(f"[{timedelta(seconds=t)}] {s}" for t, s in lines))
        pdf = render(src, "Transcript", 1444348)
        print(len(lines), "regels,", pdf.stat().st_size, "bytes", flush=True)
        if not lines or not pdf.read_bytes().startswith(b"%PDF"):
            raise RuntimeError("Proef mislukt")
    return 0


def main():
    qt = W.QApplication(sys.argv)
    qt.setApplicationName("Raadsmap")
    qt.setStyle("Fusion")
    qt.setStyleSheet(STYLE)
    if "--zelftest" in sys.argv:
        return selftest()
    app.DATA.mkdir(parents=True, exist_ok=True)
    guard = FileLock(app.DATA / ".lock")
    try:
        guard.acquire(timeout=0)
    except Timeout:
        W.QMessageBox.information(None, "Raadsmap", "Raadsmap of de opdrachtregelversie is al actief.")
        return 0
    try:
        if not app.FROZEN:
            import_previous(Path(__file__).parent / "transcripties", app.DATA)
        win = Window()
        win.show()
        return qt.exec()
    finally:
        guard.release()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
