"""Unit tests for VCBackend abstractions and chunked crossfade invariants."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

from src.vc_backend import (
    ChatterboxVCBackend,
    SeedVCBackend,
    VCConversionConfig,
    crossfade_chunks,
)


def test_crossfade_chunks_continuity():
    sr = 24000
    overlap = 480
    chunk1 = np.ones(2400, dtype=np.float32) * 0.5
    chunk2 = np.ones(2400, dtype=np.float32) * 0.5

    emit1, tail1 = crossfade_chunks(None, chunk1, overlap)
    assert emit1.shape == (2400 - overlap,)
    assert tail1.shape == (overlap,)

    emit2, tail2 = crossfade_chunks(tail1, chunk2, overlap)
    assert emit2.shape == (2400 - overlap,)
    # Raised-cosine crossfade of identical constant levels stays exactly 0.5
    assert np.allclose(emit2[:overlap], 0.5, atol=1e-5)
    assert tail2.shape == (overlap,)


def test_seed_vc_backend_mocked_buffer_invariants(tmp_path: Path):
    backend = SeedVCBackend(profile="studio_f0", device="cpu")
    backend.sample_rate = 44100

    # Mock loaded internal models to verify PCM preprocessing, shape, and clipping safety
    import torch

    backend._model = MagicMock()
    backend._model.length_regulator.return_value = (torch.zeros(1, 20, 768),)
    backend._model.cfm.inference.return_value = torch.zeros(1, 128, 30)
    backend._vocoder = MagicMock(return_value=torch.randn(1, 1, 22050) * 0.3)
    backend._campplus = MagicMock(return_value=torch.zeros(1, 192))
    backend._semantic_fn = MagicMock(return_value=torch.zeros(1, 25, 768))
    backend._f0_fn = MagicMock(return_value=np.full(50, 130.0, dtype=np.float32))
    backend._to_mel = MagicMock(return_value=torch.zeros(1, 128, 10))
    tgt_file = tmp_path / "mock_target.wav"
    tgt_key = str(tgt_file.resolve())
    backend._active_target_key = tgt_key
    backend._target_cache[tgt_key] = {
        "mel2": torch.zeros(1, 128, 10),
        "style2": torch.zeros(1, 192),
        "f0_ori": torch.full((1, 50), 220.0),
        "prompt_cond": torch.zeros(1, 10, 768),
    }

    src = np.sin(2 * np.pi * 130.0 * np.linspace(0, 0.5, 8000, dtype=np.float32)) * 0.25
    res = backend.convert_chunk(src, 16000, VCConversionConfig(auto_f0_adjust=True, semi_tone_shift=2.0))
    assert res.sample_rate == 44100
    assert res.audio.ndim == 1
    assert res.audio.dtype == np.float32
    assert res.audio.size == 22050
    assert np.all(np.isfinite(res.audio))
    assert float(np.max(np.abs(res.audio))) <= 0.98


def test_chatterbox_vc_backend_mocked_buffer_invariants():
    import torch

    backend = ChatterboxVCBackend(device="cpu")
    mock_model = MagicMock()
    mock_model.device = "cpu"
    mock_model.sr = 24000
    mock_model.ref_dict = {"dummy": torch.zeros(1)}
    mock_model.s3gen.tokenizer.return_value = (torch.zeros(1, 12, dtype=torch.long), None)
    mock_model.s3gen.inference.return_value = (torch.ones(1, 12000) * 1.5, None)
    backend._model = mock_model
    backend._active_target_key = "mock_target"

    src = np.zeros(24000, dtype=np.float32)
    res = backend.convert_chunk(src, 24000, VCConversionConfig())
    assert res.sample_rate == 24000
    assert res.audio.ndim == 1
    assert res.audio.size == 12000
    assert float(np.max(np.abs(res.audio))) <= 0.98


def test_live_xlsr_silence_gate_and_sliding_context(tmp_path: Path):
    import torch

    backend = SeedVCBackend(profile="live_xlsr", device="cpu")
    backend.sample_rate = 22050
    backend._model = MagicMock()
    backend._model.length_regulator.return_value = (torch.zeros(1, 20, 768),)
    backend._model.cfm.inference.return_value = torch.zeros(1, 80, 30)
    backend._vocoder = MagicMock(return_value=torch.ones(1, 1, 28000) * 0.25)
    backend._campplus = MagicMock(return_value=torch.zeros(1, 192))
    backend._semantic_fn = MagicMock(return_value=torch.zeros(1, 25, 768))
    backend._to_mel = MagicMock(return_value=torch.zeros(1, 80, 10))
    tgt_file = tmp_path / "mock_target.wav"
    tgt_key = str(tgt_file.resolve())
    backend._active_target_key = tgt_key
    backend._target_cache[tgt_key] = {
        "mel2": torch.zeros(1, 80, 10),
        "style2": torch.zeros(1, 192),
        "f0_ori": None,
        "prompt_cond": torch.zeros(1, 10, 768),
    }

    # Silent chunk skips GPU/model inference completely
    silent = np.zeros(12000, dtype=np.float32)
    res_silent = backend.convert_chunk(silent, 24000, VCConversionConfig())
    assert res_silent.audio.shape == (11025,)
    assert float(np.max(np.abs(res_silent.audio))) == 0.0
    assert backend._model.cfm.inference.call_count == 0

    # Voiced chunk (even quiet rms ~0.001) triggers sliding context inference and caps diffusion steps at 8
    quiet_voiced = 0.0014 * np.sin(2 * np.pi * 180.0 * np.linspace(0, 0.5, 12000, dtype=np.float32))
    res_voiced = backend.convert_chunk(quiet_voiced, 24000, VCConversionConfig(diffusion_steps=12))
    assert res_voiced.audio.shape == (11025,)
    assert backend._model.cfm.inference.call_count == 1
    assert backend._model.cfm.inference.call_args.args[5] == 8


def test_convert_clip_segments_long_audio_without_sequence_overflow(tmp_path: Path):
    import torch

    backend = SeedVCBackend(profile="studio_f0", device="cpu")
    backend.sample_rate = 44100
    backend._model = MagicMock()
    backend._model.length_regulator.return_value = (torch.zeros(1, 100, 768),)
    backend._model.cfm.inference.return_value = torch.zeros(1, 128, 120)
    backend._campplus = MagicMock(return_value=torch.zeros(1, 192))
    backend._semantic_fn = MagicMock(return_value=torch.zeros(1, 100, 768))
    backend._f0_fn = MagicMock(return_value=np.full(100, 140.0, dtype=np.float32))
    backend._to_mel = MagicMock(return_value=torch.zeros(1, 128, 40))
    tgt_file = tmp_path / "mock_target.wav"
    tgt_key = str(tgt_file.resolve())
    backend._active_target_key = tgt_key
    backend._target_cache[tgt_key] = {
        "mel2": torch.zeros(1, 128, 40),
        "style2": torch.zeros(1, 192),
        "f0_ori": torch.full((1, 100), 220.0),
        "prompt_cond": torch.zeros(1, 40, 768),
    }

    call_lengths: list[int] = []

    def fake_vocoder(_mel_tensor):
        n = call_lengths[-1] if call_lengths else 44100
        return torch.ones(1, 1, n) * 0.2

    orig_infer = backend._infer_target_sr

    def tracked_infer(seg, cfg, steps):
        call_lengths.append(int(seg.size))
        return orig_infer(seg, cfg, steps)

    backend._vocoder = fake_vocoder
    backend._infer_target_sr = tracked_infer

    long_src = 0.2 * np.sin(2 * np.pi * 130.0 * np.linspace(0, 45.0, 44100 * 45, dtype=np.float32))
    res = backend.convert_clip(long_src, 44100, tgt_file, VCConversionConfig())
    assert len(call_lengths) >= 3
    assert max(call_lengths) <= int(18.0 * 44100) + 1
    assert res.audio.size > 44100 * 40
    assert float(np.max(np.abs(res.audio))) <= 0.98
