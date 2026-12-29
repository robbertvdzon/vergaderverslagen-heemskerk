"""Optionele OpenRouter-transcriptie. Alleen de Mac-sleutelhanger bewaart de sleutel."""
import base64
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
import secrets
import ssl
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, Request
import wave

import certifi
from identity import APP_NAME

MODEL = "openai/whisper-large-v3-turbo"
ORIGIN = "https://openrouter.ai"
ACCOUNT = "OpenRouter"
CHUNK = 600


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, payload=None, key=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "X-Title": APP_NAME}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = Request(ORIGIN + "/api/v1/" + path, data=data, headers=headers)
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with build_opener(HTTPSHandler(context=context), NoRedirect()).open(
                req, timeout=100 if key else 20) as response:
            return json.load(response)
    except HTTPError as exc:
        msg = {401: "Koppel OpenRouter opnieuw via Instellingen.",
               402: "Onvoldoende tegoed bij OpenRouter.",
               429: "OpenRouter is tijdelijk te druk."}.get(exc.code, "OpenRouter kon de aanvraag niet verwerken.")
        raise RuntimeError(msg) from None
    except (OSError, ValueError):
        raise RuntimeError("Geen geldig antwoord van OpenRouter.") from None


def keychain():
    from keyring.backends.macOS import Keyring
    return Keyring()


def disconnect():
    vault = keychain()
    if vault.get_password(APP_NAME, ACCOUNT):
        vault.delete_password(APP_NAME, ACCOUNT)


class Callback(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        pass  # De tijdelijke code staat in de URL.

    def do_GET(self):
        target = urlsplit(self.path)
        code = parse_qs(target.query).get("code", [""])[0]
        if (self.headers.get("Host") != self.server.host or target.path != self.server.path
                or not code):
            self.send_error(400)
            return
        self.server.code = code
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(f"Je kunt dit venster sluiten. Controleer de koppeling in {APP_NAME}.".encode())


class Login(HTTPServer):
    timeout = 0.3
    code = None
    cancelled = False

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Callback)
        self.host = f"localhost:{self.server_port}"
        self.path = "/callback/" + secrets.token_urlsafe(24)
        self.verifier = secrets.token_urlsafe(32)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode()).digest()).decode()
        self.url = ORIGIN + "/auth?" + urlencode(dict(
            callback_url="http://" + self.host + self.path, key_label=APP_NAME,
            code_challenge=challenge.rstrip("="), code_challenge_method="S256"))

    def finish(self):
        with self:
            deadline = time.monotonic() + 300
            while not self.code and not self.cancelled and time.monotonic() < deadline:
                self.handle_request()
        if self.cancelled:
            return False
        if not self.code:
            raise RuntimeError("De aanmelding is verlopen.")
        result = request("auth/keys", dict(code=self.code, code_verifier=self.verifier,
                                           code_challenge_method="S256"))
        if not result.get("key"):
            raise RuntimeError("Koppelen met OpenRouter is mislukt.")
        if self.cancelled:
            return False
        keychain().set_password(APP_NAME, ACCOUNT, result["key"])
        return True


def quote(seconds):
    endpoints = request("models/" + MODEL + "/endpoints")["data"]["endpoints"]
    prices = [float(p["pricing"]["prompt"]) for p in endpoints]
    if not prices or not all(math.isfinite(p) and p > 0 for p in prices):
        raise ValueError("Geen tarief beschikbaar")
    return [math.ceil(seconds), min(prices)*seconds, max(prices)*seconds]


def encode(ffmpeg, audio, offset):
    return subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-ss", str(offset),
                           "-i", str(audio), "-t", str(CHUNK), "-vn", "-ac", "1",
                           "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"],
                          capture_output=True, check=True, timeout=120).stdout


def upload(ffmpeg, audio, offset, hints, key):
    mp3 = encode(ffmpeg, audio, offset)
    payload = dict(model=MODEL, language="nl", temperature=0, response_format="verbose_json",
                   timestamp_granularities=["word", "segment"],
                   input_audio=dict(data=base64.b64encode(mp3).decode(), format="mp3"))
    if hints:
        payload["provider"] = {"options": {"groq": {"prompt": "Heemskerk, " + hints}}}
    return request("audio/transcriptions", payload, key)


