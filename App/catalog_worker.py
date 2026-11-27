# SPDX-License-Identifier: GPL-3.0-only
"""Catalog-aware inspection, backup, selected-voice write and rollback."""
from pathlib import Path
import argparse,json,datetime,struct
from voice_catalog import Catalog,CLIPS,BASE,sha,MIC_KEYS
from catalog_transport import CatalogTransport
from bounded_prompt_transport import RESOURCE,INITIAL_TABLE,PROTECTION_CONTROL,PROBE
from usb_readonly import read_page
from state_store import save_json
ROOT=Path(__file__).resolve().parent
def read_sector(t,address):return b''.join(read_page(t.row,a,relay=True)[0] for a in range(address,address+4096,256))
def write_sector(t,address,data,step):
    try:
        t.set_range(address,4096);t.set_rofs_protected(False);step('erase_started',address)
        t.erase_sector(address);step('erase_completed',address)
        for at in range(0,4096,256):
            step('page_started',address+at);t.program_page(address+at,data[at:at+256]);step('page_completed',address+at)
        if read_sector(t,address)!=data:raise ValueError('Sector readback differs')
        step('sector_verified',address)
    finally:
        errors=[]
        for operation in (lambda:t.set_rofs_protected(True),lambda:t.set_range(0,0)):
            try:operation()
            except BaseException as e:errors.append(e)
        if errors:raise errors[0]
def controls(t,catalog,repair=False):
    table=t.table();start,size=struct.unpack_from('<II',table,4)
    if table[:4]!=INITIAL_TABLE[:4] or table[12:]!=INITIAL_TABLE[12:]:raise ValueError('Unknown permission table identity')
    if (start,size) not in [(0,0),(PROBE,0),(PROBE,256)]+[(a,s) for a in catalog.all_sectors for s in (0,4096)]:raise ValueError('Unknown maintenance state')
    count=t.read_word(PROTECTION_CONTROL+16)
    if count not in (5,6):raise ValueError('Unknown protected partition state')
    t.check_protection(count)
    clean=table==INITIAL_TABLE and count==6
    if repair and not clean:t.set_rofs_protected(True);t.set_range(0,0);clean=True
    return clean
