# SPDX-License-Identifier: GPL-3.0-only
"""Catalog/import UI built on the existing native Voice Studio window."""
import importlib.util,importlib.machinery,json,os,sys,datetime,subprocess,uuid,math
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from state_store import save_json
ROOT=Path(__file__).resolve().parent
loader=importlib.machinery.SourceFileLoader('studio_base',str(ROOT/'voice_studio.pyw'))
spec=importlib.util.spec_from_loader(loader.name,loader);base=importlib.util.module_from_spec(spec);loader.exec_module(base)
base.LABELS.update({'mic-mute-on':'マイクミュートON（候補）','mic-mute-off':'マイクミュートOFF（候補）'})
from voice_catalog import MIC_KEYS
read_json=base.read_json
def explain_error(error):
    for needle,message in [('exceeds device capacity','本体の保存容量を超えます。秒数を短くするか、速度調整・末尾カットを選んでください。'),('exceeds chosen duration','指定の秒数を超えます。上限秒数を増やすか、速度調整・末尾カットを選んでください。'),('VLC media player is required','音声変換には、標準の場所にインストールされたVLC media playerが必要です。')]:
        if needle in error:return message
    return base.friendly(error)
class Studio(base.Studio):
    def __init__(self,demo=False):
        self._v2_ready=False;super().__init__(demo=True);self.demo=demo
        self.title('Stealth Pro II Voice Studio v0.3.0 — 非公式 音声ユーティリティー')
        self.custom_keys=[];self.variant=tk.StringVar(value='付属の音声');self.input_path=tk.StringVar();self.seconds=tk.StringVar(value='1.5');self.fit=tk.StringVar(value='超過したら停止');self.target_caption=tk.StringVar()
        preview=next(c for c in self.voice_box.master.winfo_children() if isinstance(c,ttk.Frame))
        self.original_preview_button=ttk.Button(preview,text='元の音を試聴',command=self.play_original);self.original_preview_button.pack(side='left',padx=8)
        write=self.write_button.master.master;write.configure(text='3  選んだ案内を書き換える')
        for child in write.winfo_children():
            if isinstance(child,ttk.Label):
                text=str(child.cget('text'))
                if text.startswith('書き込み内容'):child.configure(text='',textvariable=self.target_caption)
                elif text.startswith('実機確認'):child.configure(text='USB案内の転送・復元は実機確認済みです。他の案内と持ち込み音声の本体再生は未検証です。')
                elif text.startswith('音声を含む'):child.configure(text='関係するブロックだけを転送し、同じブロックの他の案内を保持します。起動不能時の復旧は保証できません。')
        self.write_button.configure(text='選んだ案内を書き込む')
        self.restore_button.configure(text='選んだ案内を元に戻す')
        controls=self.write_button.master
        self.restore_all_button=ttk.Button(controls,text='全案内を元に戻す',command=lambda:self.start('restore_all'));self.restore_all_button.pack(side='left',padx=(0,8))
        self.recover_button=ttk.Button(controls,text='中断した処理を元に戻す',command=lambda:self.start('recover'));self.recover_button.pack(side='left')
        bottom=self.detail.master.winfo_children()[-1]
        ttk.Button(bottom,text='書き込み操作へ ↓',command=lambda:self.canvas.yview_moveto(max(0,write.winfo_y()-10)/max(1,self.body.winfo_height()))).pack(side='left',padx=8)
        form=ttk.LabelFrame(self.body,text='持ち込み音声の取り込み（本体にはまだ書き込みません）',padding=14);form.pack(fill='x',before=write,pady=(12,0))
        line=ttk.Frame(form);line.pack(fill='x')
        ttk.Label(line,text='使用する音声').pack(side='left')
        self.variant_box=ttk.Combobox(line,textvariable=self.variant,values=['付属の音声','持ち込み音声'],state='readonly',width=17);self.variant_box.pack(side='left',padx=8);self.variant_box.bind('<<ComboboxSelected>>',self.select_voice)
        self.file_button=ttk.Button(line,text='音声ファイルを選ぶ',command=self.choose_file);self.file_button.pack(side='left')
        self.import_details=ttk.Frame(form)
        self.file_name=tk.StringVar(value='WAV / MP3')
        ttk.Label(self.import_details,textvariable=self.file_name,style='Muted.TLabel',wraplength=940).pack(anchor='w',pady=6)
        line=ttk.Frame(self.import_details);line.pack(fill='x')
        ttk.Label(line,text='上限秒数（目安）').pack(side='left');ttk.Entry(line,textvariable=self.seconds,width=7).pack(side='left',padx=8)
        self.fit_box=ttk.Combobox(line,textvariable=self.fit,values=['超過したら停止','速度調整（声の高さも変化）','末尾をカット'],state='readonly',width=29);self.fit_box.pack(side='left',padx=(0,8))
        self.import_button=ttk.Button(line,text='容量に合わせて変換',command=lambda:self.start('import'));self.import_button.pack(side='left')
        ttk.Label(self.import_details,text='まず音質を調整して容量内に収めます。速度調整・カットは選んだ場合のみ適用します。変換後は試聴してください。\n変換にはこのPCのVLCを利用します。入力は60秒未満・64MB以下、秒数指定は0.2～30秒です。',style='Muted.TLabel',wraplength=980).pack(anchor='w',pady=(7,0))
        self.setup_panel=ttk.LabelFrame(self.body,text='初回の準備：元音声は同梱していません',padding=12)
        self.setup_panel.pack(fill='x',before=self.middle,pady=(0,12))
        ttk.Label(self.setup_panel,text='自分の本体から元音声を2回読み取るか、自分で保存した元バックアップを取り込んでください。\n本体からの取得は読み取りのみです。既に音声を変更している場合は元バックアップが必要です。',style='Muted.TLabel',wraplength=980).pack(anchor='w')
        setup_controls=ttk.Frame(self.setup_panel);setup_controls.pack(fill='x',pady=(8,0))
        self.setup_device_button=ttk.Button(setup_controls,text='本体から元データを取得（読み取りのみ）',command=lambda:self.start('initialize_device'));self.setup_device_button.pack(side='left')
        self.setup_import_button=ttk.Button(setup_controls,text='自分の元バックアップを選ぶ',command=self.choose_factory_backup);self.setup_import_button.pack(side='left',padx=8)
        if self.factory_ready():self.setup_panel.pack_forget()
        self._v2_ready=True;self.select_voice();self.update_buttons()
        if not demo:
            if not self.factory_ready():
                self.status.set('初回の準備が必要です。元音声を同梱していないため、バックアップを取得または取り込んでください。');return
            try:
                from voice_migration import migrate_previous
                copied=migrate_previous(ROOT)
                if copied:self.status.set('前の版から引き継ぎました：'+'、'.join(copied))
            except (OSError,ValueError,KeyError,RuntimeError) as e:
                self.status.set('データの引き継ぎを停止しました。旧版の処理を終了して再起動してください。 '+str(e));return
            self.after(600,lambda:self.start('inspect'))
    def factory_ready(self):
        try:
            from public_setup import validate_pair
            folder=ROOT/'FactoryBackup';validate_pair((folder/'headset-rofs-pass1.local.bin').read_bytes(),(folder/'headset-rofs-pass2.local.bin').read_bytes())
            data=read_json(folder/'manifest.local.json',{})
            from voice_catalog import ORIGINAL_SHA
            return data.get('identical') is True and data.get('sha256_passes')==[ORIGINAL_SHA,ORIGINAL_SHA]
        except (OSError,ValueError):return False
    def choose_factory_backup(self):
        folder=filedialog.askdirectory(parent=self,title='自分の元バックアップのフォルダーを選択')
        if folder:self.factory_folder=folder;self.start('initialize_import')
    def imported(self):
        key=self.current_voice().get('key');rows=read_json(ROOT/'CustomVoices'/'registry.json',[])
        return next((r for r in reversed(rows) if r.get('key')==key),None)
    def choose_file(self):
        name=filedialog.askopenfilename(parent=self,title='置き換える音声を選択',filetypes=[('音声','*.wav *.mp3')])
        if name:self.input_path.set(name);self.file_name.set(Path(name).name);self.variant.set('持ち込み音声');self.select_voice()
    def select_voice(self,event=None):
        if not self._v2_ready:return
        voice=self.current_voice();key=voice.get('key');row=self.imported()
        if self.variant.get()=='持ち込み音声':self.import_details.pack(fill='x')
        else:self.import_details.pack_forget()
        from voice_catalog import capacity_hint
        capacity=voice.get('original_capacity',0);rate=voice.get('sample_rate',16000);estimate=capacity_hint(capacity,rate)
        info=f'保存容量 {capacity} bytes / {rate} Hz・モノラル / 最低音質で約{estimate:.1f}秒が目安。'
        if self.variant.get()=='持ち込み音声' and row:
            self.phrase.set('持ち込み：'+row.get('source_name','音声'))
            adjustment={'none':'なし','speed':'速度変更（声の高さも変化）','trim':'末尾カット'}.get(row.get('adjustment'),'なし')
            self.preview_note.set(f"変換後 {row.get('output_seconds','?')}秒 / {row.get('bitrate_kbps','?')} kbps / 調整：{adjustment}\n音声 {row.get('encoded_bytes','?')} bytes / 保存容量 {row.get('capacity','?')} bytes。")
        elif self.variant.get()=='持ち込み音声':
            self.phrase.set('持ち込み音声は未登録です');self.preview_note.set(info+'\nファイルを選んで変換してください。')
        else:
            self.phrase.set(voice.get('text',''));self.preview_note.set(info+'\n'+('電源オンは管理情報と同じブロックのため、書き込み時に追加確認があります。' if key=='startup' else '選んだ案内だけを書き換えます。ほかのカスタム音声は保持します。'))
        if key in MIC_KEYS:self.preview_note.set(self.preview_note.get()+'\nマイク開閉ファイルから推定した候補です。実際のミュート操作との対応は未確認です。')
        self.target_caption.set('対象：'+self.voice_name.get()+' / '+self.variant.get());self.update_buttons()
    def play_original(self):
        try:
            from voice_catalog import Catalog
            key=self.current_voice()['key'];clip=Catalog(ROOT).clips[key]
            directory=ROOT/'PreviewOriginal';directory.mkdir(exist_ok=True);path=directory/(key+'.mp3');path.write_bytes(clip['original']);self.stop_audio()
            import ctypes
            api=ctypes.windll.winmm
            if api.mciSendStringW(f'open "{path}" type mpegvideo alias voice_preview',None,0,None):raise RuntimeError('元音声を開けませんでした。')
            api.mciSendStringW('play voice_preview',None,0,None)
        except (OSError,ValueError,KeyError,RuntimeError) as e:messagebox.showerror('元音声の試聴',str(e),parent=self)
    def play(self):
        if self.variant.get()!='持ち込み音声':return super().play()
        row=self.imported()
        if not row:messagebox.showinfo('持ち込み音声','先にファイルを取り込んで変換してください。');return
        path=ROOT/'CustomVoices'/(row['sha256']+'.mp3');self.stop_audio()
        import ctypes
        api=ctypes.windll.winmm
        if api.mciSendStringW(f'open "{path}" type mpegvideo alias voice_preview',None,0,None):messagebox.showerror('試聴エラー','変換後の音声を開けませんでした。');return
        api.mciSendStringW('play voice_preview',None,0,None)
    def update_buttons(self):
        if not getattr(self,'_v2_ready',False):return
        busy=self.job is not None;key=self.current_voice().get('key');variant_ok=self.variant.get()=='付属の音声' or bool(self.imported())
        last=read_json(ROOT/'State'/'last-transaction.json',{})
        rules=[(self.check_button,True),(self.backup_button,self.checked),(self.write_button,self.checked and self.backed_up and self.bank in ('original','custom') and bool(key) and variant_ok and self.risk.get()),(self.restore_button,self.checked and key in self.custom_keys),(self.restore_all_button,self.checked and bool(self.custom_keys)),(self.recover_button,self.recoverable and bool(last) and not last.get('complete')),(self.import_button,bool(key) and bool(self.input_path.get())),(self.file_button,True),(self.original_preview_button,True)]
        for widget,allowed in rules:widget.configure(state='normal' if allowed and not busy else 'disabled')
        for widget in (self.setup_device_button,self.setup_import_button):widget.configure(state='disabled' if busy else 'normal')
        for widget in (self.voice_box,self.variant_box,self.fit_box):widget.configure(state='disabled' if busy else 'readonly')
        self.risk_check.configure(state='disabled' if busy else 'normal')
        self.write_hint.set('処理中は電源・送信機を切断しないでください。' if busy else '持ち込み音声は変換・試聴後に書き込めます。変換だけでは本体を変更しません。')
    def start(self,action):
        if self.demo or self.job:return
        key=self.current_voice().get('key');directory=False
        if action not in ('inspect','backup','import','initialize_device','initialize_import'):
            selected='すべての案内' if action=='restore_all' else '中断した処理' if action=='recover' else self.voice_name.get()
            if not messagebox.askokcancel('本体への書き込み',selected+'を変更します。\n他の案内の状態を確認してから処理します。\n電源・送信機を接続したままにしてください。',icon='warning',parent=self):return
            if action=='write' and key in MIC_KEYS and not messagebox.askokcancel('マイク音の対応は未確認です','この項目はmic-close／mic-openファイルを差し替える実験機能です。\n実際のミュート／解除時の音かは未確認です。\nまず「元の音を試聴」で比較してください。元データへ戻す操作も用意しています。',icon='warning',parent=self):return
            last=read_json(ROOT/'State'/'last-transaction.json',{})
            directory=(key=='startup' and action in ('write','restore')) or (action=='restore_all' and 'startup' in self.custom_keys) or (action=='recover' and 0x43e000 in last.get('sectors',[]))
            if directory and not messagebox.askokcancel('電源オン音の追加確認','電源オン音は管理情報と同じ4KBブロックにあります。\n管理情報の内容は保持しますが、消去・再書き込み中に電源が切れると復旧困難になる可能性があります。\nこの案内の実機再生・起動不能からの復旧は未検証です。',icon='warning',parent=self):return
        self.action=action;self.started=datetime.datetime.now(datetime.timezone.utc);self.record=None
        logs=ROOT/'Logs';logs.mkdir(exist_ok=True);self.log_path=logs/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+action+'.txt');self.log_stream=self.log_path.open('w',encoding='utf-8')
        executable=Path(sys.executable)
        if executable.name.lower()=='pythonw.exe':executable=executable.with_name('python.exe')
        if action in ('initialize_device','initialize_import'):
            command=[str(executable),'-u',str(ROOT/'public_setup.py'),'device' if action=='initialize_device' else 'import']
            if action=='initialize_import':command+=['--folder',self.factory_folder]
        elif action=='import':
            try:seconds=float(self.seconds.get())
            except ValueError:self.log_stream.close();messagebox.showerror('秒数','0.2～30秒で入力してください。');return
            if not math.isfinite(seconds) or not .2<=seconds<=30:self.log_stream.close();messagebox.showerror('秒数','0.2～30秒で入力してください。');return
            mode={'超過したら停止':'keep','速度調整（声の高さも変化）':'speed','末尾をカット':'trim'}[self.fit.get()]
            command=[str(executable),'-u',str(ROOT/'voice_import.py'),'--key',key,'--input',self.input_path.get(),'--seconds',str(seconds),'--fit',mode]
        else:
            backend={'write':'apply','restore_all':'restore-all'}.get(action,action)
            command=[str(executable),'-u',str(ROOT/'catalog_worker.py'),backend]
            if action in ('write','restore'):command+=['--key',key]
            if action=='write':command+=['--variant','custom' if self.variant.get()=='持ち込み音声' else 'builtin']
            if action=='write' and key in MIC_KEYS:command+=['--ack-mic-candidate']
            if directory:command+=['--allow-directory-sector']
        env=os.environ.copy();env['PYTHONIOENCODING']='utf-8';env['PYTHONUTF8']='1'
        job_id=uuid.uuid4().hex;self.job_record=ROOT/'State'/'Jobs'/(job_id+'.json');command+=['--job-id',job_id]
        try:self.job=subprocess.Popen(command,cwd=ROOT,stdout=self.log_stream,stderr=subprocess.STDOUT,env=env,shell=False,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError as e:self.log_stream.close();self.status.set(str(e));return
        self.progress.set(0);self.bar.configure(mode='indeterminate');self.bar.start(20);self.status.set('元音声の準備中です。本体への書き込みは行いません。' if action.startswith('initialize_') else '音声を変換中です。本体への書き込みは行いません。' if action=='import' else '本体の状態を確認しています。処理中は電源・接続を維持してください。');self.update_buttons();self.after(400,self.poll)
    def latest_record(self):
        data=read_json(self.job_record,{})
        try:return data if datetime.datetime.fromisoformat(data['utc'])>=self.started else None
        except (KeyError,ValueError,TypeError):return None
    def poll(self):
        self.record=self.latest_record() or self.record
        if self.record:
            d=self.record;steps=d.get('steps',[]);total=d.get('page_total',0)
            if total:
                count=sum(s['step']=='page_completed' for s in steps);blocks=sum(s['step']=='sector_verified' for s in steps)
                self.bar.stop();self.bar.configure(mode='determinate');self.progress.set(min(99,count*100/total));self.detail.configure(text=f"ページ {count}/{total} ・ブロック照合 {blocks}/{d.get('sector_total',0)}")
            elif 'progress' in d:
                self.bar.stop();self.bar.configure(mode='determinate');self.progress.set(d['progress']);self.detail.configure(text={'reading_bank':'本体の音声領域を確認中','decoding':'音声を読み込み中','encoding':'容量に合わせて変換中','backup':'バックアップを照合中'}.get(d.get('phase'),''))
        result=self.job.poll()
        if result is None:self.after(400,self.poll);return
        self.log_stream.close();self.job=None;self.bar.stop();self.bar.configure(mode='determinate');self.record=self.latest_record() or self.record or {}
        d=self.record
        if d:save_json(self.log_path.with_suffix('.json'),d)
        if result==0 and d.get('success'):
            self.progress.set(100)
            if self.action.startswith('initialize_'):
                self.setup_panel.pack_forget();self.status.set('元音声の準備ができました。接続状態を確認します。')
                try:
                    from voice_migration import migrate_previous
                    migrate_previous(ROOT)
                    self.after(200,lambda:self.start('inspect'))
                except (OSError,ValueError,KeyError,RuntimeError) as e:self.status.set('前版データの引き継ぎを停止しました。旧版の処理を終了して再起動してください。 '+str(e))
            elif self.action=='import':
                self.variant.set('持ち込み音声');self.select_voice();self.status.set('変換しました。試聴後、書き込みボタンで本体に反映できます。')
            else:
                self.bank=d.get('bank_state');self.custom_keys=d.get('custom_keys',[]);self.checked=bool(d.get('permissions_restored') and d.get('partition_protection_restored'));self.recoverable=bool(d.get('recovery_controls_available',self.checked));self.backed_up=bool(d.get('original_backup_verified'))
                self.connection.set('● 接続・対象FWを確認済み' if self.checked else '保護状態の確認が必要です')
                labels=[base.LABELS.get(k,k) for k in self.custom_keys];self.bank_text.set('変更済み：'+('、'.join(labels) if labels else 'なし（元の音声）') if self.bank!='unknown' else '音声が既知のデータと異なります。中断した処理の復元を確認してください。')
                if self.backed_up:self.backup_text.set('元音声の2回一致バックアップを検証済み。')
                self.status.set('本体の状態を確認しました。' if self.action=='inspect' else 'バックアップを保存しました。' if self.action=='backup' else '処理と本体の全体照合が完了しました。案内の再生は本体で確認してください。')
        else:
            self.checked=False
            error=d.get('error')
            if not error:
                lines=self.log_path.read_text(encoding='utf-8',errors='replace').strip().splitlines();error=lines[-1] if lines else 'Unknown error'
            self.status.set(explain_error(error));self.recoverable=bool(d.get('recovery_controls_available'))
        self.detail.configure(text='記録：'+self.log_path.name);self.update_buttons()
if __name__=='__main__':Studio(demo='--demo' in sys.argv).mainloop()
