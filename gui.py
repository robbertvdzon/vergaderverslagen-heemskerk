"""Raadsmap • lokaal vergaderarchief voor macOS."""
from collections import defaultdict
import calendar
import json
import re
import subprocess
import sys
import multiprocessing
import tempfile
from datetime import datetime, timedelta, date
from functools import cache
from pathlib import Path

from filelock import FileLock, Timeout
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PySide6.QtSvg import QSvgRenderer

import app
from processing import Processing, worker
from documents import DOCUMENTS, folder, pdfs, import_previous, migrate_archive

MONTHS = "Januari Februari Maart April Mei Juni Juli Augustus September Oktober November December".split()
DAYS = "maandag dinsdag woensdag donderdag vrijdag zaterdag zondag".split()
STYLE = """
QWidget {color:#152e27}
QMainWindow, QDialog, #body, QScrollArea {background:#fff;border:0}
QLabel {background:transparent}
#year {font:300 40px "Helvetica Neue";color:#53655f}
#rule {background:#dfe6e2}
#dow {font-weight:600;font-size:12px;color:#53655f}
#code, #ready {color:#126048;font-weight:650;font-size:13px}
#muted {color:#53655f;font-size:13px}
QPushButton {background:transparent;border:0;border-radius:4px;padding:5px 7px;font:500 13px "Helvetica Neue"}
QPushButton:hover {background:#f2f6f3}
QPushButton:pressed {background:#e2eee8}
QPushButton:disabled {color:#80938b}
QPushButton#primary {background:#0d5f43;color:white;padding:8px 18px;font-weight:600;border-radius:6px}
QPushButton#primary:hover {background:#084933}
QPushButton#primary:disabled {background:#90a69c}
QPushButton#link {text-align:left;color:#126048;border-top:1px solid #dfe6e2;border-radius:0;padding:14px 0;font-weight:600;font-size:14px}
QPushButton#nav {font:23px 'Helvetica Neue';border:1px solid #dfe6e2;border-radius:16px;padding:0 0 3px 0}
QPushButton#source, QPushButton#map {color:#53655f;padding:5px 0}
QPushButton#online {color:#216643}
QPushButton#slot {color:#126048;border:1px solid #dfe6e2}
QPushButton#slot:checked {background:#0d5f43;color:white}
QPushButton:focus {border:1px solid #277758}
#task {background:#f2f6f3;border-radius:8px}
#taskTitle {font-size:15px;font-weight:650}
#taskText {font-size:13px;font-weight:500;color:#384b42}
QPushButton#stop {border:1px solid #aa4425;color:#983619;padding:8px 13px;border-radius:6px}
QPushButton#stop:hover {background:#f9ddcd}
QProgressBar {background:#d9d5c6;border:none;border-radius:4px}
QProgressBar::chunk {background:#28634d;border-radius:4px}
"""
BRANDING = Path(__file__).parent / "branding"


@cache
def heading_face():
    # The family and style are split differently across Trade Gothic releases.
    for family in G.QFontDatabase.families():
        if not family.casefold().replace(" ", "").startswith("tradegothic"):
            continue
        for style in G.QFontDatabase.styles(family):
            name = (family + " " + style).casefold().replace("-", " ")
            if ("heavy" in name or "hv" in name.split()) and ("cond" in name or "cn" in name.split()):
                if not any(t in name for t in ("italic", "oblique", "extended", " obl", " it")):
                    return family, style
    data = (BRANDING / "RobotoCondensed.ttf").read_bytes()
    font_id = G.QFontDatabase.addApplicationFontFromData(data)
    if font_id < 0:
        raise RuntimeError("Het meegeleverde lettertype kon niet worden geladen.")
    return "Roboto Condensed", "Black"


def wrap_title(text):
    # Allow breaks at Dutch compound boundaries, including on narrow screens.
    for left, right in (("raadsinformatie", "bijeenkomst"), ("raads", "vergadering"),
                        ("fractie", "vergadering"), ("commissie", "vergadering"),
                        ("bestuurs", "rapportage"), ("vergader", "schema")):
        text = re.sub(f"({left})({right})", r"\1" + "\u00ad" + r"\2", text, flags=re.I)
    return re.sub(r"\w{15,}", lambda m: "\u00ad".join(
        m[0][i:i+11] for i in range(0, len(m[0]), 11)), text)


