# SPDX-License-Identifier: GPL-3.0-only
"""Native, offline Stealth Pro II voice utility. USB work lives in fixed workers."""
import os,sys,json,subprocess,datetime,ctypes
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
from state_store import save_json

ROOT=Path(__file__).resolve().parent
NAVY='#00007d';PURPLE='#7538ff'
LABELS={'startup':'電源オン','goodbye':'電源オフ','usb':'USB接続','one':'接続先1','two':'接続先2','three':'接続先3','four':'接続先4','xbox':'Xbox','playstation':'PlayStation','bluetooth-connected':'Bluetooth接続','bluetooth-disconnected':'Bluetooth切断','bluetooth-pairing':'Bluetoothペアリング','battery-low':'バッテリー低下','not-connected':'未接続'}

def read_json(path,default=None):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default
def friendly(error):
    pairs=[('Swarm II is running','Swarm IIを終了してから、もう一度接続を確認してください。'),('Need exactly one known transmitter endpoint','対応する送信機を1台接続し、ヘッドセットの電源を入れてください。'),('Another Voice Studio operation','別の処理が実行中です。完了してから操作してください。'),('timed out','本体からの応答がありません。自動再送はしていません。接続・電源と処理記録を確認してください。'),('Current FW','現在のFWは検証済みの版と異なります。書き込みを行わず停止しました。'),('Current partition protection code','現在のFWは検証済みの版と異なります。書き込みを行わず停止しました。'),('original exactly','本体の音声が元データと異なります。書き込みを停止しました。'),('voice trial was already started','書き込みを開始した記録があります。先に元音声への復元を行ってください。')]
    for needle,text in pairs:
        if needle in error:return text
    return '処理を完了できませんでした。「処理記録」に詳細を保存しています。\n'+error[:220]

