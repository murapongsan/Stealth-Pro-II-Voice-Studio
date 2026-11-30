# SPDX-License-Identifier: GPL-3.0-only
"""Local WAV/MP3 conversion using installed VLC. Never accesses a device."""
from pathlib import Path
import argparse,json,subprocess,uuid,wave,array,sys,math
from audio_bank import Catalog,CLIPS,padded,profile,sha,capacity_hint
from state_store import save_json
ROOT=Path(__file__).resolve().parent
def find_encoder():
    for p in (Path(r'C:\Program Files\VideoLAN\VLC\vlc.exe'),Path(r'C:\Program Files (x86)\VideoLAN\VLC\vlc.exe')):
        if p.is_file():return p
    raise ValueError('VLC media player is required for audio conversion. Install VLC in its default folder.')
def run_vlc(source,output,rate,bitrate=None):
    if bitrate is not None:
        # VLC's MP3 encoder rejects 8 kHz on this PC. Use the same LAME path
        # for every output rate and explicitly retain the resource rate.
        try:import lameenc
        except ImportError as e:raise ValueError('Optional encoder missing. Install lameenc==1.9.0; see BUILD.md.') from e
        with wave.open(str(source),'rb') as w:
            if (w.getnchannels(),w.getsampwidth(),w.getframerate())!=(1,2,rate):raise ValueError('Unexpected encoder PCM input')
            pcm=w.readframes(w.getnframes())
        enc=lameenc.Encoder();enc.set_bit_rate(bitrate);enc.set_in_sample_rate(rate);enc.set_out_sample_rate(rate);enc.set_channels(1);enc.set_quality(2);enc.silence()
        output.write_bytes(bytes(enc.encode(pcm))+bytes(enc.flush()));return
    codec='s16l' if bitrate is None else 'mp3'
    options=f'acodec={codec},channels=1,samplerate={rate}'+('' if bitrate is None else f',ab={bitrate}')
    sout='#transcode{'+options+'}:std{access=file,mux='+('wav' if bitrate is None else 'raw')+',dst="'+output.as_posix()+'"}'
    command=[str(find_encoder()),'--ignore-config','--no-one-instance','--intf','dummy','--no-video','--no-sout-video','--no-media-library','--no-metadata-network-access','--stop-time=61','--sout',sout,source.as_uri(),'vlc://quit']
    result=subprocess.run(command,capture_output=True,timeout=45,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),shell=False)
    if result.returncode or not output.is_file() or not output.stat().st_size:raise ValueError('Local audio conversion failed: '+result.stderr.decode('utf-8',errors='replace')[-500:])
def fit_pcm(samples,rate,seconds,mode):
    limit=max(1,int(rate*seconds))
    if len(samples)<=limit:return samples,'none'
    if mode=='keep':raise ValueError('Audio exceeds chosen duration/capacity. Select speed adjustment or tail trimming.')
    if mode=='trim':return samples[:limit],'trim'
    if mode!='speed':raise ValueError('Unknown fitting method')
    scale=(len(samples)-1)/max(1,limit-1);result=array.array('h')
    for i in range(limit):
        p=i*scale;j=int(p);f=p-j;k=min(j+1,len(samples)-1)
        result.append(round(samples[j]*(1-f)+samples[k]*f))
    return result,'speed'
