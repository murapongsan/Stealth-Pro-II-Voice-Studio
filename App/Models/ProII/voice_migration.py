# SPDX-License-Identifier: GPL-3.0-only
"""Copy prior local voice-library/last-undo data without touching the device."""
from pathlib import Path
import json,shutil
from state_store import save_json
from voice_catalog import Catalog,sha,CLIPS
from device_lease import DeviceLease,LibraryLease
def migrate_data(root,old):
    root=Path(root);old=Path(old);notes=[]
    registry=old/'CustomVoices'/'registry.json';new_registry=root/'CustomVoices'/'registry.json'
    if registry.is_file() and not new_registry.exists():
        if registry.stat().st_size>2*1024*1024:raise ValueError('Previous voice registry is too large')
        rows=json.loads(registry.read_text(encoding='utf-8'))
        if not isinstance(rows,list) or len(rows)>700:raise ValueError('Invalid previous voice registry')
        new_registry.parent.mkdir(parents=True,exist_ok=True)
        for row in rows:
            digest=row['sha256']
            if row['key'] not in CLIPS or len(digest)!=64 or any(x not in '0123456789abcdef' for x in digest):raise ValueError('Invalid previous voice entry')
            source=registry.parent/(digest+'.mp3');target=new_registry.parent/source.name
            if not 0<source.stat().st_size<=20000 or sha(source.read_bytes())!=digest:raise ValueError('Previous voice checksum differs')
            if target.exists() and sha(target.read_bytes())!=digest:raise ValueError('Existing voice import conflicts; not overwriting')
            if not target.exists():shutil.copy2(source,target)
        save_json(new_registry,rows);notes.append('持ち込み音声')
    catalog=Catalog(root);old_state=old/'State';state=root/'State'
    cached=old_state/'current-bank.bin'
    if cached.is_file() and not (state/cached.name).exists():
        if cached.stat().st_size==0x42000 and catalog.identify(cached.read_bytes()) is not None:
            state.mkdir(exist_ok=True);shutil.copy2(cached,state/cached.name)
    last=old_state/'last-transaction.json'
    if last.is_file() and not (state/last.name).exists():
        data=json.loads(last.read_text(encoding='utf-8'));identifier=data['id']
        if not isinstance(identifier,str) or not 1<=len(identifier)<=64 or not identifier.isalnum():raise ValueError('Invalid previous undo path')
        folder=old_state/identifier
        for name in ('before.bin','after.bin'):
            if (folder/name).stat().st_size!=0x42000:raise ValueError('Previous undo snapshot length differs')
        before=(folder/'before.bin').read_bytes();after=(folder/'after.bin').read_bytes()
        if sha(before)!=data['before_sha256'] or sha(after)!=data['after_sha256']:raise ValueError('Previous undo snapshot checksum differs')
        plan=catalog.between(before,after,data['keys'])
        if list(plan.sectors)!=data['sectors']:raise ValueError('Previous undo scope differs')
        target=state/identifier;target.mkdir(parents=True,exist_ok=True)
        for name in ('before.bin','after.bin'):
            if (target/name).exists() and (target/name).read_bytes()!=(folder/name).read_bytes():raise ValueError('Existing undo snapshot conflicts')
            if not (target/name).exists():shutil.copy2(folder/name,target/name)
        save_json(state/last.name,data);notes.append('直近の復元データ')
    return notes
def migrate_previous(root):
    root=Path(root)
    parent=next((p for p in root.parents if p.name=='outputs'),root.parents[2])
    candidates=[parent/'Stealth-Pro-II-Voice-Studio-GitHub-v0.3.0/repository/dist/Stealth-Pro-II-Voice-Studio-Public-v0.3.0/App']
    candidates+=[parent/version/'VoiceStudio'/'App' for version in ('Stealth-Pro-II-Voice-Studio-v0.2.1','Stealth-Pro-II-Voice-Studio-v0.2.0')]
    old=next((p for p in candidates if any((p/folder/name).is_file() for folder,name in [('CustomVoices','registry.json'),('State','current-bank.bin'),('State','last-transaction.json')])),root/'NoPreviousVersion')
    if not old.is_dir():return []
    needs=any((old/folder/name).exists() and not (root/folder/name).exists() for folder,name in [('CustomVoices','registry.json'),('State','current-bank.bin'),('State','last-transaction.json')])
    if not needs:return []
    device=DeviceLease();library=None
    try:library=LibraryLease();return migrate_data(root,old)
    finally:
        if library:library.close()
        device.close()
