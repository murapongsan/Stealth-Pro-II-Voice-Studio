# SPDX-License-Identifier: GPL-3.0-only
"""Nine-language UI and stable command routing tests. No headset required."""
import ast,importlib.machinery,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;APP=ROOT/'App';sys.path.insert(0,str(APP))
from localization import LANGUAGES,Translator,fields
english=json.loads((APP/'Languages/en.json').read_text(encoding='utf-8'))['messages']
for lang in LANGUAGES:
    messages=json.loads((APP/'Languages'/(lang+'.json')).read_text(encoding='utf-8'))['messages']
    assert messages.keys()==english.keys()
    for k,v in messages.items():assert fields(k)==fields(v),(lang,k)
    tr=Translator(lang);assert len(tr.messages)==len(messages)
    for model in ('ProII','Stealth700'):
        for row in json.loads((APP/'Models'/model/'manifest.json').read_text(encoding='utf-8')):
            assert row['label'] in messages;assert tr.clip(row)['key']==row['key']
loader=importlib.machinery.SourceFileLoader('ui',str(APP/'headset_updater.pyw'));spec=importlib.util.spec_from_loader(loader.name,loader);m=importlib.util.module_from_spec(spec);loader.exec_module(m)
real_start=m.App.start;m.App.start=lambda *args,**kw:None
saved=[];m.save_settings=lambda value:saved.append(value)
for lang in LANGUAGES:
    m.load_settings=lambda:{'language':lang}
    a=m.App();a.withdraw();a.update_idletasks();assert a.title()==Translator(lang).text(m.TITLE)
    assert len(a.tree.get_children())==39
    assert a.variants.cget('values')==tuple(a.tr(x) for x in ('日本語プリセット','持ち込み音声','元の音声'))
    commands=[]
    class FakeProcess:
        def __init__(self,args,**kw):commands.append(args)
    previous=m.subprocess.Popen;m.subprocess.Popen=FakeProcess
    try:
        for model,key in [('Stealth 700 Gen 3','00bf'),('Stealth Pro II','usb')]:
            a.model.set(model);a.load_model();a.tree.selection_set(key)
            for index,variant in enumerate(('preset','custom','original')):
                a.variants.current(index);real_start(a,'preview');args=commands[-1]
                assert args[args.index('--key')+1]==key
                assert args[args.index('--variant')+1]==variant
                a.log.close();a.proc=None
        a.model.set('Stealth 700 Gen 3');a.load_model();a.query.set(a.tr('Bluetooth接続'));assert a.tree.get_children()
        a.dark.set(True);a.theme();a.update_idletasks()
        a.source.set(str(APP/'headset_updater.pyw'));fit_calls=[];a.start=lambda action,extra:fit_calls.append(extra)
        for index,fit in enumerate(('keep','speed','trim')):
            a.fits.current(index);a.convert();assert fit_calls[-1][-1]==fit
        a.language_name.set(LANGUAGES['en' if lang!='en' else 'ja']);a.change_language();assert a.restart
        assert saved[-1]['language']==('en' if lang!='en' else 'ja')
    finally:m.subprocess.Popen=previous
print('9 language catalogs, placeholders, titles, lists, searches, dialogs, model/key/variant/fit routing and language switching passed; no device access')
tree=ast.parse((APP/'headset_updater.pyw').read_text(encoding='utf-8'))
for node in ast.walk(tree):
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='tr' and node.args and isinstance(node.args[0],ast.Constant):assert node.args[0].value in english,node.args[0].value
