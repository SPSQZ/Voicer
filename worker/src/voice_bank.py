"""Voice Bank registry managing built-in and user-imported reference voice personas."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from src.env_setup import ROOT_DIR, get_data_dir

DEFAULT_VOICE_BANK_DIR = ROOT_DIR / "voice-bank"


@dataclass
class VoicePersona:
    id: str
    category: str  # "female" | "male" | "child"
    label: str
    path: str
    sample_rate: int
    duration_s: float
    median_f0_hz: float
    f0_p10_hz: float = 0.0
    f0_p90_hz: float = 0.0
    spectral_centroid_hz: float = 1500.0
    target_warmth_db: float = 0.0
    target_presence_db: float = 1.5
    builtin: bool = True


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return slug or "custom_voice"


def extract_voice_metrics(audio: np.ndarray, sr: int) -> dict:
    mono = np.asarray(audio, dtype=np.float32).squeeze()
    if mono.ndim > 1:
        mono = np.mean(mono, axis=1)

    trimmed, _ = librosa.effects.trim(mono, top_db=35)
    trimmed_s = float(len(trimmed) / sr)

    f0 = librosa.yin(trimmed[: min(len(trimmed), sr * 12)], fmin=55, fmax=500, sr=sr)
    f0_valid = f0[np.isfinite(f0) & (f0 > 60) & (f0 < 480)]
    med_f0 = float(np.median(f0_valid)) if len(f0_valid) else 0.0
    p10 = float(np.percentile(f0_valid, 10)) if len(f0_valid) else 0.0
    p90 = float(np.percentile(f0_valid, 90)) if len(f0_valid) else 0.0

    cent = librosa.feature.spectral_centroid(y=trimmed, sr=sr)
    med_cent = float(np.median(cent)) if cent.size else 1500.0

    return {
        "trimmed_duration_s": round(trimmed_s, 2),
        "median_f0_hz": round(med_f0, 1),
        "f0_p10_hz": round(p10, 1),
        "f0_p90_hz": round(p90, 1),
        "spectral_centroid_hz": round(med_cent, 1),
    }


class VoiceBankRegistry:
    """Manages reusable built-in (voice-bank/) and custom persistent (app-data/user_voices/) personas."""

    TARGET_SR = 24000

    def __init__(
        self,
        bank_dir: str | Path | None = None,
        user_bank_dir: str | Path | None = None,
    ) -> None:
        self.bank_dir = Path(bank_dir) if bank_dir else DEFAULT_VOICE_BANK_DIR
        self.bank_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.bank_dir / "manifest.json"
        if user_bank_dir is not None:
            self.user_bank_dir = Path(user_bank_dir)
        elif bank_dir is not None:
            self.user_bank_dir = self.bank_dir
        else:
            self.user_bank_dir = get_data_dir() / "user_voices"
        self.user_bank_dir.mkdir(parents=True, exist_ok=True)
        self.user_manifest_path = self.user_bank_dir / "manifest.json"
        self._voices: list[VoicePersona] = []
        self.reload()

    def _read_manifest(self, manifest_path: Path, asset_root: Path, default_builtin: bool) -> list[VoicePersona]:
        if not manifest_path.exists():
            return []
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        out: list[VoicePersona] = []
        for v in raw.get("voices", []):
            wav_path = (asset_root / v["path"]).resolve()
            if not wav_path.exists():
                continue
            out.append(
                VoicePersona(
                    id=v["id"],
                    category=v["category"],
                    label=v.get("label", v["id"]),
                    path=v["path"],
                    sample_rate=int(v.get("sample_rate", self.TARGET_SR)),
                    duration_s=float(v.get("duration_s", 0.0)),
                    median_f0_hz=float(v.get("median_f0_hz", 150.0)),
                    f0_p10_hz=float(v.get("f0_p10_hz", 0.0)),
                    f0_p90_hz=float(v.get("f0_p90_hz", 0.0)),
                    spectral_centroid_hz=float(v.get("spectral_centroid_hz", 1500.0)),
                    target_warmth_db=float(v.get("target_warmth_db", 1.5 if v["category"] == "male" else 0.5)),
                    target_presence_db=float(v.get("target_presence_db", 2.0 if v["category"] == "child" else 1.5)),
                    builtin=bool(v.get("builtin", default_builtin)),
                )
            )
        return out

    def reload(self) -> list[VoicePersona]:
        builtins = self._read_manifest(self.manifest_path, self.bank_dir, True)
        if self.user_manifest_path.resolve() == self.manifest_path.resolve():
            self._voices = builtins
            return self._voices
        customs = self._read_manifest(self.user_manifest_path, self.user_bank_dir, False)
        seen_ids = {v.id for v in builtins}
        self._voices = builtins + [v for v in customs if v.id not in seen_ids]
        return self._voices

    def save(self) -> None:
        if self.user_manifest_path.resolve() == self.manifest_path.resolve():
            payload = {"voices": [asdict(v) for v in self._voices]}
            self.manifest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            return
        builtin_list = [asdict(v) for v in self._voices if v.builtin]
        custom_list = [asdict(v) for v in self._voices if not v.builtin]
        if builtin_list or self.manifest_path.exists():
            self.manifest_path.write_text(
                json.dumps({"voices": builtin_list}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        self.user_manifest_path.write_text(
            json.dumps({"voices": custom_list}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def list_voices(self, category: str | None = None) -> list[VoicePersona]:
        if category:
            return [v for v in self._voices if v.category == category]
        return list(self._voices)

    def get(self, voice_id: str) -> VoicePersona:
        for v in self._voices:
            if v.id == voice_id:
                return v
        raise KeyError(f"Voice persona '{voice_id}' not found in Voice Bank")

    def resolve_wav_path(self, voice_id: str) -> Path:
        persona = self.get(voice_id)
        root = self.bank_dir if persona.builtin else self.user_bank_dir
        return (root / persona.path).resolve()

    def import_voice(
        self,
        source_audio_path: str | Path,
        label: str,
        category: str,
        voice_id: str | None = None,
        builtin: bool = False,
        min_duration_s: float = 5.0,
    ) -> VoicePersona:
        if category not in ("female", "male", "child"):
            raise ValueError(f"Invalid category '{category}'; expected female, male, or child")

        src = Path(source_audio_path)
        if not src.exists():
            raise FileNotFoundError(f"Reference clip not found: {src}")

        data, sr = sf.read(str(src), always_2d=False)
        if data.ndim > 1:
            data = np.mean(data, axis=1)
        data = data.astype(np.float32)
        if sr != self.TARGET_SR:
            data = librosa.resample(data, orig_sr=sr, target_sr=self.TARGET_SR)

        trimmed, _ = librosa.effects.trim(data, top_db=35)
        trimmed_s = float(len(trimmed) / self.TARGET_SR)
        if trimmed_s < min_duration_s or trimmed_s > 30.0:
            raise ValueError(
                f"Reference clip trimmed speech duration ({trimmed_s:.2f}s) must be between {min_duration_s:.1f}s and 30.0s"
            )

        pad = np.zeros(int(0.08 * self.TARGET_SR), dtype=np.float32)
        normalized = np.concatenate([pad, trimmed, pad])
        rms = float(np.sqrt(np.mean(normalized**2) + 1e-12))
        if rms < 1e-4:
            raise ValueError("Reference clip audio appears silent")
        normalized = normalized * (0.08 / rms)
        peak = float(np.max(np.abs(normalized)))
        if peak > 0.92:
            normalized = normalized * (0.92 / peak)

        vid = voice_id or f"custom_{_slugify(label)}"
        existing_ids = {v.id for v in self._voices}
        if vid in existing_ids:
            suffix = 2
            while f"{vid}_{suffix}" in existing_ids:
                suffix += 1
            vid = f"{vid}_{suffix}"

        rel_filename = f"{vid}.wav"
        target_root = self.bank_dir if builtin else self.user_bank_dir
        dest_path = target_root / rel_filename
        sf.write(str(dest_path), normalized, self.TARGET_SR, subtype="PCM_16")

        metrics = extract_voice_metrics(normalized, self.TARGET_SR)
        persona = VoicePersona(
            id=vid,
            category=category,
            label=label.strip() or vid,
            path=rel_filename,
            sample_rate=self.TARGET_SR,
            duration_s=round(len(normalized) / self.TARGET_SR, 2),
            median_f0_hz=metrics["median_f0_hz"],
            f0_p10_hz=metrics["f0_p10_hz"],
            f0_p90_hz=metrics["f0_p90_hz"],
            spectral_centroid_hz=metrics["spectral_centroid_hz"],
            target_warmth_db=2.0 if category == "male" else (0.5 if category == "female" else -1.0),
            target_presence_db=2.2 if category == "child" else 1.5,
            builtin=builtin,
        )
        self._voices.append(persona)
        self.save()
        return persona

    def remove_voice(self, voice_id: str) -> None:
        persona = self.get(voice_id)
        if persona.builtin:
            raise PermissionError(f"Cannot delete built-in voice '{voice_id}'")
        self._voices = [v for v in self._voices if v.id != voice_id]
        wav = self.user_bank_dir / persona.path
        wav.unlink(missing_ok=True)
        self.save()
