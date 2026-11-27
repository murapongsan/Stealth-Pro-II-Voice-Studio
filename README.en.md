# Stealth Pro II Voice Studio

Unofficial, experimental Windows utility for editing selected Stealth Pro II audio resources. Not an official or endorsed Turtle Beach product.

[Audio specifications (Japanese)](docs/VOICE-SPECIFICATIONS.ja.md) · [Specifications CSV](docs/VOICE-SPECIFICATIONS.csv)

Features include 16 selectable sound resources, local WAV/MP3 fitting, preview, per-resource restoration, shared-sector preservation, readback verification, and interrupted-operation recovery records.

**Writing can make the headset unusable. Recovery is not guaranteed.** USB announcement data programming, readback and restoration were tested on one supported configuration. Other announcements and user-supplied audio playback remain unverified. The microphone candidates are inferred from `mic-close`/`mic-open` filenames; their relationship to actual mute events is unconfirmed. The startup sound shares an erase sector with filesystem metadata.

Only the pinned firmware code, partition layout and factory bank are supported. Unknown configurations are rejected. No executable firmware-code update feature is provided. Do not disconnect power or the transmitter during a write. Device commands are not automatically retried.

## Setup

Public downloads contain **no manufacturer firmware, original audio bank, or personal backup**. On first launch, read your own unmodified factory bank twice, or import your own previously saved original backup. If the headset is already modified and you have no original backup, initialization cannot proceed with this version.

Close Swarm II before using device operations. Launch `Start-Voice-Studio.cmd` from a fully extracted release, or run `python App/voice_studio_v2.pyw` with Windows x64 and Python 3.14 including Tk. Audio import uses a separately installed VLC in its default Windows location. No Python packages are required.

Local-only user data is ignored by Git. Do not attach backups or firmware files to issues. Existing private development ZIPs are not suitable for publication; use `build_public.py`.

Code: GPL-3.0-only. Generated Mei audio: see `THIRD_PARTY_NOTICES.md`. The app does not upload audio to a remote service.
