"""Multilingual Hindi/English/Hinglish TTS engine routed through Voice Bank conversion."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.env_setup import bootstrap_env

bootstrap_env()

import librosa
import numpy as np
import torch

from src.hinglish_normalizer import HinglishNormalizer, NormalizedTextResult, TextSegment


@dataclass
class TTSResult:
    audio: np.ndarray
    sample_rate: int
    normalized: NormalizedTextResult


def _coalesce_segments(segments: list[TextSegment]) -> list[TextSegment]:
    """Merge consecutive segments that share the same language_id."""
    merged: list[TextSegment] = []
    for seg in segments:
        txt = seg.text.strip()
        if not txt:
            continue
        if merged and merged[-1].language_id == seg.language_id:
            merged[-1] = TextSegment(text=f"{merged[-1].text} {txt}", language_id=seg.language_id)
        else:
            merged.append(TextSegment(text=txt, language_id=seg.language_id))
    return merged


def merge_short_tts_segments(segments: list[TextSegment], min_words: int = 3) -> list[TextSegment]:
    """Fold short (< min_words) English loanword spans into adjacent Hindi spans.

    Keeps isolated 1-2 word English terms inside surrounding Hindi prosody so
    Chatterbox T3 does not drift on tiny isolated segments, while never
    re-tagging Devanagari text as English.
    """
    items = _coalesce_segments(segments)
    if len(items) <= 1:
        return items

    idx = 0
    while idx < len(items) and len(items) > 1:
        seg = items[idx]
        word_count = len(seg.text.split())
        if seg.language_id == "en" and word_count < min_words:
            has_left_hi = idx > 0 and items[idx - 1].language_id == "hi"
            has_right_hi = idx + 1 < len(items) and items[idx + 1].language_id == "hi"
            if has_left_hi:
                items[idx - 1] = TextSegment(
                    text=f"{items[idx - 1].text} {seg.text}",
                    language_id="hi",
                )
                items.pop(idx)
                items = _coalesce_segments(items)
                idx = max(0, idx - 1)
                continue
            if has_right_hi:
                items[idx + 1] = TextSegment(
                    text=f"{seg.text} {items[idx + 1].text}",
                    language_id="hi",
                )
                items.pop(idx)
                items = _coalesce_segments(items)
                continue
        idx += 1

    return _coalesce_segments(items)


class ChatterboxTTSEngine:
    """Managed Chatterbox Multilingual TTS slot with Hinglish span stitching."""

    def __init__(self, device: str | None = None, t3_model: str = "v2") -> None:
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.t3_model = t3_model
        self.sample_rate = 24000
        self._model: Any = None
        self.normalizer = HinglishNormalizer()

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self.is_loaded:
            return
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        self._model = ChatterboxMultilingualTTS.from_pretrained(device=self.device, t3_model=self.t3_model)
        self.sample_rate = int(self._model.sr)

    def unload(self) -> None:
        self._model = None

    def preview_normalized(self, text: str, force_mode: str | None = None) -> NormalizedTextResult:
        return self.normalizer.normalize(text, force_mode=force_mode)

    def synthesize(
        self,
        text: str,
        target_wav_path: str | Path,
        normalized_override: str | None = None,
        force_mode: str | None = None,
        exaggeration: float = 0.55,
        cfg_weight: float = 0.5,
        speed: float = 1.0,
    ) -> TTSResult:
        if not self.is_loaded:
            self.load()

        effective_text = normalized_override if (normalized_override and normalized_override.strip()) else text
        norm_res = self.normalizer.normalize(effective_text, force_mode=force_mode)
        raw_segments = norm_res.segments or [TextSegment(text=effective_text, language_id="en")]
        segments = merge_short_tts_segments(raw_segments, min_words=3)

        chunks: list[np.ndarray] = []
        gap = np.zeros(int(0.08 * self.sample_rate), dtype=np.float32)

        for idx, seg in enumerate(segments):
            if not seg.text.strip():
                continue
            try:
                wav_t = self._model.generate(
                    seg.text,
                    language_id=seg.language_id,
                    audio_prompt_path=str(target_wav_path),
                    exaggeration=exaggeration,
                    cfg_weight=cfg_weight,
                )
            except (AssertionError, RuntimeError):
                # Retry once with terminal pause punctuation in case T3 emitted out-of-range tail tokens.
                padded = seg.text if seg.text.rstrip().endswith((".", "!", "?", "।")) else f"{seg.text.rstrip()}."
                wav_t = self._model.generate(
                    padded,
                    language_id=seg.language_id,
                    audio_prompt_path=str(target_wav_path),
                    exaggeration=exaggeration,
                    cfg_weight=cfg_weight,
                )
            arr = wav_t.squeeze(0).detach().cpu().numpy().astype(np.float32)
            trimmed, _ = librosa.effects.trim(arr, top_db=38)
            if trimmed.size > 0:
                chunks.append(trimmed)
                if idx + 1 < len(segments):
                    chunks.append(gap)

        if not chunks:
            combined = np.zeros(int(0.25 * self.sample_rate), dtype=np.float32)
        else:
            combined = np.concatenate(chunks)

        if abs(speed - 1.0) > 0.02 and combined.size > 512:
            rate = float(np.clip(speed, 0.7, 1.45))
            combined = librosa.effects.time_stretch(combined, rate=rate).astype(np.float32)

        peak = float(np.max(np.abs(combined))) if combined.size else 0.0
        if peak > 0.96:
            combined = combined * (0.93 / peak)

        return TTSResult(audio=combined, sample_rate=self.sample_rate, normalized=norm_res)
