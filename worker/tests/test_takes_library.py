"""Unit tests for TakesLibrary persistent presets and ip/op/TTS takes storage."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from src.takes_library import TakesLibrary


def _write_tone(path: Path, freq_hz: float, dur_s: float = 2.0, sr: int = 24000) -> None:
    t = np.linspace(0, dur_s, int(sr * dur_s), endpoint=False, dtype=np.float32)
    sf.write(str(path), 0.15 * np.sin(2 * np.pi * freq_hz * t), sr)


def test_presets_seed_save_and_delete(tmp_path: Path):
    lib = TakesLibrary(tmp_path / "app-data")
    initial = lib.list_presets()
    assert len(initial) >= 2
    assert any(p["id"] == "preset_hinglish_female" for p in initial)

    saved = lib.save_preset(
        name="My Podcast Chain",
        target_voice_id="male_deep_test",
        params={"warmthDb": 4.2, "deEsserPct": 40},
        preset_id="preset_custom_1",
    )
    assert saved["name"] == "My Podcast Chain"
    assert saved["params"]["warmthDb"] == 4.2

    lib2 = TakesLibrary(tmp_path / "app-data")
    assert any(p["id"] == "preset_custom_1" for p in lib2.list_presets())

    lib2.delete_preset("preset_custom_1")
    assert not any(p["id"] == "preset_custom_1" for p in lib2.list_presets())


def test_takes_lifecycle_recorded_live_and_tts(tmp_path: Path):
    lib = TakesLibrary(tmp_path / "app-data")
    raw_in = tmp_path / "raw_in.wav"
    conv_out = tmp_path / "conv_out.wav"
    tts_out = tmp_path / "tts_out.wav"
    _write_tone(raw_in, 120.0, 2.5)
    _write_tone(conv_out, 215.0, 2.5)
    _write_tone(tts_out, 220.0, 1.8)

    live_take = lib.add_take(
        mode="live",
        target_voice_id="female_1",
        target_label="Ananya Female",
        input_wav=raw_in,
        output_wav=conv_out,
        input_f0_hz=120.0,
        output_f0_hz=215.0,
        rack_params={"warmthDb": 1.0},
    )
    assert live_take.input_wav_path is not None
    assert Path(live_take.input_wav_path).exists()
    assert Path(live_take.output_wav_path).exists()
    assert live_take.duration_s == pytest.approx(2.5, abs=0.05)

    tts_take = lib.add_take(
        mode="tts",
        target_voice_id="female_1",
        target_label="Ananya Female",
        input_wav=raw_in,  # Must be ignored in TTS mode
        output_wav=tts_out,
        tts_text="namaste dosto welcome back",
    )
    assert tts_take.input_wav_path is None
    assert len(lib.list_takes()) == 2
    assert len(lib.list_takes("tts")) == 1

    # Delete removes both WAVs cleanly
    lib.delete_take(live_take.id)
    assert not Path(live_take.output_wav_path).exists()
    assert not Path(live_take.input_wav_path).exists()
    assert len(lib.list_takes()) == 1
