# Unofficial Turtle Beach Headset Voice File Updater

Version 0.5.0 expands Stealth Pro II Voice Studio into a unified experimental Windows editor for **Stealth Pro II and Stealth 700 Gen 3**. This is not an official or endorsed Turtle Beach product.

[日本語](README.md) · [Translation guide](docs/TRANSLATING.md) · [Build / optional encoder](BUILD.md) · [Audio specifications](docs/VOICE-SPECIFICATIONS.csv)

## Features

- Stealth 700 Gen 3: 39 editable resources, all with Japanese voice presets; apply 11 announcements or all 39 sounds.
- Stealth Pro II: 34 editable resources, 16 included presets; custom recordings for the remaining 18.
- Nine UI languages: Japanese, English, Korean, Simplified and Traditional Chinese, German, French, Italian and Spanish. Edit the UTF-8 JSON files to improve translations.
- Preview original/preset/custom audio, convert local recordings, write one resource, restore one/all, and recover an interrupted operation.
- Conversion preserves the original sample rate, mono format and fixed resource capacity. Choose maximum seconds, stop on overflow, speed adjustment or end trimming.
- Separate model processes, backups, imports and recovery records; light/dark UI.

**UI language does not change the headset's spoken language.** Included voices are Japanese. Custom recordings may use other languages.

## Start

Extract the Public release ZIP and run `Start-Headset-Updater.cmd`. Python is included. Close Swarm II and the previous editor, select the model, connect one matching transmitter and power on the headset. Under Backup / restore, capture two matching original reads or import your own original backup before editing. Startup and conversion alone do not write to the headset.

From source: Windows x64, Python 3.14 with Tk, then `python App/headset_updater.pyw`. Custom conversion requires separately installed VLC. **700 Gen 3 custom conversion also requires optional lameenc**; the public packages omit its binary. See BUILD.md. Bundled preset use does not require the encoder.

## Limits

Only pinned hardware/firmware/audio layouts are accepted. 700 Gen 3 validation targets the PC transmitter PID 2262, firmware 6.163.1646. Pro II targets PID 229B with fixed code hashes. Other platform variants and firmware are unsupported.

The existing 11 Japanese 700 announcements have been transferred and read back. The additional 28 presets pass format/capacity checks and simulated write/restore tests; their real-device playback remains unverified. Some beep-event mappings, including microphone mute candidates, remain unknown. Pro II USB-announcement write/readback/restore was verified; other playback is unverified.

**Writing is experimental: audio loss or an unbootable headset is possible; recovery is not guaranteed.** Shared directory erase blocks require extra confirmation; directory bytes and unselected resources must remain identical. Write requests are not automatically retried. Do not disconnect power, USB or switch transmitters during an operation. This app does not modify firmware program code.

## Privacy and distribution

No factory audio, firmware, vendor DLLs, personal backups, recordings or logs are shipped. Original data must come from the owner's device. A modified device without its original backup cannot be initialized by this release. Do not upload Private packages or used application folders. `build_public.py` uses an explicit file allowlist.

Legacy Pro II files/releases remain in repository history. The unified entry point is `App/headset_updater.pyw`.

Code: GPL-3.0-only. Generated speech and third-party notices: THIRD_PARTY_NOTICES.md. All product names and trademarks belong to their owners.
