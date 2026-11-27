# Build / test

Windows x64 / Python 3.14 with Tk. No pip dependencies.

```powershell
python -m unittest discover -s tests -v
python build_public.py
```

`build_public.py` copies only allowlisted source/audio files and an unmodified runtime from `sys.base_prefix`. It produces a portable ZIP and SHA-256 file under `dist`. It never accesses a headset and never bundles the operator's factory backup, recordings, logs or local state.

To run directly from source:

```powershell
python App/voice_studio_v2.pyw
```

`tests` are offline. Physical USB read/write tests and firmware recovery tests are not automatically run. An owner's factory backup is intentionally absent from the repository. Do not remove model/hash/range guards to support an untested firmware.
