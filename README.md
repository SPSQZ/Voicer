# Voicer Studio

A local, human-fidelity **Hindi · English · Hinglish** AI Voice Changer & Multilingual TTS Desktop Studio for Windows 11 + NVIDIA CUDA GPUs.

Convert a single speaker into **15+ diverse Male, Female, and Child voices** (plus your own imported 5–30 s reference clips) across **Recorded Audio**, **Live Microphone**, and **Hindi/Hinglish Text-to-Speech** — paired with real-time input-aware acoustic auto-calibration and a C++ zero-VRAM DSP mastering rack.

---

## How It Works

Voicer Studio splits audio routing, signal analysis, and neural synthesis across three coordinated engines:

```mermaid
flowchart LR
    UI["Electron + React UI\n(Voice Bank · Player · Parameter Rack · Takes)"]
    CPP["C++ Audio Host (voicer-audio.exe)\nWASAPI · InputAnalyzer · Rubber Band · Tone Rack · MP3"]
    PY["Python CUDA Worker (:8765 + TCP PCM)\nSeed-VC F0/Whisper/XLSR · Chatterbox VC/TTS · Hinglish Normalizer"]
    OUT["Speakers / AirPods / VB-Cable / WAV & MP3"]

    UI <-->|"JSON-RPC stdio"| CPP
    UI <-->|"HTTP / WebSocket"| PY
    CPP <-->|"Low-latency 24 kHz PCM TCP"| PY
    CPP --> OUT
```

### Acoustic Auto-Calibration Pipeline
1. **Analyze (`InputAnalyzer`):** Measures median pitch ($F_0$), $F_0$ range, speaking rate (syllables/s), warmth (`140 Hz`), nasality (`380 Hz`), presence (`3 kHz`), sibilance, and noise floor (`dBFS`) on clips or rolling `1.5 s` live mic windows.
2. **Calibrate (`CalibrationEngine`):** Computes the semitone pitch gap between your input voice and the chosen target persona (`vcAutoF0Adjust`, `vcSemiToneShift`, noise gate threshold, de-esser, warmth, and nasal trim).
3. **Convert / Synthesize (`VramLifecycleManager`):** Keeps only one active neural model loaded inside 8 GB VRAM at a time (`~1.9–2.3 GB` resting/working VRAM on RTX 5050), automatically segmenting multi-minute recordings (`18 s` windows) so long files never overflow memory.
4. **Master & Audition (`DspRack`):** Applies zero-VRAM real-time EQ, sibilance de-essing (`श/स/s`), compression, breathiness, grit, tremor, room reverb, and Rubber Band micro-pitch/formant/speed adjustments live while playing.

---

## Key Features

### 3 Studio Modes (`FILE ip→op` · `MIC ip→op` · `TEXT→op`)
- **Recorded Clip (`FILE ip→op`):** Load WAV/MP3 files of any length (automatically segmented with raised-cosine crossfades), auto-calibrate, convert via `Seed-VC Studio F0 44kHz`, `Seed-VC Whisper 22kHz`, or `Chatterbox VC`, tweak live FX, A/B compare, and export WAV/MP3.
- **Live Microphone (`MIC ip→op`):** Independent capture + playback WASAPI streams (works across separate devices like headset mics + speakers or virtual cables such as VB-Cable), preloaded `Seed-VC XLSR-Tiny` streaming (~`100 ms` steady-state GPU inference per `750 ms` hop on RTX 5050), smoothed pre-VC mic auto-gain, rolling live calibration, and a `0 ms` **Mic Check Mode** for instant hardware verification.
- **Hindi / Hinglish TTS (`TEXT→op`):** Automatically segments Roman Hinglish, Devanagari Hindi, and English (`HinglishNormalizer`), lets you preview/edit pronunciation before synthesis via `ChatterboxMultilingualTTS`, and optionally applies an extra `Seed-VC` timbre pass.

