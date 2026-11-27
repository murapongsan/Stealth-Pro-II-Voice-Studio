# SPDX-License-Identifier: GPL-3.0-only
"""Offline wire plan for one verified audio-only change. No device APIs/imports.

This is a plan, not a flasher. HID continuation behavior, erase/program responses,
and recovery on the current hardware have not been validated.
"""
from pathlib import Path
import struct,json,hashlib
from prepare_prompt_patch import verified_original
from rofs_assets import parse_bank

ROOT=Path(__file__).resolve().parent
BASE=0x43e000
RESOURCE_ID=0x70

def hid_reports(packet,chunk_size=59):
    """SDK 0x180071080: repeat channel on every fragment, zero-fill tail."""
    if not packet or len(packet)>4096 or not 1<=chunk_size<=59:raise ValueError('Invalid bounded HID packet')
    return [(b'\x06'+bytes([len(part),0x80])+part).ljust(62,b'\0') for at in range(0,len(packet),chunk_size) if (part:=packet[at:at+chunk_size])]

def crc8_page(data):
    """SDK CRC: normal poly 0x31, init 0, reflected output (0x1800bc530).

    Input is consumed MSB-first after the SDK's byte-reversal/LSB shift pair.
    This is deliberately NOT CRC-8/MAXIM's reflected-input convention.
    """
    crc=0
    for byte in data:
        crc^=byte
        for _ in range(8):crc=((crc<<1)^(0x31 if crc&0x80 else 0))&255
    return int(f'{crc:08b}'[::-1],2)

def parse_digest_response(body):
    if len(body)!=43:raise ValueError('Unexpected digest response size')
    status,storage,kind,address,size,digest=struct.unpack('<BBBII32s',body)
    if (status,storage,kind,address,size)!=(0,0,0,BASE,0x42000):
        raise ValueError('Digest response status or target mismatch')
    return digest.hex()

def parse_program_response(body,address):
    # Current FW 0x081d2384: byte 2 increments only after an actual page write.
    # A range-rejected page can return status 0 with programmed_count 0.
    if len(body)!=7:raise ValueError('Unexpected one-page program response size')
    status,storage,programmed_count,echo=struct.unpack('<BBBI',body)
    if status!=0 or storage!=0 or echo!=address:raise ValueError('Program status/storage/address mismatch')
    if programmed_count!=1:raise ValueError('No page was programmed; status zero alone is not success')
    return True

def program_packet(address,page):
    if not BASE+0x30000<=address<BASE+0x34000 or address%256 or len(page)!=256:
        raise ValueError('Page outside the four planned resource sectors')
    payload=struct.pack('<BBBI',0,1,crc8_page(page),address)+page
    return struct.pack('<BBHH',5,0x5a,len(payload)+2,0x402)+payload

def erase_packet(address):
    if address not in [BASE+x for x in (0x30000,0x31000,0x32000,0x33000)]:
        raise ValueError('Erase outside the four planned resource sectors')
    # SDK 0x180080700 appends storage, SIZE, then ADDRESS.
    payload=struct.pack('<BII',0,4096,address)
    return struct.pack('<BBHH',5,0x5a,len(payload)+2,0x404)+payload