def convert(key,source,seconds,mode,progress=None):
    progress=progress or (lambda *a:None)
    source=Path(source).resolve()
    if source.suffix.lower() not in ('.wav','.mp3'):raise ValueError('Choose a local WAV or MP3 file')
    if not source.is_file() or not 0<source.stat().st_size<=64*1024*1024:raise ValueError('Input file must be between 1 byte and 64 MB')
    with source.open('rb') as f:header=f.read(12)
    if source.suffix.lower()=='.wav' and not(header[:4]==b'RIFF' and header[8:12]==b'WAVE'):raise ValueError('Input is not a WAV file')
    if source.suffix.lower()=='.mp3':profile(source.read_bytes())
    if not math.isfinite(seconds) or not .2<=seconds<=30:raise ValueError('Target seconds must be between 0.2 and 30')
    catalog=Catalog(ROOT);clip=catalog.clips[key];capacity=clip['entry']['size'];rate=profile(clip['original'])['sample_rates'][0]
    scratch=ROOT/'ImportWork'/uuid.uuid4().hex;scratch.mkdir(parents=True)
    paths=[]
    try:
        decoded=scratch/'decoded.wav';paths.append(decoded);progress('decoding',5)
        run_vlc(source,decoded,rate)
        if decoded.stat().st_size>12*1024*1024:raise ValueError('Decoded audio is too large')
        with wave.open(str(decoded),'rb') as w:
            if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getframerate()!=rate:raise ValueError('Unexpected decoded PCM format')
            frames=w.getnframes();samples=array.array('h',w.readframes(frames))
        if sys.byteorder!='little':samples.byteswap()
        duration=len(samples)/rate
        if not samples or duration>=60:raise ValueError('Use an audio file shorter than 60 seconds')
        rates=[64,48,40,32] if rate==48000 else [32,24,16]
        max_seconds=capacity_hint(capacity,rate)
        target=min(seconds,max_seconds) if mode!='keep' else seconds
        encoded=None;used=None;fitted=None;adjustment=None
        for attempt in range(3):
            fitted,adjustment=fit_pcm(samples,rate,target,mode)
            adjusted=scratch/f'adjusted-{attempt}.wav';paths.append(adjusted)
            with wave.open(str(adjusted),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes(fitted.tobytes())
            for n,bitrate in enumerate(rates):
                output=scratch/f'encoded-{attempt}-{bitrate}.mp3';paths.append(output);progress('encoding',20+attempt*20+n*4)
                run_vlc(adjusted,output,rate,bitrate)
                audio=output.read_bytes();mp=profile(audio)
                if mp['sample_rates']!=[rate] or mp['channels']!=[1]:raise ValueError('Encoded audio format differs from original')
                if len(audio)==capacity or len(audio)<=capacity-10:encoded=audio;used=bitrate;break
            if encoded is not None:break
            if mode=='keep':raise ValueError('Audio exceeds device capacity. Reduce seconds, or choose speed/trim.')
            target*=.85
        if encoded is None:raise ValueError('Audio could not be fitted within original capacity')
        payload=padded(encoded,capacity);digest=sha(payload);folder=ROOT/'CustomVoices';folder.mkdir(exist_ok=True)
        (folder/(digest+'.mp3')).write_bytes(payload)
        row={'key':key,'sha256':digest,'source_name':source.name,'input_seconds':round(duration,3),'output_seconds':profile(payload)['duration_seconds'],'bitrate_kbps':used,'capacity':capacity,'encoded_bytes':len(encoded),'adjustment':adjustment,'requested_seconds':seconds}
        registry=folder/'registry.json';rows=json.loads(registry.read_text(encoding='utf-8')) if registry.exists() else []
        if len(rows)>=700:raise ValueError('Imported voice history is full')
        rows.append(row);save_json(registry,rows);Catalog(ROOT)
        progress('completed',100);return row
    finally:
        for p in paths:
            if p.is_file():p.unlink()
        scratch.rmdir()
def main():
    p=argparse.ArgumentParser();p.add_argument('--key',choices=tuple(CLIPS),required=True);p.add_argument('--input',required=True);p.add_argument('--seconds',type=float,required=True);p.add_argument('--fit',choices=('keep','speed','trim'),default='keep');p.add_argument('--job-id');args=p.parse_args()
    if args.job_id and (len(args.job_id)!=32 or any(c not in '0123456789abcdef' for c in args.job_id)):p.error('Invalid job identifier')
    record=ROOT/'State'/'Jobs'/(args.job_id+'.json') if args.job_id else ROOT/'voice-import.local.json'
    state={'utc':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),'action':'import','writes':0}
    def progress(phase,value):state.update(phase=phase,progress=value);save_json(record,state)
    from device_lease import LibraryLease
    lease=None
    try:lease=LibraryLease();state['imported']=convert(args.key,args.input,args.seconds,args.fit,progress);state['success']=True
    except BaseException as e:state.update(success=False,error=str(e));raise
    finally:
        if lease:lease.close()
        save_json(record,state);print(json.dumps(state,ensure_ascii=False))
if __name__=='__main__':main()
