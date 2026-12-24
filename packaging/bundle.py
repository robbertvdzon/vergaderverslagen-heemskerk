"""Maak één universele app. Neem geen ontwikkelmap, logins of vergaderingen mee."""
import importlib.metadata
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from identity import APP_NAME, VERSION

stage = Path(tempfile.mkdtemp(dir='build', prefix='schijf-'))
app = stage / f'{APP_NAME}.app'
mac = app / 'Contents/MacOS'
res = app / 'Contents/Resources'
mac.mkdir(parents=True)
res.mkdir()
for arch in ('arm64','x86_64'):
    shutil.copytree(Path('build')/arch/'dist'/APP_NAME, res/arch, symlinks=True)
shutil.copytree('build/whisper-small', res/'whisper-small')
shutil.copy('build/AppIcon.icns',res)
plist = dict(CFBundleName=APP_NAME, CFBundleDisplayName=APP_NAME,
             CFBundleExecutable=APP_NAME, CFBundleIconFile='AppIcon.icns',
             CFBundleIdentifier='nl.vdzon.raadsmap', CFBundleShortVersionString=VERSION,
             CFBundleVersion='10', CFBundlePackageType='APPL', NSHighResolutionCapable=True,
             LSMinimumSystemVersionByArchitecture={'x86_64':'13.4','arm64':'14.0'})
(app/'Contents/Info.plist').write_bytes(plistlib.dumps(plist))
subprocess.run(['clang','-Os','-arch','arm64','-arch','x86_64','-mmacosx-version-min=13.0',
                f'-DAPP_NAME="{APP_NAME}"', 'packaging/launcher.c','-o',str(mac/APP_NAME)],check=True)
licenses=res/'Licenses'
licenses.mkdir()
shutil.copyfile("branding/OFL.txt", licenses/"RobotoCondensed-OFL.txt")
for base in ['.venv','.build-env']:
    for dist in importlib.metadata.distributions(path=[base+'/lib/python3.12/site-packages']):
        for item in dist.files or []:
            if '.dist-info/' not in str(item) or not item.name.upper().startswith(('COPYING','LICENSE','NOTICE')):
                continue
            path=dist.locate_file(item)
            if path.is_file():
                shutil.copyfile(path, licenses/(dist.name+'-'+dist.version+'-'+item.name))
shutil.copy('packaging/NOTICE.txt', licenses)
for file in Path('build/tools').glob('*.txt'):
    shutil.copy(file, licenses)
(stage/'Programma’s').symlink_to('/Applications')
shutil.copy('packaging/Lees mij.txt',stage)
subprocess.run(['codesign','--force','--sign','-',str(app)],check=True)
subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
Path('build/stage').write_text(str(stage))
print(stage)
