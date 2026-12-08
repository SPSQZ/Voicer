"""Integration tests for worker HTTP, WebSocket streaming, TCP PCM, and TTS pipeline."""

from __future__ import annotations

import base64
import socket
import struct
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import soundfile as sf
import torch
from fastapi.testclient import TestClient

from src.server import WorkerState, create_app
from src.tts_engine import ChatterboxTTSEngine
from src.vc_backend import VCBackend, VCConversionConfig, VCResult
from src.voice_bank import VoiceBankRegistry
from src.vram_manager import VramLifecycleManager


class _MockVC(VCBackend):
    def __init__(self, name: str = "mock_vc", sr: int = 24000) -> None:
        self.name = name
        self.sample_rate = sr
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        self._loaded = True

    def unload(self) -> None:
        self._loaded = False

    def set_target(self, target_wav_path: str | Path) -> None:
        self._loaded = True

    def convert_clip(self, source_audio: np.ndarray, source_sr: int, target_wav_path: str | Path, cfg: VCConversionConfig) -> VCResult:
        # Preserve sample length scaled to target sample rate
        out_len = max(1, int(len(source_audio) * (self.sample_rate / source_sr) * cfg.length_adjust))
        t = np.linspace(0, out_len / self.sample_rate, out_len, endpoint=False, dtype=np.float32)
        return VCResult(audio=0.25 * np.sin(2 * np.pi * 220.0 * t), sample_rate=self.sample_rate, backend_name=self.name)

    def convert_chunk(self, chunk_audio: np.ndarray, chunk_sr: int, cfg: VCConversionConfig) -> VCResult:
        return self.convert_clip(chunk_audio, chunk_sr, "mock.wav", cfg)


class _MockTTS(ChatterboxTTSEngine):
    def __init__(self) -> None:
        super().__init__(device="cpu")
        self._loaded_flag = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded_flag

    def load(self) -> None:
        t = np.linspace(0, 1.0, 24000, endpoint=False, dtype=np.float32)
        mock_cb = MagicMock()
        mock_cb.sr = 24000
        mock_cb.generate.return_value = torch.from_numpy(0.2 * np.sin(2 * np.pi * 210.0 * t)[None, :])
        self._model = mock_cb
        self._loaded_flag = True

    def unload(self) -> None:
        self._model = None
        self._loaded_flag = False


def _build_test_state(tmp_path: Path) -> tuple[WorkerState, str]:
    vb = VoiceBankRegistry(bank_dir=tmp_path / "vb")
    t = np.linspace(0, 6.0, 24000 * 6, endpoint=False, dtype=np.float32)
    ref_wav = tmp_path / "ref.wav"
    sf.write(str(ref_wav), 0.2 * np.sin(2 * np.pi * 220.0 * t), 24000)
    persona = vb.import_voice(ref_wav, label="Test Female", category="female", builtin=True)

    mgr = VramLifecycleManager()
    state = WorkerState(voice_bank=vb, vram_manager=mgr, enable_tcp_pcm=True, pcm_port=0, data_dir=tmp_path / "app-data")

    state.vram.register("seed_vc_studio_f0", _MockVC("seed_vc_studio_f0", 44100))
    state.vram.register("seed_vc_live_xlsr", _MockVC("seed_vc_live_xlsr", 22050))
    state.vram.register("tts_chatterbox", _MockTTS())
    return state, persona.id