def heading(text, name, size):
    w = label(wrap_title(text), name, wrap=name == "meeting")
    if text:
        w.setAccessibleName(text)
    family, style = heading_face()
    font = G.QFont(family)
    font.setStyleName(style)
    font.setPixelSize(size)
    font.setCapitalization(G.QFont.AllUppercase)
    w.setFont(font)
    return w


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
    return f"{day.day} {MONTHS[day.month-1].lower()} {day.year}"


def login_ok():
    result = subprocess.run([app.CODEX, "login", "status"], capture_output=True, timeout=120)
    return result.returncode == 0 and b"using chatgpt" in (result.stdout + result.stderr).lower()


class Events(C.QObject):
    result = C.Signal(object, object)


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


def meeting_type(title):
    for prefix, kind in (
        ("raadsinformatiebijeenkomst", "Raadsinformatie"),
        ("raadsvergadering", "Raadsvergadering"),
        ("begrotingsraad", "Raadsvergadering"),
        ("fractie", "Fractievergadering"),
        ("commissie", "Commissie"),
        ("presentatie", "Presentatie"),
        ("training", "Training"),
        ("verdiepende sessie", "Verdiepende sessie"),
    ):
        if title.casefold().startswith(prefix):
            return kind
    return "Vergadering"


def status(files, recorded):
    if DOCUMENTS.keys() <= files.keys():
        return "Verwerkt"
    if files:
        return "Deels verwerkt"
    if recorded is None:
        return "Opname controleren"
    return "Te verwerken" if recorded else "Geen opname"


# Heemskerk, NotuBiz organisations/2026/gremia. Keep the calendar usable offline.
# Fracties (14483) has no abbreviation in the public directory.
CALENDAR_LABELS = {
    14377: "RAAD", 14378: "Aud-Cie", 14379: "BFE", 14380: "MMW", 14381: "RWK",
    14382: "Raadsb-Cie", 14383: "Raadsinfo", 14483: "Fracties", 14517: "Presidium",
    14520: "Ag-Cie", 6985: "IJmondcie", 14508: "Regio IJmond",
    8809: "ABV", 8810: "FDFE", 8811: "SDO", 14504: "ABF", 14503: "RWD",
}


def calendar_label(entry):
    title = entry["title"]
    name = title.casefold()
    # NotuBiz also files presentations, training and other sessions under Raadsinfo.
    kind = meeting_type(title)
    if kind in ("Presentatie", "Training", "Verdiepende sessie"):
        return kind
    code = CALENDAR_LABELS.get(entry.get("category_id"))
    if code:
        return code
    # Older local calendars contain only the full title.
    for prefix, category in (
        ("commissie bestuur, financiën en economische zaken", 14379),
        ("commissie mens, maatschappij en welzijn", 14380),
        ("commissie ruimte, wonen en klimaat", 14381),
        ("raadsvergadering", 14377), ("begrotingsraad", 14377), ("fractie", 14483),
        ("raadsinformatiebijeenkomst zkl en regio ijmond", 14508),
        ("raadsinformatiebijeenkomst regio ijmond", 6985),
        ("raadsinformatiebijeenkomst", 14383), ("auditcommissie", 14378),
        ("agendacommissie", 14520), ("raadsbrede commissie", 14382),
    ):
        if name.startswith(prefix):
            return CALENDAR_LABELS[category]
    return title


def rule(vertical=False):
    line = W.QFrame()
    line.setObjectName("rule")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def svg_icon(path):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" '
           'fill="none" stroke="#126048" stroke-width="1.6" stroke-linejoin="round" '
           f'stroke-linecap="round"><path d="{path}"/></svg>')
    renderer = QSvgRenderer(svg.encode())
    pix = G.QPixmap(36, 36)
    pix.fill(C.Qt.transparent)
    with G.QPainter(pix) as painter:
        renderer.render(painter)
    pix.setDevicePixelRatio(2)
    return G.QIcon(pix)


