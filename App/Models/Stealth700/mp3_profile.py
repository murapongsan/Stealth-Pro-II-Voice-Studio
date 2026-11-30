# SPDX-License-Identifier: GPL-3.0-only
"""Inspect MPEG Layer III frame headers offline; does not play audio."""
from pathlib import Path
import json,struct,argparse,collections

def profile(data):
    start=0
    if data[:3]==b'ID3':
        if len(data)<10 or any(x&128 for x in data[6:10]):raise ValueError('Invalid ID3 size')
        n=0
        for x in data[6:10]:n=(n<<7)|x
        start=10+n+(10 if data[3]==4 and data[5]&16 else 0)
    pos=start;frames=[]
    while pos+4<=len(data):
        h=int.from_bytes(data[pos:pos+4],'big');version=(h>>19)&3;layer=(h>>17)&3;br=(h>>12)&15;sr=(h>>10)&3
        if h>>21!=0x7ff or version==1 or layer!=1 or br in (0,15) or sr==3:break
        rate=[44100,48000,32000][sr]//{3:1,2:2,0:4}[version]
        bitrates=[0,32,40,48,56,64,80,96,112,128,160,192,224,256,320] if version==3 else [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160]
        kbps=bitrates[br];size=(144000 if version==3 else 72000)*kbps//rate+((h>>9)&1)
        if pos+size>len(data):raise ValueError('Truncated MP3 frame')
        frames.append((rate,kbps,1 if (h>>6)&3==3 else 2,1152 if version==3 else 576));pos+=size
    if not frames:raise ValueError('No valid MP3 frames')
    tail=data[pos:]
    if tail and not (len(tail)==128 and tail[:3]==b'TAG') and any(x not in (0,255) for x in tail):raise ValueError('Unexpected MP3 trailing data')
    return {'sample_rates':sorted({x[0] for x in frames}),'bitrates_kbps':sorted({x[1] for x in frames}),'channels':sorted({x[2] for x in frames}),'frame_count':len(frames),'duration_seconds':round(sum(x[3]/x[0] for x in frames),4),'id3_bytes':start,'audio_bytes':pos-start,'trailing_bytes':len(tail)}

