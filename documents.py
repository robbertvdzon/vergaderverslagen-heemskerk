"""Lokale mappen en doorzoekbare PDF's voor de drie documenten."""
import html
import re
import shutil
from pathlib import Path

from identity import APP_NAME

DOCUMENTS = {"samenvatting": "Samenvatting", "transcript": "Transcript", "verslag-PRO": "Verslag PRO"}
SOURCES = {"samenvatting": "md", "verslag-PRO": "md", "transcript": "txt"}


def folder(root, mid):
    return root / str(int(mid))


def work_folder(root, mid):
    # Keep recoverable source files out of the shareable PDF archive.
    if root != Path.home() / "Gemeentevergaderingen":
        return folder(root / ".werk", mid)
    support = Path.home() / "Library/Application Support"
    # Continue using the old directory on upgrades, including paused recordings.
    legacy = support / "Raadsmap" / "Werkbestanden"
    base = legacy if legacy.is_dir() else support / APP_NAME / "Werkbestanden"
    return folder(base, mid)


def migrate(root, mid):
    directory = folder(root, mid)
    work = work_folder(root, mid)
    if not directory.is_dir() or directory.is_symlink():
        return
    names = [f"{mid}-{name}.{ext}" for name, ext in SOURCES.items()]
    names.extend([f"{mid}-verslag.md", f"{mid}-verslag.pdf"])
    for name in names:
        source = directory / name
        if not source.is_file() or source.is_symlink():
            continue
        work.mkdir(parents=True, exist_ok=True)
        dest = work / name
        index = 0
        while dest.exists() or dest.is_symlink():
            index += 1
            dest = work / f"bewaard-{index}-{name}"
        shutil.move(source, dest)


def migrate_archive(root):
    for directory in root.iterdir():
        if directory.name.isdecimal() and directory.name == str(int(directory.name)):
            migrate(root, int(directory.name))


def pdfs(root, mid):
    directory = folder(root, mid)
    return {name: path for name in DOCUMENTS
            if (path := directory / f"{mid}-{name}.pdf").is_file()
            and path.stat().st_size > 0}


def import_previous(source, root):
    """Kopieer uitsluitend de herkende documenten. Laat de originelen staan."""
    if not source.is_dir():
        return
    for path in source.iterdir():
        match = re.fullmatch(r"(\d+)-(?:transcript|samenvatting|verslag(?:-PRO)?)\.(?:txt|md|pdf)", path.name)
        if not match or path.is_symlink() or not path.is_file():
            continue
        mid = int(match[1])
        is_output = path.name in {f"{mid}-{name}.pdf" for name in DOCUMENTS}
        dest = (folder(root, mid) if is_output else work_folder(root, mid)) / path.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            tmp = dest.with_suffix(dest.suffix + ".import")
            shutil.copy2(path, tmp)
            tmp.replace(dest)


def render(source, label, mid, target=None):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer

    target = target or source.with_suffix(".pdf")
    tmp = source.with_suffix(".pdf.tmp")
    width, height = A4
    navy, teal = "#143448", "#00695F"
    lines = source.read_text(encoding="utf-8").splitlines()
    title = lines[0].lstrip("# ")
    url = f"https://heemskerk.raadsinformatie.nl/vergadering/{mid}"

    def frame(c, doc):
        c.saveState()
        c.setFillColor(HexColor(teal))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(43, height-36, "HEEMSKERK    /    " + label.upper())
        c.drawRightString(width-43, height-36, f"VERGADERING  {mid}")
        c.setStrokeColor(HexColor("#BDD4D1"))
        for y in (height-49, 45):
            c.line(43, y, width-43, y)
        c.setFont("Helvetica", 9)
        c.drawString(43, 28, "Automatisch opgesteld  ·  Geen officiële notulen")
        c.drawString(315, 28, "Opname en agenda")
        c.linkURL(url, (310, 22, 415, 42))
        c.drawRightString(width-43, 28, str(doc.page))
        c.restoreState()

    def paragraph(text, size=10.6, bold=False, color=navy, gap=6, heading=False):
        safe = html.escape(text)
        safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
        safe = re.sub(r"\*([^*]+)\*", r"<i>\1</i>", safe)
        style = ParagraphStyle("tekst", fontName="Helvetica-Bold" if bold else "Helvetica",
                               fontSize=size, leading=size*1.35, textColor=HexColor(color),
                               spaceAfter=gap, spaceBefore=7 if heading else 0,
                               keepWithNext=heading, allowOrphans=0, allowWidows=0)
        return Paragraph(safe, style)

    story = [paragraph(title, 17, True, gap=14)]
    rows = []

    def flush():
        if not rows:
            return
        cols = max(map(len, rows))
        table = Table(rows, colWidths=[(width-102)/cols]*cols, repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HexColor(navy)),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                                    [HexColor("#EDF6F4"), HexColor("#F6F8FA")]),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.extend([table, Spacer(1, 10)])
        rows.clear()

    for line in lines[1:]:
        line = line.strip()
        if line.startswith("|"):
            if not re.fullmatch(r"[- |:]+", line):
                rows.append([paragraph(x.strip(), 9.5, not rows, navy if rows else "#FFFFFF", 0)
                             for x in line.strip("|").split("|")])
            continue
        flush()
        if not line or line == url or line.startswith("[Opname en agenda]") or line == "---":
            continue
        match = re.match(r"^(\[\d+:\d\d:\d\d\])\s+(.*)", line)
        if match and source.suffix == ".txt":
            speaker = re.match(r"^\*\*(.+?)\*\* (.*)$", match[2])
            if speaker:
                content = [paragraph(speaker[1], 10.4, True, teal, 2),
                           paragraph(speaker[2], 10.4, gap=0)]
            else:
                content = paragraph(match[2], 10.4, gap=0)
            story.append(Table([[paragraph(match[1], 9, True, teal, 0), content]], colWidths=[65, width-160],
                               style=[("VALIGN", (0, 0), (-1, -1), "TOP"),
                                      ("TOPPADDING", (0, 0), (-1, -1), 2),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 2)], splitInRow=1))
        elif line.startswith("#") or re.fullmatch(r"Deel \d+", line):
            story.append(paragraph(line.lstrip("# "), 13, True, teal, heading=True))
        else:
            story.append(paragraph(re.sub(r"^[-*] ", "•  ", line).removeprefix("> ")))
    flush()
    doc = SimpleDocTemplate(str(tmp), pagesize=A4, topMargin=58, bottomMargin=54,
                            leftMargin=43, rightMargin=43, title=title, author=APP_NAME)
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    tmp.replace(target)
    return target


def complete_pdfs(root, mid):
    directory = work_folder(root, mid)
    created = False
    for name, ext in SOURCES.items():
        source = directory / f"{mid}-{name}.{ext}"
        if source.is_file() and source.stat().st_size:
            pdf = folder(root, mid) / source.with_suffix(".pdf").name
            if not pdf.exists() or not pdf.stat().st_size or pdf.stat().st_mtime < source.stat().st_mtime:
                pdf.parent.mkdir(parents=True, exist_ok=True)
                render(source, DOCUMENTS[name], mid, pdf)
                created = True
    return created


SOCIAL = "## Voor sociale media"


def extract_post(text):
    before, sep, post = text.partition("\n" + SOCIAL + "\n")
    if not sep or not before.strip() or not post.strip() or re.search(r"^#{1,6}\s", post, re.M):
        return ""
    return post.strip()


def social_post(root, mid):
    try:
        return extract_post((work_folder(root, mid) / f"{mid}-samenvatting.md").read_text())
    except (OSError, UnicodeError):
        return ""