def test_http_endpoints_and_websocket_stream(tmp_path: Path):
    state, voice_id = _build_test_state(tmp_path)
    app = create_app(state)

    try:
        with TestClient(app) as client:
            print("-> /health", flush=True)
            r = client.get("/health")
            assert r.status_code == 200
            assert r.json()["status"] == "ok"
            assert r.json()["pcm_port"] > 0

            # 3-second source clip -> HTTP /vc/convert
            src_wav = tmp_path / "src_3s.wav"
            t3 = np.linspace(0, 3.0, 24000 * 3, endpoint=False, dtype=np.float32)
            sf.write(str(src_wav), 0.2 * np.sin(2 * np.pi * 120.0 * t3), 24000)

            out_wav = tmp_path / "converted_3s.wav"
            print("-> /vc/convert", flush=True)
            conv_resp = client.post(
                "/vc/convert",
                json={
                    "source_path": str(src_wav),
                    "target_voice_id": voice_id,
                    "output_path": str(out_wav),
                    "backend": "seed_vc_studio_f0",
                },
            )
            assert conv_resp.status_code == 200
            assert out_wav.exists()
            assert conv_resp.json()["duration_s"] >= 2.9
            assert conv_resp.json()["take"]["mode"] == "recorded"
            assert conv_resp.json()["take"]["input_wav_path"] is not None

            # Hinglish TTS normalize & synthesize
            print("-> /tts/normalize", flush=True)
            norm_resp = client.post("/tts/normalize", json={"text": "bhai aaj ki meeting thoda late ho gayi hai"})
            assert norm_resp.status_code == 200
            assert norm_resp.json()["detected_mode"] == "hinglish"
            assert "भाई" in norm_resp.json()["normalized_text"]

            tts_out = tmp_path / "tts_out.wav"
            print("-> /tts/synthesize", flush=True)
            tts_resp = client.post(
                "/tts/synthesize",
                json={
                    "text": "bhai aaj ki meeting thoda late ho gayi hai",
                    "target_voice_id": voice_id,
                    "output_path": str(tts_out),
                    "apply_vc_pass": True,
                },
            )
            assert tts_resp.status_code == 200
            assert tts_out.exists()
            assert tts_resp.json()["take"]["mode"] == "tts"
            assert tts_resp.json()["take"]["input_wav_path"] is None

            # /live/target preloads model & caches prompt
            lt_resp = client.post(
                "/live/target",
                json={"target_voice_id": voice_id, "backend": "seed_vc_live_xlsr", "preload": True},
            )
            assert lt_resp.status_code == 200
            assert lt_resp.json()["preloaded"] is True
            assert state.vram._slots["seed_vc_live_xlsr"].is_loaded

            # Save a Live Take (ip + op), list Takes, promote to Voice Bank, and clean delete
            live_in = tmp_path / "live_in.wav"
            live_out = tmp_path / "live_out.wav"
            t4 = np.linspace(0, 4.0, 24000 * 4, endpoint=False, dtype=np.float32)
            sf.write(str(live_in), 0.2 * np.sin(2 * np.pi * 125.0 * t4), 24000)
            sf.write(str(live_out), 0.2 * np.sin(2 * np.pi * 230.0 * t4), 24000)
            save_live = client.post(
                "/takes/live",
                json={
                    "target_voice_id": voice_id,
                    "input_path": str(live_in),
                    "output_path": str(live_out),
                    "input_f0_hz": 125.0,
                    "output_f0_hz": 230.0,
                },
            )
            assert save_live.status_code == 200
            live_take_id = save_live.json()["take"]["id"]

            takes_list = client.get("/takes").json()["takes"]
            assert len(takes_list) == 3  # live + tts + recorded

            promoted = client.post(
                f"/takes/{live_take_id}/promote",
                json={"label": "Promoted Live Take", "category": "female"},
            )
            assert promoted.status_code == 200
            assert promoted.json()["voice"]["label"] == "Promoted Live Take"

            # Presets CRUD
            presets_resp = client.get("/presets")
            assert presets_resp.status_code == 200
            assert len(presets_resp.json()["presets"]) >= 2
            created_p = client.post(
                "/presets",
                json={"name": "Night Radio", "targetVoiceId": voice_id, "params": {"warmthDb": 4.0}},
            )
            assert created_p.status_code == 200
            pid = created_p.json()["preset"]["id"]
            assert client.delete(f"/presets/{pid}").status_code == 200

            assert client.delete(f"/takes/{live_take_id}").status_code == 200

            # WebSocket streaming conversion of 3s audio in chunks
            print("-> /ws/vc/stream", flush=True)
            with client.websocket_connect("/ws/vc/stream") as ws:
                ws.send_json({"action": "configure", "config": {"target_voice_id": voice_id, "backend": "seed_vc_live_xlsr"}})
                assert ws.receive_json()["ok"] is True

                pcm_chunk = (0.2 * np.sin(2 * np.pi * 120.0 * t3[:24000])).astype(np.float32)
                b64 = base64.b64encode(pcm_chunk.tobytes()).decode("ascii")
                ws.send_json({"action": "chunk", "sample_rate": 24000, "pcm_f32_b64": b64})
                msg = ws.receive_json()
                assert msg["ok"] is True
                out_pcm = np.frombuffer(base64.b64decode(msg["pcm_f32_b64"]), dtype=np.float32)
                assert out_pcm.size > 10000
                ws.send_json({"action": "close"})

            # Raw TCP PCM bridge socket round-trip (used by C++ AudioHost)
            print("-> tcp pcm", flush=True)
            with socket.create_connection(("127.0.0.1", state.pcm_port), timeout=5.0) as sock:
                pcm_bytes = np.zeros(6000, dtype=np.float32).tobytes()
                sock.sendall(struct.pack("!I", len(pcm_bytes)) + pcm_bytes)
                hdr = sock.recv(4)
                resp_len = struct.unpack("!I", hdr)[0]
                assert resp_len == len(pcm_bytes)
                body = bytearray()
                while len(body) < resp_len:
                    body.extend(sock.recv(resp_len - len(body)))
                assert len(body) == resp_len
    finally:
        state.shutdown()
