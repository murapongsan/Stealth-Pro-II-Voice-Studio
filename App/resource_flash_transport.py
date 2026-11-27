# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-sector ROFS transport, accepting only pinned original/candidate bytes.

This does not alter firmware code, the ROFS directory, or update metadata.
"""
import struct,hashlib
from scoped_probe_transport import ScopedProbeTransport
from bounded_prompt_transport import TABLE,PROTECTION_CONTROL,INITIAL_TABLE,RESOURCE
from prompt_flash_plan import crc8_page,parse_program_response
EMPTY_SECTOR=0x47f000
TARGET_SECTORS=(0x46e000,0x46f000,0x470000,0x471000)

def parse_erase_response(body,address):
    if len(body)!=10 or struct.unpack('<BBII',body)!=(0,0,4096,address):raise ValueError('Erase completion status/storage/size/address mismatch')

class ResourceFlashTransport(ScopedProbeTransport):
    sectors=TARGET_SECTORS
    def __init__(self,original,candidate,event=None):
        if len(original)!=RESOURCE[1] or len(candidate)!=len(original):raise ValueError('Incorrect bank length')
        # Pin both complete banks, independently of caller-provided paths.
        if hashlib.sha256(original).hexdigest()!='9116eddf525fa9005de45e7d5dbf2435600a823511b7d95f30e755e63d2b2684':raise ValueError('Original backup differs')
        if hashlib.sha256(candidate).hexdigest()!='629396c26acf7c3801cfd15ea0420906eab19770e964877731a69b60ec125d67':raise ValueError('Candidate differs')
        self.original=original;self.candidate=candidate
        self._active_sector_cache=None;self._rofs_unprotected_cache=False
        self.permitted_pages={}
        for sector in TARGET_SECTORS:
            for address in range(sector,sector+4096,256):
                offset=address-RESOURCE[0]
                self.permitted_pages[address]={original[offset:offset+256],candidate[offset:offset+256]}
        super().__init__(event=event)
    def _validate(self,command,payload):
        if command==0x200 and len(payload)==10:
            mode,a,width,value=struct.unpack('<BIBI',payload)
            if a in (TABLE+4,TABLE+8):
                return self.code_verified and self.protection_code_verified and mode==1 and width==4 and ((a==TABLE+4 and value in (0,*self.sectors)) or (a==TABLE+8 and value in (0,4096)))
        if command==0x404:
            return self.code_verified and self.protection_code_verified and len(payload)==9 and struct.unpack('<BII',payload) in [(0,4096,a) for a in self.sectors]
        if command==0x402:
            if not self.code_verified or not self.protection_code_verified or len(payload)!=263:return False
            storage,count,crc,address=struct.unpack_from('<BBBI',payload)
            return storage==0 and count==1 and payload[7:] in self.permitted_pages.get(address,set()) and crc==crc8_page(payload[7:])
        return super()._validate(command,payload)
    def set_range(self,start,size):
        if (start,size)!=(0,0) and not(start in self.sectors and size==4096):raise ValueError('Only one pinned sector can be enabled at a time')
        self._active_sector_cache=None;self._rofs_unprotected_cache=False
        table=self.table()
        if table[:4]!=INITIAL_TABLE[:4] or table[12:]!=INITIAL_TABLE[12:]:raise ValueError('Other permission records changed')
        self._write_range_word(TABLE+8,0);self._write_range_word(TABLE+4,start);self._write_range_word(TABLE+8,size)
        expected=bytearray(INITIAL_TABLE);struct.pack_into('<II',expected,4,start,size)
        if self.table()!=expected:raise ValueError('Single-sector permission verification failed')
        self._active_sector_cache=start if size else None
    def active_sector(self):
        table=self.table()
        if table[:4]!=INITIAL_TABLE[:4] or table[12:]!=INITIAL_TABLE[12:]:raise ValueError('Other permission records changed')
        address,size=struct.unpack_from('<II',table,4)
        if address not in self.sectors or size!=4096:raise ValueError('Exact single-sector permission is required')
        return address
    def set_rofs_protected(self,protected):
        self._rofs_unprotected_cache=False
        count=self.read_word(PROTECTION_CONTROL+16)
        if count not in (5,6):raise ValueError('Unexpected protected list length')
        self.check_protection(count)
        if not protected:self.active_sector()
        wanted=6 if protected else 5
        if count!=wanted:
            body=self._exchange(0x200,struct.pack('<BIBI',1,PROTECTION_CONTROL+16,4,wanted))
            if len(body)!=5 or body[0]!=0:raise ValueError('Protection write acknowledgement mismatch')
        self.check_protection(wanted)
        self._rofs_unprotected_cache=not protected
    def erase_sector(self,address):
        if address!=self.active_sector():raise ValueError('Erase does not match active sector')
        self.check_protection(5)
        body=self._exchange(0x404,struct.pack('<BII',0,4096,address),notification=True)
        parse_erase_response(body,address)
    def program_page(self,address,page):
        # The lease excludes other utility workers; Swarm II is checked on every
        # exchange. Each sector is read back before moving on. A headset reset
        # clears its primary permission and returns programmed_count=0, which is
        # rejected. Do not re-read twenty RAM words before every 256-byte page.
        try:
            sector=getattr(self,'_active_sector_cache',None)
            if sector is None or not getattr(self,'_rofs_unprotected_cache',False):
                sector=self.active_sector();self.check_protection(5)
            if address&~4095!=sector:raise ValueError('Page does not match active sector')
            body=self._exchange(0x402,struct.pack('<BBBI',0,1,crc8_page(page),address)+page)
            parse_program_response(body,address)
        except BaseException:
            self._active_sector_cache=None;self._rofs_unprotected_cache=False
            raise
