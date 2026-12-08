"""Full end-to-end integration test across Live Mic TCP/WS, Recorded Hinglish M->F/M/Kid + WAV/MP3 export, and Roman Hinglish TTS."""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
from pathlib import Path

import librosa
import numpy as np
import pytest
import soundfile as sf
import torch
from fastapi.testclient import TestClient

from src.server import WorkerState, create_app
from src.tts_engine import ChatterboxTTSEngine
from src.vc_backend import SeedVCBackend
from src.voice_bank import VoiceBankRegistry
from src.vram_manager import VramLifecycleManager

ROOT_DIR = Path(__file__).resolve().parents[2]
AUDIO_EXE = ROOT_DIR / "audio-engine" / "build" / "Release" / "voicer-audio.exe"


def _rpc(proc: subprocess.Popen[str], req_id: int, cmd: str, args: dict | None = None) -> dict:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps({"id": req_id, "cmd": cmd, "args": args or {}}) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"voicer-audio.exe EOF on '{cmd}'")
    resp = json.loads(line)
    if not resp.get("ok"):
        raise RuntimeError(f"voicer-audio.exe '{cmd}' error: {resp.get('error')}")
    return resp["result"]


def _median_f0(path: Path) -> float:
    y, sr = sf.read(str(path), always_2d=False)
    y = np.asarray(y, dtype=np.float32).squeeze()
    if y.ndim > 1:
        y = np.mean(y, axis=1)
    assert np.all(np.isfinite(y))
    f0 = librosa.yin(y[: min(len(y), sr * 10)], fmin=55, fmax=500, sr=sr)
    valid = f0[np.isfinite(f0) & (f0 > 60) & (f0 < 480)]
    return float(np.median(valid)) if len(valid) else 0.0


