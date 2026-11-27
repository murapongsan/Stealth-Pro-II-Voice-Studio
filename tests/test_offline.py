# SPDX-License-Identifier: GPL-3.0-only
"""No hardware or manufacturer data required."""
from pathlib import Path
import sys,unittest,hashlib,uuid,shutil
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'App'))
from prompt_flash_plan import crc8_page,parse_program_response
import public_setup
from voice_catalog import CLIPS,sha,capacity_hint
class OfflineTests(unittest.TestCase):
    def test_crc(self):self.assertEqual(crc8_page(b'123456789'),0x45)
    def test_zero_page_is_not_success(self):
        with self.assertRaises(ValueError):parse_program_response(bytes.fromhex('00000000ff4700'),0x47ff00)
    def test_generated_assets(self):
        self.assertEqual(len(CLIPS),16)
        for key,(_,digest) in CLIPS.items():self.assertEqual(sha((ROOT/'App'/'Voices'/(key+'.mp3')).read_bytes()),digest)
    def test_mic_hint(self):self.assertGreater(capacity_hint(1584,16000),.5)
    def test_backup_rejections(self):
        for a,b in ((b'1',b'1'),(bytes(public_setup.SIZE),b'1'*public_setup.SIZE)):
            with self.assertRaises(ValueError):public_setup.validate_pair(a,b)
    def test_synthetic_install_has_no_personal_fields(self):
        # Patching the expected digest is strictly confined to this offline test.
        # Never relax this pin in production to support another firmware.
        folder=Path(__file__).parent/('.tmp-'+uuid.uuid4().hex);folder.mkdir()
        data=bytes(public_setup.SIZE);digest=hashlib.sha256(data).hexdigest()
        try:
            with patch.object(public_setup,'ORIGINAL_SHA',digest):public_setup.install_pair(data,data,folder)
            text=(folder/'FactoryBackup'/'manifest.local.json').read_text(encoding='utf-8')
            self.assertNotIn('endpoint',text);self.assertNotIn('Users',text)
        finally:
            assert folder.resolve().parent==Path(__file__).resolve().parent and folder.name.startswith('.tmp-');shutil.rmtree(folder)
if __name__=='__main__':unittest.main()
