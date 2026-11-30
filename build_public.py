# SPDX-License-Identifier: GPL-3.0-only
"""Build strictly allowlisted public archives; never scans personal state."""
import argparse,hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent;VERSION='0.5.0'
def main():
    p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path);a=p.parse_args()
    names=json.loads((ROOT/'PUBLIC_FILES.json').read_text(encoding='utf-8'))
    sources=[]
    for name in names:
        rel=Path(name)
        if rel.is_absolute() or '..' in rel.parts or any(part in ('State','FactoryBackup','CustomVoices','Backups','ImportWork','Runtime','Logs') for part in rel.parts) or rel.suffix in ('.bin','.pyd','.whl') or '.local.' in rel.name:raise ValueError('Private/invalid path in allowlist: '+name)
        path=ROOT/rel
        if not path.resolve().is_relative_to(ROOT.resolve()):raise ValueError('Path escapes repository')
        sources.append((path,name))
    out=ROOT/'dist';out.mkdir(exist_ok=True)
    def archive(name,entries,launcher=None):
        target=out/(name+'.zip')
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
            for source,relative in entries:z.write(source,name+'/'+relative)
            if launcher:z.writestr(name+'/Start-Headset-Updater.cmd',launcher)
        Path(str(target)+'.sha256').write_text(hashlib.sha256(target.read_bytes()).hexdigest()+'  '+target.name+'\n',encoding='ascii');print(target)
    archive('Turtle-Beach-Headset-Voice-Updater-Source-v'+VERSION,sources)
    if a.runtime:
        runtime=a.runtime.resolve()
        for name in ('python.exe','pythonw.exe','python314.dll','LICENSE.txt'):
            if not (runtime/name).is_file():raise ValueError('Unmodified Python 3.14 runtime required: '+name)
        entries=sources+[(path,'Runtime/'+path.relative_to(runtime).as_posix()) for path in runtime.rglob('*') if path.is_file() and '__pycache__' not in path.parts and 'site-packages' not in path.parts and path.suffix!='.pyc']
        launcher='@echo off\r\nsetlocal\r\nset "PYTHONHOME=%~dp0Runtime"\r\nset "PYTHONPATH="\r\nset "PYTHONNOUSERSITE=1"\r\nstart "" "%~dp0Runtime\\pythonw.exe" -s "%~dp0App\\headset_updater.pyw"\r\n'
        archive('Turtle-Beach-Headset-Voice-Updater-Public-v'+VERSION,entries,launcher)
if __name__=='__main__':main()
