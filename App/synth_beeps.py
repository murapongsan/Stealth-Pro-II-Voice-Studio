# SPDX-License-Identifier: GPL-3.0-only
"""Preferred source for the two synthesized sample beeps; no hardware access.

Run with --output to reproduce WAV/MP3 samples using installed VLC. Encoder
versions can change MP3 bytes; this never overwrites the shipped catalog assets.
"""
from pathlib import Path
import argparse,array,math,wave
from voice_import import run_vlc
from mp3_profile import profile
def pcm(muted):
    values=array.array('h');rate=16000
    for frequency in ((880,440) if muted else (440,880)):
        count=int(rate*.065)
        for i in range(count):
            envelope=max(0,min(1,i/(rate*.008),(count-1-i)/(rate*.008)))
            values.append(round(4000*envelope*math.sin(2*math.pi*frequency*i/rate)))
        values.extend([0]*int(rate*.015))
    frames=21 if muted else 11
    values.extend([0]*max(0,(frames+10)*576-len(values)))
    return values,frames*144
def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);args=p.parse_args();out=Path(args.output).resolve()
    if out==Path(__file__).resolve().parent/'Voices':p.error('Choose a separate output folder')
    out.mkdir(parents=True,exist_ok=True)
    for muted,key in ((True,'mic-mute-on'),(False,'mic-mute-off')):
        values,capacity=pcm(muted);wav=out/(key+'.wav');mp3=out/(key+'.mp3')
        with wave.open(str(wav),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(values.tobytes())
        run_vlc(wav,mp3,16000,32);data=mp3.read_bytes()
        if profile(data)['id3_bytes'] or len(data)<capacity:raise ValueError('Unexpected encoder output')
        # Only the synthesized trailing-silence suffix is removed.
        data=data[:capacity];profile(data);mp3.write_bytes(data)
if __name__=='__main__':main()
