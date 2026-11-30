# SPDX-License-Identifier: GPL-3.0-only
"""Unified native editor. Model libraries are only loaded in child processes."""
import json, os, subprocess, sys, uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from audio_preview import AudioPreview
from localization import Translator, LANGUAGES, load_settings, save_settings
ROOT = Path(__file__).resolve().parent
TITLE = 'Turtle Beach非公式ヘッドセット音声ファイルアップデーター'
MODELS = {'Stealth 700 Gen 3': 'Stealth700', 'Stealth Pro II': 'ProII'}

class App(tk.Tk):

    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.language = self.settings.get('language', 'ja')
        self.translator = Translator(self.language)
        self.restart = False
        self.title(self.tr(TITLE))
        self.geometry('1180x820')
        self.minsize(1040, 740)
        self.proc = None
        self.log = None
        self.rows = []
        self.job = None
        self.pending = None
        self.player = AudioPreview(ROOT / 'State/Previews')
        self.model = tk.StringVar(value=self.settings.get('model', 'Stealth 700 Gen 3'))
        self.variant = tk.StringVar(value=self.tr('日本語プリセット'))
        self.query = tk.StringVar()
        self.detail = tk.StringVar()
        self.status = tk.StringVar(value=self.tr('起動時は本体を変更しません。'))
        self.seconds = tk.StringVar(value='1.5')
        self.fit = tk.StringVar(value=self.tr('速度を調整'))
        self.source = tk.StringVar()
        self.directory = tk.BooleanVar()
        self.mapping = tk.BooleanVar()
        self.dark = tk.BooleanVar(value=self.settings.get('dark', False))
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', font=('Yu Gothic UI', 10))
        style.configure('Title.TLabel', font=('Yu Gothic UI', 18, 'bold'))
        style.configure('Accent.TButton', background='#7538ff', foreground='white', padding=9)
        head = tk.Frame(self, bg='#00007d', padx=22, pady=17)
        head.pack(fill='x')
        tk.Label(head, text='HEADSET VOICE UPDATER', fg='white', bg='#00007d', font=('Segoe UI', 19, 'bold')).pack(anchor='w')
        tk.Label(head, text=self.tr(TITLE), fg='#d2d2f0', bg='#00007d', font=('Yu Gothic UI', 10)).pack(anchor='w', pady=(4, 0))
        top = ttk.Frame(self, padding=(18, 12))
        top.pack(fill='x')
        ttk.Label(top, text=self.tr('機種')).pack(side='left')
        self.models = ttk.Combobox(top, textvariable=self.model, values=list(MODELS), state='readonly', width=25)
        self.models.pack(side='left', padx=10)
        self.models.bind('<<ComboboxSelected>>', self.load_model)
        self.button(top, self.tr('本体の状態を確認'), lambda: self.start('inspect')).pack(side='left', padx=5)
        ttk.Checkbutton(top, text=self.tr('ダークモード'), variable=self.dark, command=self.theme).pack(side='right')
        self.language_name = tk.StringVar(value=LANGUAGES[self.language])
        self.language_box = ttk.Combobox(top, textvariable=self.language_name, values=list(LANGUAGES.values()), state='readonly', width=14)
        self.language_box.pack(side='right', padx=8)
        self.language_box.bind('<<ComboboxSelected>>', self.change_language)
        self.backup = ttk.Label(self, padding=(20, 0))
        self.backup.pack(anchor='w')
        panes = ttk.Panedwindow(self, orient='horizontal')
        panes.pack(fill='both', expand=True, padx=18, pady=12)
        left = ttk.Frame(panes, padding=10)
        right = ttk.Frame(panes, padding=14)
        panes.add(left, weight=2)
        panes.add(right, weight=3)
        ttk.Label(left, text=self.tr('1  音声を選ぶ'), style='Title.TLabel').pack(anchor='w')
        search = ttk.Entry(left, textvariable=self.query)
        search.pack(fill='x', pady=10)
        self.query.trace_add('write', lambda *_: self.populate())
        self.tree = ttk.Treeview(left, columns=('rate', 'preset'), show='tree headings', selectmode='browse')
        self.tree.heading('#0', text=self.tr('音声・機能'))
        self.tree.heading('rate', text=self.tr('形式'))
        self.tree.heading('preset', text=self.tr('日本語'))
        self.tree.column('#0', width=230)
        self.tree.column('rate', width=70, stretch=False)
        self.tree.column('preset', width=60, stretch=False)
        scroll = ttk.Scrollbar(left, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.tree.pack(fill='both', expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.selected)
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill='both', expand=True)
        edit_host = ttk.Frame(self.tabs)
        maintenance = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(edit_host, text=self.tr('音声を編集'))
        self.tabs.add(maintenance, text=self.tr('バックアップ・復元'))
        canvas = tk.Canvas(edit_host, highlightthickness=0)
        bar = ttk.Scrollbar(edit_host, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)
        edit = ttk.Frame(canvas, padding=12)
        window = canvas.create_window(0, 0, window=edit, anchor='nw')
        edit.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window, width=e.width))
        self.edit_canvas = canvas
        canvas.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-int(e.delta / 120), 'units'))
        ttk.Label(edit, text=self.tr('2  内容を確認・試聴'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(edit, textvariable=self.detail, wraplength=530, justify='left').pack(anchor='w', pady=12)
        row = ttk.Frame(edit)
        row.pack(fill='x')
        self.variants = ttk.Combobox(row, textvariable=self.variant, values=[self.tr('日本語プリセット'), self.tr('持ち込み音声'), self.tr('元の音声')], state='readonly', width=20)
        self.variants.pack(side='left')
        self.button(row, self.tr('▶ 試聴'), lambda: self.start('preview')).pack(side='left', padx=8)
        self.button(row, self.tr('■ 停止'), self.player.close).pack(side='left')
        custom = ttk.LabelFrame(edit, text=self.tr('持ち込み音声（WAV / MP3 等）'), padding=12)
        custom.pack(fill='x', pady=14)
        self.button(custom, self.tr('ファイルを選択'), self.choose).pack(anchor='w')
        ttk.Label(custom, textvariable=self.source, wraplength=480).pack(anchor='w', pady=5)
        row = ttk.Frame(custom)
        row.pack(fill='x')
        ttk.Label(row, text=self.tr('仕上がりの上限秒数')).pack(side='left')
        ttk.Entry(row, textvariable=self.seconds, width=7).pack(side='left', padx=8)
        self.fits = ttk.Combobox(row, textvariable=self.fit, values=[self.tr('超過時は停止'), self.tr('速度を調整'), self.tr('末尾をカット')], state='readonly', width=14)
        self.fits.pack(side='left')
        self.button(custom, self.tr('本体サイズに変換（転送しない）'), self.convert).pack(anchor='w', pady=(10, 0))
        ttk.Label(custom, text=self.tr('変換にはVLCが必要です。元の周波数・容量を維持します。'), wraplength=490).pack(anchor='w', pady=(7, 0))
        ttk.Separator(edit).pack(fill='x', pady=7)
        ttk.Label(edit, text=self.tr('3  本体へ反映'), style='Title.TLabel').pack(anchor='w')
        ttk.Checkbutton(edit, text=self.tr('用途が推定の音声も、内容を確認しました'), variable=self.mapping).pack(anchor='w', pady=(8, 3))
        ttk.Checkbutton(edit, text=self.tr('管理情報と同じ消去ブロックの更新を許可する'), variable=self.directory).pack(anchor='w')
        self.button(edit, self.tr('選択した音声を書き込む'), lambda: self.write('apply'), accent=True).pack(anchor='w', pady=10)
        self.batch = ttk.Frame(edit)
        self.batch.pack(fill='x')
        self.button(self.batch, self.tr('日本語の案内11件を書き込む'), lambda: self.write('apply-announcements')).pack(anchor='w', pady=3)
        self.button(self.batch, self.tr('全39件を日本語音声にする'), lambda: self.write('apply-presets')).pack(anchor='w', pady=3)
        ttk.Label(maintenance, text=self.tr('元に戻せるように備える'), style='Title.TLabel').pack(anchor='w')
        ttk.Label(maintenance, text=self.tr('Swarm IIを終了し、対象の送信機を1台だけ接続してください。\n本体の電源を入れ、処理中は電源・接続先を変えないでください。\n\n対応は検証済みの機種・FWに限ります。FWが一致しなければ停止します。\n音声の管理情報・他の音声を保持し、書き込み後に読み戻します。\n起動不能時の復旧は保証できません。'), wraplength=515, justify='left').pack(anchor='w', pady=14)
        for text, action in [(self.tr('初回：元音声を2回読み取り保存'), 'setup-capture'), (self.tr('自分の元バックアップを取り込む'), 'setup-import'), (self.tr('選択した音声を元に戻す'), 'restore'), (self.tr('全音声を元に戻す'), 'restore-all'), (self.tr('書き込み中断から復元'), 'recover')]:
            self.button(maintenance, text, lambda x=action: self.maintenance(x)).pack(anchor='w', pady=6)
        self.button(maintenance, self.tr('処理記録のフォルダーを開く'), lambda: os.startfile(str(self.model_root() / 'State'))).pack(anchor='w', pady=6)
        bottom = ttk.Frame(self, padding=(18, 4, 18, 14))
        bottom.pack(fill='x')
        self.progress = ttk.Progressbar(bottom, maximum=100)
        self.progress.pack(fill='x')
        ttk.Label(bottom, textvariable=self.status, wraplength=1100).pack(anchor='w', pady=(7, 0))
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.theme()
        self.load_model()

    def tr(self, text, **values):
        return self.translator.text(text, **values)

    def change_language(self, event=None):
        if self.proc:
            return
        selected = next((k for k, v in LANGUAGES.items() if v == self.language_name.get()))
        if selected == self.language:
            return
        save_settings({'language': selected, 'dark': self.dark.get(), 'model': self.model.get()})
        self.player.close()
        self.restart = True
        self.destroy()

    def button(self, parent, text, command, accent=False):
        return ttk.Button(parent, text=text, command=command, style='Accent.TButton' if accent else 'TButton')

    def model_root(self):
        return ROOT / 'Models' / MODELS[self.model.get()]

    def load_model(self, event=None):
        self.player.close()
        self.query.set('')
        self.source.set('')
        self.directory.set(False)
        self.mapping.set(False)
        self.rows = [self.translator.clip(r) for r in json.loads((self.model_root() / 'manifest.json').read_text(encoding='utf-8'))]
        self.populate()
        if self.model.get() == 'Stealth 700 Gen 3':
            self.batch.pack(fill='x')
        else:
            self.batch.pack_forget()
        self.backup.configure(text=self.tr('{v0} · {v1}項目 · 機種ごとに元音声・変換音声・復元記録を分離', v0=self.model.get(), v1=len(self.rows)))
        self.start('describe')

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        q = self.query.get().casefold()
        for r in self.rows:
            if q in (r['label'] + ' ' + r['filename'] + ' ' + r['text']).casefold():
                self.tree.insert('', 'end', iid=r['key'], text=r['label'], values=(str(r['rate'] // 1000) + ' kHz', self.tr('あり') if r['preset'] else self.tr('持込')))
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children[0])
            self.selected()

    def item(self):
        sel = self.tree.selection()
        if not sel:
            raise ValueError(self.tr('音声を選択してください。'))
        return next((r for r in self.rows if r['key'] == sel[0]))

    def selected(self, event=None):
        if not self.tree.selection():
            return
        r = self.item()
        self.detail.set(self.tr('{v0}\n{v1}\n{v2:,} Hz · モノラル · {v3:,} bytes\n\n日本語：{v4}\n{v5}', v0=r['label'], v1=r['filename'], v2=r['rate'], v3=r['capacity'], v4=r['text'] or self.tr('付属なし（持ち込み音声を使用）'), v5=r['purpose']))

    def choose(self):
        p = filedialog.askopenfilename(title=self.tr('音声を選択'), filetypes=[(self.tr('音声'), '*.wav *.mp3 *.ogg *.flac *.m4a'), (self.tr('すべて'), '*.*')])
        if p:
            self.source.set(p)

    def convert(self):
        try:
            seconds = float(self.seconds.get())
            if not 0 < seconds <= 60 or not Path(self.source.get()).is_file():
                raise ValueError(self.tr('音声ファイルと0〜60秒の上限を指定してください。'))
        except ValueError as e:
            messagebox.showerror(self.tr(TITLE), str(e))
            return
        self.start('convert', ['--input', self.source.get(), '--seconds', str(seconds), '--fit', ('keep', 'speed', 'trim')[self.fits.current()]])

    def write(self, action):
        if self.proc:
            return
        try:
            if not self.mapping.get():
                raise ValueError(self.tr('用途の推定・音声の内容を確認し、確認欄にチェックしてください。'))
            if (action == 'apply-presets' or self.item()['directory']) and (not self.directory.get()):
                raise ValueError(self.tr('この音声は管理情報と同じ消去ブロックにあります。許可の確認欄が必要です。'))
            if action == 'apply' and self.variants.current() == 2:
                raise ValueError(self.tr('元に戻す操作は「バックアップ・復元」を使ってください。'))
        except ValueError as e:
            messagebox.showinfo(self.tr(TITLE), str(e))
            return
        note = self.tr('全39件（効果音も短い声に置換）') if action == 'apply-presets' else self.tr('日本語の案内11件') if action == 'apply-announcements' else self.item()['label']
        if messagebox.askyesno(self.tr(TITLE), self.tr('{v0}：{v1}\n本体に書き込みますか？\n\nSwarm IIを終了してください。完了するまで接続・電源を変えないでください。', v0=self.model.get(), v1=note)):
            self.start(action)

    def maintenance(self, action):
        if self.proc:
            return
        extra = []
        if action == 'restore':
            try:
                self.item()
            except ValueError as e:
                messagebox.showinfo(self.tr(TITLE), str(e))
                return
        if action == 'setup-import':
            folder = filedialog.askdirectory(title=self.tr('自分の元バックアップを選択'))
            if not folder:
                return
            extra = ['--input', folder]
        if action in ('restore', 'restore-all', 'recover'):
            if not self.directory.get() and (action != 'restore' or self.item()['directory']):
                messagebox.showinfo(self.tr(TITLE), self.tr('管理情報と同じ消去ブロックの更新許可を確認してください。'))
                return
            if not messagebox.askyesno(self.tr(TITLE), self.tr('{v0}の音声を復元しますか？\n処理中は接続・電源を変えないでください。', v0=self.model.get())):
                return
        self.start(action, extra)

    def start(self, action, extra=None):
        if self.proc:
            return
        self.player.close()
        self.job = uuid.uuid4().hex
        self.pending = action
        model = MODELS[self.model.get()]
        root = self.model_root()
        folder = root / 'State/Jobs'
        folder.mkdir(parents=True, exist_ok=True)
        self.record = folder / (self.job + '.json')
        args = [sys.executable, str(ROOT / 'backend.py'), '--model', model, '--action', action, '--job', self.job, '--variant', ('preset', 'custom', 'original')[self.variants.current()]]
        if action in ('preview', 'convert', 'apply', 'restore'):
            try:
                args += ['--key', self.item()['key']]
            except ValueError as e:
                messagebox.showinfo(self.tr(TITLE), str(e))
                return
        if self.directory.get():
            args += ['--allow-directory']
        if self.mapping.get():
            args += ['--ack-mapping']
        args += extra or []
        self.log = (folder / (self.job + '.log')).open('w', encoding='utf-8')
        self.proc = subprocess.Popen(args, cwd=ROOT, stdout=self.log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.language_box.configure(state='disabled')
        self.models.configure(state='disabled')
        self.tree.configure(selectmode='none')
        self.variants.configure(state='disabled')
        self.status.set(self.tr('処理中です。接続・電源を変えず、そのままお待ちください。'))
        self.after(250, self.poll)

    def poll(self):
        try:
            s = json.loads(self.record.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            s = {}
        self.progress['value'] = s.get('progress', 0)
        self.status.set(self.translator.phase(s.get('phase', self.tr('処理中'))))
        if self.proc.poll() is None:
            self.after(300, self.poll)
            return
        self.log.close()
        self.proc = None
        self.language_box.configure(state='readonly')
        self.models.configure(state='readonly')
        self.tree.configure(selectmode='browse')
        self.variants.configure(state='readonly')
        if not s.get('success'):
            self.status.set(self.tr('停止：') + self.translator.error(s.get('error', self.tr('処理記録を確認してください。'))))
            messagebox.showerror(self.tr(TITLE), self.status.get())
            return
        if self.pending == 'preview':
            path = Path(s['result'])
            try:
                self.player.play(path.read_bytes())
            except Exception as e:
                messagebox.showerror(self.tr(TITLE), str(e))
            finally:
                path.unlink(missing_ok=True)
        if self.pending == 'convert':
            self.variant.set(self.tr('持ち込み音声'))
        if self.pending == 'describe':
            self.status.set(self.tr('準備完了。本体には書き込んでいません。') if s.get('backup_ready') else self.tr('初回バックアップが必要です。「バックアップ・復元」を開いてください。'))
        else:
            self.status.set(self.tr('完了：') + {'preview': self.tr('PCで試聴中（本体は変更していません）'), 'convert': self.tr('変換済み。本体への書き込みは別操作です。')}.get(self.pending, self.tr('処理記録を保存しました。')))

    def theme(self):
        dark = self.dark.get()
        bg = '#191929' if dark else '#f7f5ff'
        fg = '#efefff' if dark else '#17173d'
        field = '#28283e' if dark else '#ffffff'
        s = ttk.Style(self)
        s.configure('.', background=bg, foreground=fg)
        s.configure('TEntry', fieldbackground=field, foreground=fg)
        s.configure('TCombobox', fieldbackground=field, foreground=fg)
        s.map('TCombobox', fieldbackground=[('readonly', field)], foreground=[('readonly', fg)])
        s.configure('Treeview', background=field, fieldbackground=field, foreground=fg, rowheight=28)
        s.map('Treeview', background=[('selected', '#7538ff')], foreground=[('selected', 'white')])
        s.configure('Accent.TButton', background='#7538ff', foreground='white')
        self.configure(bg=bg)
        self.edit_canvas.configure(bg=bg)

    def close(self):
        if self.proc:
            messagebox.showinfo(self.tr(TITLE), self.tr('処理中です。完了するまでお待ちください。'))
            return
        save_settings({'language': self.language, 'dark': self.dark.get(), 'model': self.model.get()})
        self.player.close()
        self.destroy()
if __name__ == '__main__':
    while True:
        app = App()
        app.mainloop()
        if not app.restart:
            break
