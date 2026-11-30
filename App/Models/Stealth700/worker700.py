"""Persist-before-erase transactions and bounded recovery for 700 Gen 3."""
import argparse,datetime,hashlib,json,sys
from pathlib import Path
from audio_bank import ROOT,SPEC,BASE,SIZE,CLIPS,Catalog,sha
from writer700 import Writer,INITIAL
from state_store import save_json

STATE=ROOT/'State'
def run(action,key=None,allow_directory=False,progress=None,variant='custom'):
    if action not in ('inspect','apply','apply-presets','apply-announcements','restore','restore-all','recover'):raise ValueError('Unknown action')
    STATE.mkdir(exist_ok=True);progress=progress or (lambda **kw:None)
    operation={'action':action,'phase':'starting','erase_started':False,'error':None}
    def report(phase,**kwargs):
        operation.update(phase=phase,**kwargs);save_json(STATE/'last-operation.json',operation);progress(phase=phase,**kwargs)
    if action!='inspect':
        proof=json.loads((ROOT/'hardware-validation.json').read_text(encoding='utf-8'))
        if proof.get('pid')!='2262' or proof.get('code')!=[v[2] for v in SPEC['code']] or not proof.get('empty_program_erase_verified'):raise ValueError('This hardware/FW storage path has not been validated')
    c=Catalog();t=Writer();record=None;last=STATE/'last-transaction.json'
    try:
        report('接続・FWの照合中（本体への書き込み前）');t.verify_firmware()
        table=t.table()
        if table!=INITIAL:raise ValueError('Maintenance range is not reset. Reconnect headset before retrying.')
        report('音声領域の照合中（本体への書き込み前）')
        digest=t.checked_digest(BASE,SIZE,retry_read_only=True)
        if action=='recover':
            r=json.loads(last.read_text(encoding='utf-8'));folder=STATE/r['id']
            if r.get('complete') or not r.get('erase_started'):raise ValueError('復元が必要な中断処理はありません。通常の「元に戻す」を使用してください。')
            if folder.parent!=STATE or not r['id'].isalnum():raise ValueError('Invalid recovery folder')
            before=(folder/'before.bin').read_bytes();after=(folder/'after.bin').read_bytes()
            if sha(before)!=r['before_sha256'] or sha(after)!=r['after_sha256']:raise ValueError('Recovery checksums differ')
            plan=c.between(after,before,r['keys'])
            for offset in range(0,SIZE,256):
                if BASE+(offset//4096)*4096 in plan.sectors:continue
                if t.read_page(BASE+offset)!=before[offset:offset+256]:raise ValueError('Unexpected changes outside interrupted operation')
            record=r
        else:
            candidates=[c.original]
            cached=STATE/'current-bank.bin'
            if cached.exists():candidates.append(cached.read_bytes())
            # A previous transfer may be complete even if its final digest
            # timed out. Recognize verified snapshots without rewriting them.
            if last.exists():
                prior=json.loads(last.read_text(encoding='utf-8'));tid=prior.get('id','')
                if not isinstance(tid,str) or not tid.isalnum():raise ValueError('Invalid transaction identity')
                for label in ('before','after'):
                    path=STATE/tid/(label+'.bin')
                    if path.exists():
                        candidate=path.read_bytes()
                        if sha(candidate)!=prior.get(label+'_sha256'):raise ValueError('Transaction snapshot checksum differs')
                        candidates.append(candidate)
            current=next((b for b in candidates if sha(b)==digest and c.identify(b) is not None),None)
            if current is None:raise ValueError('Current audio is unknown. Restore the interrupted operation first.')
            if action=='inspect':
                if last.exists() and sha(current)==prior.get('after_sha256') and not prior.get('complete'):
                    prior.update(complete=True,phase='verified_by_inspection');save_json(last,prior)
                (STATE/'current-bank.bin').write_bytes(current);report('本体の照合が完了しました')
                return {'custom_keys':c.identify(current),'resources':len(CLIPS),'flash_writes':0}
            keys=tuple(CLIPS) if action=='restore-all' else tuple(c.presets) if action=='apply-presets' else tuple(k for k,r in c.presets.items() if r.get('category')=='announcement') if action=='apply-announcements' else (key,)
            if action=='apply-presets' and len(keys)!=39:raise ValueError('Expected the complete 39-item Japanese voice pack')
            if action=='apply-announcements' and len(keys)!=11:raise ValueError('Expected 11 announcements')
            plan=c.plan(current,keys,restore=action not in ('apply','apply-presets','apply-announcements'),variant='preset' if action in ('apply-presets','apply-announcements') else variant)
            if not plan.sectors:return {'changed':False,'message':'Already matches requested audio'}
            if plan.touches_directory and not allow_directory:raise ValueError('This audio shares the directory erase block; explicit confirmation required')
            tid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');folder=STATE/tid;folder.mkdir()
            (folder/'before.bin').write_bytes(plan.before);(folder/'after.bin').write_bytes(plan.after)
            record={'id':tid,'keys':list(plan.keys),'sectors':list(plan.sectors),'before_sha256':sha(plan.before),'after_sha256':sha(plan.after),'complete':False,'erase_started':False}
            save_json(last,record)
        # Only validated, selected MP3 bytes are accepted by the write plan.
        checked=c.between(plan.before,plan.after,plan.keys)
        if checked!=plan:raise ValueError('Plan altered')
        t.arm(plan)
        for i,a in enumerate(plan.sectors):
            report(f'本体へ転送中 {i+1}/{len(plan.sectors)}',progress=100*i/len(plan.sectors))
            if action!='recover' and t.read_sector(a)!=plan.before[a-BASE:a-BASE+4096]:raise ValueError('Sector changed before write')
            try:
                t.set_range(a,4096)
                record.update(erase_started=True,sector=a,phase='erase_requested');save_json(last,record)
                operation['erase_started']=True;report(f'本体へ転送中 {i+1}/{len(plan.sectors)}')
                t.erase(a)
                for offset in range(0,4096,256):
                    record.update(phase='page_requested',page=a+offset);save_json(last,record)
                    t.program(a+offset,plan.after[a-BASE+offset:a-BASE+offset+256])
                if t.read_sector(a)!=plan.after[a-BASE:a-BASE+4096]:raise ValueError('Sector verification failed')
                record.update(phase='sector_verified');save_json(last,record)
            finally:t.set_range(0,0)
        report('転送後の音声全体を照合中（再書き込みは行いません）')
        if t.checked_digest(BASE,SIZE,retry_read_only=False)!=sha(plan.after):raise ValueError('Whole bank digest differs')
        if t.table()!=INITIAL:raise ValueError('Permission cleanup unconfirmed')
        (STATE/'current-bank.bin').write_bytes(plan.after)
        record.update(complete=True,phase='completed');save_json(last,record)
        report('転送・読み戻し・音声全体の照合が完了しました',progress=100)
        return {'changed':True,'resources':list(plan.keys),'sectors':len(plan.sectors),'verified':True,'custom_keys':c.identify(plan.after)}
    except BaseException as e:
        operation['error']=str(e);save_json(STATE/'last-operation.json',operation)
        if isinstance(e,TimeoutError):
            suffix='消去・書き込み前に停止しました。本体の電源と送信機の接続先を確認し、本体確認を行ってください。' if not operation['erase_started'] else '本体への転送開始後に停止しました。繰り返し書き込まず、本体確認で状態を確認してください。'
            raise RuntimeError(str(e)+'\n'+suffix) from e
        raise
    finally:t.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['inspect','apply','apply-presets','apply-announcements','restore','restore-all','recover']);p.add_argument('--key',choices=CLIPS);p.add_argument('--variant',choices=['preset','custom'],default='custom');p.add_argument('--allow-directory',action='store_true');a=p.parse_args()
    print(json.dumps(run(a.action,a.key,a.allow_directory,variant=a.variant),ensure_ascii=True))
