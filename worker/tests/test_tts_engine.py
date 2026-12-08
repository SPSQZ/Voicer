"""Unit tests for Hinglish TTS segment merging and ChatterboxTTSEngine synthesis."""

from __future__ import annotations

from unittest.mock import MagicMock

import numpy as np
import torch

from src.hinglish_normalizer import TextSegment
from src.tts_engine import ChatterboxTTSEngine, merge_short_tts_segments


def test_merge_short_tts_segments_folds_loanwords_and_preserves_long_switches() -> None:
    segments = [
        TextSegment(text="भाई आज की", language_id="hi"),
        TextSegment(text="meeting", language_id="en"),
        TextSegment(text="थोड़ा", language_id="hi"),
        TextSegment(text="late", language_id="en"),
        TextSegment(text="हो गई है,", language_id="hi"),
        TextSegment(text="please send the final report", language_id="en"),
        TextSegment(text="शाम तक", language_id="hi"),
    ]
    merged = merge_short_tts_segments(segments, min_words=3)

    assert len(merged) == 3
    assert merged[0].language_id == "hi"
    assert "meeting" in merged[0].text
    assert "late" in merged[0].text
    assert merged[1] == TextSegment(text="please send the final report", language_id="en")
    assert merged[2] == TextSegment(text="शाम तक", language_id="hi")


def test_tts_engine_handles_hinglish_override_and_retry(tmp_path) -> None:
    engine = ChatterboxTTSEngine(device="cpu")
    t = np.linspace(0, 0.4, 24000 * 2 // 5, endpoint=False, dtype=np.float32)
    sine = torch.from_numpy(0.2 * np.sin(2 * np.pi * 220.0 * t)[None, :])

    calls: list[tuple[str, str]] = []

    def fake_generate(text: str, *, language_id: str, **_kwargs):
        calls.append((text, language_id))
        if len(calls) == 1:
            raise AssertionError("Simulated out-of-range T3 token on first attempt")
        return sine

    mock_model = MagicMock()
    mock_model.sr = 24000
    mock_model.generate.side_effect = fake_generate
    engine._model = mock_model

    res = engine.synthesize(
        text="bhai aaj ki meeting thoda late hai",
        target_wav_path=tmp_path / "voice.wav",
        normalized_override="नमस्ते दोस्तों please send the final report शाम तक",
        speed=1.0,
    )

    assert res.sample_rate == 24000
    assert res.audio.size > 0
    assert calls[0][1] == "hi"
    assert calls[1][0].endswith(".")
    assert any(lang == "en" and "please send the final report" in txt for txt, lang in calls)
