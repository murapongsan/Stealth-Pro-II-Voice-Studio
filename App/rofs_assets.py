# SPDX-License-Identifier: GPL-3.0-only
"""Offline, bounded parser for the actually acquired Stealth Pro II ROFS bank.

Never accesses a device. Extraction requires two identical verified backups.
"""
from pathlib import Path
import argparse,hashlib,json,struct,re,xml.etree.ElementTree as ET
P1,P2,P3,P4,P5=0x9e3779b1,0x85ebca77,0xc2b2ae3d,0x27d4eb2f,0x165667b1
MASK=0xffffffff
def rot(v,n):v&=MASK;return ((v<<n)|(v>>(32-n)))&MASK
def xxh32(data):
    i=0
    if len(data)>=16:
        v=[(P1+P2)&MASK,P2,0,(-P1)&MASK]
        while i<=len(data)-16:
            words=struct.unpack_from('<4I',data,i);i+=16
            v=[(rot(a+x*P2,13)*P1)&MASK for a,x in zip(v,words)]
        h=sum(rot(a,n) for a,n in zip(v,[1,7,12,18]))&MASK
    else:h=P5
    h=(h+len(data))&MASK
    while i<=len(data)-4:
        h=(rot(h+struct.unpack_from('<I',data,i)[0]*P3,17)*P4)&MASK;i+=4
    while i<len(data):h=(rot(h+data[i]*P5,11)*P1)&MASK;i+=1
    h=((h^(h>>15))*P2)&MASK;h=((h^(h>>13))*P3)&MASK
    return (h^(h>>16))&MASK

def lz4_block(src,limit):
    result=bytearray();i=0
    def length(n):
        nonlocal i
        if n==15:
            while True:
                if i>=len(src):raise ValueError('Truncated LZ4 length')
                x=src[i];i+=1;n+=x
                if x!=255:break
        return n
    while i<len(src):
        token=src[i];i+=1;n=length(token>>4)
        if i+n>len(src) or len(result)+n>limit:raise ValueError('LZ4 literal out of bounds')
        result.extend(src[i:i+n]);i+=n
        if i==len(src):break
        if i+2>len(src):raise ValueError('Truncated LZ4 offset')
        distance=struct.unpack_from('<H',src,i)[0];i+=2;n=length(token&15)+4
        if distance==0 or distance>len(result) or len(result)+n>limit:raise ValueError('Invalid LZ4 match')
        for _ in range(n):result.append(result[-distance])
    return bytes(result)

def lz4_frame(src):
    if len(src)<11 or src[:4]!=b'\x04\x22\x4d\x18':raise ValueError('Not LZ4 frame')
    flg,bd=src[4:6]
    if flg>>6!=1 or not flg&32 or flg&3 or bd&0x8f:raise ValueError('Unsupported LZ4 flags')
    pos=6;expected=None
    if flg&8:expected=struct.unpack_from('<Q',src,pos)[0];pos+=8
    if pos>=len(src) or ((xxh32(src[4:pos])>>8)&255)!=src[pos]:raise ValueError('LZ4 header checksum mismatch')
    pos+=1;result=bytearray();maxblock={4:65536,5:262144,6:1048576,7:4194304}.get((bd>>4)&7)
    if not maxblock:raise ValueError('Invalid LZ4 block size')
    while True:
        if pos+4>len(src):raise ValueError('Truncated LZ4 block')
        size=struct.unpack_from('<I',src,pos)[0];pos+=4
        if size==0:break
        n=size&0x7fffffff
        if n>maxblock or pos+n>len(src):raise ValueError('LZ4 block out of bounds')
        block=src[pos:pos+n];pos+=n
        if flg&16:
            if pos+4>len(src) or struct.unpack_from('<I',src,pos)[0]!=xxh32(block):raise ValueError('LZ4 block checksum mismatch')
            pos+=4
        result.extend(block if size>>31 else lz4_block(block,maxblock))
        if len(result)>1048576:raise ValueError('LZ4 output limit exceeded')
    if expected is not None and expected!=len(result):raise ValueError('LZ4 size mismatch')
    if flg&4:
        if pos+4>len(src) or struct.unpack_from('<I',src,pos)[0]!=xxh32(result):raise ValueError('LZ4 content checksum mismatch')
        pos+=4
    if pos!=len(src):raise ValueError('LZ4 trailing data')
    return bytes(result)

