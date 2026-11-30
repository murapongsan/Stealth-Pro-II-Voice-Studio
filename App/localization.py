# SPDX-License-Identifier: GPL-3.0-only
"""Data-only UTF-8 translations; invalid placeholders fall back to English."""
import json,string,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
LANGUAGES={'ja':'日本語','en':'English','ko':'한국어','zh-CN':'简体中文','zh-TW':'繁體中文','de':'Deutsch','fr':'Français','it':'Italiano','es':'Español'}
def load_settings():
    try:
        value=json.loads((ROOT/'State/preferences.json').read_text(encoding='utf-8'))
        if value.get('language') not in LANGUAGES:value['language']='ja'
        if value.get('model') not in ('Stealth Pro II','Stealth 700 Gen 3'):value['model']='Stealth 700 Gen 3'
        return value
    except (OSError,ValueError,AttributeError):return {}
def save_settings(value):
    p=ROOT/'State/preferences.json';p.parent.mkdir(exist_ok=True)
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,p)
def fields(s):
    result=[]
    for _,key,spec,conversion in string.Formatter().parse(s):
        if key is not None:
            if not key.startswith('v') or not key[1:].isdigit() or spec not in ('',',') or conversion:raise ValueError('Invalid translation placeholder')
            result.append((key,spec))
    return sorted(result)
class Translator:
    def __init__(self,language='ja'):
        self.language=language if language in LANGUAGES else 'ja'
        self.english=self.load('en');self.messages=self.load(self.language)
    def load(self,language):
        try:
            p=ROOT/'Languages'/(language+'.json')
            if p.stat().st_size>1024*1024:return {}
            d=json.loads(p.read_text(encoding='utf-8'))['messages'];result={}
            for k,v in d.items():
                try:
                    if isinstance(k,str) and isinstance(v,str) and fields(k)==fields(v):result[k]=v
                except ValueError:continue
            return result
        except (OSError,ValueError,KeyError,TypeError):return {}
    def text(self,source,**values):
        template=self.messages.get(source,self.english.get(source,source))
        return template.format_map(values) if values else template
    def clip(self,row):
        r=dict(row);label=r['label'];r['label']=self.text(label)
        if self.language!='ja':
            r['purpose']=self.text('用途はファイル名から推定しています。実際の操作との対応が未確認の項目があります。')
            if row['key']=='00cd':r['purpose']+=' '+self.text('この「オン」はマイクが使用可能な状態を意味します。')
            if not r['preset']:r['text']=self.text('付属なし（持ち込み音声を使用）')
        return r
    def phase(self,phase):
        if phase in self.messages or phase in self.english:return self.text(phase)
        if phase in ('completed',):return self.text('完了：')
        if phase in ('failed',):return self.text('停止：')
        return self.text('処理中')
    def error(self,error):
        pairs=[('VLC media player is required','変換にはVLCが必要です。元の周波数・容量を維持します。'),('Another Voice Studio operation','処理中です。完了するまでお待ちください。'),('timed out','応答がありません。接続と処理記録を確認してください。自動再送はしていません。'),('Swarm II is running','Swarm IIを終了してください。'),('Two matching factory backups','初回バックアップが必要です。「バックアップ・復元」を開いてください。')]
        if error in self.english or error in self.messages:return self.text(error)
        for needle,key in pairs:
            if needle in error:return self.text(key)
        return self.text('処理記録を確認してください。')+'\n'+self.text('技術的な詳細：')+error
