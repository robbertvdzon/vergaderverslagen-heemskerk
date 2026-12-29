"""Verpak alleen de geteste app in een macOS-installatiepakket zonder scripts."""
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from identity import APP_NAME, VERSION


def run(*args):
    subprocess.run(args, check=True)


def build():
    source = Path(Path("build/stage").read_text().strip()) / f"{APP_NAME}.app"
    info = plistlib.loads((source / "Contents/Info.plist").read_bytes())
    if info["CFBundleShortVersionString"] != VERSION or info["CFBundleName"] != APP_NAME:
        raise ValueError("Bouw eerst de app voor de huidige versie.")
    run("codesign", "--verify", "--deep", "--strict", source)
    identifier = info["CFBundleIdentifier"] + ".pkg"
    output = Path("dist") / (APP_NAME.replace(" ", "-") + ".pkg")
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="build") as tmp:
        work = Path(tmp)
        root = work / "root"
        root.mkdir()
        run("ditto", source, root / source.name)
        components = work / "components.plist"
        components.write_bytes(plistlib.dumps([{
            "RootRelativeBundlePath": source.name,
            "BundleIsRelocatable": False,
            "BundleIsVersionChecked": True,
            "BundleHasStrictIdentifier": True,
            "BundleOverwriteAction": "upgrade",
        }]))
        run("pkgbuild", "--root", root, "--component-plist", components,
            "--install-location", "/Applications", "--identifier", identifier,
            "--version", VERSION, work / "app.pkg")

        resources = work / "resources"
        resources.mkdir()
        (resources / "welkom.txt").write_text(
            f"{APP_NAME} {VERSION}\n\n"
            "Dit installatieprogramma plaatst de app in Programma’s. Sluit een eventueel "
            "geopende versie voordat je doorgaat. Je bestaande pdf’s blijven bewaard.\n\n"
            "Je hebt minstens 5 GB vrije ruimte nodig en een internetverbinding voor "
            "de agenda, opnamen en ChatGPT.\n\n"
            "Intel vereist macOS 13.4 of hoger. Apple Silicon vereist macOS 14 of hoger.\n\n"
            "Whisper werkt standaard lokaal. Optioneel kun je per vergadering betaalde online "
            "transcriptie via OpenRouter kiezen. Voor de samenvatting en het PRO-verslag "
            "gaat de transcripttekst naar ChatGPT.", encoding="utf-8")
        (resources / "klaar.txt").write_text(
            f"Open {APP_NAME} in Programma’s.\n\n"
            "Kies een vergadering met een opname en klik op ‘Verwerken’. "
            "Log zo nodig in met je eigen ChatGPT-account met Codex-toegang.\n\n"
            "De app maakt de mappen zelf aan. Via ‘Open map’ vind je na het verwerken "
            "de drie pdf’s van de vergadering.", encoding="utf-8")
        distribution = work / "Distribution.xml"
        distribution.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>{escape(APP_NAME)}</title>
  <options customize="never" require-scripts="false" hostArchitectures="arm64,x86_64"/>
  <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
  <volume-check><allowed-os-versions><os-version min="13.4"/></allowed-os-versions></volume-check>
  <welcome file="welkom.txt" mime-type="text/plain"/>
  <conclusion file="klaar.txt" mime-type="text/plain"/>
  <choices-outline><line choice="app"/></choices-outline>
  <choice id="app" visible="false" title="{escape(APP_NAME)}"><pkg-ref id="{identifier}"/></choice>
  <pkg-ref id="{identifier}" version="{VERSION}" onConclusion="none">#app.pkg</pkg-ref>
</installer-gui-script>
""", encoding="utf-8")
        package = work / output.name
        run("productbuild", "--distribution", distribution, "--resources", resources,
            "--package-path", work, package)
        package.replace(output)
    print(output)


if __name__ == "__main__":
    build()
