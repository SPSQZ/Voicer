"""Local HTTP + WebSocket + TCP PCM IPC server for Voicer GPU worker."""

from __future__ import annotations

import asyncio
import base64
import json
import socket
import struct
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.env_setup import ROOT_DIR, bootstrap_env, get_data_dir

bootstrap_env()

import librosa
import numpy as np
import soundfile as sf
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from src.takes_library import TakesLibrary
from src.tts_engine import ChatterboxTTSEngine
from src.vc_backend import ChatterboxVCBackend, SeedVCBackend, VCConversionConfig, crossfade_chunks
from src.voice_bank import VoiceBankRegistry
from src.vram_manager import VramLifecycleManager


class ConvertRequest(BaseModel):
    source_path: str
    target_voice_id: str
    output_path: str
    backend: str = "seed_vc_studio_f0"  # seed_vc_studio_f0 | seed_vc_studio_whisper | seed_vc_live_xlsr | chatterbox_vc
    auto_f0_adjust: bool = True
    semi_tone_shift: float = 0.0
    length_adjust: float = 1.0
    diffusion_steps: int = 25
    save_take: bool = True
    title: str | None = None
    input_f0_hz: float = 0.0
    output_f0_hz: float = 0.0
    rack_params: dict[str, Any] | None = None


class NormalizeTextRequest(BaseModel):
    text: str
    force_mode: str | None = None


class SynthesizeTTSRequest(BaseModel):
    text: str
    target_voice_id: str
    output_path: str
    normalized_override: str | None = None
    force_mode: str | None = None
    exaggeration: float = 0.55
    speed: float = 1.0
    apply_vc_pass: bool = False
    vc_backend: str = "seed_vc_studio_f0"
    auto_f0_adjust: bool = True
    semi_tone_shift: float = 0.0
    save_take: bool = True
    title: str | None = None
    rack_params: dict[str, Any] | None = None


class ImportVoiceRequest(BaseModel):
    source_path: str
    label: str
    category: str


class LiveTargetRequest(BaseModel):
    target_voice_id: str
    backend: str = "seed_vc_live_xlsr"
    auto_f0_adjust: bool = True
    semi_tone_shift: float = 0.0
    length_adjust: float = 1.0
    preload: bool = True


class SaveLiveTakeRequest(BaseModel):
    target_voice_id: str
    output_path: str
    input_path: str | None = None
    title: str | None = None
    input_f0_hz: float = 0.0
    output_f0_hz: float = 0.0
    rack_params: dict[str, Any] | None = None


class PromoteTakeRequest(BaseModel):
    label: str
    category: str = "male"
    use_input: bool = False


class SavePresetRequest(BaseModel):
    id: str | None = None
    name: str
    targetVoiceId: str
    params: dict[str, Any]


