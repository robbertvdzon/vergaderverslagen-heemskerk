"""Controleer de laatste openbare Mac-release zonder account of gebruikersgegevens."""
from dataclasses import dataclass
import json
import re
import ssl
from urllib.request import Request, urlopen

import certifi
from identity import VERSION

REPO = "robbertvdzon/vergaderverslagen-heemskerk"
PACKAGE = "Vergaderverslagen-Heemskerk.pkg"


@dataclass(frozen=True)
class Release:
    version: str
    size: int

    @property
    def download(self):
        return f"https://github.com/{REPO}/releases/download/v{self.version}/{PACKAGE}"


def latest_release(data, installed=VERSION):
    tag = data["tag_name"]
    if data["draft"] or data["prerelease"]:
        return None
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Onbekend versienummer")
    version = tag[1:]
    if tuple(map(int, version.split("."))) <= tuple(map(int, installed.split("."))):
        return None
    for asset in data["assets"]:
        if asset["name"] == PACKAGE and asset["state"] == "uploaded" and asset["size"] > 0:
            release = Release(version, asset["size"])
            if asset["browser_download_url"] == release.download:
                return release
    raise ValueError("Installatiepakket ontbreekt")


def check(installed=VERSION):
    request = Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                      headers={"Accept": "application/vnd.github+json",
                               "User-Agent": "Vergaderverslagen-Heemskerk"})
    with urlopen(request, timeout=10, context=ssl.create_default_context(cafile=certifi.where())) as response:
        return latest_release(json.load(response), installed)