class DayCell(W.QAbstractButton):
    def __init__(self):
        super().__init__()
        self.setSizePolicy(W.QSizePolicy.Expanding, W.QSizePolicy.Expanding)
        self.setAttribute(C.Qt.WA_Hover)
        self.setMinimumHeight(47)

    def bind(self, day, entries, current, selected, today, processed):
        self.processed = processed
        self.day = day
        self.entries = entries
        self.current = current
        self.selected = selected
        self.today = today
        self.setEnabled(bool(entries))
        self.setCursor(C.Qt.PointingHandCursor if entries else C.Qt.ArrowCursor)
        description = " · ".join(f"{e['time']} {calendar_label(e)} · {e['title']}" for e in entries)
        if processed:
            description += "  ·  Verwerkt"
        self.setToolTip(description)
        self.setAccessibleName(f"{fmt(day)} {description}")
        self.update()

    def paintEvent(self, event):
        with G.QPainter(self) as p:
            p.setRenderHint(G.QPainter.Antialiasing)
            p.setPen(C.Qt.NoPen)
            if self.selected:
                fill = "#0d5f43"
            elif self.entries and self.underMouse():
                fill = "#e0eee6"
            else:
                fill = "#f2f6f3" if self.entries or self.day.weekday() > 4 else "#ffffff"
            p.setBrush(G.QColor(fill))
            box = self.rect().adjusted(1, 1, -1, -1)
            p.drawRoundedRect(box, 9, 9)
            if self.hasFocus() or self.today:
                p.setPen(G.QPen(G.QColor("#74ab92" if self.selected else "#428268"), 1.5))
                p.setBrush(C.Qt.NoBrush)
                p.drawRoundedRect(box, 9, 9)
            titles = [calendar_label(e) for e in self.entries]
            if len(titles) > 2:
                titles = [titles[0], f"+ {len(titles)-1} andere"]
            if self.width() < 76:
                titles = [{"Presentatie": "Pres.", "Verdiepende sessie": "Sessie"}.get(t, t) for t in titles]
            if self.today and not titles:
                titles = ["Vandaag"]
            y = (self.height() - 20 - 15*len(titles)) // 2
            ink = "#152e27" if self.current else "#a5b0aa"
            p.setPen(G.QColor("#ffffff" if self.selected else ink))
            number = G.QFont("Helvetica Neue")
            number.setPixelSize(16)
            p.setFont(number)
            p.drawText(0, y, self.width(), 20, C.Qt.AlignCenter, str(self.day.day))
            caption = G.QFont("Helvetica Neue")
            caption.setPixelSize(12 if self.width() >= 78 else 11)
            caption.setWeight(G.QFont.DemiBold)
            p.setFont(caption)
            p.setPen(G.QColor("#ffffff" if self.selected else "#126048"))
            for i, text in enumerate(titles):
                shown = p.fontMetrics().elidedText(text, C.Qt.ElideRight, self.width()-5)
                p.drawText(0, y+21+i*15, self.width(), 15, C.Qt.AlignCenter, shown)
            if self.processed:
                p.translate(self.width()-12 if self.width() < 76 else self.width()-15, 15)
                if self.width() < 76:
                    p.scale(.8, .8)
                p.setPen(C.Qt.NoPen)
                p.setBrush(G.QColor("#ffffff" if self.selected else "#206149"))
                p.drawEllipse(-10, -10, 20, 20)
                p.setPen(G.QPen(G.QColor("#206149" if self.selected else "#ffffff"),
                                2.2, C.Qt.SolidLine, C.Qt.RoundCap, C.Qt.RoundJoin))
                p.drawPolyline(G.QPolygon([C.QPoint(-5, 0), C.QPoint(-1, 4), C.QPoint(6, -4)]))


