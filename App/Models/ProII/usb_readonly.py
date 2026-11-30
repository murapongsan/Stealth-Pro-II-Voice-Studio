# SPDX-License-Identifier: GPL-3.0-only
"""Windows USB inventory and bounded Stealth Pro II flash-read research.

No erase/program/update/reset commands exist in this module.
Default invocation only enumerates HID metadata, without sending reports.
"""
import ctypes as C
from ctypes import wintypes as W
import hashlib,json,struct,time,argparse
from pathlib import Path

class GUID(C.Structure):
    _fields_=[('d1',W.DWORD),('d2',W.WORD),('d3',W.WORD),('d4',C.c_ubyte*8)]
class Interface(C.Structure):
    _fields_=[('size',W.DWORD),('guid',GUID),('flags',W.DWORD),('reserved',C.c_void_p)]
class Attributes(C.Structure):
    _fields_=[('size',W.DWORD),('vid',W.WORD),('pid',W.WORD),('version',W.WORD)]
class Caps(C.Structure):
    _fields_=[('usage',W.WORD),('page',W.WORD),('input',W.WORD),('output',W.WORD),('feature',W.WORD),('reserved',W.WORD*17),('rest',W.WORD*10)]

kernel=C.WinDLL('kernel32',use_last_error=True);hid=C.WinDLL('hid',use_last_error=True);setup=C.WinDLL('setupapi',use_last_error=True)
kernel.CreateFileW.argtypes=[W.LPCWSTR,W.DWORD,W.DWORD,C.c_void_p,W.DWORD,W.DWORD,W.HANDLE];kernel.CreateFileW.restype=W.HANDLE
kernel.CloseHandle.argtypes=[W.HANDLE];kernel.CloseHandle.restype=W.BOOL
kernel.WriteFile.argtypes=[W.HANDLE,C.c_void_p,W.DWORD,C.POINTER(W.DWORD),C.c_void_p];kernel.WriteFile.restype=W.BOOL
hid.HidD_GetHidGuid.argtypes=[C.POINTER(GUID)]
setup.SetupDiGetClassDevsW.argtypes=[C.POINTER(GUID),W.LPCWSTR,W.HWND,W.DWORD];setup.SetupDiGetClassDevsW.restype=W.HANDLE
setup.SetupDiEnumDeviceInterfaces.argtypes=[W.HANDLE,C.c_void_p,C.POINTER(GUID),W.DWORD,C.POINTER(Interface)];setup.SetupDiEnumDeviceInterfaces.restype=W.BOOL
setup.SetupDiGetDeviceInterfaceDetailW.argtypes=[W.HANDLE,C.POINTER(Interface),C.c_void_p,W.DWORD,C.POINTER(W.DWORD),C.c_void_p];setup.SetupDiGetDeviceInterfaceDetailW.restype=W.BOOL
setup.SetupDiDestroyDeviceInfoList.argtypes=[W.HANDLE]
hid.HidD_GetAttributes.argtypes=[W.HANDLE,C.POINTER(Attributes)];hid.HidD_GetAttributes.restype=W.BOOL
hid.HidD_GetPreparsedData.argtypes=[W.HANDLE,C.POINTER(C.c_void_p)];hid.HidD_GetPreparsedData.restype=W.BOOL
hid.HidP_GetCaps.argtypes=[C.c_void_p,C.POINTER(Caps)];hid.HidP_GetCaps.restype=C.c_long
hid.HidD_FreePreparsedData.argtypes=[C.c_void_p]
for name in ['HidD_GetInputReport','HidD_SetOutputReport']:
    f=getattr(hid,name);f.argtypes=[W.HANDLE,C.c_void_p,W.DWORD];f.restype=W.BOOL

PIDS={0x229b,0x229c,0x229d,0x229e,0x229f,0x22a0,0x2283,0x2284,0x2285,0x2286,0x2287,0x2288,0x2289}
def inventory():
    guid=GUID();hid.HidD_GetHidGuid(C.byref(guid));devs=setup.SetupDiGetClassDevsW(C.byref(guid),None,None,0x12)
    if devs==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
    rows=[]
    try:
        for index in range(512):
            iface=Interface();iface.size=C.sizeof(iface)
            if not setup.SetupDiEnumDeviceInterfaces(devs,None,C.byref(guid),index,C.byref(iface)):
                if C.get_last_error()!=259:raise C.WinError(C.get_last_error())
                break
            required=W.DWORD();setup.SetupDiGetDeviceInterfaceDetailW(devs,C.byref(iface),None,0,C.byref(required),None)
            buf=C.create_string_buffer(required.value);C.cast(buf,C.POINTER(W.DWORD))[0]=8 if C.sizeof(C.c_void_p)==8 else 6
            if not setup.SetupDiGetDeviceInterfaceDetailW(devs,C.byref(iface),buf,required.value,C.byref(required),None):continue
            path=C.wstring_at(C.addressof(buf)+4)
            if 'vid_10f5' not in path.lower():continue
            h=kernel.CreateFileW(path,0,3,None,3,0,None)
            if h==C.c_void_p(-1).value:continue
            try:
                attr=Attributes();attr.size=C.sizeof(attr)
                if not hid.HidD_GetAttributes(h,C.byref(attr)) or attr.pid not in PIDS:continue
                pp=C.c_void_p()
                if not hid.HidD_GetPreparsedData(h,C.byref(pp)):continue
                try:
                    caps=Caps();status=hid.HidP_GetCaps(pp,C.byref(caps))
                finally:hid.HidD_FreePreparsedData(pp)
                if status<0:continue
                rows.append({'path':path,'id':hashlib.sha256(path.lower().encode()).hexdigest()[:16],'vid':f'{attr.vid:04X}','pid':f'{attr.pid:04X}','usage_page':f'{caps.page:04X}','usage':f'{caps.usage:04X}','input':caps.input,'output':caps.output,'feature':caps.feature})
            finally:kernel.CloseHandle(h)
    finally:setup.SetupDiDestroyDeviceInfoList(devs)
    return rows