### Voice Bank, Unified Player & In-App Vault
- **15 Built-in Target Voices** (`Female`, `Male`, `Child`) + **Custom Voice Import** (5–30 s WAV/MP3).
- **Unified Player Bar:** Clickable/draggable timeline scrubber, waveform click-to-seek, `<- 5s` / `▶/⏸` / `5s ->`, loop region, live preview speed, explicit **`A · Output (Converted + FX)` vs `B · Input (Original Dry)`** compare, and safe **Output MP3/WAV** export (always exports Converted+FX even when previewing B).
- **Persistent In-App Storage (`%APPDATA%\voicer-studio`):** Instant auto-save of both `ip` and `op` takes on Stop Live, Recorded Convert, and TTS Synthesize, **+ Voice** promotion of any >= 3 s take into your custom Voice Bank, and persistent Saved Presets.

---

## Quick Start (Windows 11 + NVIDIA CUDA GPU)

### Prerequisites
- **Windows 11** + **NVIDIA CUDA GPU** (8 GB VRAM recommended)
- **Visual Studio 2022** with *Desktop development with C++* & CMake
- **Git**, **Node.js 20+**, and **[uv](https://docs.astral.sh/uv/)**

See [Setup_Guide.md](./Setup_Guide.md) for the complete dependency map (where every library and model downloads locally), clean GitHub push workflow, and Windows troubleshooting.

### 1-Command Clone, Build & Launch

```powershell
git clone <your-repo-url> Voicer
cd Voicer
.\bootstrap.ps1 -Launch
```

What `bootstrap.ps1` automates:
1. Clones runtime vendor dependencies (`Seed-VC`, `Chatterbox`, `miniaudio`, `Rubber Band`, `nlohmann/json`).
2. Creates a Python 3.12 CUDA (`cu128`) environment with `uv` inside `worker/.venv`.
3. Configures and builds `audio-engine/build/Release/voicer-audio.exe` via CMake/MSVC.
4. Installs Node packages and builds the Electron + React frontend (`ui/`).
5. Verifies the 15 built-in personas in `voice-bank/` (and launches the app when `-Launch` is passed).

### Subsequent Launches

```powershell
# Fast desktop launch (prebuilt UI + C++ host + CUDA worker)
npm --prefix ui run start

# Development launch with hot-reloading UI
npm --prefix ui run electron:dev
```

*(First neural conversion / live start downloads cached HuggingFace model checkpoints into `worker/models/`.)*

---

## Running Tests

```powershell
# C++ Engine Unit Tests
ctest --test-dir audio-engine/build -C Release --output-on-failure

# UI Typecheck & Vitest
npm --prefix ui run typecheck
npm --prefix ui run test

# Python CPU Unit Tests
$env:CUDA_VISIBLE_DEVICES=""; $env:PYTHONPATH="worker"
uv --project worker run pytest worker/tests -v --ignore=worker/tests/test_gpu_e2e.py
```

---

## Project Structure

```text
Voicer/
├── audio-engine/    # C++20 WASAPI host, InputAnalyzer, CalibrationEngine, DspRack, MP3 export
├── worker/          # FastAPI + TCP PCM server, Seed-VC & Chatterbox backends, Hinglish normalizer, TakesLibrary
├── ui/              # Electron main/preload + React Studio Workspace, Player Bar, Rack & Takes UI
├── voice-bank/      # 15 curated Female / Male / Child target personas (WAV + manifest.json)
└── bootstrap.ps1    # Automated Windows clone-to-run setup script
```

## Third-Party Engines & Licensing Notes

Voicer orchestrates open-source components downloaded locally by `bootstrap.ps1`:
- **Seed-VC** (`Plachta/seed-vc`) — **GPL-3.0**
- **Rubber Band Library** (`breakfastquay/rubberband`) — **GPL-2.0**
- **Chatterbox** (`resemble-ai/chatterbox`) — **MIT**
- **miniaudio** & **nlohmann/json** — Permissive (**MIT / Unlicense**)
