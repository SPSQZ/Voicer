"""Unit tests for VoiceBankRegistry import, acoustic metadata, and validation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from src.voice_bank import VoiceBankRegistry


def test_voice_bank_import_list_and_remove(tmp_path: Path):
    reg = VoiceBankRegistry(bank_dir=tmp_path / "vb")
    assert reg.list_voices() == []

    # Create a 6.0 second 44.1 kHz 215 Hz synthetic custom reference WAV
    sr = 44100
    t = np.linspace(0, 6.0, sr * 6, endpoint=False, dtype=np.float32)
    wave = 0.2 * np.sin(2 * np.pi * 215.0 * t)
    src_wav = tmp_path / "custom_input.wav"
    sf.write(str(src_wav), wave, sr)

    persona = reg.import_voice(src_wav, label="Custom Female Test", category="female")
    assert persona.category == "female"
    assert persona.sample_rate == 24000
    assert abs(persona.median_f0_hz - 215.0) < 3.0
    assert len(reg.list_voices("female")) == 1
    assert reg.resolve_wav_path(persona.id).exists()

    # Reload from disk manifest
    reg2 = VoiceBankRegistry(bank_dir=tmp_path / "vb")
    assert len(reg2.list_voices()) == 1
    assert reg2.get(persona.id).label == "Custom Female Test"

    # Reject too-short clips (< 5.0 s)
    short_wav = tmp_path / "too_short.wav"
    sf.write(str(short_wav), wave[: sr * 2], sr)
    with pytest.raises(ValueError):
        reg2.import_voice(short_wav, label="Too Short", category="male")

    reg2.remove_voice(persona.id)
    assert reg2.list_voices() == []


def test_voice_bank_dual_root_and_missing_wav_resilience(tmp_path: Path):
    builtin_dir = tmp_path / "builtin_vb"
    user_dir = tmp_path / "user_vb"
    builtin_dir.mkdir(parents=True, exist_ok=True)
    # Manifest with a missing wav should not crash and should skip missing entry
    (builtin_dir / "manifest.json").write_text(
        '{"voices":[{"id":"missing_v","category":"male","label":"Missing","path":"missing.wav","builtin":true}]}',
        encoding="utf-8",
    )

    sr = 24000
    t = np.linspace(0, 6.0, sr * 6, endpoint=False, dtype=np.float32)
    wave = 0.2 * np.sin(2 * np.pi * 135.0 * t)
    src_wav = tmp_path / "src_male.wav"
    sf.write(str(src_wav), wave, sr)

    reg = VoiceBankRegistry(bank_dir=builtin_dir, user_bank_dir=user_dir)
    assert reg.list_voices() == []
    custom = reg.import_voice(src_wav, label="User Persistent Voice", category="male", min_duration_s=3.0)
    assert not custom.builtin
    assert (user_dir / custom.path).exists()
    assert not (builtin_dir / custom.path).exists()
    assert reg.resolve_wav_path(custom.id) == (user_dir / custom.path).resolve()
