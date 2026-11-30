# SPDX-License-Identifier: GPL-3.0-only
"""Fixed official read-only status/version queries. No update-mode or flash writes."""
from pathlib import Path
import ctypes as C,struct,time,json
from usb_readonly import inventory,kernel,hid,W

# Identified in the installed official DLL/IL. No arbitrary command argument.
QUERIES={'connection':(0x9931,b''),'coap-status':(0x9950,b''),'version':(0x1c07,b'\x00'),'fota-inquiry':(0x1c00,b'\x00')}
# ReadRegister's fixed 0x0201 format, copied from metadata/IL (not 0x0200 write).
# Only nine words of the storage range table are exposed, never arbitrary RAM.
QUERIES.update({f'storage-range-word-{i}':(0x0201,struct.pack('<BIB',1,0x14207ba0+4*i,4)) for i in range(9)})
def assert_idle():
    class ProcessEntry(C.Structure):
        _fields_=[('size',W.DWORD),('usage',W.DWORD),('pid',W.DWORD),('heap',C.c_size_t),('module',W.DWORD),('threads',W.DWORD),('parent',W.DWORD),('priority',W.LONG),('flags',W.DWORD),('name',W.WCHAR*260)]
    kernel.CreateToolhelp32Snapshot.argtypes=[W.DWORD,W.DWORD];kernel.CreateToolhelp32Snapshot.restype=W.HANDLE
    for name in ['Process32FirstW','Process32NextW']:
        f=getattr(kernel,name);f.argtypes=[W.HANDLE,C.POINTER(ProcessEntry)];f.restype=W.BOOL
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if snapshot==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
    try:
        entry=ProcessEntry();entry.size=C.sizeof(entry)
        ok=kernel.Process32FirstW(snapshot,C.byref(entry))
        if not ok:raise C.WinError(C.get_last_error())
        while ok:
            if entry.name.lower()=='turtle beach swarm ii.exe':raise RuntimeError('Swarm II is running; no query sent')
            ok=kernel.Process32NextW(snapshot,C.byref(entry))
        if C.get_last_error()!=18:raise C.WinError(C.get_last_error())
    finally:kernel.CloseHandle(snapshot)

def exchange(row,name,ota=False):
    assert_idle()
    if name not in QUERIES:raise ValueError('Query not allowed')
    if row['vid']!='10F5' or row['pid']!='229B' or row['usage_page']!='FF13' or row['usage']!='0001' or row['input']!=62 or row['output']!=62:raise ValueError('Unexpected endpoint')
    cmd,payload=QUERIES[name]
    packet=struct.pack('<BBHH',5,0x5a,len(payload)+2,cmd)+payload
    framed=b'\x06'+bytes([len(packet),0x80 if ota else 0])+packet
    h=kernel.CreateFileW(row['path'],0xc0000000,3,None,3,0,None)
    if h==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
    raw_reports=[]
    def receive():
        buf=C.create_string_buffer(62);buf[0]=7
        if not hid.HidD_GetInputReport(h,buf,62):raise C.WinError(C.get_last_error())
        raw=buf.raw;n=raw[1]
        if raw[0]!=7 or n>59:raise ValueError('Unexpected report framing')
        return raw,raw[3:3+n]
    try:
        for _ in range(32):
            _,part=receive()
            if not part:break
        buf=C.create_string_buffer(framed.ljust(62,b'\x00'),62)
        if not hid.HidD_SetOutputReport(h,buf,62):raise C.WinError(C.get_last_error())
        pending=bytearray();deadline=time.monotonic()+3;ack=None
        while time.monotonic()<deadline:
            raw,part=receive()
            if part:
                raw_reports.append(raw.hex());pending.extend(part)
                while len(pending)>=6:
                    head,typ,n,reply=struct.unpack_from('<BBHH',pending)
                    if head not in (5,0x15) or typ not in (0x5b,0x5d) or n<2 or n>4096:
                        del pending[0];continue
                    if len(pending)<n+4:break
                    body=bytes(pending[6:n+4]);del pending[:n+4]
                    if reply==cmd:
                        if name=='version' and typ==0x5b:
                            ack=body.hex();continue
                        assert_idle()
                        return {'query':name,'ota_flag':ota,'reply_type':hex(typ),'payload_hex':body.hex(),'ack_hex':ack,'reports':len(raw_reports),'flash_writes':0}
            time.sleep(.02)
        assert_idle()
        return {'query':name,'ota_flag':ota,'timeout':True,'ack_hex':ack,'reports':len(raw_reports),'flash_writes':0}
    finally:kernel.CloseHandle(h)

if __name__=='__main__':
    assert_idle()
    rows=[r for r in inventory() if r['pid']=='229B' and r['usage_page']=='FF13' and r['usage']=='0001']
    if len(rows)!=1:raise ValueError('Need one matching transmitter')
    results=[]
    for name,ota in [('connection',False),('coap-status',False),('version',False),('version',True)]:
        r=exchange(rows[0],name,ota);results.append(r);print(json.dumps(r))
    Path(__file__).with_name('status-version-queries.local.json').write_text(json.dumps(results,indent=2),encoding='utf8')
