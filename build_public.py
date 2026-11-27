# SPDX-License-Identifier: GPL-3.0-only
"""Allowlisted portable release; no device or user-state access."""
from pathlib import Path
import sys,shutil,json,hashlib,zipfile
ROOT=Path(__file__).resolve().parent;VERSION='0.3.0'
MODULES=('voice_studio.pyw','voice_studio_v2.pyw','voice_catalog.py','catalog_transport.py','catalog_worker.py','voice_import.py','voice_migration.py','public_setup.py','device_lease.py','state_store.py','resource_flash_transport.py','bounded_prompt_transport.py','scoped_probe_transport.py','usb_readonly.py','race_queries.py','prompt_flash_plan.py','prepare_prompt_patch.py','rofs_assets.py','mp3_profile.py')
DOCS=('README.md','README.en.md','LICENSE','THIRD_PARTY_NOTICES.md','docs/USAGE.md')
def source_files():
    files=[ROOT/'App'/name for name in MODULES]+[ROOT/name for name in DOCS]
    meta=json.loads((ROOT/'App'/'Voices'/'prompts.json').read_text(encoding='utf-8'))
    files+=[ROOT/'App'/'Voices'/(c['key']+'.mp3') for c in meta['clips']]
    files+=[ROOT/'App'/'Voices'/n for n in ('prompts.json','LICENSE-Mei.txt','README.txt','MIC-BEEPS.txt')]
    return files
def main():
    out=ROOT/'dist';dest=out/f'Stealth-Pro-II-Voice-Studio-Public-v{VERSION}';dest.mkdir(parents=True,exist_ok=True)
    entries=[]
    for source in source_files():
        target=dest/source.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target);entries.append(target)
    runtime=dest/'Runtime';runtime.mkdir(exist_ok=True);installed=Path(sys.base_prefix)
    for name in ('python.exe','pythonw.exe','python3.dll','python314.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
        target=runtime/name;shutil.copy2(installed/name,target);entries.append(target)
    for name in ('Lib','DLLs'):
        shutil.copytree(installed/name,runtime/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','site-packages','test','tests','idlelib','turtledemo','ensurepip'))
        entries.extend(p for p in (runtime/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
    start=dest/'Start-Voice-Studio.cmd';start.write_text('@echo off\r\nsetlocal\r\nset PYTHONHOME=%~dp0Runtime\r\nset PYTHONPATH=\r\nset PYTHONNOUSERSITE=1\r\nstart "" "%~dp0Runtime\\pythonw.exe" -s "%~dp0App\\voice_studio_v2.pyw"\r\n',encoding='ascii');entries.append(start)
    manifest=dest/'SHA256.json';manifest.write_text(json.dumps({p.relative_to(dest).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in entries},indent=2),encoding='utf-8');entries.append(manifest)
    archive=out/(dest.name+'.zip')
    # Iterate the allowlist, not the destination directory: a developer's local
    # FactoryBackup or recordings must never enter a later release rebuild.
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in entries:z.write(path,path.relative_to(out))
    Path(str(archive)+'.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n',encoding='ascii')
    print(archive)
if __name__=='__main__':main()
