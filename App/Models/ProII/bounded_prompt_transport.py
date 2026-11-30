# SPDX-License-Identifier: GPL-3.0-only
"""Model-specific maintenance transport; fixed queries and volatile range fields.

No arbitrary RAM/register access, update start, firmware commit, reset, or erase.
The only flash program allowed here is an unchanged all-FF probe page.
"""
import ctypes as C,struct,time,hashlib
from usb_readonly import inventory,kernel,hid,W
from race_queries import assert_idle
from prompt_flash_plan import hid_reports,crc8_page,parse_program_response
from device_lease import DeviceLease

TABLE=0x14207ba0
PROBE=0x47ff00
RESOURCE=(0x43e000,0x42000)
CODE=(0x1d0000,0x10000)
CODE_SHA='4243a23e764d984eac8718be0d77645ebd2dff95ff072f5e445203b09754c129'
INITIAL_TABLE=bytes.fromhex('010000000000000000000000010100000000000000000000000000000000000000000000')
PROTECTION_CONTROL=0x14231edc

class PromptTransport:
    def __init__(self,permit_range_changes=False,event=None):
        self.permit_range_changes=permit_range_changes
        self.event=event or (lambda *args:None)
        self._readable_words=set(range(TABLE,TABLE+36,4))|set(range(PROTECTION_CONTROL,PROTECTION_CONTROL+20,4))
        assert_idle()
        rows=[r for r in inventory() if r['vid']=='10F5' and r['pid']=='229B' and r['usage_page']=='FF13' and r['usage']=='0001' and r['input']==62 and r['output']==62]
        if len(rows)!=1:raise ValueError('Need exactly one known transmitter endpoint')
        self.row=rows[0]
        self.lease=DeviceLease()
        try:
            self.handle=kernel.CreateFileW(self.row['path'],0xc0000000,3,None,3,0,None)
            if self.handle==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
        except BaseException:
            self.lease.close();raise
        self.code_verified=False
    def close(self):
        if self.handle is not None:kernel.CloseHandle(self.handle);self.handle=None
        if getattr(self,'lease',None):self.lease.close()
    def receive(self):
        buf=C.create_string_buffer(62);buf[0]=7
        if not hid.HidD_GetInputReport(self.handle,buf,62):raise C.WinError(C.get_last_error())
        raw=buf.raw;n=int.from_bytes(raw[1:3],'little')&0x7fff
        if raw[0]!=7 or n>59:raise ValueError('Unexpected HID framing')
        return raw[3:3+n]
    def _validate(self,command,payload):
        if command==0x0201:
            return len(payload)==6 and payload[0]==1 and payload[-1]==4 and struct.unpack_from('<I',payload,1)[0] in self._readable_words
        if command==0x0200:
            if not self.permit_range_changes or not self.code_verified or len(payload)!=10:return False
            mode,address,width,value=struct.unpack('<BIBI',payload)
            return mode==1 and width==4 and ((address==TABLE+4 and value in (0,PROBE,0x46e000)) or (address==TABLE+8 and value in (0,256,16384)))
        if command==0x0431:
            return len(payload)==10 and struct.unpack('<BBII',payload)[:2]==(0,0) and struct.unpack('<BBII',payload)[2:] in (RESOURCE,CODE)
        if command==0x0402:
            return self.permit_range_changes and self.code_verified and payload==struct.pack('<BBBI',0,1,crc8_page(b'\xff'*256),PROBE)+b'\xff'*256
        return False
    def _exchange(self,command,payload,notification=False):
        if not self._validate(command,payload):raise ValueError('Request outside model-specific maintenance allowlist')
        assert_idle()
        for _ in range(32):
            if not self.receive():break
        packet=struct.pack('<BBHH',5,0x5a,len(payload)+2,command)+payload
        self.event('request',{'command':hex(command),'payload_sha256':hashlib.sha256(payload).hexdigest()})
        for framed in hid_reports(packet):
            buf=C.create_string_buffer(framed,62);sent=W.DWORD()
            if not kernel.WriteFile(self.handle,buf,62,C.byref(sent),None) or sent.value!=62:raise C.WinError(C.get_last_error())
            time.sleep(.015)
        pending=bytearray();deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            part=self.receive()
            if part:
                pending.extend(part)
                if len(pending)>8192:raise ValueError('Response limit exceeded')
                while len(pending)>=6:
                    head,typ,n,reply=struct.unpack_from('<BBHH',pending)
                    if head not in (5,0x15) or typ not in (0x5b,0x5d) or not 2<=n<=4096:
                        del pending[0];continue
                    if len(pending)<n+4:break
                    body=bytes(pending[6:n+4]);del pending[:n+4]
                    if reply!=command:continue
                    self.event('reply',{'command':hex(command),'type':hex(typ),'payload':body.hex()})
                    if notification and typ==0x5b:
                        if body!=b'\0':raise ValueError('Digest acknowledgement refused')
                        continue
                    if typ!=(0x5d if notification else 0x5b):raise ValueError('Unexpected response type')
                    assert_idle();return body
            time.sleep(.015)
        raise TimeoutError('Maintenance response timed out; request is not automatically retried')
    def read_word(self,address):
        payload=struct.pack('<BIB',1,address,4)
        body=self._exchange(0x0201,payload)
        if len(body)!=10 or body[:6]!=b'\0'+payload[1:]:raise ValueError('Register read response mismatch')
        return struct.unpack_from('<I',body,6)[0]
    def table(self):return b''.join(struct.pack('<I',self.read_word(TABLE+4*i)) for i in range(9))
    def protection_info(self):
        words=[self.read_word(PROTECTION_CONTROL+4*i) for i in range(5)]
        pointer,count=words[3:5]
        if not 0<=count<=32:raise ValueError('Unbounded protected partition list')
        if count and not (0x0818c000<=pointer and pointer+4*count<=0x083ec000) and not (0x14200000<=pointer and pointer+4*count<=0x14280000):
            raise ValueError('Protected list is outside known code or RAM address ranges')
        allowed=set(range(pointer,pointer+4*count,4))
        self._readable_words.update(allowed)
        try:identifiers=[self.read_word(pointer+4*i) for i in range(count)]
        finally:self._readable_words.difference_update(allowed-set(range(TABLE,TABLE+36,4))-set(range(PROTECTION_CONTROL,PROTECTION_CONTROL+20,4)))
        if any(i>31 for i in identifiers):raise ValueError('Unexpected protected partition identifier')
        return {'control_address':hex(PROTECTION_CONTROL),'control_words':[hex(i) for i in words],'list_pointer':hex(pointer),'ids':identifiers,'rofs_id9_listed':9 in identifiers,'list_in_ram':0x14200000<=pointer<0x14280000}
    def digest(self,area):
        body=self._exchange(0x0431,struct.pack('<BBII',0,0,*area),notification=True)
        if len(body)!=43 or struct.unpack_from('<BBBII',body)!=(0,0,0,*area):raise ValueError('Digest response target/status mismatch')
        return body[11:].hex()
    def verify_code(self):
        self.code_verified=False
        # Bank selection can change after a firmware recovery. Verify the live
        # partition map too; a cached layout file alone is not sufficient.
        from pathlib import Path
        from usb_readonly import read_page
        live=b''.join(read_page(self.row,a,relay=True)[0] for a in range(0x13000,0x13300,256))
        if len(live)!=768 or hashlib.sha256(live).hexdigest()!='ef86a93ca0f2b841fa42d3f53c75a497a85008e0ebd820623ccb6fff47e012c0':raise ValueError('Current FW partition map differs; no maintenance write allowed')
        layout_file=Path(__file__).with_name('headset-layout.local.bin')
        if layout_file.exists() and layout_file.read_bytes()!=live:raise ValueError('Cached partition map differs; no maintenance write allowed')
        if not layout_file.exists():layout_file.write_bytes(live)
        if self.digest(CODE)!=CODE_SHA:raise ValueError('Current FW permission-handling code differs from verified two-pass capture')
        self.code_verified=True
    def _write_range_word(self,address,value):
        # Never expose a generic write-register operation.
        if address not in (TABLE+4,TABLE+8):raise ValueError('Not a storage range word')
        if self.read_word(address)==value:return
        body=self._exchange(0x0200,struct.pack('<BIBI',1,address,4,value))
        # Official WriteRegister IL checks length 5 and status byte only.
        # This firmware returns four zero/reserved bytes, not an address echo.
        if len(body)!=5 or body[0]!=0:raise ValueError('Volatile range write acknowledgement mismatch')
        if self.read_word(address)!=value:raise ValueError('Volatile range readback mismatch')
    def set_range(self,start,size):
        if (start,size) not in [(0,0),(PROBE,256),(0x46e000,16384)]:raise ValueError('Unapproved write range')
        table=self.table()
        if table[:4]!=INITIAL_TABLE[:4] or table[12:]!=INITIAL_TABLE[12:]:raise ValueError('Unexpected permission table identity or other entries')
        # Disable first; no intermediate expanded range can become active.
        self._write_range_word(TABLE+8,0)
        self._write_range_word(TABLE+4,start)
        self._write_range_word(TABLE+8,size)
        expected=bytearray(INITIAL_TABLE);struct.pack_into('<II',expected,4,start,size)
        if self.table()!=expected:raise ValueError('Permission table verification failed')
    def program_unchanged_probe(self):
        expected=bytearray(INITIAL_TABLE);struct.pack_into('<II',expected,4,PROBE,256)
        if self.table()!=expected:raise ValueError('Probe requires exactly one volatile page permission')
        body=self._exchange(0x0402,struct.pack('<BBBI',0,1,crc8_page(b'\xff'*256),PROBE)+b'\xff'*256)
        parse_program_response(body,PROBE)
        return {'status':0,'programmed_pages':1,'address':hex(PROBE),'response':body.hex()}
