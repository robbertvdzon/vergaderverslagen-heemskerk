"""Raadsmap • lokaal vergaderarchief voor macOS."""
from collections import defaultdict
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
DAYS = "ma di wo do vr za zo".split()
STYLE = """
QWidget {color:#212b40;font:13px 'Helvetica Neue'}
QMainWindow, #body, QScrollArea, #list {background:#fff;border:0}
QLabel {background:transparent}
#title {font-size:26px;font-weight:700;letter-spacing:-0.6px}
#latest {background:#f1f3ff;border-radius:12px}
#caption {font-size:12px;font-weight:600;color:#5055a5}
#columns {background:#f3f5f8;border-radius:6px}
#columns QLabel {font-size:12px;font-weight:600;color:#546176}
#empty, #meeting {background:white;border-top:1px solid #eef0f4}
#week {background:white;border-top:2px solid #c9d1df}
#name {font-size:14px;font-weight:600}
#latest #name {font-size:16px}
#date {font-weight:600}
#quiet {font-size:12px;color:#788599}
#muted {color:#606e84}
#status, #ready, #todo {font-size:12px;font-weight:500;color:#68768a}
#ready, #online {color:#087557}
#todo {color:#4951ac}
QPushButton {background:white;border:1px solid #dce1ea;border-radius:7px;padding:7px 12px;font-weight:500}
QPushButton:hover {background:#eef1ff;border-color:#a6ade4}
QPushButton:pressed {background:#dce1ff}
QPushButton:disabled {color:#8090a7}
QPushButton#primary {background:#5159bf;color:white;border:0;font-weight:600}
QPushButton#primary:hover {background:#383f9c}
QPushButton#primary:disabled {background:#adb4d0}
QPushButton#link {color:#3f479f;border:1px solid #dfe3fa;padding:8px 10px}
QPushButton#source, QPushButton#online {background:transparent;border:0;padding:5px;color:#566680}
QPushButton#online {color:#087557}
QPushButton#source:hover, QPushButton#online:hover {background:#edf1f8}
#switch {background:#edf0f5;border-radius:8px}
#switch QPushButton {border:none;background:transparent;color:#546176;padding:5px 13px;border-radius:6px}
#switch QPushButton:checked {background:#fff;color:#232e47;font-weight:600}
QPushButton:focus {border:1px solid #8991e0}
QCheckBox {spacing:7px}
QScrollBar:vertical {background:#fff;width:10px;margin:0}
QScrollBar::handle:vertical {background:#c9d0dc;min-height:32px;border-radius:4px;margin:1px}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none}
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
        self.selecting = False
        self.choice = None
        self.latest_mid = None
        self.resume_mid = None
        self.months = 1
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
        top.addWidget(label("Vergaderingen", "title"))
        top.addStretch()
        self.login = button("ChatGPT controleren…", self.signin)
        self.login.setEnabled(False)
        top.addWidget(self.login)
        top.addWidget(button("Archiefmap", lambda: open_path(app.DATA)))
        layout.addWidget(banner)
        self.refresh_btn = button("Vernieuwen", self.refresh)
        top.addWidget(self.refresh_btn)
        self.latest = W.QFrame()
        self.latest.setObjectName("latest")
        self.latest_line = row(self.latest)
        self.latest_line.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(self.latest)
        toolbar = row()
        self.period = label("", "name")
        toolbar.addWidget(self.period)
        self.count = label("", "muted")
        toolbar.addWidget(self.count)
        toolbar.addStretch()
        switch = W.QFrame()
        switch.setObjectName("switch")
        modes = row(switch)
        modes.setContentsMargins(3, 3, 3, 3)
        modes.setSpacing(2)
        self.compact = button("Vergaderdagen", self.change_view)
        self.all_days = button("Alle dagen", self.change_view)
        for option in (self.compact, self.all_days):
            option.setCheckable(True)
            option.setAutoExclusive(True)
            modes.addWidget(option)
        self.all_days.setChecked((app.DATA / ".alledagen").exists())
        self.compact.setChecked(not self.all_days.isChecked())
        toolbar.addWidget(switch)
        layout.addLayout(toolbar)
        table = W.QVBoxLayout()
        table.setSpacing(0)
        header = W.QFrame()
        header.setObjectName("columns")
        grid = self.columns(header)
        for col, text in enumerate(("Datum", "Tijd", "Vergadering", "Status", "Actie")):
            grid.addWidget(label(text), 0, col)
        header.setFixedHeight(31)
        table.addWidget(header)
        self.scroll = W.QScrollArea()
        self.scroll.setWidgetResizable(True)
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda low, high: grid.setContentsMargins(
            14, 3, 14 + (bar.sizeHint().width() if high > low else 0), 3))
        table.addWidget(self.scroll, 1)
        layout.addLayout(table, 1)
        controls = row()
        self.older = button("Laad meer", self.load_more)
        self.older.setToolTip("Toon een maand extra")
        controls.addWidget(self.older)
        controls.addStretch()
        self.info = label("", "muted", True)
        self.events.progress.connect(self.info.setText)
        self.logger = Progress(self.events)
        logging.getLogger().addHandler(self.logger)
        logging.getLogger().setLevel(logging.INFO)
        controls.addWidget(self.info, 2)
        layout.addLayout(controls)
        bottom = row()
        self.auto = W.QCheckBox("Nieuwe opnamen automatisch verwerken")
        self.auto.setChecked((app.DATA / ".automatisch").is_file())
        self.auto.toggled.connect(self.toggle_auto)
        bottom.addWidget(self.auto)
        bottom.addStretch()
        self.model_btn = button("Tekstmodel", self.model_details, "source")
        self.model_btn.setEnabled(False)
        bottom.addWidget(self.model_btn)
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
            "Raadsmap toont openbare vergaderingen van Heemskerk van de afgelopen maand. Kies ‘Laad meer’ om "
            "een maand verder terug te kijken. Alleen bij een openbare opname kan de verwerking starten.\n\n"
            "Bij het starten vraagt Raadsmap het standaardmodel om een licht tekstmodel te kiezen. "
            "Klik onderaan op het tekstmodel voor de toelichting.\n\n"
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

    def change_view(self):
        path = app.DATA / ".alledagen"
        if self.all_days.isChecked():
            path.touch()
        else:
            path.unlink(missing_ok=True)
        self.draw()
        self.scroll.verticalScrollBar().setValue(0)

    def model_details(self):
        if self.choice:
            dialog = W.QMessageBox(self)
            dialog.setWindowTitle("Modelkeuze")
            dialog.setTextFormat(C.Qt.PlainText)
            dialog.setText("Tekstmodel · " + (self.choice.model or "Codex-standaard"))
            dialog.setInformativeText(self.choice.reason + "\n\nStandaardmodel · "
                + (self.choice.default or "Onbekend") + "\nBeschikbaar · "
                + (", ".join(self.choice.available) or "Onbekend")
                + "\n\nWhisper Small verwerkt de audio lokaal. De tekst gaat naar ChatGPT.")
            dialog.exec()

    def model_selected(self, choice):
        self.selecting = False
        if isinstance(choice, Exception):
            choice = app.modelkeuze.Choice(None, "Modellen ophalen mislukt. Codex kiest het standaardmodel.")
        self.choice = choice
        self.model_btn.setText("Tekstmodel  ·  " + (choice.model or "Codex-standaard"))
        self.model_btn.setToolTip("Klik voor de modelkeuze en beschikbare modellen")
        self.model_btn.setEnabled(True)
        self.login.setEnabled(True)
        self.draw()
        resume, self.resume_mid = self.resume_mid, None
        if resume:
            self.process(resume)
        self.enqueue_recent()

    def set_login(self, value):
        self.signing_in = False
        self.signed_in = value is True
        self.login.setText("●  ChatGPT verbonden" if self.signed_in else "Inloggen met ChatGPT")
        self.login.setObjectName("online" if self.signed_in else "")
        self.login.style().unpolish(self.login)
        self.login.style().polish(self.login)
        self.selecting = self.signed_in and self.choice is None
        self.login.setEnabled(not self.selecting)
        if self.selecting:
            self.model_btn.setText("Tekstmodel kiezen…")
            self.submit(app.choose_model, self.model_selected)
        elif not self.signed_in:
            self.choice = self.resume_mid = None
            self.model_btn.setText("Tekstmodel")
            self.model_btn.setEnabled(False)
            if isinstance(value, Exception):
                self.info.setText("Aanmelden is niet gelukt. Probeer het opnieuw via de inlogknop.")
        self.draw()

    def signin(self):
        if self.signed_in:
            self.explain()
            return
        self.signing_in = True
        self.draw()
        self.login.setEnabled(False)
        self.login.setText("Wacht op browser…")

        def sign():
            subprocess.run([app.CODEX, "login", "-c", 'forced_login_method="chatgpt"'],
                           capture_output=True, timeout=240, check=True)
            return login_ok()

        self.submit(sign, self.set_login)

    def load_more(self):
        self.months += 1
        self.refresh()

    def refresh(self):
        if self.loading:
            return
        self.today = datetime.now(app.TZ).date()
        self.start = C.QDate(self.today).addMonths(-self.months).toPython()
        self.period.setText(fmt(self.start) + "   —   " + fmt(self.today))
        self.loading = True
        self.recorded.clear()
        self.queue.clear()
        for b in (self.older, self.refresh_btn):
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
        self.refresh_btn.setEnabled(True)
        if isinstance(result, Exception):
            self.info.setText("Kalender niet bereikbaar. Opgeslagen vergaderingen blijven beschikbaar. Kies Vernieuwen.")
            self.draw()
            return
        if not self.busy:
            self.info.setText("Bijgewerkt om " + datetime.now().strftime("%H:%M"))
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
        if self.selecting or not self.auto.isChecked() or not self.signed_in:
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
        if self.busy or self.signing_in or self.selecting:
            return
        if not self.signed_in:
            self.resume_mid = mid
            self.signin()
            return
        self.busy = True
        self.active = mid
        self.info.setText("Verwerking starten…")
        self.draw()
        model = self.choice.model if self.choice else None
        self.submit(lambda: app.process(mid, model), self.finished)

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

    @staticmethod
    def columns(frame):
        grid = W.QGridLayout(frame)
        grid.setContentsMargins(14, 3, 14, 3)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        for col, width in enumerate((110, 44, 0, 136, 108)):
            grid.setColumnMinimumWidth(col, width)
        grid.setColumnStretch(2, 1)
        return grid

    def documents(self, line, mid, files):
        for key, path in files.items():
            b = button(DOCUMENTS.get(key, "PRO") + " ↗", lambda p=path: open_path(p), "link")
            b.setToolTip(f"Open pdf • {path.name}")
            line.addWidget(b)
        line.addWidget(button("Map", lambda: open_path(folder(app.DATA, mid)), "link"))

    def show_latest(self):
        latest = None
        for directory in app.DATA.iterdir():
            if not directory.name.isdecimal() or not directory.is_dir():
                continue
            mid = int(directory.name)
            files = pdfs(app.DATA, mid)
            if DOCUMENTS.keys() <= files.keys():
                stamp = max(path.stat().st_mtime_ns for path in files.values())
                if latest is None or stamp > latest[0]:
                    latest = stamp, mid, files
        key = (latest, self.entries.get(latest[1]) if latest else None)
        if getattr(self, "latest_key", None) == key:
            return
        self.latest_key = key
        self.latest_mid = latest[1] if latest else None
        while self.latest_line.count():
            widget = self.latest_line.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.latest.setVisible(latest is not None)
        if latest is None:
            return
        _, mid, files = latest
        entry = self.entries.get(mid)
        if entry:
            title = entry["title"].removeprefix("Raadsvergadering ")
        else:
            title = f"Vergadering {mid}"
            try:
                with files["transcript"].with_suffix(".txt").open() as source:
                    title = source.readline(160).strip() or title
            except (OSError, UnicodeError):
                pass
        summary = W.QWidget()
        stack = W.QVBoxLayout(summary)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(3)
        stack.addWidget(label("Laatst verwerkt" + ("   ·   " + fmt(date.fromisoformat(entry["day"])) if entry else ""), "caption"))
        stack.addWidget(label(title, "name", True))
        self.latest_line.addWidget(summary, 1)
        self.documents(self.latest_line, mid, files)

    def draw(self):
        self.show_latest()
        bar = self.scroll.verticalScrollBar()
        old = bar.value()
        container = W.QWidget()
        container.setObjectName("list")
        rows = W.QVBoxLayout(container)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        entries = self.visible_entries()
        self.count.setText("·  " + ("Ophalen…" if self.loading else (
            "1 vergadering" if len(entries) == 1 else f"{len(entries)} vergaderingen")))
        by_day = defaultdict(list)
        for entry in entries:
            by_day[date.fromisoformat(entry["day"])].append(entry)
        if not entries and self.compact.isChecked():
            rows.addWidget(label("Agenda ophalen…" if self.loading else
                                 "Geen vergaderingen gevonden. Kies ‘Laad meer’ voor een eerdere maand.", "muted"))
        previous = None
        day = self.today
        while day >= self.start:
            if self.compact.isChecked() and day not in by_day:
                day -= timedelta(days=1)
                continue
            frame = W.QFrame()
            week = previous is not None and previous.isocalendar()[:2] != day.isocalendar()[:2]
            previous = day
            meetings = by_day[day]
            frame.setObjectName("week" if week else "meeting" if meetings else "empty")
            grid = self.columns(frame)
            if meetings:
                padding = 13 if self.compact.isChecked() else 7
                grid.setContentsMargins(14, padding, 14, padding)
                grid.setVerticalSpacing(12)
                frame.setMinimumHeight(58 if self.compact.isChecked() else 44)
            grid.addWidget(label(f"{DAYS[day.weekday()]}  {fmt(day)}",
                                 "date" if meetings else "quiet"), 0, 0)
            for i, entry in enumerate(meetings):
                self.meeting(grid, 2*i, entry)
            rows.addWidget(frame, 0, C.Qt.AlignTop)
            day -= timedelta(days=1)
        rows.addStretch(1)
        self.scroll.setWidget(container)
        bar.setValue(old)

    def meeting(self, grid, index, entry):
        mid = entry["mid"]
        grid.addWidget(label(entry["time"], "muted"), index, 1)
        title = row()
        title.addWidget(label(entry["title"], "name", True), 1)
        title.addWidget(button("Bron ↗", lambda: G.QDesktopServices.openUrl(
            C.QUrl(f"https://heemskerk.raadsinformatie.nl/vergadering/{mid}")), "source"))
        grid.addLayout(title, index, 2)
        files = pdfs(app.DATA, mid)
        state = status(files, self.recorded.get(mid))
        complete = state == "Verwerkt"
        if mid == self.active:
            state = "Bezig…"
        elif mid in self.queue:
            state = "In wachtrij"
        elif mid in self.pending:
            state = "Controleren…"
        elif mid in self.recorded and self.recorded[mid] is None:
            state = "Opnieuw proberen"
        style = "ready" if complete else "todo" if state == "Te verwerken" else "status"
        grid.addWidget(label("●  " + state, style), index, 3, C.Qt.AlignLeft)
        if not complete and (self.recorded.get(mid) is not False or files):
            run = button("Aanvullen" if files else "Verwerken", lambda: self.process(mid), "primary")
            run.setEnabled(not self.busy and mid not in self.pending and not self.signing_in and not self.selecting)
            grid.addWidget(run, index, 4)
        if mid == self.latest_mid:
            grid.addWidget(button("Open map", lambda: open_path(folder(app.DATA, mid))), index, 4)
        elif files or folder(app.DATA, mid).is_dir():
            actions = row()
            self.documents(actions, mid, files)
            actions.addStretch()
            grid.addLayout(actions, index+1, 2, 1, 3)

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