def state_dir():p=ROOT/'State';p.mkdir(exist_ok=True);return p
def snapshot(t,catalog,progress):
    digest=t.digest(RESOURCE)
    candidates=[catalog.original,catalog.plan(catalog.original,['usb']).after]
    cached=state_dir()/'current-bank.bin'
    if cached.is_file():candidates.append(cached.read_bytes())
    for data in candidates:
        if sha(data)==digest and catalog.identify(data) is not None:return data
    data=bytearray();progress(phase='reading_bank',progress=0)
    for a in range(BASE,BASE+RESOURCE[1],256):
        data.extend(read_page(t.row,a,relay=True)[0])
        if len(data)%4096==0:progress(phase='reading_bank',progress=round(len(data)*100/RESOURCE[1],1))
    if sha(data)!=digest or t.digest(RESOURCE)!=digest:raise ValueError('Audio bank changed while being read')
    if catalog.identify(data) is None:raise ValueError('Unrecognized bank. Use interrupted-operation recovery rather than overwriting.')
    cached.write_bytes(data);return bytes(data)
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=('inspect','backup','apply','restore','restore-all','recover'));p.add_argument('--key',choices=tuple(CLIPS));p.add_argument('--variant',choices=('builtin','custom'),default='builtin');p.add_argument('--allow-directory-sector',action='store_true');p.add_argument('--ack-mic-candidate',action='store_true');p.add_argument('--job-id');args=p.parse_args()
    if args.job_id and (len(args.job_id)!=32 or any(c not in '0123456789abcdef' for c in args.job_id)):p.error('Invalid job identifier')
    if args.action in ('apply','restore') and not args.key:p.error('--key is required')
    if args.action=='apply' and args.key in MIC_KEYS and not args.ack_mic_candidate:p.error('Microphone event mapping is unverified; explicit --ack-mic-candidate is required')
    catalog=Catalog(ROOT);state={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'action':args.action,'steps':[],'events':[],'phase':'connecting','progress':0,'device_flash_page_writes':0,'erase_requests':0}
    record=ROOT/'State'/'Jobs'/(args.job_id+'.json') if args.job_id else ROOT/'voice-job.local.json'
    def update(**values):state.update(values);save_json(record,state)
    def event(kind,data):
        state['events'].append({'kind':kind,**data});state['events']=state['events'][-64:]
        if data.get('command') in ('0x200','0x402','0x404'):update()
    transaction=None
    def step(name,address):
        state['steps'].append({'step':name,'address':hex(address)})
        if name=='erase_started':state['destructive_request_started']=True;state['erase_requests']+=1
        if name=='page_completed':state['device_flash_page_writes']+=1
        update()
        if transaction:
            transaction.update(destructive_request_started=state.get('destructive_request_started',False),last_step=name,last_address=hex(address))
            save_json(state_dir()/'last-transaction.json',transaction)
    t=None
    try:
        t=CatalogTransport(catalog,event);update();t.verify_code()
        clean=controls(t,catalog,repair=args.action=='recover')
        if not clean and args.action!='inspect':raise ValueError('Previous maintenance state needs recovery')
        state.update(code_verified=True,permissions_restored=clean,partition_protection_restored=clean,recovery_controls_available=True)
        if args.action=='recover':
            last=json.loads((state_dir()/'last-transaction.json').read_text(encoding='utf-8'))
            folder=state_dir()/last['id']
            if folder.parent!=state_dir() or not last['id'].isalnum():raise ValueError('Invalid recovery record path')
            before=(folder/'before.bin').read_bytes();after=(folder/'after.bin').read_bytes()
            if sha(before)!=last['before_sha256'] or sha(after)!=last['after_sha256']:raise ValueError('Recovery snapshot checksum differs')
            plan=catalog.between(after,before,last['keys']);scope=set(plan.sectors)
            transaction=last
            for a in range(BASE,BASE+RESOURCE[1],256):
                if a&~4095 in scope:continue
                if read_page(t.row,a,relay=True)[0]!=before[a-BASE:a-BASE+256]:raise ValueError('Unexpected changes outside last operation')
        else:
            try:current=snapshot(t,catalog,update)
            except ValueError as e:
                if args.action!='inspect':raise
                update(bank_state='unknown',custom_keys=[],original_backup_verified=False,error_detail=str(e),success=True,phase='completed');return
            keys=catalog.identify(current);update(bank_state='custom' if keys else 'original',custom_keys=keys,original_backup_verified=True)
            if args.action=='backup':
                folder=ROOT/'Backups'/datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');folder.mkdir(parents=True)
                (folder/'bank-pass1.bin').write_bytes(current);second=bytearray()
                for a in range(BASE,BASE+RESOURCE[1],256):
                    second.extend(read_page(t.row,a,relay=True)[0])
                    if len(second)%4096==0:update(phase='backup',progress=round(len(second)*100/RESOURCE[1],1))
                if bytes(second)!=current:raise ValueError('Backup readbacks differ')
                (folder/'bank-pass2.bin').write_bytes(second);save_json(folder/'manifest.json',{'sha256':sha(current),'verified':True,'device_writes':0});update(backup_verified=True)
            if args.action in ('inspect','backup'):update(success=True,phase='completed',progress=100);return
            keys=tuple(CLIPS) if args.action=='restore-all' else (args.key,)
            plan=catalog.plan(current,keys,restore=args.action!='apply',variant=args.variant)
        t.arm(plan,args.allow_directory_sector)
        if plan.sectors and args.action!='recover':
            tid=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');folder=state_dir()/tid;folder.mkdir()
            (folder/'before.bin').write_bytes(plan.before);(folder/'after.bin').write_bytes(plan.after)
            transaction={'id':tid,'keys':list(plan.keys),'before_sha256':sha(plan.before),'after_sha256':sha(plan.after),'sectors':list(plan.sectors),'complete':False,'destructive_request_started':False}
            save_json(state_dir()/'last-transaction.json',transaction)
        update(phase='writing',page_total=len(plan.sectors)*16,sector_total=len(plan.sectors),selected_keys=list(plan.keys))
        for address in plan.sectors:write_sector(t,address,plan.after[address-BASE:address-BASE+4096],step)
        if t.digest(RESOURCE)!=sha(plan.after):raise ValueError('Whole audio bank readback differs')
        if not controls(t,catalog):raise ValueError('Protection restoration was not confirmed')
        (state_dir()/'current-bank.bin').write_bytes(plan.after)
        if transaction:
            transaction['complete']=True
            if args.action=='recover':transaction['recovered']=True
            save_json(state_dir()/'last-transaction.json',transaction)
        keys=catalog.identify(plan.after);update(bank_verified=True,bank_state='custom' if keys else 'original',custom_keys=keys,permissions_restored=True,partition_protection_restored=True,original_backup_verified=True,success=True,phase='completed',progress=100)
    except BaseException as e:update(success=False,error=str(e),phase='failed');raise
    finally:
        if t:t.close()
        print(json.dumps({k:v for k,v in state.items() if k not in ('events','steps')},ensure_ascii=False))
if __name__=='__main__':main()
