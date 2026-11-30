# Translation guide / 翻訳への参加

The UI catalogs are `App/Languages/{ja,en,ko,zh-CN,zh-TW,de,fr,it,es}.json`.
Open a UTF-8 JSON file, edit only values inside `messages`, and submit a pull request. Keys are stable Japanese source messages; do not rename keys. Keep `{v0}`, `{v1}` and numeric formats such as `{v2:,}` unchanged. `\n` means a line break. Do not include Python code, commands or HTML: catalogs are parsed only as data. Invalid/missing entries fall back to English. A broken JSON file falls back as a whole.

Run `python test_languages.py` on Windows with Tk. It checks every locale's keys/placeholders, both models' labels, native UI construction and stable model/key/variant/fit routing. UI language changes rebuild the window when idle and persist locally. Do not add a language-switch operation during a write.

Audio filenames, product names and the quoted Japanese speech itself remain unchanged. The voice presets are Japanese regardless of UI language. Some event mappings remain inferred; do not translate them as confirmed facts. Technical exception details can retain their original diagnostic language.

日本語：翻訳を直す場合は `messages` 内の値だけを編集してください。キーと `{v0}` 等の差し込み記号は維持してください。新しい言語を追加する際は `App/localization.py` の `LANGUAGES` にも登録します。翻訳ファイルには元音声や個人データを含めません。
