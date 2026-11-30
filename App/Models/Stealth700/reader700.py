"""Stealth 700 PC Gen 3: fixed read-only RACE storage requests, no mutations."""
import ctypes as C
import hashlib
import json
import struct
import sys
import time
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent

import usb_readonly as usb
from race_queries import assert_idle
from device_lease import DeviceLease

usb.PIDS.add(0x2262)
RESOURCE_BASE = 0x45f000
RESOURCE_SIZE = 0x42000
BOOT_PAGE_SHA='46312ae8082f71755242a45e58ead4bcad95939018281fa6b3da30cca74e5b43'

def digest_reply(value,address,size):
    if len(value)!=43:raise ValueError('Digest response length differs')
    status,storage,kind,echo,amount=struct.unpack_from('<BBBII',value)
    if (echo,amount)!=(address,size):return None # A delayed read-only reply.
    if (status,storage,kind)!=(0,0,0):raise ValueError('Digest status differs')
    return value[11:].hex()


class Reader:
    def __init__(self):
        assert_idle()
        self.spec=json.loads((ROOT/'audio-specs.json').read_text(encoding='utf-8'))
        rows = [r for r in usb.inventory() if r['vid']=='10F5' and r['pid']=='2262' and r['usage_page']=='FF13' and r['usage']=='0001' and r['input']==62 and r['output']==62]
        if len(rows)!=1:raise ValueError('Need exactly one Stealth 700PC Gen 3 transmitter')
        self.row=rows[0];self.lease=DeviceLease();self.layout_verified=False
        self.handle=usb.kernel.CreateFileW(self.row['path'],0xc0000000,3,None,3,0,None)
        if self.handle==C.c_void_p(-1).value:
            self.lease.close();raise C.WinError(C.get_last_error())
    def close(self):
        if self.handle is not None:usb.kernel.CloseHandle(self.handle);self.handle=None
        self.lease.close()
    def receive(self):
        b=C.create_string_buffer(62);b[0]=7
        if not usb.hid.HidD_GetInputReport(self.handle,b,62):raise C.WinError(C.get_last_error())
        n=int.from_bytes(b.raw[1:3],'little')&0x7fff
        if b.raw[0]!=7 or n>59:raise ValueError('Unexpected HID frame')
        return b.raw[3:3+n]
    def read_page(self,address):
        layout=0x13000<=address<0x13100
        audio=self.layout_verified and RESOURCE_BASE<=address<RESOURCE_BASE+RESOURCE_SIZE
        if address%256 or not(layout or audio):raise ValueError('Outside verified read-only region')
        assert_idle()
        for _ in range(32):
            if not self.receive():break
        packet=struct.pack('<BBHHBBI',5,0x5a,8,0x403,0,1,address)
        report=b'\x06'+struct.pack('<H',len(packet)|0x8000)+packet
        buf=C.create_string_buffer(report.ljust(62,b'\0'),62);sent=usb.W.DWORD()
        if not usb.kernel.WriteFile(self.handle,buf,62,C.byref(sent),None) or sent.value!=62:raise C.WinError(C.get_last_error())
        pending=bytearray();deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            pending.extend(self.receive())
            if len(pending)>8192:raise ValueError('Response too large')
            while len(pending)>=6:
                head,typ,n,cmd=struct.unpack_from('<BBHH',pending)
                if head not in (5,0x15) or typ not in (0x5b,0x5d) or not 2<=n<=4096:
                    del pending[0];continue
                if len(pending)<n+4:break
                body=bytes(pending[6:n+4]);del pending[:n+4]
                if cmd!=0x403 or typ!=0x5b:continue
                if len(body)!=264 or body[0:2]!=b'\0\0' or struct.unpack_from('<I',body,4)[0]!=address:raise ValueError('Storage read rejected/mismatched')
                return body[8:]
            time.sleep(.01)
        raise TimeoutError('Read timed out; no automatic retry')
    def digest(self,address,size):
        if (address,size) not in [(a,n) for a,n,h in self.spec['code']]+[(RESOURCE_BASE,RESOURCE_SIZE)]:raise ValueError('Unknown digest area')
        assert_idle()
        for _ in range(32):
            if not self.receive():break
        body=struct.pack('<BBII',0,0,address,size)
        packet=struct.pack('<BBHH',5,0x5a,len(body)+2,0x431)+body
        buf=C.create_string_buffer((b'\x06'+struct.pack('<H',len(packet)|0x8000)+packet).ljust(62,b'\0'),62)
        sent=usb.W.DWORD()
        if not usb.kernel.WriteFile(self.handle,buf,62,C.byref(sent),None) or sent.value!=62:raise C.WinError(C.get_last_error())
        pending=bytearray();deadline=time.monotonic()+30;acknowledged=False
        while time.monotonic()<deadline:
            pending.extend(self.receive())
            if len(pending)>8192:raise ValueError('Response too large')
            while len(pending)>=6:
                head,typ,n,cmd=struct.unpack_from('<BBHH',pending)
                if head not in (5,0x15) or typ not in (0x5b,0x5d) or not 2<=n<=4096:
                    del pending[0];continue
                if len(pending)<n+4:break
                value=bytes(pending[6:n+4]);del pending[:n+4]
                if cmd!=0x431:continue
                if typ==0x5b:
                    if value!=b'\0':raise ValueError('Digest rejected')
                    acknowledged=True
                    continue
                result=digest_reply(value,address,size)
                if result is not None:return result
            time.sleep(.01)
        raise TimeoutError(f'照合応答の待機が終了しました（領域 0x{address:X}、受付応答：{"あり" if acknowledged else "なし"}）。')
    def preflight(self):
        # Read a single, pinned code page before asking the wireless headset
        # for larger SHA256 calculations. This cannot erase or program flash.
        if hashlib.sha256(self.read_page(0x13000)).hexdigest()!=BOOT_PAGE_SHA:raise ValueError('Current device boot page differs from verified firmware')
    def checked_digest(self,address,size,retry_read_only=False):
        try:return self.digest(address,size)
        except TimeoutError:
            if not retry_read_only:raise
            # One explicit read-only recovery attempt. Never used to resend
            # erase/program commands or after the destructive phase begins.
            self.preflight()
            return self.digest(address,size)
    def verify_firmware(self):
        self.layout_verified=False
        self.preflight()
        checks=[]
        for address,size,expected in self.spec['code']:
            actual=self.checked_digest(address,size,retry_read_only=True)
            if actual!=expected:raise ValueError('Current firmware differs from the supported version')
            checks.append({'address':address,'sha256':actual})
        self.layout_verified=True
        return checks
