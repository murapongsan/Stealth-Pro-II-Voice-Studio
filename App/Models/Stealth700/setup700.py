"""Owner-only factory backup setup; fixed reads, never flash writes."""
import json
from pathlib import Path
from audio_bank import ROOT,SPEC,BASE,SIZE,sha,Catalog
from reader700 import Reader
from state_store import save_json

def install_pair(a,b):
    if len(a)!=SIZE or a!=b or sha(a)!=SPEC['original_sha256']:raise ValueError('元の音声バックアップ2件が一致しないか、対応版と異なります。')
    folder=ROOT/'FactoryBackup';folder.mkdir(exist_ok=True)
    for name,data in [('bank-pass1.bin',a),('bank-pass2.bin',b)]:
        p=folder/name
        if p.exists() and p.read_bytes()!=data:raise ValueError('既存のバックアップが異なるため停止しました。')
        if not p.exists():p.write_bytes(data)
    save_json(folder/'manifest.local.json',{'identical':True,'length':SIZE,'sha256':sha(a),'device_flash_writes':0})
    Catalog()

def import_pair(folder):
    folder=Path(folder)
    install_pair((folder/'bank-pass1.bin').read_bytes(),(folder/'bank-pass2.bin').read_bytes())
    return '元バックアップを取り込みました。本体は変更していません。'

def capture(progress=None):
    progress=progress or (lambda **kw:None)
    t=Reader();reads=[]
    try:
        t.verify_firmware()
        if t.digest(BASE,SIZE)!=SPEC['original_sha256']:raise ValueError('本体の音声が元と異なります。自分の元バックアップを取り込んでください。')
        for attempt in (1,2):
            data=bytearray()
            for offset in range(0,SIZE,256):
                data.extend(t.read_page(BASE+offset))
                if offset%4096==0:progress(phase=f'元音声を読み取り中 {attempt}/2 · {offset*100//SIZE}%')
            reads.append(bytes(data))
        if t.digest(BASE,SIZE)!=SPEC['original_sha256']:raise ValueError('読み取り中に本体が変化しました。保存を停止しました。')
        install_pair(*reads)
        return '2回一致のバックアップを保存しました。本体は変更していません。'
    finally:t.close()
