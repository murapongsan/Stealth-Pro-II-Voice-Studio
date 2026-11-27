# SPDX-License-Identifier: GPL-3.0-only
"""Prepare and validate an offline candidate and exact restore image. No USB APIs.

This does not establish device acceptance or boot-failure recovery.
"""
from pathlib import Path
import argparse,json,struct,hashlib,datetime
from rofs_assets import parse_bank,prompt_mapping
from mp3_profile import profile

def verified_original(root):
    manifest=json.loads((root/'manifest.local.json').read_text())
    a=(root/'headset-rofs-pass1.local.bin').read_bytes();b=(root/'headset-rofs-pass2.local.bin').read_bytes()
    sha=hashlib.sha256(a).hexdigest()
    if a!=b or not manifest['identical'] or manifest['sha256_passes']!=[sha,sha]:raise ValueError('Backup verification failed')
    return a,parse_bank(a),sha

