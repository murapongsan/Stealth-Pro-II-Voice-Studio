"""Local, credited Japanese presets. Never reads a device or user registry."""
import hashlib,json
from pathlib import Path

def load_presets(root):
    folder=Path(root)/'JapaneseVoices';manifest=folder/'presets.json'
    if not manifest.exists():return {}
    rows=json.loads(manifest.read_text(encoding='utf-8'));result={}
    if len(rows)>39:raise ValueError('Preset list is too large')
    for r in rows:
        if r['key'] in result or r['filename']!=r['key']+'.mp3' or len(r['key'])!=4 or any(c not in '0123456789abcdef' for c in r['key']):raise ValueError('Invalid preset identity')
        data=(folder/r['filename']).read_bytes()
        if hashlib.sha256(data).hexdigest()!=r['sha256']:raise ValueError('Preset checksum differs')
        result[r['key']]={**r,'data':data}
    return result
