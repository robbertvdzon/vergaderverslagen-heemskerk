"""Vraag de Codex-catalogus op en laat het standaardmodel één tekstmodel kiezen."""
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from threading import Timer

from identity import SLUG, VERSION


@dataclass(frozen=True)
class Choice:
    model: str | None
    reason: str
    available: tuple[str, ...] = ()
    default: str | None = None


def catalog(cli, env):
    models = {}
    default = None
    with tempfile.TemporaryDirectory() as work, subprocess.Popen(
            [cli, "app-server"], cwd=work, env=env, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = Timer(15, proc.kill)
        timer.start()
        try:
            def request(method, params, number=None):
                message = dict(method=method, params=params)
                if number is not None:
                    message["id"] = number
                print(json.dumps(message), file=proc.stdin, flush=True)
                if number is None:
                    return
                for line in proc.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == number:
                        return reply["result"]
                raise RuntimeError("Geen antwoord van Codex")

            request("initialize", {"clientInfo": {"name": SLUG, "version": VERSION}}, 1)
            request("initialized", {})
            cursor = None
            for number in range(2, 22):
                page = request("model/list", {"cursor": cursor, "includeHidden": False}, number)
                for item in page["data"]:
                    name = item["model"]
                    if (item.get("hidden") or "text" not in item.get("inputModalities", ["text"])
                            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,99}", name)):
                        continue
                    models[name] = item["description"][:300]
                    if item.get("isDefault"):
                        default = name
                cursor = page.get("nextCursor")
                if not cursor:
                    break
        finally:
            timer.cancel()
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
    return models, default


def choose(cli, env, ask):
    models, default = catalog(cli, env)
    available = tuple(models)
    if not available:
        return Choice(None, "Geen tekstmodellen gevonden. Codex kiest het standaardmodel.")
    if len(available) == 1:
        return Choice(available[0], "Dit is het enige beschikbare tekstmodel.", available, default)
    prompt = """Kies uit de bijgevoegde Codex-catalogus één model voor Nederlandse raadsverslagen.
Het maakt werknotities, korte samenvattingen en uitgebreide verslagen uit transcriptdelen
van maximaal 90.000 tekens. Behoud citaten, fracties, argumenten, besluiten en tijdcodes.
Kies bij voorkeur een licht, snel en betaalbaar model dat deze teksttaken aankan.
Vermijd verouderde modellen als er een passend actueel alternatief is.
Gebruik geen tools. Geef alleen JSON met 'model' (exacte sleutel uit de lijst) en
'reason' (één korte Nederlandse zin op basis van de beschrijvingen). Catalogus:
""" + json.dumps(models, ensure_ascii=False)
    try:
        answer = json.loads(ask(prompt, model=default, timeout=40))
        name, reason = answer["model"], answer["reason"]
        if name in models and isinstance(reason, str) and reason.strip():
            return Choice(name, reason.strip()[:300], available, default)
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, subprocess.SubprocessError):
        pass
    return Choice(default, "Geen geldig advies ontvangen. Het standaardmodel wordt gebruikt.",
                  available, default)