@pytest.mark.skipif(
    not torch.cuda.is_available() or os.environ.get("VOICER_RUN_GPU_TESTS") != "1",
    reason="Set VOICER_RUN_GPU_TESTS=1 on a CUDA host to run full GPU + C++ E2E verification",
)
def test_e2e_three_modes_real_gpu_and_cpp_host(tmp_path: Path) -> None:
    assert AUDIO_EXE.exists(), f"Missing {AUDIO_EXE}"

    vb = VoiceBankRegistry(ROOT_DIR / "voice-bank")
    mgr = VramLifecycleManager(vram_soft_limit_mb=6500.0)
    mgr.register("seed_vc_studio_f0", SeedVCBackend(profile="studio_f0", device="cuda"))
    mgr.register("seed_vc_live_xlsr", SeedVCBackend(profile="live_xlsr", device="cuda"))
    mgr.register("tts_chatterbox", ChatterboxTTSEngine(device="cuda", t3_model="v2"))

    state = WorkerState(
        voice_bank=vb,
        vram_manager=mgr,
        enable_tcp_pcm=True,
        pcm_port=0,
        data_dir=tmp_path / "app-data",
    )
    app = create_app(state)

    audio_proc = subprocess.Popen(
        [str(AUDIO_EXE), "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(ROOT_DIR),
    )

    try:
        ping_res = _rpc(audio_proc, 1, "ping")
        assert ping_res["status"] == "ready"
        assert ping_res["rubberbandVersion"]

        src_hinglish = ROOT_DIR / "benchmarks" / "clips" / "src_male_hinglish.wav"
        female_persona = vb.get("female_hindi_clean")
        male_persona = vb.get("male_trump_deep")
        kid_persona = vb.get("child_teio_youthful")

        # --- C++ InputAnalyzer + Calibration ---
        load_res = _rpc(
            audio_proc,
            2,
            "load_clip",
            {
                "dryPath": str(src_hinglish),
                "target": {
                    "id": female_persona.id,
                    "category": female_persona.category,
                    "medianF0Hz": female_persona.median_f0_hz,
                    "targetWarmthDb": female_persona.target_warmth_db,
                    "targetPresenceDb": female_persona.target_presence_db,
                },
            },
        )
        profile = load_res["inputProfile"]
        assert profile["medianF0Hz"] > 80.0
        cal_female = load_res["calibration"]["params"]

        cal_male = _rpc(
            audio_proc,
            3,
            "calibrate",
            {
                "inputProfile": profile,
                "target": {
                    "id": male_persona.id,
                    "category": male_persona.category,
                    "medianF0Hz": male_persona.median_f0_hz,
                },
                "autoCalibrate": True,
            },
        )["params"]

        cal_kid = _rpc(
            audio_proc,
            4,
            "calibrate",
            {
                "inputProfile": profile,
                "target": {
                    "id": kid_persona.id,
                    "category": kid_persona.category,
                    "medianF0Hz": kid_persona.median_f0_hz,
                },
                "autoCalibrate": True,
            },
        )["params"]

        assert cal_kid["vcSemiToneShift"] > cal_female["vcSemiToneShift"] > cal_male["vcSemiToneShift"]

        with TestClient(app) as client:
            health = client.get("/health").json()
            assert health["status"] == "ok"
            pcm_port = int(health["pcm_port"])
            assert pcm_port > 0

            # --- Mode 2: Recorded Hinglish Male -> Female / Male / Kid + WAV/MP3 Export ---
            out_fem = tmp_path / "rec_m2f.wav"
            r_fem = client.post(
                "/vc/convert",
                json={
                    "source_path": str(src_hinglish),
                    "target_voice_id": female_persona.id,
                    "output_path": str(out_fem),
                    "backend": "seed_vc_studio_f0",
                    "auto_f0_adjust": True,
                    "diffusion_steps": 15,
                },
            )
            assert r_fem.status_code == 200 and out_fem.exists()
            f0_fem = _median_f0(out_fem)

            out_male = tmp_path / "rec_m2m.wav"
            r_male = client.post(
                "/vc/convert",
                json={
                    "source_path": str(src_hinglish),
                    "target_voice_id": male_persona.id,
                    "output_path": str(out_male),
                    "backend": "seed_vc_studio_f0",
                    "auto_f0_adjust": True,
                    "diffusion_steps": 15,
                },
            )
            assert r_male.status_code == 200 and out_male.exists()
            f0_male = _median_f0(out_male)

            out_kid = tmp_path / "rec_m2kid.wav"
            r_kid = client.post(
                "/vc/convert",
                json={
                    "source_path": str(src_hinglish),
                    "target_voice_id": kid_persona.id,
                    "output_path": str(out_kid),
                    "backend": "seed_vc_studio_f0",
                    "auto_f0_adjust": True,
                    "length_adjust": 0.92,
                    "diffusion_steps": 15,
                },
            )
            assert r_kid.status_code == 200 and out_kid.exists()
            f0_kid = _median_f0(out_kid)
            print(f"[E2E Recorded F0] M2M={f0_male:.1f}Hz M2F={f0_fem:.1f}Hz M2Kid={f0_kid:.1f}Hz")
            assert f0_kid > 290.0 and f0_fem > 175.0 and f0_male < f0_fem

            # Load into C++ AudioHost, configure Live Rack DSP, export WAV & MP3
            _rpc(audio_proc, 5, "set_converted_clip", {"convertedPath": str(out_fem)})
            _rpc(
                audio_proc,
                6,
                "set_params",
                {"warmthDb": 1.5, "deEsserPct": 35.0, "compressionPct": 40.0, "bypass": False},
            )
            exp_wav = tmp_path / "studio_export.wav"
            exp_mp3 = tmp_path / "studio_export.mp3"
            _rpc(audio_proc, 7, "export_audio", {"outputPath": str(exp_wav), "format": "wav"})
            _rpc(audio_proc, 8, "export_audio", {"outputPath": str(exp_mp3), "format": "mp3"})
            assert exp_wav.exists() and exp_wav.stat().st_size > 50_000
            assert exp_mp3.exists() and exp_mp3.stat().st_size > 15_000
            assert _median_f0(exp_wav) > 175.0

            # --- Mode 1: Live Mic TCP PCM Streaming ---
            assert (
                client.post(
                    "/live/target",
                    json={"target_voice_id": female_persona.id, "backend": "seed_vc_live_xlsr", "auto_f0_adjust": True},
                ).status_code
                == 200
            )
            src_y, src_sr = sf.read(str(src_hinglish), always_2d=False)
            src_24k = librosa.resample(np.asarray(src_y, dtype=np.float32), orig_sr=src_sr, target_sr=24000)
            chunk_24k = src_24k[: 24000 * 2].astype(np.float32)

            with socket.create_connection(("127.0.0.1", pcm_port), timeout=45.0) as sock:
                payload = chunk_24k.tobytes()
                sock.sendall(struct.pack("!I", len(payload)) + payload)
                hdr = b""
                while len(hdr) < 4:
                    part = sock.recv(4 - len(hdr))
                    if not part:
                        break
                    hdr += part
                assert len(hdr) == 4
                (out_len,) = struct.unpack("!I", hdr)
                assert out_len == len(payload)
                buf = bytearray()
                while len(buf) < out_len:
                    part = sock.recv(out_len - len(buf))
                    if not part:
                        break
                    buf.extend(part)
                assert len(buf) == out_len
                live_out = np.frombuffer(bytes(buf), dtype=np.float32)
                assert live_out.size == chunk_24k.size and np.all(np.isfinite(live_out))
                assert float(np.max(np.abs(live_out))) > 0.01

            # --- Mode 3: Roman Hinglish TTS -> Female Conversion ---
            norm_r = client.post(
                "/tts/normalize",
                json={"text": "bhai aaj ki meeting thoda late ho gayi hai, please send the final report sham tak."},
            )
            assert norm_r.status_code == 200
            assert norm_r.json()["detected_mode"] == "hinglish"

            out_tts = tmp_path / "tts_hinglish_fem.wav"
            tts_r = client.post(
                "/tts/synthesize",
                json={
                    "text": "bhai aaj ki meeting thoda late ho gayi hai, please send the final report sham tak.",
                    "target_voice_id": female_persona.id,
                    "output_path": str(out_tts),
                    "apply_vc_pass": True,
                    "vc_backend": "seed_vc_studio_f0",
                    "auto_f0_adjust": True,
                },
            )
            assert tts_r.status_code == 200 and out_tts.exists()
            assert tts_r.json()["duration_s"] > 2.5
            assert _median_f0(out_tts) > 170.0

            tel = client.get("/health").json()["vram"]
            print(f"[E2E VRAM] active={tel['active_slot']} peak={tel['peak_mb']} MB")
            assert tel["peak_mb"] <= 6500.0
    finally:
        try:
            _rpc(audio_proc, 99, "shutdown")
        except Exception:
            pass
        audio_proc.terminate()
        audio_proc.wait(timeout=5)
        mgr.unload_all()
