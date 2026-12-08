"""Persistent storage for user presets and recorded/live/TTS takes inside VOICER_DATA_DIR."""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import soundfile as sf

DEFAULT_RACK_PARAMS: dict[str, Any] = {
    "highPassHz": 80,
    "noiseGateDb": -56,
    "vcAutoF0Adjust": True,
    "vcSemiToneShift": 0,
    "vcLengthAdjust": 1.0,
    "finePitchSt": 0,
    "fineFormantSt": 0,
    "speedRate": 1.0,
    "tremorPct": 0,
    "warmthDb": 1.0,
    "nasalControlDb": -1.0,
    "presenceDb": 1.5,
    "deEsserPct": 28,
    "breathinessPct": 0,
    "gritPct": 0,
    "robotPct": 0,
    "reverbPct": 6,
    "compressionPct": 35,
    "bypass": False,
}

DEFAULT_PRESETS: list[dict[str, Any]] = [
    {
        "id": "preset_hinglish_female",
        "name": "Crisp Hinglish Female",
        "targetVoiceId": "female_hindi_clean",
        "params": {**DEFAULT_RACK_PARAMS, "deEsserPct": 32, "presenceDb": 2.0},
    },
    {
        "id": "preset_deep_podcast_male",
        "name": "Deep Podcast Male",
        "targetVoiceId": "male_trump_deep",
        "params": {**DEFAULT_RACK_PARAMS, "warmthDb": 3.0, "compressionPct": 45},
    },
]


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return cleaned or "item"


@dataclass
class TakeRecord:
    id: str
    mode: str  # "recorded" | "live" | "tts"
    title: str
    created_at: str
    duration_s: float
    target_voice_id: str
    target_label: str
    output_wav_path: str
    input_wav_path: str | None = None
    input_f0_hz: float = 0.0
    output_f0_hz: float = 0.0
    tts_text: str = ""
    rack_params: dict[str, Any] = field(default_factory=dict)


