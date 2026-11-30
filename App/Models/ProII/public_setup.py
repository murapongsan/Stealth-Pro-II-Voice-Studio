# SPDX-License-Identifier: GPL-3.0-only
"""Owner-created factory backup setup. Only read requests can reach the device."""
from pathlib import Path
import argparse,json,datetime,uuid,shutil
from voice_catalog import ORIGINAL_SHA,sha
from state_store import save_json
ROOT=Path(__file__).resolve().parent
SIZE=0x42000
def validate_pair(first,second):
    if len(first)!=SIZE or len(second)!=SIZE:raise ValueError('Factory backup must contain two 270336-byte banks')
    if first!=second:raise ValueError('The two backup passes differ')
    if sha(first)!=ORIGINAL_SHA:raise ValueError('This factory audio version is unsupported or already modified')
def install_pair(first,second,root=ROOT):
    root=Path(root);validate_pair(first,second);target=root/'FactoryBackup'
    if target.exists():
        validate_pair((target/'headset-rofs-pass1.local.bin').read_bytes(),(target/'headset-rofs-pass2.local.bin').read_bytes())
        save_json(target/'manifest.local.json',{'identical':True,'sha256_passes':[ORIGINAL_SHA,ORIGINAL_SHA],'size':SIZE,'source':'owner-created local backup','device_flash_writes':0})
        return
    temporary=root/('FactoryBackup-pending-'+uuid.uuid4().hex);temporary.mkdir()
    try:
        (temporary/'headset-rofs-pass1.local.bin').write_bytes(first);(temporary/'headset-rofs-pass2.local.bin').write_bytes(second)
        save_json(temporary/'manifest.local.json',{'identical':True,'sha256_passes':[ORIGINAL_SHA,ORIGINAL_SHA],'size':SIZE,'source':'owner-created local backup','device_flash_writes':0})
        temporary.rename(target)
    finally:
        if temporary.exists():
            for p in temporary.iterdir():p.unlink()
            temporary.rmdir()
def import_pair(folder,root=ROOT):
    folder=Path(folder).resolve()
    for names in [('headset-rofs-pass1.local.bin','headset-rofs-pass2.local.bin'),('bank-pass1.bin','bank-pass2.bin')]:
        paths=[folder/n for n in names]
        if all(p.is_file() for p in paths):
            if any(p.stat().st_size!=SIZE for p in paths):raise ValueError('Factory backup length differs')
            install_pair(paths[0].read_bytes(),paths[1].read_bytes(),root);return
    raise ValueError('Select a folder containing both original backup passes')
def capture(progress,root=ROOT):
    from bounded_prompt_transport import PromptTransport,RESOURCE
    from usb_readonly import read_page
    t=PromptTransport(permit_range_changes=False)
    try:
        t.verify_code()
        if t.digest(RESOURCE)!=ORIGINAL_SHA:raise ValueError('Audio bank is modified or unsupported. Import your own original backup instead.')
        passes=[]
        for iteration in (0,1):
            data=bytearray()
            for address in range(RESOURCE[0],RESOURCE[0]+SIZE,256):
                data.extend(read_page(t.row,address,relay=True)[0])
                if len(data)%4096==0:progress('reading_factory',round((iteration*SIZE+len(data))*100/(SIZE*2),1))
            passes.append(bytes(data))
        if t.digest(RESOURCE)!=ORIGINAL_SHA:raise ValueError('Audio bank changed during backup')
        install_pair(*passes,root)
    finally:t.close()
def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=('device','import'));p.add_argument('--folder');p.add_argument('--job-id',required=True);args=p.parse_args()
    if len(args.job_id)!=32 or any(c not in '0123456789abcdef' for c in args.job_id):p.error('Invalid job identifier')
    if args.action=='import' and not args.folder:p.error('--folder is required')
    state={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'action':'initialize','phase':'starting','progress':0,'device_flash_page_writes':0,'erase_requests':0}
    record=ROOT/'State'/'Jobs'/(args.job_id+'.json')
    def progress(phase,value):state.update(phase=phase,progress=value);save_json(record,state)
    progress('starting',0)
    try:
        if args.action=='device':capture(progress)
        else:import_pair(args.folder)
        state.update(success=True,phase='completed',progress=100)
    except BaseException as e:state.update(success=False,error=str(e),phase='failed');raise
    finally:save_json(record,state);print(json.dumps(state,ensure_ascii=False))
if __name__=='__main__':main()