class Studio(tk.Tk):
    def __init__(self,demo=False):
        super().__init__();self.demo=demo;self.job=None;self.log_stream=None;self.bank=None;self.checked=False;self.recoverable=False;self.backed_up=False;self.record=None
        self.title('Stealth Pro II Voice Studio — 非公式 音声ユーティリティー')
        self.app_icon=tk.PhotoImage(width=32,height=32);self.app_icon.put(PURPLE,to=(0,0,32,32))
        for x,y in ((6,12),(11,7),(16,4),(21,9),(26,13)):self.app_icon.put('white',to=(x,y,x+2,32-y))
        self.iconphoto(True,self.app_icon)
        self.geometry('1100x830');self.minsize(980,760)
        self.style=ttk.Style(self);self.style.theme_use('clam')
        self.settings=read_json(ROOT/'voice-studio-settings.local.json',{})
        self.validation=read_json(ROOT/'hardware-validation.local.json',{})
        self.theme=tk.StringVar(value=self.settings.get('theme','ライト'))
        self.connection=tk.StringVar(value='未確認');self.bank_text=tk.StringVar(value='接続を確認してください')
        self.backup_text=tk.StringVar(value='元データ：初回バックアップが必要です')
        self.status=tk.StringVar(value='まず接続を確認してください。起動しただけでは書き込みません。')
        self.phrase=tk.StringVar(value='USBにつながったよ。');self.voice_name=tk.StringVar(value='USB接続')
        self.preview_note=tk.StringVar(value='書き込み対応：USB接続の案内1件。他の案内は試聴のみです。')
        self.progress=tk.DoubleVar(value=0);self.risk=tk.BooleanVar(value=False)
        header=tk.Frame(self,bg=NAVY,padx=25,pady=18);header.pack(fill='x')
        tk.Label(header,text='VOICE STUDIO',fg='white',bg=NAVY,font=('Segoe UI',22,'bold')).pack(side='left')
        tk.Label(header,text='Stealth Pro II\n非公式・個体専用',fg='#d2d2f0',bg=NAVY,justify='left').pack(side='left',padx=20)
        switch=ttk.Combobox(header,textvariable=self.theme,values=['ライト','ダーク'],width=8,state='readonly');switch.pack(side='right');switch.bind('<<ComboboxSelected>>',lambda e:self.apply_theme())
        viewport=ttk.Frame(self);viewport.pack(fill='both',expand=True)
        self.canvas=tk.Canvas(viewport,highlightthickness=0,borderwidth=0)
        scroll=ttk.Scrollbar(viewport,orient='vertical',command=self.canvas.yview);scroll.pack(side='right',fill='y')
        self.canvas.configure(yscrollcommand=scroll.set);self.canvas.pack(side='left',fill='both',expand=True)
        self.body=ttk.Frame(self.canvas,padding=(24,18));body_id=self.canvas.create_window((0,0),window=self.body,anchor='nw')
        self.body.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(body_id,width=e.width))
        self.bind('<MouseWheel>',lambda e:self.canvas.yview_scroll(-int(e.delta/120),'units') if e.widget.winfo_class()!='TCombobox' else None)
        intro=ttk.Frame(self.body);intro.pack(fill='x',pady=(0,10))
        ttk.Label(intro,text='声の設定を、ひとつの画面で。',style='Title.TLabel').pack(anchor='w')
        ttk.Label(intro,text='①接続を確認 → ②音声を試聴・バックアップ → ③本体へ書き込み',style='Muted.TLabel').pack(anchor='w',pady=(5,0))
        device=ttk.LabelFrame(self.body,text='1  接続と元データ',padding=15);device.pack(fill='x',pady=(0,12))
        row=ttk.Frame(device);row.pack(fill='x')
        ttk.Label(row,textvariable=self.connection,style='Strong.TLabel').pack(side='left')
        self.check_button=ttk.Button(row,text='接続を確認',command=lambda:self.start('inspect'));self.check_button.pack(side='right')
        ttk.Label(device,textvariable=self.bank_text,style='Muted.TLabel').pack(anchor='w',pady=(6,0))
        ttk.Label(device,textvariable=self.backup_text,style='Muted.TLabel').pack(anchor='w',pady=(6,0))
        self.middle=ttk.Frame(self.body);self.middle.pack(fill='x')
        audio=ttk.LabelFrame(self.middle,text='2  案内を選ぶ・試聴する',padding=15);audio.pack(side='left',fill='both',expand=True,padx=(0,12))
        self.voices=read_json(ROOT/'Voices'/'prompts.json',{}).get('clips',[])
        values=[LABELS.get(c['key'],c['key']) for c in self.voices]
        self.voice_box=ttk.Combobox(audio,textvariable=self.voice_name,values=values,state='readonly',width=27);self.voice_box.pack(anchor='w');self.voice_box.bind('<<ComboboxSelected>>',self.select_voice)
        ttk.Label(audio,textvariable=self.phrase,style='Phrase.TLabel',wraplength=450).pack(anchor='w',pady=(14,10))
        preview=ttk.Frame(audio);preview.pack(anchor='w')
        ttk.Button(preview,text='▶ 選んだ音声を試聴',command=self.play).pack(side='left',padx=(0,8))
        ttk.Button(preview,text='■ 停止',command=self.stop_audio).pack(side='left')
        ttk.Label(audio,textvariable=self.preview_note,style='Muted.TLabel',wraplength=470).pack(anchor='w',pady=(12,0))
        backup=ttk.LabelFrame(self.middle,text='バックアップ',padding=15);backup.pack(side='right',fill='both')
        ttk.Label(backup,text='本体の音声領域を2回読み、\n一致を確認して保存します。',style='Muted.TLabel').pack(anchor='w',pady=(0,12))
        self.backup_button=ttk.Button(backup,text='本体をバックアップ',command=lambda:self.start('backup'));self.backup_button.pack(fill='x')
        ttk.Button(backup,text='保存先を開く',command=lambda:self.open_folder(ROOT/'Backups')).pack(fill='x',pady=(8,0))
        write=ttk.LabelFrame(self.body,text='3  USB接続時の案内を書き換える',padding=15);write.pack(fill='x',pady=12)
        ttk.Label(write,text='書き込み内容：「USBにつながったよ。」',style='Strong.TLabel').pack(anchor='w')
        verified=self.validation.get('voice_write_verified') and self.validation.get('restore_verified')
        note='実機確認：音声の書き込み・全体照合・元データへの復元。本体での再生確認は未完了です。' if verified else '実機確認：空きページへの同内容の書き込み。音声差し替え・消去後の復元・本体再生は未検証です。'
        ttk.Label(write,text=note,style='Warning.TLabel',wraplength=980).pack(anchor='w',pady=(7,5))
        ttk.Label(write,text='音声を含む4ブロックだけを処理します。FWコードは変更しません。起動不能時の復旧は保証できません。',style='Muted.TLabel',wraplength=980).pack(anchor='w')
        self.risk_check=ttk.Checkbutton(write,text='実験機能の制約を確認し、電源・送信機を接続したまま実行します',variable=self.risk,command=self.update_buttons);self.risk_check.pack(anchor='w',pady=10)
        controls=ttk.Frame(write);controls.pack(fill='x')
        self.write_button=ttk.Button(controls,text='USB案内を本体へ書き込む',style='Accent.TButton',command=lambda:self.start('write'));self.write_button.pack(side='left')
        self.restore_button=ttk.Button(controls,text='元の音声へ戻す',command=lambda:self.start('restore'));self.restore_button.pack(side='left',padx=10)
        self.write_hint=tk.StringVar();ttk.Label(write,textvariable=self.write_hint,style='Muted.TLabel').pack(anchor='w',pady=(10,0))
        footer=ttk.LabelFrame(self,text='処理状況',padding=12);footer.pack(side='bottom',fill='x',padx=24,pady=(0,12))
        ttk.Label(footer,textvariable=self.status,wraplength=960).pack(anchor='w')
        self.bar=ttk.Progressbar(footer,variable=self.progress,maximum=100);self.bar.pack(fill='x',pady=10)
        self.detail=ttk.Label(footer,text='');self.detail.pack(anchor='w')
        bottom=ttk.Frame(footer);bottom.pack(fill='x',pady=(8,0))
        ttk.Button(bottom,text='処理記録を開く',command=lambda:self.open_folder(ROOT/'Logs')).pack(side='left')
        ttk.Button(bottom,text='使い方・対応範囲',command=lambda:os.startfile(str(ROOT.parent/'はじめに.txt'))).pack(side='left',padx=8)
        ttk.Label(bottom,text='ローカル処理 / 外部通信なし / 管理者権限不要',style='Muted.TLabel').pack(side='right')
        self.protocol('WM_DELETE_WINDOW',self.close);self.apply_theme();self.update_buttons()
        if not demo:self.after(600,lambda:self.start('inspect'))
    def apply_theme(self):
        dark=self.theme.get()=='ダーク';bg='#181827' if dark else '#f7f5ff';fg='#f5f4ff' if dark else '#111145';muted='#c4c0dd' if dark else '#625e7b';panel='#222237' if dark else '#ffffff'
        self.configure(bg=bg)
        self.canvas.configure(bg=bg)
        self.style.configure('.',background=bg,foreground=fg,font=('Yu Gothic UI',10))
        self.style.configure('TFrame',background=bg);self.style.configure('TLabelframe',background=bg,bordercolor='#494264' if dark else '#d2c9ef')
        self.style.configure('TLabelframe.Label',background=bg,foreground=fg,font=('Yu Gothic UI',11,'bold'))
        self.style.configure('TLabel',background=bg,foreground=fg);self.style.configure('Muted.TLabel',foreground=muted)
        self.style.configure('Title.TLabel',font=('Yu Gothic UI',19,'bold'));self.style.configure('Strong.TLabel',font=('Yu Gothic UI',11,'bold'));self.style.configure('Phrase.TLabel',font=('Yu Gothic UI',17,'bold'))
        self.style.configure('Warning.TLabel',foreground='#ffcc7c' if dark else '#8b4c00')
        self.style.configure('TButton',background=panel,foreground=fg,padding=(12,7),bordercolor='#67598c' if dark else '#c4b7e8')
        self.style.map('TButton',background=[('active','#423366' if dark else '#eee8ff')],foreground=[('disabled','#858092' if dark else '#928aab')])
        self.style.configure('Accent.TButton',background=PURPLE,foreground='white');self.style.map('Accent.TButton',background=[('disabled','#454057' if dark else '#d6c8ff'),('active','#5a00b4')],foreground=[('disabled','#aaa3bb' if dark else '#716681')])
        self.style.configure('TCheckbutton',background=bg,foreground=fg);self.style.map('TCheckbutton',background=[('active',bg)],foreground=[('disabled',muted)])
        self.style.configure('TCombobox',fieldbackground=panel,background=panel,foreground=fg,arrowcolor=fg);self.style.map('TCombobox',fieldbackground=[('readonly',panel)],foreground=[('readonly',fg)])
        self.option_add('*TCombobox*Listbox.background',panel);self.option_add('*TCombobox*Listbox.foreground',fg)
        self.style.configure('Horizontal.TProgressbar',background=PURPLE,troughcolor='#383249' if dark else '#e9e0ff')
        if not self.demo:save_json(ROOT/'voice-studio-settings.local.json',{'theme':self.theme.get()})
    def select_voice(self,event=None):
        selected=self.current_voice();self.phrase.set(selected.get('text',''))
        self.preview_note.set('書き込み対応：USB接続の案内1件です。' if selected.get('key')=='usb' else 'この案内はPCでの試聴のみ対応しています。本体へは書き込みません。')
        self.update_buttons()
    def current_voice(self):return next((c for c in self.voices if LABELS.get(c['key'],c['key'])==self.voice_name.get()),{})
    def stop_audio(self):ctypes.windll.winmm.mciSendStringW('close voice_preview',None,0,None)
    def play(self):
        self.stop_audio();clip=self.current_voice();path=ROOT/'Voices'/(clip.get('key','usb')+'.mp3')
        if not path.is_file():messagebox.showerror('試聴できません','音声ファイルが見つかりません。');return
        result=ctypes.windll.winmm.mciSendStringW(f'open "{path}" type mpegvideo alias voice_preview',None,0,None)
        if not result:ctypes.windll.winmm.mciSendStringW('play voice_preview',None,0,None)
        else:messagebox.showerror('試聴できません','Windowsの音声再生機能でファイルを開けませんでした。')
    def open_folder(self,path):path.mkdir(parents=True,exist_ok=True);os.startfile(str(path))
    def update_buttons(self):
        busy=self.job is not None
        journal=read_json(ROOT/'usb-voice-write.local.json',{}) or {}
        needs_restore=journal.get('destructive_request_started') and (not journal.get('restored') or self.bank!='original')
        for button,allowed in ((self.check_button,True),(self.backup_button,self.checked),(self.write_button,self.checked and self.bank=='original' and self.backed_up and self.risk.get() and self.current_voice().get('key')=='usb'),(self.restore_button,(self.checked or self.recoverable) and bool(needs_restore))):
            button.configure(state='normal' if allowed and not busy else 'disabled')
        self.voice_box.configure(state='disabled' if busy else 'readonly');self.risk_check.configure(state='disabled' if busy else 'normal')
        self.write_hint.set('処理中は終了・電源の切断をしないでください。' if busy else '書き込みには、接続確認・本体バックアップ・USB接続の選択・制約の確認が必要です。')
    def start(self,action):
        if self.job or self.demo:return
        if action in ('write','restore'):
            text='USB接続時の案内1件を変更します。\n本体での新音声再生は未確認の実験機能です。\nヘッドセットと送信機の電源・接続を維持してください。' if action=='write' else '記録された元の音声データへ戻します。\n復元にも本体の消去・書き込みを伴います。'
            if not messagebox.askokcancel('本体への書き込みを開始',text,icon='warning',parent=self):return
        stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f');logs=ROOT/'Logs';logs.mkdir(exist_ok=True)
        self.log_path=logs/(stamp+'-'+action+'.txt');self.log_stream=self.log_path.open('w',encoding='utf-8')
        executable=Path(sys.executable)
        if executable.name.lower()=='pythonw.exe':executable=executable.with_name('python.exe')
        command=[str(executable),'-u',str(ROOT/('voice_service.py' if action in ('inspect','backup') else 'write_usb_voice.py'))]
        command+=([action] if action in ('inspect','backup') else ['--write-usb-voice' if action=='write' else '--restore-original'])
        self.started=datetime.datetime.now(datetime.timezone.utc);self.action=action;self.record=None;self.progress.set(0);self.bar.configure(mode='indeterminate');self.bar.start(20)
        self.status.set({'inspect':'接続と本体の状態を確認しています…','backup':'本体の音声領域を読み出しています。数分かかることがあります。','write':'本体へ書き込み中です。電源・接続を維持してください。','restore':'元の音声へ復元中です。電源・接続を維持してください。'}[action])
        env=os.environ.copy();env['PYTHONIOENCODING']='utf-8';env['PYTHONUTF8']='1'
        try:self.job=subprocess.Popen(command,cwd=ROOT,stdout=self.log_stream,stderr=subprocess.STDOUT,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),shell=False)
        except OSError as error:
            self.log_stream.close();self.log_stream=None;self.bar.stop();self.status.set(friendly(str(error)));self.job=None;self.update_buttons();return
        self.update_buttons();self.after(400,self.poll)
    def latest_record(self):
        paths=[ROOT/'voice-service.local.json'] if self.action in ('inspect','backup') else [ROOT/'usb-voice-write.local.json'] if self.action=='write' else list(ROOT.glob('usb-voice-restore-*.local.json'))
        valid=[]
        for path in paths:
            data=read_json(path,{})
            try:
                if datetime.datetime.fromisoformat(data['utc'])>=self.started:valid.append((data['utc'],data))
            except (KeyError,ValueError,TypeError):pass
        return max(valid,key=lambda x:x[0])[1] if valid else None
    def poll(self):
        self.record=self.latest_record() or self.record
        if self.record:
            steps=self.record.get('steps',[])
            if self.action=='backup' and self.record.get('phase')=='backup':
                self.bar.stop();self.bar.configure(mode='determinate');self.progress.set(self.record.get('progress',0));self.detail.configure(text=f'読み出し・照合 {self.progress.get():.0f}%')
            elif steps:
                pages=sum(s['step']=='page_completed' for s in steps);sectors=sum(s['step'] in ('sector_verified','sector_already_matches') for s in steps)
                self.bar.stop();self.bar.configure(mode='determinate');self.progress.set(min(99,pages*100/64));self.detail.configure(text=f'ページ {pages}/64 ・ブロック照合 {sectors}/4')
            elif self.record.get('phase')=='checking_partial_bank':
                self.detail.configure(text=f"復元前の照合：{self.record.get('verification_pages',0)}/{self.record.get('verification_total',0)} ページ")
        result=self.job.poll()
        if result is None:self.after(400,self.poll);return
        self.log_stream.close();self.log_stream=None;self.job=None;self.bar.stop();self.bar.configure(mode='determinate')
        self.record=self.latest_record() or self.record or {}
        if self.record:save_json(self.log_path.with_suffix('.json'),self.record)
        okay=result==0 and bool(self.record.get('success') if self.action in ('inspect','backup') else self.record.get('bank_verified'))
        if okay:
            self.progress.set(100)
            if self.action in ('inspect','backup'):
                self.bank=self.record.get('bank_state');self.checked=bool(self.record.get('permissions_restored') and self.record.get('partition_protection_restored'))
                self.recoverable=bool(self.record.get('recovery_controls_available'))
                self.backed_up=bool(self.record.get('original_backup_verified'))
                if self.backed_up:self.backup_text.set('元データ：2回一致の控えと本体を照合済み。再バックアップは任意です。')
                self.connection.set('● 接続済み・対象FWを照合済み' if self.checked else '保護状態の確認が必要です')
                self.bank_text.set({'original':'本体：元の音声データと一致','custom':'本体：カスタム音声データと一致','unknown':'本体：既知の音声データと異なります。書き込みはできません。'}.get(self.bank,'未確認'))
                if self.action=='backup':self.backed_up=bool(self.record.get('backup_verified'));self.backup_text.set('本体のバックアップ：2回の読み出しが一致しました。')
            else:
                self.bank='original' if self.action=='restore' else 'custom';self.bank_text.set('本体：元の音声へ復元・全体照合済み' if self.action=='restore' else '本体：書き込み・全体照合済み。本体で音声の再生確認が必要です。');self.backed_up=False
            self.status.set({'inspect':'接続と元データの確認が完了しました。','backup':'バックアップを保存しました。','write':'書き込みと照合が完了しました。本体でUSB接続の案内を確認してください。','restore':'元の音声への復元と照合が完了しました。'}[self.action])
        else:
            self.checked=False;self.recoverable=False;self.connection.set('確認が必要です')
            error=self.record.get('error')
            if not error:
                text=self.log_path.read_text(encoding='utf-8',errors='replace');error=text.strip().splitlines()[-1] if text.strip() else 'Unknown error'
            self.status.set(friendly(error))
            if self.action in ('write','restore'):messagebox.showerror('処理を停止しました','自動再送は行っていません。接続を確認し、処理記録を確認してください。\n変更が始まっている場合は「元の音声へ戻す」を使用してください。',parent=self)
        self.detail.configure(text='記録：'+self.log_path.name);self.update_buttons()
    def close(self):
        if self.job:
            messagebox.showinfo('処理中です','処理が完了するまで画面を閉じられません。電源・接続を維持してください。',parent=self);return
        self.stop_audio();self.destroy()
if __name__=='__main__':Studio(demo='--demo' in sys.argv).mainloop()
