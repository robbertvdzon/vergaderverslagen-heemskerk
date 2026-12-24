"""Verwerk openbare Heemskerkse vergaderingen, één opname tegelijk."""
import html
import json
import logging
import os
import re
import subprocess
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

DATA = Path(os.getenv("DATA", "data"))
START = date.fromisoformat(os.getenv("START_DATE", "2026-12-24"))
TZ = ZoneInfo("Europe/Amsterdam")
ORG = 2026  # NotuBiz-organisatienummer van Heemskerk
status = {"laatste_controle": None, "bezig": None, "fouten": 0}


def api(path):
    sep = "&" if "?" in path else "?"
    with urlopen(f"https://api.notubiz.nl/{path}{sep}format=json&version=1.10.0", timeout=40) as r:
        return json.load(r)


def public(event):
    a = event["@attributes"]
    return (event["organisation"] == ORG and a.get("permission_group") == "public"
            and a.get("confidential") == 0 and not a.get("canceled"))


def meetings(today):
    month = START.replace(day=1)
    while month <= today:
        result = api(f"events?organisation={ORG}&year={month.year}&month={month.month}")
        for event in result["events"].get("event") or []:
            if not public(event):
                continue
            d = date.fromisoformat(event["start_dates"]["start_date"]["@attributes"]["date"])
            if START <= d <= today:
                yield int(event["@attributes"]["id"]), d
        month = (month + timedelta(days=32)).replace(day=1)


def stream(video):
    host = video["httpstreamer"]
    name = video["httpstreamname"]
    if not re.fullmatch(r"https?://wowza\d+\.notubiz\.nl/nbvod/_definst_/?", host):
        raise ValueError("Onbekende mediaserver")
    if not re.fullmatch(r"Heemskerk/bestanden/[\w. -]+/playlist\.m3u8", name):
        raise ValueError("Onbekend mediapad")
    return host.replace("http:", "https:").rstrip("/") + "/" + name.replace(" ", "%20")


@lru_cache(maxsize=1)
def model():
    from faster_whisper import WhisperModel
    return WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=2)


def transcribe(url):
    audio = DATA / "opname.wav"
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-y",
                        "-protocol_whitelist", "https,tls,tcp,crypto", "-rw_timeout", "30000000",
                        "-i", url, "-vn", "-ar", "16000", "-ac", "1", str(audio)],
                       check=True, timeout=10800)
        segments, _ = model().transcribe(str(audio), language="nl", vad_filter=True, beam_size=2)
        lines = [(int(s.start), s.text.strip()) for s in segments if s.text.strip()]
        if not lines:
            raise ValueError("Geen spraak gevonden")
        return lines
    finally:
        audio.unlink(missing_ok=True)


def summary(lines):
    # Selecteer inhoudelijke zinnen uit verschillende delen van de vergadering.
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(t for _, t in lines))
    candidates = {}
    for sentence in sentences:
        if 45 <= len(sentence) <= 360:
            words = set(re.findall(r"\b[a-zà-ÿ]{6,}\b", sentence.lower()))
            words -= set("voorzitter hebben worden kunnen moeten willen dankuwel volgens eigenlijk gemeente".split())
            if words:
                candidates[sentence] = words
    if not candidates:
        return sentences[:3]
    counts = Counter(w for words in candidates.values() for w in words)
    items = list(candidates)
    size = (len(items) + 7) // 8
    def score(sentence):
        terms = candidates[sentence]
        bonus = 2 if re.search("besluit|aangenomen|verworpen|toezeg|stemming", sentence.lower()) else 1
        return bonus * sum(counts[w] for w in terms) / len(terms)**0.5
    return [max(items[i:i+size], key=score) for i in range(0, len(items), size)]


def process(mid, day):
    output = DATA / f"{mid}.json"
    if output.exists():
        return
    event = api(f"events/{mid}")["event"][0]
    if not public(event) or event["@attributes"]["id"] != mid:
        return
    media = event.get("media") or {}
    videos = media.get("video") or media.get("audio") or []
    if not videos:
        return
    parts = []
    for video in videos:
        parts.append(transcribe(stream(video)))
    result = dict(id=mid, datum=str(day), titel=event["title"],
                  samenvatting=summary([line for part in parts for line in part]),
                  transcript=parts)
    tmp = output.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False))
    tmp.replace(output)
    logging.info("Gereed %d", mid)


def worker():
    while True:
        errors = 0
        try:
            for mid, day in meetings(datetime.now(TZ).date()):
                status["bezig"] = mid
                try:
                    process(mid, day)
                except Exception:
                    errors += 1
                    logging.exception("Verwerking mislukt %d", mid)
                finally:
                    status["bezig"] = None
            status["laatste_controle"] = datetime.now(TZ).isoformat()
            logging.info("Controle klaar, fouten: %d", errors)
        except Exception:
            errors += 1
            logging.exception("Kalender ophalen mislukt")
        status["fouten"] = errors
        time.sleep(900)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            body = json.dumps(status)
            mime = "application/json"
        elif self.path == "/":
            mime = "text/html"
            body = '<meta charset="utf-8"><h1>Vergaderingen Heemskerk</h1>'
            body += '<p>Automatische transcripties en kernzinnen. Controleer de opname.</p>'
            for path in sorted(DATA.glob("[0-9]*.json"), key=os.path.getmtime, reverse=True):
                item = json.loads(path.read_text())
                body += f'<p><a href="/{path.stem}">{item["datum"]} · {html.escape(item["titel"])}</a></p>'
            if not list(DATA.glob("[0-9]*.json")):
                body += "<p>Nog geen vergaderingen verwerkt.</p>"
        elif re.fullmatch(r"/[0-9]+", self.path) and (file := DATA / (self.path[1:] + ".json")).exists():
            item = json.loads(file.read_text())
            mime = "text/html"
            body = f'<meta charset="utf-8"><h1>{html.escape(item["titel"])} · {item["datum"]}</h1>'
            body += f'<a href="https://heemskerk.raadsinformatie.nl/vergadering/{item["id"]}">Bron</a>'
            body += "<h2>Automatische samenvatting in kernzinnen</h2>"
            body += "".join(f"<p>{html.escape(t)}</p>" for t in item["samenvatting"])
            for i, part in enumerate(item["transcript"], 1):
                body += f"<h2>Transcript deel {i}</h2>"
                body += "".join(f"<p>[{timedelta(seconds=s)}] {html.escape(t)}</p>" for s, t in part)
        else:
            return self.send_error(404)
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    DATA.mkdir(exist_ok=True)
    threading.Thread(target=worker, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