def read_page(row,address,relay=False,research_code=False):
    # Narrow allowlist: only the known stock TX code page for the first probe.
    if row['vid']!='10F5' or row['pid']!='229B' or row['usage_page']!='FF13' or row['usage']!='0001' or row['input']!=62 or row['output']!=62:
        raise ValueError('Unexpected endpoint; no command sent')
    resource=relay and 0x43e000<=address<0x480000 and address%256==0
    research_ranges=((0x1d0000,0x1e0000),(0x192100,0x192500),(0x1a9700,0x1a9c00),(0x23c000,0x23c400))
    code_slice=research_code and relay and any(lo<=address<hi for lo,hi in research_ranges) and address%256==0
    if research_code and not code_slice:raise ValueError('Outside fixed storage-handler code research slice')
    if resource or code_slice:
        raw_layout=Path(__file__).with_name('headset-layout.local.bin').read_bytes()
        if hashlib.sha256(raw_layout).hexdigest()!='ef86a93ca0f2b841fa42d3f53c75a497a85008e0ebd820623ccb6fff47e012c0':raise ValueError('Verified headset layout changed')
        entries=[struct.unpack_from('<12I',raw_layout,o) for o in range(0,len(raw_layout)-47,48) if raw_layout[o:o+8]!=b'DUMMYEND']
        if not any(e[0]==9 and e[3]==0x0843e000 and e[5]==0x42000 for e in entries):raise ValueError('Resource partition does not match verified layout')
        if code_slice and not any(e[0]==3 and e[3]==0x0818c000 and e[5]==0x260000 for e in entries):raise ValueError('Code partition does not match verified layout')
    if not resource and not code_slice and address!=0x15000 and not (0x13000<=address<0x14000 and address%256==0):raise ValueError('Address not allowed by this probe')
    h=kernel.CreateFileW(row['path'],0xc0000000,3,None,3,0,None)
    if h==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
    reports=[]
    def receive():
        buf=C.create_string_buffer(62);buf[0]=7
        if not hid.HidD_GetInputReport(h,buf,62):raise C.WinError(C.get_last_error())
        raw=buf.raw
        if raw[0]!=7:raise ValueError('Unexpected report ID')
        n=struct.unpack_from('<H',raw,1)[0]
        n &= 0x7fff  # Official OTA transport uses bit 15 as a destination flag.
        if n>59:raise ValueError('Unexpected report length: '+raw[:12].hex())
        return raw,raw[3:3+n]
    try:
        for _ in range(16):
            _,pending=receive()
            if not pending:break
        # RACE_STORAGE_PAGE_READ (0x0403); no state-changing commands.
        packet=struct.pack('<BBHHBBI',5,0x5a,8,0x403,0,1,address)
        # Confirmed in official RaceDevice.SendRACECommandWithOTA IL:
        # the high length byte is 0x80 for the wireless headset destination.
        framed=b'\x06'+struct.pack('<H',len(packet)|(0x8000 if relay else 0))+packet
        tx=C.create_string_buffer(framed.ljust(62,b'\x00'),62)
        if relay:
            sent=W.DWORD()
            if not kernel.WriteFile(h,tx,62,C.byref(sent),None):raise C.WinError(C.get_last_error())
            if sent.value!=62:raise ValueError('Incomplete HID write')
        elif not hid.HidD_SetOutputReport(h,tx,62):raise C.WinError(C.get_last_error())
        data=bytearray();deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            raw,part=receive()
            if part:
                reports.append(raw.hex());data.extend(part)
                while len(data)>=6:
                    head,typ,n,cmd=struct.unpack_from('<BBHH',data)
                    if head not in (5,0x15) or typ not in (0x5b,0x5d) or cmd!=0x403 or n<3 or n>266:
                        del data[0];continue
                    total=n+4
                    if len(data)<total:break
                    payload=bytes(data[6:total]);del data[:total]
                    if typ!=0x5b or cmd!=0x403:continue
                    if not payload or payload[0]!=0:raise ValueError('Device refused flash read: '+payload.hex())
                    if len(payload)!=264:raise ValueError('Unexpected flash response size')
                    if payload[1]!=0 or struct.unpack_from('<I',payload,4)[0]!=address:raise ValueError('Read address/storage mismatch')
                    return payload[8:],reports
            time.sleep(.015)
        raise TimeoutError('No matching flash-read response within 3 seconds')
    finally:
        kernel.CloseHandle(h)
        Path(__file__).with_name('probe-reports.local.json').write_text(json.dumps(reports,indent=2),encoding='utf8')