class TakesLibrary:
    """Manages persistent saved presets and in-app ip/op/TTS takes."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.presets_path = self.data_dir / "presets.json"
        self.takes_dir = self.data_dir / "takes"
        self.takes_dir.mkdir(parents=True, exist_ok=True)
        self.takes_manifest_path = self.takes_dir / "manifest.json"
        self._ensure_presets()

    # ── Presets ───────────────────────────────────────────────────────────────

    def _ensure_presets(self) -> None:
        if not self.presets_path.exists():
            self.presets_path.write_text(
                json.dumps({"presets": DEFAULT_PRESETS}, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def list_presets(self) -> list[dict[str, Any]]:
        self._ensure_presets()
        raw = json.loads(self.presets_path.read_text(encoding="utf-8"))
        return list(raw.get("presets", []))

    def save_preset(
        self,
        name: str,
        target_voice_id: str,
        params: dict[str, Any],
        preset_id: str | None = None,
    ) -> dict[str, Any]:
        clean_name = name.strip() or "Custom Preset"
        presets = self.list_presets()
        pid = preset_id or f"preset_{_slug(clean_name)}_{int(time.time())}"
        merged_params = {**DEFAULT_RACK_PARAMS, **params}
        entry = {
            "id": pid,
            "name": clean_name,
            "targetVoiceId": target_voice_id,
            "params": merged_params,
        }
        updated = [p for p in presets if p.get("id") != pid]
        updated.append(entry)
        self.presets_path.write_text(
            json.dumps({"presets": updated}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return entry

    def delete_preset(self, preset_id: str) -> None:
        presets = [p for p in self.list_presets() if p.get("id") != preset_id]
        self.presets_path.write_text(
            json.dumps({"presets": presets}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # ── Takes (ip/op/TTS) ─────────────────────────────────────────────────────

    def _load_takes(self) -> list[TakeRecord]:
        if not self.takes_manifest_path.exists():
            return []
        raw = json.loads(self.takes_manifest_path.read_text(encoding="utf-8"))
        out: list[TakeRecord] = []
        for item in raw.get("takes", []):
            op_path = Path(item.get("output_wav_path", ""))
            if not op_path.exists():
                continue
            ip_raw = item.get("input_wav_path")
            ip_path = ip_raw if (ip_raw and Path(ip_raw).exists()) else None
            out.append(
                TakeRecord(
                    id=item["id"],
                    mode=item.get("mode", "recorded"),
                    title=item.get("title", item["id"]),
                    created_at=item.get("created_at", ""),
                    duration_s=float(item.get("duration_s", 0.0)),
                    target_voice_id=item.get("target_voice_id", ""),
                    target_label=item.get("target_label", ""),
                    output_wav_path=str(op_path.resolve()),
                    input_wav_path=str(Path(ip_path).resolve()) if ip_path else None,
                    input_f0_hz=float(item.get("input_f0_hz", 0.0)),
                    output_f0_hz=float(item.get("output_f0_hz", 0.0)),
                    tts_text=item.get("tts_text", ""),
                    rack_params=dict(item.get("rack_params") or {}),
                )
            )
        return out

    def _save_takes(self, takes: list[TakeRecord]) -> None:
        payload = {"takes": [asdict(t) for t in takes]}
        self.takes_manifest_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def add_take(
        self,
        mode: str,
        target_voice_id: str,
        target_label: str,
        output_wav: str | Path,
        input_wav: str | Path | None = None,
        title: str | None = None,
        input_f0_hz: float = 0.0,
        output_f0_hz: float = 0.0,
        tts_text: str = "",
        rack_params: dict[str, Any] | None = None,
    ) -> TakeRecord:
        if mode not in ("recorded", "live", "tts"):
            raise ValueError(f"Unsupported take mode '{mode}'")
        op_src = Path(output_wav)
        if not op_src.exists():
            raise FileNotFoundError(f"Output take audio not found: {op_src}")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        take_id = f"take_{mode}_{stamp}_{uuid.uuid4().hex[:6]}"
        op_dest = (self.takes_dir / f"{take_id}_op.wav").resolve()
        if op_src.resolve() != op_dest:
            shutil.copy2(str(op_src), str(op_dest))

        ip_dest: Path | None = None
        if input_wav is not None and Path(input_wav).exists() and mode != "tts":
            ip_src = Path(input_wav)
            ip_dest = (self.takes_dir / f"{take_id}_ip.wav").resolve()
            if ip_src.resolve() != ip_dest:
                shutil.copy2(str(ip_src), str(ip_dest))

        try:
            info = sf.info(str(op_dest))
            dur = round(float(info.frames) / float(info.samplerate or 24000), 2)
        except Exception:
            dur = 0.0

        display_title = (title or "").strip() or (
            f"{mode.upper()} · {target_label}"
            + (f" ({tts_text[:28].strip()}...)" if mode == "tts" and tts_text else "")
        )
        rec = TakeRecord(
            id=take_id,
            mode=mode,
            title=display_title,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            duration_s=dur,
            target_voice_id=target_voice_id,
            target_label=target_label,
            output_wav_path=str(op_dest),
            input_wav_path=str(ip_dest) if ip_dest else None,
            input_f0_hz=round(float(input_f0_hz or 0.0), 1),
            output_f0_hz=round(float(output_f0_hz or 0.0), 1),
            tts_text=tts_text.strip(),
            rack_params=dict(rack_params or {}),
        )
        takes = self._load_takes()
        takes.insert(0, rec)
        self._save_takes(takes)
        return rec

    def list_takes(self, mode: str | None = None) -> list[TakeRecord]:
        takes = self._load_takes()
        if mode:
            return [t for t in takes if t.mode == mode]
        return takes

    def get_take(self, take_id: str) -> TakeRecord:
        for t in self._load_takes():
            if t.id == take_id:
                return t
        raise KeyError(f"Take '{take_id}' not found")

    def delete_take(self, take_id: str) -> None:
        takes = self._load_takes()
        target = next((t for t in takes if t.id == take_id), None)
        if target is None:
            raise KeyError(f"Take '{take_id}' not found")
        Path(target.output_wav_path).unlink(missing_ok=True)
        if target.input_wav_path:
            Path(target.input_wav_path).unlink(missing_ok=True)
        remaining = [t for t in takes if t.id != take_id]
        self._save_takes(remaining)