class WorkerState:
    def __init__(
        self,
        voice_bank: VoiceBankRegistry | None = None,
        vram_manager: VramLifecycleManager | None = None,
        enable_tcp_pcm: bool = True,
        pcm_port: int = 0,
        data_dir: str | Path | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else get_data_dir()
        self.voice_bank = voice_bank or VoiceBankRegistry()
        self.takes_lib = TakesLibrary(self.data_dir)
        self.vram = vram_manager or VramLifecycleManager()
        self._lock = threading.Lock()
        self.live_config = LiveTargetRequest(target_voice_id="female_hindi_clean")
        self.pcm_port = pcm_port

        self._register_default_slots()

        self._tcp_sock: socket.socket | None = None
        self._tcp_stop = threading.Event()
        self._tcp_thread: threading.Thread | None = None
        if enable_tcp_pcm:
            self._start_pcm_tcp_server(pcm_port)

    def _register_default_slots(self) -> None:
        self.vram.register("seed_vc_studio_f0", SeedVCBackend(profile="studio_f0"))
        self.vram.register("seed_vc_studio_whisper", SeedVCBackend(profile="studio_whisper"))
        self.vram.register("seed_vc_live_xlsr", SeedVCBackend(profile="live_xlsr"))
        self.vram.register("chatterbox_vc", ChatterboxVCBackend())
        self.vram.register("tts_chatterbox", ChatterboxTTSEngine())

    def _start_pcm_tcp_server(self, port: int) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(4)
        srv.settimeout(0.25)
        self._tcp_sock = srv
        self.pcm_port = int(srv.getsockname()[1])
        self._tcp_thread = threading.Thread(target=self._pcm_accept_loop, daemon=True)
        self._tcp_thread.start()

    def _pcm_accept_loop(self) -> None:
        while not self._tcp_stop.is_set() and self._tcp_sock is not None:
            try:
                conn, _ = self._tcp_sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_pcm_client, args=(conn,), daemon=True).start()

    def _handle_pcm_client(self, conn: socket.socket) -> None:
        try:
            while not self._tcp_stop.is_set():
                hdr = self._recv_exact(conn, 4)
                if not hdr:
                    break
                nbytes = struct.unpack("!I", hdr)[0]
                if nbytes == 0 or nbytes > 4_000_000:
                    break
                payload = self._recv_exact(conn, nbytes)
                if not payload:
                    break
                pcm_24k = np.frombuffer(payload, dtype=np.float32)
                out_24k = self.convert_live_chunk(pcm_24k, 24000)
                if out_24k.size != pcm_24k.size:
                    out_24k = librosa.resample(out_24k, orig_sr=24000, target_sr=24000)
                    if out_24k.size > pcm_24k.size:
                        out_24k = out_24k[: pcm_24k.size]
                    elif out_24k.size < pcm_24k.size:
                        out_24k = np.pad(out_24k, (0, pcm_24k.size - out_24k.size))
                out_bytes = out_24k.astype(np.float32).tobytes()
                conn.sendall(struct.pack("!I", len(out_bytes)) + out_bytes)
        except Exception as exc:
            print(f"[voicer-worker] TCP PCM stream error: {exc}", flush=True)
        finally:
            conn.close()

    @staticmethod
    def _recv_exact(conn: socket.socket, nbytes: int) -> bytes:
        buf = bytearray()
        while len(buf) < nbytes:
            chunk = conn.recv(nbytes - len(buf))
            if not chunk:
                return b""
            buf.extend(chunk)
        return bytes(buf)

    def convert_live_chunk(self, chunk_audio: np.ndarray, chunk_sr: int = 24000) -> np.ndarray:
        with self._lock:
            cfg = self.live_config
            tgt_wav = self.voice_bank.resolve_wav_path(cfg.target_voice_id)
            backend: Any = self.vram.acquire(cfg.backend)
            backend.set_target(tgt_wav)
            t0 = time.perf_counter()
            res = backend.convert_chunk(
                chunk_audio,
                chunk_sr,
                VCConversionConfig(
                    auto_f0_adjust=cfg.auto_f0_adjust,
                    semi_tone_shift=cfg.semi_tone_shift,
                    length_adjust=cfg.length_adjust,
                    diffusion_steps=8 if "live" in cfg.backend else 20,
                ),
            )
            self.vram.record_inference_ms((time.perf_counter() - t0) * 1000.0)
            out = res.audio
            if res.sample_rate != chunk_sr:
                out = librosa.resample(out, orig_sr=res.sample_rate, target_sr=chunk_sr)
            return out.astype(np.float32)

    def shutdown(self) -> None:
        self._tcp_stop.set()
        if self._tcp_sock is not None:
            try:
                self._tcp_sock.close()
            except OSError:
                pass
        self.vram.unload_all()


