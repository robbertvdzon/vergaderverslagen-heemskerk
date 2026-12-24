"""Verzamel uitsluitend publieke platformbestanden voor de distributie."""
from pathlib import Path
import base64
import hashlib
import json
import shutil
import tarfile
import urllib.request

dest = Path("build/tools")
dest.mkdir(exist_ok=True, parents=True)
for cpu, arch in (("x64", "x86_64"), ("arm64", "arm64")):
    with urllib.request.urlopen(f"https://registry.npmjs.org/@openai%2fcodex/0.164.0-darwin-{cpu}") as r:
        dist = json.load(r)["dist"]
    archive = dest / f"codex-{arch}.tgz"
    if not archive.exists():
        urllib.request.urlretrieve(dist["tarball"], archive)
    digest = hashlib.file_digest(archive.open("rb"), "sha512").digest()
    assert dist["integrity"] == "sha512-" + base64.b64encode(digest).decode()
    with tarfile.open(archive) as tar:
        for member in tar:
            if member.isfile() and member.name.endswith("/codex"):
                out = dest / f"codex-{arch}"
                with out.open("wb") as w:
                    shutil.copyfileobj(tar.extractfile(member), w)
                out.chmod(0o755)
                print(out, member.name)
