# SPDX-License-Identifier: GPL-3.0-only
"""Offline catalog and constrained in-place voice plans. Never opens a device."""
from pathlib import Path
from dataclasses import dataclass
import hashlib,json,struct
from prepare_prompt_patch import verified_original
from mp3_profile import profile
from rofs_assets import parse_bank
BASE=0x43e000
ORIGINAL_SHA='9116eddf525fa9005de45e7d5dbf2435600a823511b7d95f30e755e63d2b2684'
MIC_KEYS=('mic-mute-on','mic-mute-off')
CLIPS={
 'startup':(82,'7ff53ea5607871139cdd7cfeebf7209f4c14b0065033552e090776ee60fc2726'),
 'goodbye':(91,'12e6ba2bce5162975445077df5149720fd7e5951f8efaaca5f23b67f54e292a3'),
 'not-connected':(88,'9bb81eac569958b1aaebd2b90b4dc32b714fee6eacaada0fb3986e6fb8805578'),
 'battery-low':(100,'ce0811ed4557b85ce7fa02253c7bc7af4a4b4002d0df897f3120ed497ba19359'),
 'bluetooth-pairing':(103,'ce9906158805d6cae6bf0cb14bb4463b06f0b3cd76db0ddaf93f4da394cae12e'),
 'bluetooth-connected':(104,'3e603ba72cd86b73e9b9cefcb6cc130678cad3c30369beef12f350c69870bc20'),
 'bluetooth-disconnected':(105,'f2c4f3d4a4f07f0e4377529069fa617f91939e8a3d88d95f002139e6c64a13ab'),
 'xbox':(109,'f8be8d251137e0c609bdcb8aae4de217f4bc9d529bea864c896e2f14be27d7c8'),
 'playstation':(110,'f232053d62cbb5f162e3e793927581dc23aa5cf271b3d75120db5c11f05a7adf'),
 'usb':(112,'928b71c72497015ce23c7809366ae36e072e025a79ffa59c56480dbff422bed7'),
 'one':(113,'a077d734d1d8a159157cb15201ba1c15a4755834198e524050f9459c4743e803'),
 'two':(114,'9544a02effd58962f248ef59dee63971b5c4290c6106028957aac82dd3404a23'),
 'three':(115,'167123a8a29ae89726a7ef816fc4abe3982e3a5266f1b6f5fe75ae3796118a5b'),
 'four':(116,'77acf237ce8151ee72e455f22a6acacc5c80100b9aa050ccb47899b103c932b4'),
 'mic-mute-on':(86,'05e9795178104b88fd29e8cbe746d4b6540b83b0cc6857cf2e9fc154338c492e'),
 'mic-mute-off':(87,'e7e9e07cc3a1b04210383e7e6fcfdfc4ae3c0d6e9777d612bffdb7e7c7a16850')}

CLIPS.update({'doorbell': (83, None), 'double': (84, None), 'low-high': (92, None), 'high-low': (93, None), 'mid-one': (94, None), 'mid-two': (95, None), 'mid-three': (96, None), 'mid-four': (97, None), 'low-two': (98, None), 'high-two': (99, None), 'battery-medium': (101, None), 'battery-high': (102, None), 'bluetooth-pairing-failed': (106, None), 'bluetooth-mode': (107, None), 'wireless-mode': (108, None), 'twc-incoming-call': (111, None), 'incoming-call': (117, None), 'mid-five': (119, None)})

def capacity_hint(capacity,rate):
    return max(.2,(capacity-10)*8/(32000 if rate==48000 else 16000)-.12)
def sha(data):return hashlib.sha256(data).hexdigest()
def padded(audio,capacity):
    n=capacity-len(audio)
    if n==0:return audio
    if n<10:raise ValueError('Insufficient room for a valid same-length MP3')
    size=n-10
    return b'ID3\x03\0\0'+bytes([(size>>21)&127,(size>>14)&127,(size>>7)&127,size&127])+bytes(size)+audio
@dataclass(frozen=True)
class SoundPlan:
    before:bytes
    after:bytes
    keys:tuple
    sectors:tuple
    @property
    def touches_directory(self):return BASE in self.sectors
