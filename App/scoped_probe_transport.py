# SPDX-License-Identifier: GPL-3.0-only
"""One unchanged-page experiment; temporarily omit ROFS from RAM protection.

No erase, audio data, code patch, list pointer change, or update mode allowed.
"""
import struct
from bounded_prompt_transport import PromptTransport,PROTECTION_CONTROL,PROBE,RESOURCE,INITIAL_TABLE,TABLE

SLICES={
 (0x192100,0x400):'56f90417482a6f3dbf890c11206798af0be2353db6dfc6d3473f9f2178a418e7',
 (0x1a9700,0x500):'ec9ff07fcb5efe6f3414d529349350c2601fe54f8550879391c42bfc8c934b91',
 (0x23c000,0x400):'ab7b47360d866b47912d004ccfd943f35633a147b1b7a7e01c1c067a2ddb228d',
}
WORDS=['0x1','0xc','0x1420d900','0x82fc874','0x6']
IDS=[1,0,8,3,4,9]

class ScopedProbeTransport(PromptTransport):
    def __init__(self,event=None):
        super().__init__(permit_range_changes=True,event=event)
        self.protection_code_verified=False
    def _validate(self,command,payload):
        if command==0x0431 and len(payload)==10 and struct.unpack('<BBII',payload)[:2]==(0,0) and struct.unpack('<BBII',payload)[2:] in SLICES:return True
        if command==0x0200 and len(payload)==10:
            mode,address,width,value=struct.unpack('<BIBI',payload)
            if address==PROTECTION_CONTROL+16:
                return self.code_verified and self.protection_code_verified and mode==1 and width==4 and value in (5,6)
            if address==TABLE+4 and value not in (0,PROBE):return False
            if address==TABLE+8 and value not in (0,256):return False
        return super()._validate(command,payload)
    def verify_code(self):
        self.protection_code_verified=False
        super().verify_code()
        for area,expected in SLICES.items():
            if self.digest(area)!=expected:raise ValueError('Current partition protection code differs from verified two-pass capture')
        self.protection_code_verified=True
    def set_range(self,start,size):
        if (start,size) not in ((0,0),(PROBE,256)):raise ValueError('This experiment permits only the unchanged FF page')
        return super().set_range(start,size)
    def check_protection(self,count):
        info=self.protection_info()
        expected=WORDS.copy();expected[-1]=hex(count)
        if info['control_words']!=expected or info['ids']!=IDS[:count]:raise ValueError('Protected partition identity differs from pinned original')
        return info
    def set_rofs_protected(self,protected):
        current=self.read_word(PROTECTION_CONTROL+16)
        if current not in (5,6):raise ValueError('Unexpected protection list length')
        self.check_protection(current)
        if not protected:
            expected=bytearray(INITIAL_TABLE);struct.pack_into('<II',expected,4,PROBE,256)
            if self.table()!=expected:raise ValueError('Only the single unchanged probe page may be writable')
        wanted=6 if protected else 5
        if current!=wanted:
            body=self._exchange(0x0200,struct.pack('<BIBI',1,PROTECTION_CONTROL+16,4,wanted))
            if len(body)!=5 or body[0]!=0:raise ValueError('Protection count acknowledgement mismatch')
        self.check_protection(wanted)
    def program_unchanged_probe(self):
        self.check_protection(5)
        return super().program_unchanged_probe()
