# Voicer Studio — Complete Setup & Third-Party Dependency Guide

This guide explains **where every external library, binary, and AI model lives**, **why it is needed**, and **how to restore and run the full app from the lightweight (~8 MB) GitHub skeleton** on Windows 11 + NVIDIA CUDA.

---

## 1. Prerequisites (Install Once on Windows 11)

Before running the setup script on a fresh machine, install:
1. **NVIDIA CUDA GPU + Up-to-Date Driver** (8 GB VRAM recommended; tested on RTX 5050 Laptop GPU)
2. **[Git for Windows](https://git-scm.com/downloads)**
3. **[Visual Studio 2022](https://visualstudio.microsoft.com/)** with the **Desktop development with C++** workload *(includes MSVC + CMake)*
4. **[Node.js 20+](https://nodejs.org/)** *(includes `npm`)*
5. **[uv](https://docs.astral.sh/uv/)** *(manages Python 3.12 + CUDA packages automatically without touching system Python)*

---

## 2. One-Command Clone, Build & Launch

Open PowerShell in the folder where you want the project and run:

```powershell
git clone <your-github-repo-url> Voicer
cd Voicer
.\bootstrap.ps1 -Launch
```

After setup finishes, launch Voicer Studio anytime with:

```powershell
# Fast launch using built UI + C++ audio daemon + Python GPU worker
npm --prefix ui run start

# Or development mode (Vite UI hot-reload)
npm --prefix ui run electron:dev
```

Wait ~5–15 seconds on launch until both status pills in the top-right turn green:
- **C++ Audio Host (RB 4.0.0)**
- **GPU Worker (NVIDIA GeForce ...)**

---

## 3. What Gets Downloaded Where (Directory & Dependency Map)

The Git repository only stores Voicer source code, build scripts, and the 15 starter target voices (`voice-bank/`, ~7 MB). Everything else is ignored by `.gitignore` and rebuilt locally by `bootstrap.ps1` or at first runtime:

### A. Cloned Third-Party Source Repos (`bootstrap.ps1` Step 1/5)

| Library | GitHub Source | Local Path | Role in Voicer |
| :--- | :--- | :--- | :--- |
| **Seed-VC** | `https://github.com/Plachta/seed-vc.git` | `worker/vendor/seed-vc/` | Zero-shot neural voice conversion models (`DiT`, `CAMPPlus`, `RMVPE`, `BigVGAN`, `HiFTGenerator`, `mel_spectrogram`) imported by `worker/src/vc_backend.py` (`GPL-3.0`) |
| **Chatterbox** | `https://github.com/resemble-ai/chatterbox.git` | `worker/vendor/chatterbox/` | Upstream Chatterbox VC & Multilingual TTS reference repository (`MIT`) |
| **miniaudio** | `https://github.com/mackron/miniaudio.git` | `audio-engine/third_party/miniaudio/` | Single-header low-latency WASAPI capture/playback engine compiled into `voicer-audio.exe` (`Unlicense / MIT-0`) |
| **Rubber Band** | `https://github.com/breakfastquay/rubberband.git` | `audio-engine/third_party/rubberband/` | Zero-VRAM real-time pitch, formant, and clip-speed engine compiled via `RubberBandSingle.cpp` (`GPL-2.0`) |
| **nlohmann/json** | `https://github.com/nlohmann/json.git` | `audio-engine/third_party/json/` | Header-only C++ JSON parser used in `audio-engine/src/main.cpp` for Electron ↔ C++ JSON-RPC (`MIT`) |

### B. Python CUDA Runtime (`bootstrap.ps1` Step 2/5 → `worker/.venv/`, ~4.9 GB)
Installed from `worker/pyproject.toml` and `worker/uv.lock`:
- **PyTorch `2.11.0` + `torchvision` + `torchaudio` (`cu128`):** GPU tensor execution and resampling (`~80%` of `.venv` size).
- **Neural & Audio Stack:** `transformers`, `diffusers`, `huggingface-hub`, `accelerate`, `einops`, `munch`, `librosa`, `soundfile`, `scipy`, `pydub`, `pyloudnorm`, `s3tokenizer`, `conformer`, `descript-audiotools`, `descript-audio-codec==1.0.0`, `chatterbox-tts==0.1.7`, `indic-transliteration` (Roman Hinglish → Devanagari).
- **Local Server & TLS:** `fastapi`, `uvicorn[standard]`, `websockets`, `pydantic`, `truststore`.

### C. C++ Audio Daemon (`bootstrap.ps1` Step 3/5 → `audio-engine/build/Release/voicer-audio.exe`, ~1.1 MB)
Built with CMake + MSVC C++20 linking `ws2_32`, `mf`, `mfplat`, `mfreadwrite`, `mfuuid`, and `ole32` for Windows Media Foundation MP3 export, WASAPI device streaming, acoustic input analysis, and the DSP rack.

### D. Electron Desktop & React Frontend (`bootstrap.ps1` Step 4/5 → `ui/node_modules/`, ~434 MB)
Installed from `ui/package.json`:
- **`electron` (~180 MB runtime):** Desktop window spawning `voicer-audio.exe` + `uvicorn` worker.
- **`react`, `react-dom`, `lucide-react`, `vite`, `typescript`, `vitest`:** Studio UI, waveforms, Player Bar, Rack, Takes Library, and automated UI tests.

### E. AI Model Checkpoints (Lazy Runtime Download → `worker/models/`, up to ~9.7 GB)
Not downloaded during `bootstrap.ps1`; `worker/src/env_setup.py` configures `HF_CACHE_DIR` (`worker/models/hf_cache`) and `HF_HOME` (`worker/models/hf_home`), so models download automatically the first time you use a mode:

| Mode / Profile | Downloaded HuggingFace Assets |
| :--- | :--- |
| **All Seed-VC Modes** | `funasr/campplus` (`campplus_cn_common.bin` speaker encoder) |
| **Recorded: `Seed-VC Studio F0 44kHz`** *(highest quality)* | `Plachta/Seed-VC` (`DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth`), OpenAI Whisper Base encoder, `lj1995/VoiceConversionWebUI` (`rmvpe.pt`), BigVGAN 44.1 kHz vocoder |
| **Recorded: `Seed-VC Whisper 22kHz`** | `Plachta/Seed-VC` (`DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth`), Whisper small encoder, BigVGAN vocoder |
| **Live Mic: `Seed-VC XLSR-Tiny`** | `Plachta/Seed-VC` (`DiT_uvit_tat_xlsr_ema.pth`), `facebook/wav2vec2-xls-r-300m`, `FunAudioLLM/CosyVoice-300M` (`hift.pt`) |
| **Chatterbox VC & Hindi/Hinglish TTS** | `ChatterboxVC` and `ChatterboxMultilingualTTS` pretrained checkpoints |

### F. Persistent User Data (Outside Repo)
Created automatically at runtime inside `%APPDATA%\voicer-studio` (`VOICER_DATA_DIR` injected by Electron):
- `takes/` — Auto-saved Live (`ip + op`), Recorded (`ip + op`), and TTS (`op`) WAV recordings + `manifest.json`
- `user_voices/` — Custom voices imported via **Import** or promoted from Takes via **+ Voice**
- `presets.json` — Saved Target Voice + Parameter Rack presets

---

## 4. Pushing the Clean Skeleton to GitHub

Because `.gitignore` already excludes `worker/models/`, `worker/.venv/`, `worker/vendor/`, `audio-engine/third_party/`, `audio-engine/build/`, `ui/node_modules/`, `ui/dist*`, `benchmarks/`, `app-data/`, `userData/`, `docs/`, and `openspec/`, initializing Git only stages the clean skeleton:

```powershell
git init
git status   # verify ~8 MB total (code + 15 voice-bank WAVs) and no heavy caches
git add .
git commit -m "Initial Voicer Studio v1 skeleton"
git remote add origin <your-github-repo-url>
git branch -M main
git push -u origin main
```

---

## 5. Quick Windows Troubleshooting & Verification

- **Live Mic reads `-90 dBFS` / flat silence alert:** Open **Windows Settings → Privacy & security → Microphone**, turn ON **Microphone access** and **Let desktop apps access your microphone**, and verify your mic isn't hardware-muted.
- **Avoid Speaker Echo / Call Bandwidth in Live Mic:** Output Live audio to wired headphones, AirPods, or a virtual mic cable (**VB-Cable**) instead of open laptop speakers. For brighter mic capture, check **Windows Settings → System → Sound → Input Properties** and disable **Audio enhancements** if it compresses bandwidth.
- **Live vs Recorded quality:** Live Mic uses lightweight `22.05 kHz XLSR-Tiny` for `< 250 ms` streaming chunks; for studio video/dubbing quality, record clean audio (or TTS) and convert with **`Seed-VC Studio F0 44kHz`** in **Recorded Clip**.

### Developer Test Suite

```powershell
# C++ Engine Unit Tests
ctest --test-dir audio-engine/build -C Release --output-on-failure

# UI Typecheck, Tests & Production Build
npm --prefix ui run typecheck
npm --prefix ui run test
npm --prefix ui run build

# Python CPU Unit Tests (skips CUDA E2E tests)
$env:CUDA_VISIBLE_DEVICES=""; $env:PYTHONPATH="worker"
uv --project worker run pytest worker/tests -v --ignore=worker/tests/test_gpu_e2e.py
```
