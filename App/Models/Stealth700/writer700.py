"""700 Gen 3 exact-plan storage transport; no executable code/OTA updates."""
import ctypes as C,hashlib,struct,time
from reader700 import Reader,usb,assert_idle,RESOURCE_BASE,RESOURCE_SIZE
TABLE=0x14201fb0
INITIAL=bytes.fromhex('010000000000000000000000010100000000000000000000000000000000000000000000')
PROBE=RESOURCE_BASE+RESOURCE_SIZE-256

def crc8(data):
    crc=0
    for b in data:
        crc^=b
        for _ in range(8):crc=((crc<<1)^(0x31 if crc&128 else 0))&255
    return int(f'{crc:08b}'[::-1],2)

class Writer(Reader):
    def __init__(self):
        super().__init__();self.armed=False;self.pages={};self.sectors=();self.code_verified=False
    def verify_firmware(self):
        checks=super().verify_firmware();self.code_verified=True;return checks
    def allowed(self,cmd,p):
        if cmd==0x201:return len(p)==6 and p[0]==1 and p[-1]==4 and struct.unpack_from('<I',p,1)[0] in range(TABLE,TABLE+36,4)
        if not self.code_verified or not self.armed:return False
        if cmd==0x200 and len(p)==10:
            mode,a,width,v=struct.unpack('<BIBI',p)
            return mode==1 and width==4 and ((a==TABLE+4 and v in (0,*self.sectors)) or (a==TABLE+8 and v in (0,4096)))
        if cmd==0x404:return len(p)==9 and struct.unpack('<BII',p) in [(0,4096,a) for a in self.sectors]
        if cmd==0x402 and len(p)==263:
            storage,count,crc,a=struct.unpack_from('<BBBI',p)
            return storage==0 and count==1 and a%256==0 and p[7:] in self.pages.get(a,set()) and crc==crc8(p[7:])
        return False
    def exchange(self,cmd,p,notification=False):
        if not self.allowed(cmd,p):raise ValueError('Outside exact 700 Gen 3 maintenance plan')
        assert_idle()
        for _ in range(32):
            if not self.receive():break
        packet=struct.pack('<BBHH',5,0x5a,len(p)+2,cmd)+p
        for at in range(0,len(packet),59):
            chunk=packet[at:at+59];b=C.create_string_buffer((b'\x06'+bytes([len(chunk),0x80])+chunk).ljust(62,b'\0'),62);sent=usb.W.DWORD()
            if not usb.kernel.WriteFile(self.handle,b,62,C.byref(sent),None) or sent.value!=62:raise C.WinError(C.get_last_error())
            time.sleep(.015)
        pending=bytearray();deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            pending.extend(self.receive())
            if len(pending)>8192:raise ValueError('Reply too large')
            while len(pending)>=6:
                h,t,n,c=struct.unpack_from('<BBHH',pending)
                if h not in (5,0x15) or t not in (0x5b,0x5d) or not 2<=n<=4096:
                    del pending[0];continue
                if len(pending)<n+4:break
                body=bytes(pending[6:n+4]);del pending[:n+4]
                if c!=cmd:continue
                if notification and t==0x5b:
                    if body!=b'\0':raise ValueError('Erase rejected')
                    continue
                if t!=(0x5d if notification else 0x5b):raise ValueError('Unexpected reply type')
                return body
            time.sleep(.01)
        raise TimeoutError('No response; command was not retried')
    def word(self,a):
        p=struct.pack('<BIB',1,a,4);b=self.exchange(0x201,p)
        if len(b)!=10 or b[:6]!=b'\0'+p[1:]:raise ValueError('RAM read reply mismatch')
        return struct.unpack_from('<I',b,6)[0]
    def table(self):return b''.join(struct.pack('<I',self.word(TABLE+i)) for i in range(0,36,4))
    def arm(self,plan):
        self.sectors=plan.sectors
        self.pages={a:{plan.before[a-RESOURCE_BASE:a-RESOURCE_BASE+256],plan.after[a-RESOURCE_BASE:a-RESOURCE_BASE+256]} for s in self.sectors for a in range(s,s+4096,256)}
        self.armed=True
    def set_range(self,start,size):
        if (start,size)!=(0,0) and (start not in self.sectors or size!=4096):raise ValueError('Only one planned sector may be writable')
        t=self.table()
        if t[:4]!=INITIAL[:4] or t[12:]!=INITIAL[12:]:raise ValueError('Other permission records differ')
        for a,v in ((TABLE+8,0),(TABLE+4,start),(TABLE+8,size)):
            if self.word(a)==v:continue
            b=self.exchange(0x200,struct.pack('<BIBI',1,a,4,v))
            if len(b)!=5 or b[0]!=0 or self.word(a)!=v:raise ValueError('Range update could not be confirmed')
        expected=bytearray(INITIAL);struct.pack_into('<II',expected,4,start,size)
        actual=self.table()
        if actual!=expected:raise ValueError('Range table differs: actual='+actual.hex()+' expected='+expected.hex())
    def program(self,a,page):
        if len(page)!=256:raise ValueError('Bad page size')
        b=self.exchange(0x402,struct.pack('<BBBI',0,1,crc8(page),a)+page)
        if len(b)!=7 or struct.unpack('<BBBI',b)!=(0,0,1,a):raise ValueError('Actual page programming not confirmed')
    def erase(self,a):
        expected=bytearray(INITIAL);struct.pack_into('<II',expected,4,a,4096)
        if self.table()!=expected:raise ValueError('Erase target is not the enabled sector')
        b=self.exchange(0x404,struct.pack('<BII',0,4096,a),notification=True)
        if len(b)!=10 or struct.unpack('<BBII',b)!=(0,0,4096,a):raise ValueError('Erase completion mismatch')
    def read_sector(self,a):return b''.join(self.read_page(p) for p in range(a,a+4096,256))
