# SPDX-License-Identifier: GPL-3.0-only
"""Isolated model adapter. One model per process; no device I/O at import."""
import argparse,json,os,sys,uuid,runpy,traceback
from pathlib import Path
APP=Path(__file__).resolve().parent
MODELS={'ProII':'Stealth Pro II','Stealth700':'Stealth 700 Gen 3'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--model',choices=MODELS,required=True)
    p.add_argument('--action',choices=['describe','preview','convert','inspect','apply','apply-presets','apply-announcements','restore','restore-all','recover','setup-capture','setup-import'],required=True)
    p.add_argument('--key');p.add_argument('--variant',choices=['preset','custom','original'],default='preset');p.add_argument('--job',required=True)
    p.add_argument('--input');p.add_argument('--seconds',type=float,default=1.5);p.add_argument('--fit',choices=['keep','speed','trim'],default='keep');p.add_argument('--allow-directory',action='store_true');p.add_argument('--ack-mapping',action='store_true')
    a=p.parse_args()
    if len(a.job)!=32 or any(c not in '0123456789abcdef' for c in a.job):p.error('Invalid job')
    root=APP/'Models'/a.model;sys.path.insert(0,str(root));os.chdir(root)
    from state_store import save_json
    record=root/'State'/'Jobs'/(a.job+'.json');state={'model':a.model,'phase':'準備中','progress':0}
    def report(*args,**kw):
        if args:kw.update(phase=args[0],progress=args[1])
        state.update(kw);save_json(record,state)
    leases=[]
    try:
        pro=a.model=='ProII'
        if pro:
            from voice_catalog import Catalog,CLIPS
            catalog=lambda:Catalog(root)
        else:
            from audio_bank import Catalog,CLIPS
            catalog=Catalog
        if a.key is not None and a.key not in CLIPS:raise ValueError('この機種に存在しない音声項目です。')
        if a.action in ('preview','convert','apply','restore') and a.key is None:raise ValueError('音声を選んでください。')
        if a.action=='describe':
            rows=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
            try:
                c=catalog()
                for r in rows:r['imported']=bool(c.imports[r['key']])
                state['backup_ready']=True
            except FileNotFoundError:state['backup_ready']=False
            state['result']=rows
        else:
            from device_lease import LibraryLease
            leases.append(LibraryLease())
            # Hardware transports acquire their own DeviceLease. Taking it
            # here as well would block our own child operation.
            if a.action.startswith('apply') and not a.ack_mapping:raise ValueError('音声と用途の確認が必要です。')
            if a.action=='apply-presets' and not a.allow_directory:raise ValueError('管理情報と同じブロックの更新許可が必要です。')
            if a.action=='preview':
                c=catalog();item=c.clips[a.key]
                if a.variant=='original':data=item['original']
                elif a.variant=='custom':
                    if not c.imports[a.key]:raise ValueError('先に持ち込み音声を選んで変換してください。')
                    data=c.imports[a.key][-1]['data']
                else:data=item['custom'] if pro else c.presets[a.key]['data']
                if not data:raise ValueError('この項目には付属音声がありません。音声を取り込んでください。')
                folder=root/'State'/'PreviewExports';folder.mkdir(parents=True,exist_ok=True)
                path=folder/(a.job+'.mp3');path.write_bytes(data);state['result']=str(path)
            elif a.action=='convert':
                from voice_import import convert
                state['result']=convert(a.key,a.input,a.seconds,a.fit,report)
            elif a.action.startswith('setup-'):
                if pro:from public_setup import capture,import_pair
                else:from setup700 import capture,import_pair
                state['result']=capture(report) if a.action=='setup-capture' else import_pair(a.input)
            elif not pro:
                from worker700 import run
                state['result']=run(a.action,a.key,a.allow_directory,report,'preset' if a.variant=='original' else a.variant)
            else:
                if a.action in ('apply-presets','apply-announcements'):raise ValueError('Pro IIでは音声を1件ずつ選んで書き込みます。')
                argv=['catalog_worker.py',a.action,'--job-id',a.job,'--variant','builtin' if a.variant=='preset' else 'custom']
                if a.key:argv+=['--key',a.key]
                if a.allow_directory:argv+=['--allow-directory-sector']
                if a.ack_mapping:argv+=['--ack-mic-candidate']
                sys.argv=argv;runpy.run_path(str(root/'catalog_worker.py'),run_name='__main__')
                state.update(json.loads(record.read_text(encoding='utf-8')))
                if not state.get('success'):raise ValueError(state.get('error','処理に失敗しました'))
        state.update(success=True,phase='完了',progress=100)
    except BaseException as e:
        state.update(success=False,error=str(e),phase='停止');traceback.print_exc()
    finally:
        for lease in reversed(leases):lease.close()
        save_json(record,state)
    return 0 if state.get('success') else 1
if __name__=='__main__':sys.exit(main())