class Catalog:
    def __init__(self,root):
        self.root=Path(root)
        for name in ('headset-rofs-pass1.local.bin','headset-rofs-pass2.local.bin'):
            if (self.root/'FactoryBackup'/name).stat().st_size!=0x42000:raise ValueError('Backup length differs')
        self.original,self.entries,digest=verified_original(self.root/'FactoryBackup')
        if digest!=ORIGINAL_SHA:raise ValueError('Original audio bank differs from pinned backup')
        self.clips={}
        for key,(rid,digest) in CLIPS.items():
            e=next(e for e in self.entries if e['id']==rid);path=self.root/'Voices'/(key+'.mp3')
            old=self.original[e['offset']:e['offset']+e['size']]
            new=None
            if digest is not None:
                if not 0<path.stat().st_size<=e['size']:raise ValueError('Bundled voice is too large')
                audio=path.read_bytes()
                if sha(audio)!=digest:raise ValueError('Bundled voice differs: '+key)
                new=padded(audio,e['size'])
                a,b=profile(old),profile(new)
                if a['sample_rates']!=b['sample_rates'] or a['channels']!=b['channels']:raise ValueError('Voice format mismatch: '+key)
            self.clips[key]={'entry':e,'original':old,'custom':new}
        self.all_sectors=tuple(sorted({BASE+(i//4096)*4096 for c in self.clips.values() for i in range(c['entry']['offset'],c['entry']['offset']+c['entry']['size'])}))
        self.imports={key:[] for key in self.clips}
        registry=self.root/'CustomVoices'/'registry.json'
        if registry.exists():
            if registry.stat().st_size>2*1024*1024:raise ValueError('Imported voice registry is too large')
            rows=json.loads(registry.read_text(encoding='utf-8'))
            if not isinstance(rows,list) or len(rows)>700:raise ValueError('Invalid imported voice registry')
            for row in rows:
                key=row['key'];digest=row['sha256']
                if key not in self.clips or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid imported voice identity')
                c=self.clips[key];path=registry.parent/(digest+'.mp3')
                if path.stat().st_size!=c['entry']['size']:raise ValueError('Imported voice length differs')
                data=path.read_bytes()
                if sha(data)!=digest or len(data)!=c['entry']['size']:raise ValueError('Imported audio checksum/size mismatch')
                a,b=profile(c['original']),profile(data)
                if a['sample_rates']!=b['sample_rates'] or a['channels']!=b['channels']:raise ValueError('Imported voice format differs')
                self.imports[key].append({**row,'data':data})
    def identify(self,data):
        if len(data)!=len(self.original):return None
        normalized=bytearray(data);changed=[]
        for key,c in self.clips.items():
            a=c['entry']['offset'];b=a+c['entry']['size'];blob=data[a:b]
            if blob==c['original']:pass
            elif blob==c['custom'] or any(blob==r['data'] for r in self.imports[key]):changed.append(key)
            else:return None
            normalized[a:b]=c['original']
        return changed if bytes(normalized)==self.original else None
    def between(self,before,after,keys):
        keys=tuple(dict.fromkeys(keys))
        if not keys or any(k not in self.clips for k in keys):raise ValueError('Unknown or empty voice selection')
        if self.identify(before) is None or self.identify(after) is None:raise ValueError('Unrecognized audio bank content')
        allowed=bytearray(before)
        for key in keys:
            e=self.clips[key]['entry'];a=e['offset'];b=a+e['size'];allowed[a:b]=after[a:b]
        if bytes(allowed)!=after:raise ValueError('Unselected resources changed')
        sectors=tuple(sorted({BASE+(i//4096)*4096 for i,(a,b) in enumerate(zip(before,after)) if a!=b}))
        if any(a not in self.all_sectors for a in sectors):raise ValueError('Sector outside voice storage')
        # Directory records and both ROFS headers must remain byte-identical.
        end=16+72*len(self.entries)
        if after[:end]!=self.original[:end]:raise ValueError('ROFS directory changed')
        parse_bank(after)
        return SoundPlan(bytes(before),bytes(after),keys,sectors)
    def plan(self,before,keys,restore=False,variant='builtin'):
        keys=tuple(keys);after=bytearray(before)
        for key in keys:
            c=self.clips[key];e=c['entry'];a=e['offset']
            if restore:payload=c['original']
            elif variant=='builtin' and c['custom'] is not None:payload=c['custom']
            elif variant=='custom' and self.imports[key]:payload=self.imports[key][-1]['data']
            else:raise ValueError('No imported voice is available for selected announcement')
            after[a:a+e['size']]=payload
        return self.between(before,bytes(after),keys)
