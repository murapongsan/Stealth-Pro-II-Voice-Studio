# Build and run

Windows x64, Python 3.14 with Tk. From the source root:

```powershell
python App/headset_updater.pyw
python test_languages.py
```

VLC must be installed separately in its standard Windows location for custom conversion. No encoder is needed to use included presets.

## Optional Stealth 700 encoder

The public source and Public portable ZIP do not redistribute the native lameenc encoder. Install the pinned package from PyPI using a separately installed Python 3.14:

```powershell
py -3.14 -m pip install --target App/Models/Stealth700 lameenc==1.9.0
```

Run this from the extracted source or portable application folder. For source use, `py -3.14 -m pip install lameenc==1.9.0` also works in your active environment. The target install keeps the optional encoder beside the 700 model. Do not add installed dependencies or their binaries to this repository. Follow the encoder's LGPL terms if redistributing it.

## Public packages

```powershell
python build_public.py
python build_public.py --runtime PATH_TO_UNMODIFIED_PYTHON314_RUNTIME
```

The first command creates an allowlisted source ZIP. The optional argument also creates a portable Public ZIP and copies the runtime's license. Both archives enumerate `PUBLIC_FILES.json`, never the entire working directory. Private backups, imports, state, binaries and vendor material are excluded. Native encoder binaries remain excluded even if installed locally.

Updates must preserve the fixed device/FW hashes, model process isolation, selected-resource checks, persistent pre-erase snapshots and readback checks. Do not remove guards to accommodate a different model or firmware.