def create_app(state: WorkerState | None = None) -> FastAPI:
    app = FastAPI(title="Voicer GPU Speech Worker", version="0.1.0")
    ws_state = state or WorkerState()
    app.state.worker = ws_state

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "pcm_port": ws_state.pcm_port,
            "vram": asdict(ws_state.vram.telemetry()),
        }

    @app.get("/voices")
    def list_voices(category: str | None = None) -> dict[str, Any]:
        ws_state.voice_bank.reload()
        return {"voices": [asdict(v) for v in ws_state.voice_bank.list_voices(category)]}

    @app.post("/voices/import")
    def import_voice(req: ImportVoiceRequest) -> dict[str, Any]:
        try:
            persona = ws_state.voice_bank.import_voice(req.source_path, req.label, req.category)
            return {"voice": asdict(persona)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/live/target")
    def set_live_target(req: LiveTargetRequest) -> dict[str, Any]:
        try:
            tgt_wav = ws_state.voice_bank.resolve_wav_path(req.target_voice_id)
            with ws_state._lock:
                ws_state.live_config = req
                if req.preload:
                    backend: Any = ws_state.vram.acquire(req.backend)
                    backend.set_target(tgt_wav)
            return {
                "ok": True,
                "preloaded": req.preload,
                "live_config": req.model_dump(),
                "vram": asdict(ws_state.vram.telemetry()),
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/vc/convert")
    def convert_clip(req: ConvertRequest) -> dict[str, Any]:
        src_path = Path(req.source_path)
        if not src_path.exists():
            raise HTTPException(status_code=404, detail=f"Source audio not found: {src_path}")
        try:
            persona = ws_state.voice_bank.get(req.target_voice_id)
            tgt_path = ws_state.voice_bank.resolve_wav_path(req.target_voice_id)
            audio, sr = sf.read(str(src_path), always_2d=False)
            if audio.ndim > 1:
                audio = np.mean(audio, axis=1)
            audio = audio.astype(np.float32)

            with ws_state._lock:
                backend: Any = ws_state.vram.acquire(req.backend)
                t0 = time.perf_counter()
                res = backend.convert_clip(
                    audio,
                    sr,
                    tgt_path,
                    VCConversionConfig(
                        auto_f0_adjust=req.auto_f0_adjust,
                        semi_tone_shift=req.semi_tone_shift,
                        length_adjust=req.length_adjust,
                        diffusion_steps=req.diffusion_steps,
                    ),
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                ws_state.vram.record_inference_ms(elapsed_ms)

            out_path = Path(req.output_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(out_path), res.audio, res.sample_rate, subtype="PCM_16")
            take_dict = None
            if req.save_take:
                take = ws_state.takes_lib.add_take(
                    mode="recorded",
                    target_voice_id=req.target_voice_id,
                    target_label=persona.label,
                    output_wav=out_path,
                    input_wav=src_path,
                    title=req.title,
                    input_f0_hz=req.input_f0_hz,
                    output_f0_hz=req.output_f0_hz,
                    rack_params=req.rack_params,
                )
                take_dict = asdict(take)
            return {
                "output_path": str(out_path.resolve()),
                "sample_rate": res.sample_rate,
                "duration_s": round(len(res.audio) / res.sample_rate, 3),
                "inference_ms": round(elapsed_ms, 1),
                "backend": res.backend_name,
                "take": take_dict,
                "vram": asdict(ws_state.vram.telemetry()),
            }
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.post("/tts/normalize")
    def normalize_tts(req: NormalizeTextRequest) -> dict[str, Any]:
        from src.hinglish_normalizer import HinglishNormalizer

        norm = HinglishNormalizer().normalize(req.text, force_mode=req.force_mode)
        return {
            "original_text": norm.original_text,
            "normalized_text": norm.normalized_text,
            "detected_mode": norm.detected_mode,
            "segments": [asdict(s) for s in norm.segments],
        }

    @app.post("/tts/synthesize")
    def synthesize_tts(req: SynthesizeTTSRequest) -> dict[str, Any]:
        try:
            persona = ws_state.voice_bank.get(req.target_voice_id)
            tgt_path = ws_state.voice_bank.resolve_wav_path(req.target_voice_id)
            with ws_state._lock:
                tts: Any = ws_state.vram.acquire("tts_chatterbox")
                t0 = time.perf_counter()
                tts_res = tts.synthesize(
                    text=req.text,
                    target_wav_path=tgt_path,
                    normalized_override=req.normalized_override,
                    force_mode=req.force_mode,
                    exaggeration=req.exaggeration,
                    speed=req.speed,
                )
                audio, sr = tts_res.audio, tts_res.sample_rate

                if req.apply_vc_pass:
                    vc: Any = ws_state.vram.acquire(req.vc_backend)
                    vc_res = vc.convert_clip(
                        audio,
                        sr,
                        tgt_path,
                        VCConversionConfig(
                            auto_f0_adjust=req.auto_f0_adjust,
                            semi_tone_shift=req.semi_tone_shift,
                        ),
                    )
                    audio, sr = vc_res.audio, vc_res.sample_rate

                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                ws_state.vram.record_inference_ms(elapsed_ms)

            out_path = Path(req.output_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(out_path), audio, sr, subtype="PCM_16")
            take_dict = None
            if req.save_take:
                take = ws_state.takes_lib.add_take(
                    mode="tts",
                    target_voice_id=req.target_voice_id,
                    target_label=persona.label,
                    output_wav=out_path,
                    title=req.title,
                    output_f0_hz=persona.median_f0_hz,
                    tts_text=req.text,
                    rack_params=req.rack_params,
                )
                take_dict = asdict(take)
            return {
                "output_path": str(out_path.resolve()),
                "sample_rate": sr,
                "duration_s": round(len(audio) / sr, 3),
                "inference_ms": round(elapsed_ms, 1),
                "normalized": {
                    "normalized_text": tts_res.normalized.normalized_text,
                    "detected_mode": tts_res.normalized.detected_mode,
                    "segments": [asdict(s) for s in tts_res.normalized.segments],
                },
                "take": take_dict,
                "vram": asdict(ws_state.vram.telemetry()),
            }
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.get("/takes")
    def list_takes(mode: str | None = None) -> dict[str, Any]:
        return {"takes": [asdict(t) for t in ws_state.takes_lib.list_takes(mode)]}

    @app.post("/takes/live")
    def save_live_take(req: SaveLiveTakeRequest) -> dict[str, Any]:
        try:
            persona = ws_state.voice_bank.get(req.target_voice_id)
            take = ws_state.takes_lib.add_take(
                mode="live",
                target_voice_id=req.target_voice_id,
                target_label=persona.label,
                output_wav=req.output_path,
                input_wav=req.input_path,
                title=req.title,
                input_f0_hz=req.input_f0_hz,
                output_f0_hz=req.output_f0_hz,
                rack_params=req.rack_params,
            )
            return {"take": asdict(take)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.delete("/takes/{take_id}")
    def delete_take(take_id: str) -> dict[str, Any]:
        try:
            ws_state.takes_lib.delete_take(take_id)
            return {"ok": True}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post("/takes/{take_id}/promote")
    def promote_take(take_id: str, req: PromoteTakeRequest) -> dict[str, Any]:
        try:
            take = ws_state.takes_lib.get_take(take_id)
            src = take.input_wav_path if (req.use_input and take.input_wav_path) else take.output_wav_path
            persona = ws_state.voice_bank.import_voice(src, req.label, req.category, min_duration_s=3.0)
            return {"voice": asdict(persona)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/presets")
    def list_presets() -> dict[str, Any]:
        return {"presets": ws_state.takes_lib.list_presets()}

    @app.post("/presets")
    def save_preset(req: SavePresetRequest) -> dict[str, Any]:
        preset = ws_state.takes_lib.save_preset(
            name=req.name,
            target_voice_id=req.targetVoiceId,
            params=req.params,
            preset_id=req.id,
        )
        return {"preset": preset}

    @app.delete("/presets/{preset_id}")
    def delete_preset(preset_id: str) -> dict[str, Any]:
        ws_state.takes_lib.delete_preset(preset_id)
        return {"ok": True}

    @app.websocket("/ws/vc/stream")
    async def ws_stream_vc(websocket: WebSocket) -> None:
        await websocket.accept()
        prev_tail: np.ndarray | None = None
        try:
            while True:
                msg = await websocket.receive_json()
                action = msg.get("action")
                if action == "configure":
                    req = LiveTargetRequest(**msg.get("config", {}))
                    ws_state.voice_bank.resolve_wav_path(req.target_voice_id)
                    with ws_state._lock:
                        ws_state.live_config = req
                    await websocket.send_json({"ok": True, "action": "configured"})
                elif action == "chunk":
                    sr = int(msg.get("sample_rate", 24000))
                    raw = base64.b64decode(msg["pcm_f32_b64"])
                    pcm = np.frombuffer(raw, dtype=np.float32)
                    converted = await asyncio.to_thread(ws_state.convert_live_chunk, pcm, sr)
                    overlap = int(0.02 * sr)
                    if converted.size > overlap * 2:
                        emit, prev_tail = crossfade_chunks(prev_tail, converted, overlap)
                    else:
                        emit = converted
                    await websocket.send_json(
                        {
                            "ok": True,
                            "action": "chunk",
                            "sample_rate": sr,
                            "pcm_f32_b64": base64.b64encode(emit.astype(np.float32).tobytes()).decode("ascii"),
                        }
                    )
                elif action == "close":
                    break
        except WebSocketDisconnect:
            pass

    return app


if __name__ == "__main__":
    import uvicorn

    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")
