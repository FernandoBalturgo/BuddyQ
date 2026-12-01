# Bundled TTS — versions & licenses

BuddyQ ships everything required for Piper TTS. Nothing is downloaded at
runtime and no global install or `PATH` entry is needed.

## Layout

```
tts/
├── bin/
│   ├── windows/   piper.exe + onnxruntime.dll + espeak-ng.dll + piper_phonemize.dll
│   │              + MSVCP140/VCRUNTIME140/VCRUNTIME140_1.dll (VC++ runtime)
│   │              + libtashkeel_model.ort + espeak-ng-data/
│   └── linux/     piper + libonnxruntime.so.1.14.1 + libespeak-ng.so.1
│                  + libpiper_phonemize.so.1 + libtashkeel_model.ort + espeak-ng-data/
└── voices/
    ├── default_voice.onnx / .onnx.json        English (ljspeech) — fallback
    └── pt_BR-edresson-low.onnx / .onnx.json   Portuguese (edresson)
```

`core/config.py` picks `tts/bin/windows/piper.exe` on Windows and
`tts/bin/linux/piper` on Linux. The voice is chosen from `LANGUAGE`:
`pt` / `pt-br` → `pt_BR-edresson-low`; every other language → `default_voice`.

## Versions

| Component | Version / source |
|---|---|
| Piper | 2023.11.14-2 — https://github.com/rhasspy/piper/releases |
| ONNX Runtime | 1.14.1 (bundled in the Piper release) |
| eSpeak NG | 1.52.0 (library 1.52.0.1, bundled in the Piper release) |
| Voice (default) | `en_US-ljspeech-medium` — https://huggingface.co/rhasspy/piper-voices |
| Voice (pt-BR) | `pt_BR-edresson-low` — https://huggingface.co/rhasspy/piper-voices |

## Licenses

- **Piper** — MIT License — https://github.com/rhasspy/piper/blob/master/LICENSE
- **Piper Phonemize** (`piper_phonemize.dll` / `libpiper_phonemize.so.1`) — MIT — https://github.com/rhasspy/piper-phonemize
- **ONNX Runtime** — MIT License — https://github.com/microsoft/onnxruntime/blob/master/LICENSE
- **eSpeak NG** — GNU GPL v3 — https://github.com/espeak-ng/espeak-ng/blob/master/COPYING
  (the `espeak-ng-data/` directory and the `espeak-ng` library are GPL v3; see the
  source offer below.)
- **libtashkeel** (`libtashkeel_model.ort`, Arabic diacritics model) — MIT — https://github.com/mush42/libtashkeel
- **Microsoft Visual C++ Redistributable DLLs** (`MSVCP140.dll`, `VCRUNTIME140.dll`,
  `VCRUNTIME140_1.dll`, v14.44) — bundled app-locally so `piper.exe` runs on a clean
  Windows install without the VC++ Redistributable preinstalled. These are Microsoft
  redistributable files; redistribution is permitted under the Microsoft Software
  License Terms for the Visual C++ Redistributable (app-local deployment). See
  https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist.
- **Voice model (`en_US-ljspeech-medium`)** — the underlying **LJSpeech** dataset
  is in the **public domain** (https://keithito.com/LJ-Speech-Dataset/), so the
  model may be redistributed freely.
- **Voice model (`pt_BR-edresson-low`)** — trained on the **TTS-Portuguese-Corpus**
  by Edresson Casanova, licensed **CC BY 4.0**
  (https://github.com/Edresson/TTS-Portuguese-Corpus); redistribution with
  attribution is permitted.

## Source offer (GPLv3 §6(b))

eSpeak NG is bundled under the GNU GPL v3. If you redistribute BuddyQ, this
written offer applies for **3 years** from the date of distribution: any recipient
of the binaries may obtain the complete corresponding eSpeak NG source.

- eSpeak NG **1.52.0** source (exact version bundled):
  https://github.com/espeak-ng/espeak-ng/archive/refs/tags/1.52.0.tar.gz
- Upstream repository: https://github.com/espeak-ng/espeak-ng

The source is unmodified upstream code; no BuddyQ changes were made to it.

## Linux notes

The Linux build is the official `piper_linux_x86_64` release. The `piper` binary
loads `libonnxruntime.so.1.14.1` directly (its `DT_NEEDED`), plus the
`libespeak-ng.so.1` and `libpiper_phonemize.so.1` aliases; those two aliases are
bundled as real files (not symlinks) so the tree is portable, and the binary's
`$ORIGIN` run-path finds everything in the same directory. On first use on Linux
you may need to make the executable runnable once:

```bash
chmod +x tts/bin/linux/piper
```

`core/config.py` reports a clear error at startup if the executable bit is missing.