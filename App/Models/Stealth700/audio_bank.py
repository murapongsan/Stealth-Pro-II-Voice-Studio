"""Offline, exact-size plans for all 39 verified 700 Gen 3 MP3 resources."""
from pathlib import Path
from dataclasses import dataclass
import hashlib,json,math
from mp3_profile import profile
from rofs_assets import parse_bank
from voice_presets import load_presets

ROOT=Path(__file__).resolve().parent
SPEC=json.loads((ROOT/'audio-specs.json').read_text(encoding='utf-8'))
BASE=SPEC['base'];SIZE=SPEC['length']
CLIPS={e['key']:e for e in SPEC['entries']}
def sha(data):return hashlib.sha256(data).hexdigest()
def capacity_hint(capacity,rate):return max(.2,(capacity-10)*8/(32000 if rate==48000 else 16000)-.12)
def padded(data,capacity):
    n=capacity-len(data)
    if n==0:return data
    if n<10:raise ValueError('Insufficient space for MP3 padding')
    n-=10
    return b'ID3\x03\0\0'+bytes([(n>>21)&127,(n>>14)&127,(n>>7)&127,n&127])+bytes(n)+data
@dataclass(frozen=True)
class Plan:
    before:bytes
    after:bytes
    keys:tuple
    sectors:tuple
    @property
    def touches_directory(self):return BASE in self.sectors

class Catalog:
    def __init__(self,root=ROOT):
        self.root=Path(root);folder=self.root/'FactoryBackup'
        a=(folder/'bank-pass1.bin').read_bytes();b=(folder/'bank-pass2.bin').read_bytes()
        if a!=b or len(a)!=SIZE or sha(a)!=SPEC['original_sha256']:raise ValueError('Two matching factory backups are required')
        self.original=a;parse_bank(a);self.clips={};self.imports={k:[] for k in CLIPS}
        for key,e in CLIPS.items():
            raw=a[e['offset']:e['offset']+e['size']]
            if sha(raw)!=e['sha256']:raise ValueError('Factory resource differs')
            self.clips[key]={'entry':e,'original':raw}
        self.presets=load_presets(self.root)
        for key,row in self.presets.items():
            if key not in CLIPS:raise ValueError('Unknown preset resource')
            self.validate_audio(key,row['data'])
        registry=self.root/'CustomVoices/registry.json'
        if registry.exists():
            if registry.stat().st_size>2*1024*1024:raise ValueError('Registry too large')
            rows=json.loads(registry.read_text(encoding='utf-8'))
            if not isinstance(rows,list) or len(rows)>700:raise ValueError('Invalid import registry')
            for r in rows:
                key=r['key'];digest=r['sha256']
                if key not in CLIPS or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid import identity')
                data=(registry.parent/(digest+'.mp3')).read_bytes();self.validate_audio(key,data)
                if sha(data)!=digest:raise ValueError('Import checksum differs')
                self.imports[key].append({**r,'data':data})
    def validate_audio(self,key,data):
        e=CLIPS[key];p=profile(data)
        if len(data)!=e['size'] or p['sample_rates']!=e['profile']['sample_rates'] or p['channels']!=[1]:raise ValueError('Audio size or format differs')
    def identify(self,data):
        if len(data)!=SIZE:return None
        normalized=bytearray(data);changed=[]
        for key,e in CLIPS.items():
            at=e['offset'];raw=data[at:at+e['size']];old=self.clips[key]['original']
            if raw!=old:
                if raw!=self.presets.get(key,{}).get('data') and not any(raw==r['data'] for r in self.imports[key]):return None
                changed.append(key)
            normalized[at:at+e['size']]=old
        return changed if bytes(normalized)==self.original else None
    def between(self,before,after,keys):
        keys=tuple(dict.fromkeys(keys))
        if not keys or any(k not in CLIPS for k in keys):raise ValueError('Invalid resource selection')
        if self.identify(before) is None or self.identify(after) is None:raise ValueError('Unknown audio bank; refusing overwrite')
        allowed=bytearray(before)
        for key in keys:
            e=CLIPS[key];at=e['offset'];allowed[at:at+e['size']]=after[at:at+e['size']]
        if bytes(allowed)!=after:raise ValueError('Unselected data changed')
        if before[:SPEC['directory_end']]!=after[:SPEC['directory_end']]:raise ValueError('Directory change rejected')
        parse_bank(after)
        sectors=tuple(sorted({BASE+(i//4096)*4096 for i,(a,b) in enumerate(zip(before,after)) if a!=b}))
        if any(a<BASE or a+4096>BASE+SIZE for a in sectors):raise ValueError('Outside audio region')
        return Plan(bytes(before),bytes(after),keys,sectors)
    def plan(self,before,keys,restore=False,variant='custom'):
        after=bytearray(before)
        for key in keys:
            e=CLIPS[key]
            if variant not in ('custom','preset'):raise ValueError('Unknown audio variant')
            if not restore and variant=='custom' and not self.imports[key]:raise ValueError('Convert a custom audio file first')
            if not restore and variant=='preset' and key not in self.presets:raise ValueError('Japanese voice is not available for this sound effect')
            data=self.clips[key]['original'] if restore else self.presets[key]['data'] if variant=='preset' else self.imports[key][-1]['data']
            after[e['offset']:e['offset']+e['size']]=data
        return self.between(before,bytes(after),keys)
