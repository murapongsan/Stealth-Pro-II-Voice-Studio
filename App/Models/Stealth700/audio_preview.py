"""Local MCI preview: close handles before deleting files, isolated per player."""
import ctypes
import uuid
from pathlib import Path

class AudioPreview:
    def __init__(self,folder,send=None):
        self.folder=Path(folder);self.alias='Voice700_'+uuid.uuid4().hex
        self.path=None
        self.send=send or (lambda command:ctypes.windll.winmm.mciSendStringW(command,None,0,None))
    def close(self):
        if self.path is None:return
        if self.send('close '+self.alias):raise RuntimeError('試聴音声を閉じられませんでした。アプリを終了して開き直してください。')
        old=self.path;self.path=None
        try:old.unlink(missing_ok=True)
        except OSError:pass  # A scanner can briefly hold a file; never reuse it.
    def play(self,data):
        self.close()
        self.folder.mkdir(exist_ok=True,parents=True)
        path=self.folder/('preview-'+uuid.uuid4().hex+'.mp3')
        path.write_bytes(data)
        if self.send(f'open "{path}" type mpegvideo alias {self.alias}'):
            path.unlink(missing_ok=True)
            raise RuntimeError('Windowsで試聴音声を開けませんでした。')
        self.path=path
        if self.send('play '+self.alias):
            self.close()
            raise RuntimeError('試聴の再生を開始できませんでした。')