def lines(info, offset, timeline):
    words = info.get("words") or []
    segments = info.get("segments") or []
    if not segments and words:
        # Sommige aanbieders geven alleen woordtijden.
        segments = [dict(start=batch[0]["start"], end=batch[-1]["end"],
                         text=" ".join(w["word"].strip() for w in batch))
                    for i in range(0, len(words), 24) if (batch := words[i:i+24])]
    if not segments and info.get("text", "").strip():
        raise RuntimeError("De online transcriptie mist tijdcodes.")
    result = []
    for seg in segments:
        start, end = float(seg["start"]), float(seg["end"])
        timed = [(offset + w["start"], " " + w["word"].strip())
                 for w in (seg.get("words") or words) if start <= w["start"] < end]
        result.extend(timeline.segment(offset+start, offset+end, seg["text"], timed))
    return result


def total(directory):
    values = []
    for path in directory.glob("online-*.json"):
        try:
            values.append(json.loads(path.read_text())["cost"])
        except (OSError, ValueError, KeyError):
            return "OpenRouter · kosten onbekend"
    if not values:
        return ""
    amount = sum(v for v in values if v is not None)
    if None in values:
        return f"OpenRouter · minimaal $ {amount:.5f}" if amount else "OpenRouter · kosten onbekend"
    return f"OpenRouter · $ {amount:.5f}".replace(".", ",")


def parts(directory, audio):
    with wave.open(str(audio)) as f:
        seconds = f.getnframes() / f.getframerate()
    with audio.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return [(audio, offset, min(seconds-offset, CHUNK), directory / f"online-{digest}-{offset}.json")
            for offset in range(0, math.ceil(seconds), CHUNK)]


def transcribe(batches, ffmpeg, confirm, progress):
    pending = [(audio, offset, duration, path, timeline.hints)
               for chunks, timeline in batches for audio, offset, duration, path in chunks
               if not path.exists()]
    if pending:
        try:
            offer = quote(sum(part[2] for part in pending))
        except (RuntimeError, ValueError, TypeError, KeyError):
            offer = None
        if not confirm(offer):
            return None
        if not offer:
            raise RuntimeError("Kosten onbekend. Kies lokale transcriptie.")
        try:
            key = keychain().get_password(APP_NAME, ACCOUNT)
        except Exception:
            key = None
        if not key:
            raise RuntimeError("Koppel OpenRouter opnieuw via Instellingen.")
        run_uploads(pending, ffmpeg, key, progress)
    result = []
    for chunks, timeline in batches:
        transcript = []
        for _, offset, _, path in chunks:
            transcript.extend(lines(json.loads(path.read_text()), offset, timeline))
        if not transcript:
            raise RuntimeError("Geen spraak gevonden in de online transcriptie.")
        result.append(transcript)
    return result


def run_uploads(pending, ffmpeg, key, progress):
    # Bewaar reeds betaalde delen, ook als een andere aanvraag mislukt.
    tasks, error, done = {}, None, 0
    queue = iter(pending)
    progress("OpenRouter", f"0 van {len(pending)} delen", 0)
    with ThreadPoolExecutor(max_workers=3) as pool:
        while True:
            while not error and len(tasks) < 3 and (part := next(queue, None)):
                audio, offset, _, path, hints = part
                tasks[pool.submit(upload, ffmpeg, audio, offset, hints, key)] = path
            if not tasks:
                break
            for future in wait(tasks, return_when=FIRST_COMPLETED)[0]:
                path = tasks.pop(future)
                try:
                    info = future.result()
                    if "error" in info or "text" not in info:
                        raise RuntimeError("OpenRouter gaf geen transcript terug.")
                    cost = (info.get("usage") or {}).get("cost")
                    info["cost"] = float(cost) if cost is not None else None
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps(info, ensure_ascii=False))
                    tmp.replace(path)
                    done += 1
                    progress("OpenRouter", f"{done} van {len(pending)} delen", 100*done//len(pending))
                except Exception as exc:
                    error = exc if isinstance(exc, RuntimeError) else RuntimeError("Online transcriptie mislukt.")
    if error:
        raise error