class Window(W.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Raadsmap · Heemskerk")
        self.resize(1040, 710)
        self.setFont(G.QFont("Helvetica Neue", 14))
        self.setMinimumSize(800, 645)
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
        self.today = self.month = self.selected = None
        self.revision = 0
        self.active = None
        self.recorded = {}
        self.pause_file = app.DATA / ".onderbroken.json"
        try:
            self.paused = {int(mid) for mid in json.loads(self.pause_file.read_text())}
        except (OSError, ValueError, TypeError):
            self.paused = set()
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
        layout.setContentsMargins(30, 18, 30, 13)
        layout.setSpacing(0)
        self.latest = button("", self.jump_latest, "source")
        self.setFocusPolicy(C.Qt.StrongFocus)
        self.settings = W.QDialog(self)
        self.settings.setWindowTitle("Raadsmap · Instellingen")
        settings_layout = W.QVBoxLayout(self.settings)
        settings_layout.setContentsMargins(24, 20, 24, 20)
        settings_layout.setSpacing(12)
        settings_btn = button("", self.settings.show)
        settings_btn.setIcon(svg_icon("M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M18 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0"))
        settings_btn.setAccessibleName("Instellingen")
        settings_btn.setToolTip("ChatGPT, agenda en archiefmap")
        header = row()
        month_info = W.QVBoxLayout()
        month_info.setSpacing(0)
        mast = row()
        self.month_label = heading("", "month", 46)
        self.year_label = label("", "year")
        mast.addWidget(self.month_label)
        mast.addWidget(self.year_label)
        self.older = button("‹", lambda: self.move_month(-1), "nav")
        self.newer = button("›", lambda: self.move_month(1), "nav")
        for b, title in ((self.older, "Vorige maand"), (self.newer, "Volgende maand")):
            b.setFixedSize(32, 32)
            b.setToolTip(title)
            b.setAccessibleName(title)
            mast.addWidget(b)
        mast.addStretch()
        month_info.addLayout(mast)
        month_info.addWidget(self.latest, 0, C.Qt.AlignLeft)
        header.addLayout(month_info, 1)
        logo = label("", "logo")
        logo.setAccessibleName("PRO Heemskerk")
        image = G.QPixmap(str(BRANDING / "pro-heemskerk.png"))
        image = image.scaledToWidth(216, C.Qt.SmoothTransformation)
        image.setDevicePixelRatio(2)
        logo.setPixmap(image)
        header.addWidget(logo)
        header.addSpacing(8)
        header.addWidget(settings_btn)
        layout.addLayout(header)
        layout.addSpacing(16)
        layout.addWidget(rule())
        layout.addSpacing(17)
        content = row()
        content.setSpacing(22)
        grid = W.QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(3)
        for col, day in enumerate(DAYS):
            weekday = label(day[:2].capitalize(), "dow")
            weekday.setAlignment(C.Qt.AlignCenter)
            weekday.setFixedHeight(28)
            grid.addWidget(weekday, 0, col)
            grid.setColumnStretch(col, 1)
        self.grid = grid
        self.cells = []
        for i in range(42):
            cell = DayCell()
            cell.clicked.connect(lambda checked=False, c=cell: self.pick(c.entries[0]["mid"]))
            grid.addWidget(cell, 1 + i//7, i%7)
            self.cells.append(cell)
        content.addLayout(grid, 21)
        content.addWidget(rule(vertical=True))
        self.dossier = W.QScrollArea()
        self.dossier.setMinimumWidth(249)
        self.dossier.setWidgetResizable(True)
        self.dossier.setHorizontalScrollBarPolicy(C.Qt.ScrollBarAlwaysOff)
        sidebar = W.QWidget()
        sidebar.setObjectName("body")
        self.details = W.QVBoxLayout(sidebar)
        self.details.setContentsMargins(0, 16, 0, 0)
        self.dossier.setWidget(sidebar)
        content.addWidget(self.dossier, 10)
        layout.addLayout(content, 1)
        layout.addSpacing(14)
        self.task_panel = W.QFrame()
        self.task_panel.setObjectName("task")
        task = W.QGridLayout(self.task_panel)
        task.setContentsMargins(15, 9, 15, 11)
        task.setVerticalSpacing(5)
        task.setHorizontalSpacing(15)
        task.setColumnStretch(0, 1)
        self.task_title = label("", "taskTitle")
        self.task_title.setSizePolicy(W.QSizePolicy.Ignored, W.QSizePolicy.Preferred)
        self.task_text = label("", "taskText")
        self.task_clock = label("", "muted")
        self.task_bar = W.QProgressBar()
        self.task_bar.setTextVisible(False)
        self.task_bar.setFixedHeight(8)
        self.stop_btn = button("■   Stoppen", self.stop, "stop")
        task.addWidget(self.task_title, 0, 0)
        task.addWidget(self.task_clock, 0, 1, C.Qt.AlignRight)
        task.addWidget(self.task_text, 1, 0, 1, 2)
        task.addWidget(self.task_bar, 2, 0, 1, 2)
        task.addWidget(self.stop_btn, 0, 2, 3, 1)
        self.task_panel.hide()
        layout.addWidget(self.task_panel)
        self.processor = Processing(self)
        self.processor.update.connect(self.progress)
        self.processor.done.connect(self.finished)
        self.elapsed = C.QElapsedTimer()
        self.tick = C.QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self.update_clock)
        self.info = label("", "muted", True)
        self.info.setAlignment(C.Qt.AlignRight)
        layout.addWidget(self.info)
        self.login = button("ChatGPT controleren…", self.signin)
        self.login.setEnabled(False)
        settings_layout.addWidget(self.login)
        self.model_btn = button("Tekstmodel", self.model_details, "source")
        self.model_btn.setEnabled(False)
        settings_layout.addWidget(self.model_btn)
        settings_layout.addWidget(label("Audio blijft lokaal. Het transcript gaat naar ChatGPT.", "muted"))
        self.refresh_btn = button("Agenda vernieuwen", self.refresh)
        self.refresh_btn.setToolTip("Controleer de getoonde maand op nieuwe vergaderingen en opnamen")
        settings_layout.addWidget(self.refresh_btn)
        settings_layout.addWidget(button("Archiefmap", lambda: open_path(app.DATA)))
        settings_layout.addWidget(button("Uitleg", self.explain))
        self.timer = C.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(900000)
        self.refresh()
        self.submit(login_ok, self.set_login)
        self.setFocus()

    @C.Slot(object, object)
    def dispatch(self, callback, value):
        callback(value)

    def submit(self, fn, callback):
        self.pool.start(Job(self.events, fn, callback))

    def explain(self):
        W.QMessageBox.information(self.settings, "Over Raadsmap",
            "Blader met de pijlen door de kalender. Kies een vergaderdag en eventueel een tijdstip. "
            "‘Laatst verwerkt’ opent de laatste vergadering met drie pdf’s.\n\n"
            "Stoppen onderbreekt de actieve vergadering. Afgeronde documenten blijven staan. "
            "Een onvoltooide transcriptie begint bij hervatten opnieuw.\n\n"
            "Bij het starten vraagt Raadsmap het standaardmodel om een licht tekstmodel te kiezen. "
            "Klik in Instellingen op het tekstmodel voor de toelichting.\n\n"
            "Whisper zet de audio op deze Mac om in tekst. Voor de samenvatting en het verslag gaat "
            "het transcript via Codex naar je eigen ChatGPT-account. Je gebruikslimiet geldt. "
            "Controleer belangrijke feiten in de opname.\n\n"
            "De agenda en beschikbare opnamen worden elk kwartier bijgewerkt. "
            "Je start elke verwerking zelf.\n\n"
            f"Documenten staan per vergadernummer in {app.DATA}.")

    def model_details(self):
        if self.choice:
            dialog = W.QMessageBox(self.settings)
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

    def move_month(self, offset):
        self.show_month(C.QDate(self.month).addMonths(offset).toPython())

    def jump_latest(self):
        if self.latest_mid in self.entries:
            entry = self.entries[self.latest_mid]
            self.show_month(date.fromisoformat(entry["day"]).replace(day=1), self.latest_mid)
        elif self.latest_mid:
            open_path(folder(app.DATA, self.latest_mid))

    def show_month(self, month, mid=None):
        self.month = month
        self.selected = mid
        self.dossier.verticalScrollBar().setValue(0)
        self.refresh()

    def refresh(self):
        today = datetime.now(app.TZ).date()
        if self.month is None or (self.month == self.today.replace(day=1) and today != self.today):
            self.month = today.replace(day=1)
        self.today = today
        self.last = min(self.today, C.QDate(self.month).addMonths(1).toPython() - timedelta(days=1))
        self.loading = True
        self.refresh_btn.setText("Agenda ophalen…")
        self.refresh_btn.setEnabled(False)
        self.revision += 1
        revision = self.revision
        month, last = self.month, self.last
        self.draw()
        self.submit(lambda: list(app.calendar(last, month)),
                    lambda value: self.loaded(value, revision, month, last))

    def visible_entries(self):
        return sorted((e for e in self.entries.values()
                       if self.month.isoformat() <= e["day"] <= self.last.isoformat()),
                      key=lambda x: (x["day"], x["time"]), reverse=True)

    def loaded(self, result, revision, start, end):
        if revision != self.revision:
            return
        self.loading = False
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText("Agenda vernieuwen")
        if isinstance(result, Exception):
            self.refresh_btn.setText("Agenda opnieuw proberen")
            if not self.busy:
                self.info.setText("Agenda niet bereikbaar. Opgeslagen vergaderingen blijven beschikbaar.")
            self.draw()
            return
        if not self.busy:
            self.info.setText("Bijgewerkt om " + datetime.now().strftime("%H:%M"))
        for mid, entry in list(self.entries.items()):
            if start.isoformat() <= entry["day"] <= end.isoformat() and not pdfs(app.DATA, mid):
                self.entries.pop(mid)
        self.entries.update((e["mid"], e) for e in result)
        app.save(self.cache, json.dumps(list(self.entries.values())))
        for e in result:
            mid = e["mid"]
            if mid in self.pending or DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys():
                continue
            self.pending.add(mid)
            self.submit(lambda m=mid: bool(app.recording(m)[1]),
                        lambda available, m=mid: self.received(m, available))
        self.draw()

    def received(self, mid, available):
        self.pending.discard(mid)
        self.recorded[mid] = available if isinstance(available, bool) else None
        self.draw()

    def process(self, mid):
        if self.busy or self.signing_in or self.selecting:
            return
        if not self.signed_in:
            self.resume_mid = mid
            self.signin()
            return
        self.paused.discard(mid)
        self.busy = True
        self.active = mid
        entry = self.entries[mid]
        title = f"{fmt(date.fromisoformat(entry['day']))}   ·   {entry['title']}"
        self.task_title.setText(title)
        self.task_title.setToolTip(title)
        self.info.hide()
        self.task_panel.show()
        self.stop_btn.setText("■   Stoppen")
        self.stop_btn.setEnabled(True)
        self.elapsed.start()
        self.update_clock()
        self.tick.start()
        self.progress("Voorbereiden", "Verwerking starten", None)
        self.draw()
        model = self.choice.model if self.choice else None
        try:
            self.processor.start(mid, model)
        except OSError as exc:
            self.finished(exc)

    def update_clock(self):
        self.task_clock.setText(f"Verstreken  ·  {timedelta(seconds=self.elapsed.elapsed()//1000)}")

    def progress(self, stage, text, percent):
        suffix = "" if percent is None else f"    ·    {percent}%"
        self.task_text.setText(f"{stage}    ·    {text}{suffix}")
        self.task_bar.setRange(0, 0 if percent is None else 100)
        if percent is not None:
            self.task_bar.setValue(percent)

    def stop(self):
        if not self.busy:
            return
        self.stop_btn.setEnabled(False)
        self.stop_btn.setText("Stoppen…")
        self.processor.stop()

    def finished(self, result):
        mid = self.active
        self.active = None
        self.busy = False
        self.tick.stop()
        self.task_panel.hide()
        self.info.show()
        if result == "stopped" and not DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys():
            self.paused.add(mid)
            self.info.setText("Gestopt. Opgeslagen documenten blijven bewaard. Kies ‘Hervatten’ om verder te gaan.")
        elif isinstance(result, Exception):
            self.paused.add(mid)
            self.recorded[mid] = None
            reason = str(result) if isinstance(result, RuntimeError) else "Controleer de vrije schijfruimte."
            self.info.setText(f"{reason} Kies ‘Hervatten’ om het opnieuw te proberen.")
            self.submit(login_ok, self.set_login)
        elif DOCUMENTS.keys() <= pdfs(app.DATA, mid).keys():
            self.info.setText(f"Gereed  ·  De drie pdf’s staan in {folder(app.DATA, mid)}")
        else:
            self.recorded[mid] = False
            self.info.setText("Er is nog geen openbare opname beschikbaar.")
        try:
            app.save(self.pause_file, json.dumps(sorted(self.paused)))
        except OSError:
            self.info.setText("De onderbroken vergaderingen konden niet worden bewaard voor de volgende start.")
        self.draw()

    def pick(self, mid):
        self.selected = mid
        self.dossier.verticalScrollBar().setValue(0)
        self.draw()

    def update_latest(self):
        completed = []
        for directory in app.DATA.iterdir():
            if not directory.name.isdecimal() or not directory.is_dir():
                continue
            mid = int(directory.name)
            files = pdfs(app.DATA, mid)
            if DOCUMENTS.keys() <= files.keys():
                completed.append((max(path.stat().st_mtime_ns for path in files.values()), mid))
        self.processed = {mid for _, mid in completed}
        self.latest_mid = max(completed)[1] if completed else None
        self.latest.setVisible(bool(completed))
        if completed:
            entry = self.entries.get(self.latest_mid)
            title = str(self.latest_mid)
            if entry:
                day = date.fromisoformat(entry["day"])
                title = f"{calendar_label(entry)}, {day.day} {MONTHS[day.month-1][:3].lower()}"
            self.latest.setText("Laatst verwerkt  ·  " + self.latest.fontMetrics().elidedText(
                title, C.Qt.ElideRight, 290))

    def draw(self):
        self.update_latest()
        self.month_label.setText(MONTHS[self.month.month-1])
        self.year_label.setText(str(self.month.year))
        self.newer.setEnabled(self.month < self.today.replace(day=1))
        entries = self.visible_entries()
        by_day = defaultdict(list)
        for e in reversed(entries):
            by_day[date.fromisoformat(e["day"])].append(e)
        if not any(e["mid"] == self.selected for e in entries):
            self.selected = next((e["mid"] for e in entries if e["mid"] == self.latest_mid),
                                 entries[0]["mid"] if entries else None)
        weeks = calendar.Calendar().monthdatescalendar(self.month.year, self.month.month)
        for n in range(6):
            self.grid.setRowStretch(n+1, 1 if n < len(weeks) else 0)
            for col in range(7):
                cell = self.cells[n*7+col]
                if n >= len(weeks):
                    cell.hide()
                    continue
                day = weeks[n][col]
                meetings = by_day[day]
                cell.bind(day, meetings, day.month == self.month.month,
                          any(e["mid"] == self.selected for e in meetings), day == self.today,
                          any(e["mid"] in self.processed for e in meetings))
                cell.show()
        self.show_details(by_day)

    def show_details(self, by_day):
        if self.details.count():
            old = self.details.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        panel = W.QWidget()
        panel.setObjectName("body")
        self.details.addWidget(panel)
        layout = W.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setAlignment(C.Qt.AlignTop)
        mid = self.selected
        if mid is None:
            layout.addWidget(label("Agenda ophalen…" if self.loading else
                                   "Geen vergaderingen in deze maand.", "muted"))
            return
        entry = self.entries[mid]
        day = date.fromisoformat(entry["day"])
        if len(by_day[day]) > 1:
            slots = W.QVBoxLayout()
            slots.setSpacing(3)
            for item in by_day[day]:
                slot = button(item["time"] + "  " + calendar_label(item)[:20],
                              lambda m=item["mid"]: self.pick(m), "slot")
                slot.setCheckable(True)
                slot.setChecked(item["mid"] == mid)
                slot.setToolTip(item["title"])
                slots.addWidget(slot)
            layout.addLayout(slots)
            layout.addSpacing(12)
        files = pdfs(app.DATA, mid)
        state = status(files, self.recorded.get(mid))
        complete = state == "Verwerkt"
        if mid == self.active:
            state = "Bezig met verwerken…"
        elif not complete and mid in self.paused:
            state = "Onderbroken"
        elif mid in self.pending:
            state = "Opname controleren…"
        elif not complete and mid in self.recorded and self.recorded[mid] is None:
            state = "Opnieuw proberen"
        layout.addWidget(label(wrap_title(calendar_label(entry).upper()), "code", True))
        layout.addSpacing(10)
        title = heading(entry["title"], "meeting", 27)
        title.setToolTip(entry["title"])
        layout.addWidget(title)
        layout.addSpacing(14)
        layout.addWidget(label(f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month-1].lower()}  ·  {entry['time']}\u00a0uur", "muted", True))
        layout.addSpacing(6)
        if files:
            state += f"  ·  {len(files)} " + ("pdf" if len(files) == 1 else "pdf’s")
        layout.addWidget(label(("✓  " if complete else "") + state, "ready" if complete else "muted", True))
        layout.addSpacing(18)
        for key, path in files.items():
            b = button(DOCUMENTS[key], lambda p=path: open_path(p), "link")
            b.setIcon(svg_icon("M14 2H5v20h14V7l-5-5Zm0 0v5h5M8 11h8M8 15h8"))
            b.setToolTip(path.name)
            arrow = row(b)
            arrow.addStretch()
            arrow.addWidget(label("↗", "ready"))
            layout.addWidget(b)
        if mid != self.active and not complete and (self.recorded.get(mid) is not False or files):
            caption = "Hervatten" if mid in self.paused else ("Aanvullen" if files else "Verwerken")
            run = button(caption, lambda: self.process(mid), "primary")
            run.setEnabled(not (self.busy or self.signing_in or self.selecting or mid in self.pending))
            if self.selecting:
                run.setToolTip("Raadsmap kiest het tekstmodel…")
            layout.addWidget(run, 0, C.Qt.AlignLeft)
        layout.addSpacing(18)
        links = row()
        links.setSpacing(18)
        links.addWidget(button("Bron ↗", lambda: G.QDesktopServices.openUrl(
            C.QUrl(f"https://heemskerk.raadsinformatie.nl/vergadering/{mid}")), "source"))
        if folder(app.DATA, mid).is_dir():
            show = button("Open map", lambda: open_path(folder(app.DATA, mid)), "map")
            show.setIcon(svg_icon("M2 7V5a1 1 0 0 1 1-1h6l2 2h10a1 1 0 0 1 1 1v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7Zm0 2h20"))
            links.addWidget(show)
        links.addStretch()
        layout.addLayout(links)
        layout.addStretch()

    def closeEvent(self, event):
        if self.busy or self.signing_in:
            W.QMessageBox.information(self, "Raadsmap is bezig", "Kies eerst Stoppen of wacht tot de verwerking of aanmelding klaar is.")
            event.ignore()
        else:
            event.accept()


def selftest():
    """Controleer de meegeleverde onderdelen zonder login of ChatGPT-verbruik."""
    import platform
    from documents import render
    print(platform.machine(), flush=True)
    title = heading("November", "month", 46)
    if title.fontInfo().family() != heading_face()[0] or G.QPixmap(str(BRANDING / "pro-heemskerk.png")).isNull():
        raise RuntimeError("Lettertype of logo ontbreekt")
    print("Koppen:", title.fontInfo().family(), title.fontInfo().styleName(), flush=True)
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
    if sys.argv[1:2] == ["--verwerk"] and len(sys.argv) == 4:
        return worker(sys.argv[2:])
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
        migrate_archive(app.DATA)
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
