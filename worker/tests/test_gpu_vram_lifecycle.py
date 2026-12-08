"""Real-GPU VRAM lifecycle smoke test switching Studio VC, Live VC, and Hinglish TTS twice."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import torch

from src.tts_engine import ChatterboxTTSEngine
from src.vc_backend import SeedVCBackend, VCConversionConfig
from src.voice_bank import VoiceBankRegistry
from src.vram_manager import VramLifecycleManager

ROOT_DIR = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(
    not torch.cuda.is_available() or os.environ.get("VOICER_RUN_GPU_TESTS") != "1",
    reason="Set VOICER_RUN_GPU_TESTS=1 on a CUDA GPU host to run the live VRAM switch smoke test",
)
def test_real_gpu_vram_switch_cycles_without_oom() -> None:
    mgr = VramLifecycleManager(vram_soft_limit_mb=6500.0)
    studio = SeedVCBackend(profile="studio_f0", device="cuda")
    live = SeedVCBackend(profile="live_xlsr", device="cuda")
    tts = ChatterboxTTSEngine(device="cuda", t3_model="v2")

    mgr.register("seed_vc_studio_f0", studio)
    mgr.register("seed_vc_live_xlsr", live)
    mgr.register("tts_chatterbox", tts)

    vb = VoiceBankRegistry(ROOT_DIR / "voice-bank")
    tgt_female = vb.resolve_wav_path("female_hindi_clean")
    src_wav, src_sr = sf.read(str(ROOT_DIR / "benchmarks" / "clips" / "src_male_hinglish.wav"), always_2d=False)
    src_short = np.asarray(src_wav[: int(src_sr * 2.0)], dtype=np.float32)

    try:
        for cycle in range(2):
            torch.cuda.reset_peak_memory_stats()

            # 1) Studio Seed-VC (44.1 kHz Whisper-Base + RMVPE + BigVGAN)
            s_mod = mgr.acquire("seed_vc_studio_f0")
            assert studio.is_loaded and not live.is_loaded and not tts.is_loaded
            res_s = s_mod.convert_clip(
                src_short,
                src_sr,
                tgt_female,
                VCConversionConfig(auto_f0_adjust=True, diffusion_steps=10),
            )
            assert res_s.sample_rate == 44100
            assert res_s.audio.size > 44100 and np.all(np.isfinite(res_s.audio))

            # 2) Live Mic Seed-VC XLSR (22.05 kHz HiFT)
            l_mod = mgr.acquire("seed_vc_live_xlsr")
            assert not studio.is_loaded and live.is_loaded and not tts.is_loaded
            l_mod.set_target(tgt_female)
            res_l = l_mod.convert_chunk(
                src_short[: src_sr],
                src_sr,
                VCConversionConfig(auto_f0_adjust=False, diffusion_steps=6),
            )
            assert res_l.sample_rate == 22050
            assert res_l.audio.size > 11025 and np.all(np.isfinite(res_l.audio))

            # 3) Hinglish Chatterbox Multilingual TTS (24 kHz)
            t_mod = mgr.acquire("tts_chatterbox")
            assert not studio.is_loaded and not live.is_loaded and tts.is_loaded
            res_t = t_mod.synthesize(
                text="kal meeting 5 baje hai, please email check karna.",
                target_wav_path=tgt_female,
            )
            assert res_t.sample_rate == 24000
            assert res_t.audio.size > 12000 and np.all(np.isfinite(res_t.audio))

            tel = mgr.telemetry()
            print(f"[GPU Cycle {cycle + 1}] peak={tel.peak_mb} MB alloc={tel.allocated_mb} MB switch={tel.last_switch_ms} ms")
            assert tel.peak_mb <= 6500.0
    finally:
        mgr.unload_all()
