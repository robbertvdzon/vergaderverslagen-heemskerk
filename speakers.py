"""Koppel de tijdcodes van de openbare sprekersindex aan de opname."""
from bisect import bisect_right
from collections import defaultdict
import math
import re
from difflib import SequenceMatcher

UNKNOWN = "Spreker onbekend"


def items(value):
    return value if isinstance(value, list) else [value] if isinstance(value, dict) else []


def markers(node):
    if isinstance(node, dict):
        for key, child in node.items():
            if key == "speaker_index":
                for entry in items(child):
                    yield entry.get("@attributes", {})
            else:
                yield from markers(child)
    elif isinstance(node, list):
        for child in node:
            yield from markers(child)


def roster(event):
    people = {}
    for person in items((event.get("speakers") or {}).get("speaker")):
        sid = person.get("@attributes", {}).get("id")
        name = " ".join((person.get(k) or "").strip() for k in
                        ("firstname", "lastname_prefix", "lastname"))
        name = " ".join(name.split()) if person.get("lastname") else person.get("name")
        if not name or sid is None:
            continue
        role = (person.get("function") or "").strip()
        party = (person.get("party") or {}).get("name")
        if role.lower() in {"voorzitter", "commissievoorzitter", "raadsvoorzitter", "burgemeester",
                             "wethouder", "griffier", "commissiegriffier"} or party in (None, "", "Geen partij"):
            party = role
        people[str(sid)] = (name, name + (f" — {party}" if party else ""))
    return people


NAME = re.compile(r"\b([A-ZÀ-Þ][\w’-]+|meneer|mevrouw|de heer) ((?:(?:van|der|de|den|ten) )*[A-ZÀ-Þ][\w’-]+)\b")


def spelling(match, names):
    # Corrigeer alleen een bijna gelijke achternaam met voornaam of aanspreektitel.
    first, surname = match.groups()
    if len(surname) < 6:
        return match[0]
    options = {last for given, _, last in names if
               (first == given or first.lower() in {"meneer", "mevrouw", "de heer"})
               and SequenceMatcher(None, surname.casefold(), last.casefold()).ratio() >= 0.88}
    if len(options) != 1:
        return match[0]
    last = options.pop()
    if surname[0].isupper():
        last = last[0].upper() + last[1:]
    return first + " " + last


class Timeline:
    def __init__(self, event, duration, single=True):
        people = roster(event)
        self.names = [name.partition(" ") for name, _ in people.values()]
        self.hints = ", ".join(dict.fromkeys(name for name, _ in people.values()))[:480]
        turns = defaultdict(set)
        if single:
            for marker in markers(event.get("agenda")):
                try:
                    t = float(marker["start_time"])
                except (KeyError, ValueError, TypeError):
                    continue
                if t < 0:
                    t += round(duration)
                if math.isfinite(t) and 0 <= t < duration:
                    turns[t].add(str(marker.get("speaker_id")))
        self.times, self.labels = [], []
        for t, ids in sorted(turns.items()):
            label = people.get(next(iter(ids)), ("", UNKNOWN))[1] if len(ids) == 1 else UNKNOWN
            if not self.labels or self.labels[-1] != label:
                self.times.append(t)
                self.labels.append(label)
        self.previous = None

    def segment(self, start, end, text, words=()):
        """Behoud de tekst. Splits alleen met echte woordtijden op een sprekersgrens."""
        if not text.strip():
            return []
        # De eerste markering valt soms iets ná de openingswoorden.
        if (self.previous is None and self.times and 0 < self.times[0] - start <= 8
                and self.times[0] <= end and "voorzitter" in self.labels[0].lower()):
            self.times[0] = start
        left = bisect_right(self.times, start)
        right = bisect_right(self.times, max(start, end - 0.001))
        if left == right:
            return [self.line(start, text, left)]
        words = list(words)
        if not words or ''.join(text.split()) != ''.join(''.join(w.split()) for _, w in words):
            return [self.line(start, text, 0)]
        result = []
        group, part, since = None, "", start
        for stamp, word in words:
            index = bisect_right(self.times, stamp)
            if index != group:
                if part.strip():
                    result.append(self.line(since, part, group))
                group, part, since = index, "", stamp
            part += word
        if part.strip():
            result.append(self.line(since, part, group))
        return result

    def line(self, stamp, text, index):
        name = self.labels[index-1] if index else UNKNOWN
        prefix = f"**{name}** " if name != self.previous else ""
        self.previous = name
        text = NAME.sub(lambda m: spelling(m, self.names), text.strip())
        return int(stamp), prefix + text


def annotate(text, timeline):
    """Verrijk een bestaand transcript zonder de woorden opnieuw te genereren."""
    rows = text.splitlines()
    stamps = []
    for i, line in enumerate(rows):
        if match := re.match(r"^\[(\d+):(\d\d):(\d\d)\] (.*)", line):
            h, m, s = map(int, match.groups()[:3])
            stamps.append((i, h*3600 + m*60 + s, match[4]))
    for index, (i, start, words) in enumerate(stamps):
        end = stamps[index+1][1] if index+1 < len(stamps) else start
        label = timeline.segment(start, end, words)
        if label:
            rows[i] = rows[i].split("] ", 1)[0] + "] " + label[0][1]
    if stamps:
        rows.insert(2, "Namen volgens de openbare sprekersindex. Controleer wisselingen en citaten in de opname.")
    return "\n".join(rows)