def parse_bank(data):
    if len(data)!=0x42000 or data[:4]!=b'ROFS':raise ValueError('Unexpected resource bank')
    nextblock,extent,count=struct.unpack_from('<III',data,4)
    if count>4096 or 16+72*count>extent or extent>len(data):raise ValueError('Invalid ROFS directory')
    entries=[];ranges=[];ids=set()
    for i in range(count):
        at=16+72*i;rid,block,flags=struct.unpack_from('<HBB',data,at)
        if rid in ids or block!=0:raise ValueError('Duplicate ID or unsupported data block')
        ids.add(rid)
        name=data[at+4:at+36].split(b'\0')[0].rstrip(b'\xff').decode('ascii')
        if not name or any(c in name for c in '/\\:') or name in ('.','..'):raise ValueError('Unsafe asset name')
        attr,start,size,locale,extra=struct.unpack_from('<5I',data,at+36)
        if start<16+72*count or start+size>extent:raise ValueError('Asset out of bounds')
        for x,y in ranges:
            if start<y and x<start+size:raise ValueError('Overlapping resource assets')
        ranges.append((start,start+size));blob=data[start:start+size]
        entries.append({'id':rid,'name':name,'directory_offset':at,'offset':start,'size':size,'flags':flags,'attributes':hex(attr),'locale_metadata':hex(locale),'extra_metadata':hex(extra),'sha256':hashlib.sha256(blob).hexdigest()})
    if data[nextblock:nextblock+4]!=b'ROFS' or struct.unpack_from('<I',data,nextblock+12)[0]!=0:raise ValueError('Unexpected final ROFS block')
    return entries

def prompt_mapping(blob,entries):
    lookup={e['id']:e['name'] for e in entries};n=blob[0];pos=1;rows=[]
    for _ in range(n):
        if pos+2>len(blob):raise ValueError('Truncated voice mapping')
        event,count=blob[pos:pos+2];pos+=2
        if pos+2*count>len(blob):raise ValueError('Voice mapping list out of bounds')
        resources=list(struct.unpack_from('<'+'H'*count,blob,pos));pos+=2*count
        if any(x not in lookup for x in resources):raise ValueError('Voice mapping references absent file')
        rows.append({'event_id':event,'resource_ids':resources,'files':[lookup[x] for x in resources]})
    if pos!=len(blob):raise ValueError('Voice mapping trailing bytes')
    return rows

def main():
    parser=argparse.ArgumentParser();parser.add_argument('backup_directory');args=parser.parse_args();root=Path(args.backup_directory)
    manifest=json.loads((root/'manifest.local.json').read_text())
    first=(root/'headset-rofs-pass1.local.bin').read_bytes();second=(root/'headset-rofs-pass2.local.bin').read_bytes()
    sha=hashlib.sha256(first).hexdigest()
    if not manifest['identical'] or first!=second or manifest['sha256_passes']!=[sha,sha]:raise ValueError('Two-pass backup verification failed')
    entries=parse_bank(first);assets=root/'extracted-local';assets.mkdir(exist_ok=True)
    for entry in entries:
        target=assets/(f'{entry["id"]:04X}-'+entry['name'])
        target.write_bytes(first[entry['offset']:entry['offset']+entry['size']])
    get=lambda name:next(first[e['offset']:e['offset']+e['size']] for e in entries if e['name']==name)
    mapping=prompt_mapping(get('en-US.bin'),entries)
    ui=lz4_frame(get('ui.lz4'))
    if b'<!DOCTYPE' in ui.upper():raise ValueError('External XML declarations not supported')
    ET.fromstring(ui)
    (assets/'ui.decoded.xml').write_bytes(ui)
    (root/'asset-inventory.local.json').write_text(json.dumps({'bank_sha256':sha,'entries':entries,'event_mapping':mapping,'ui_checksum_verified':True,'ui_xml_bytes':len(ui)},indent=2),encoding='utf8')
    print(json.dumps({'asset_count':len(entries),'mp3_count':sum(e['name'].lower().endswith('.mp3') for e in entries),'voice_events':len(mapping),'ui_xml_bytes':len(ui),'ui_lz4_checksums':'verified','output':str(assets)},indent=2))
if __name__=='__main__':main()
