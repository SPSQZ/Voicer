"""Unified neural voice conversion backend abstraction (Seed-VC + Chatterbox VC)."""

from __future__ import annotations

import contextlib
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.env_setup import HF_CACHE_DIR, SEED_VC_DIR, bootstrap_env

bootstrap_env()

import librosa
import numpy as np
import torch
import torchaudio
import yaml


@contextlib.contextmanager
def _pushd(path: Path):
    prev = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(prev)


def _hf_get(repo_id: str, filename: str, config_filename: str | None = None):
    from huggingface_hub import hf_hub_download

    def _get(fn: str) -> str:
        try:
            return hf_hub_download(repo_id=repo_id, filename=fn, cache_dir=str(HF_CACHE_DIR), local_files_only=True)
        except Exception:
            return hf_hub_download(repo_id=repo_id, filename=fn, cache_dir=str(HF_CACHE_DIR))

    m = _get(filename)
    if config_filename is None:
        return m
    c = _get(config_filename)
    return m, c


def _from_pretrained_cached(cls: Any, model_id: str, **kwargs: Any) -> Any:
    try:
        return cls.from_pretrained(model_id, local_files_only=True, **kwargs)
    except Exception:
        return cls.from_pretrained(model_id, **kwargs)


@dataclass
class VCConversionConfig:
    auto_f0_adjust: bool = True
    semi_tone_shift: float = 0.0
    length_adjust: float = 1.0
    diffusion_steps: int = 25
    inference_cfg_rate: float = 0.7


@dataclass
class VCResult:
    audio: np.ndarray  # mono float32 in [-1, 1]
    sample_rate: int
    backend_name: str


def crossfade_chunks(prev_tail: np.ndarray | None, cur_chunk: np.ndarray, overlap_samples: int) -> tuple[np.ndarray, np.ndarray]:
    """Crossfade current chunk with previous chunk tail using raised-cosine window."""
    cur = np.asarray(cur_chunk, dtype=np.float32).squeeze()
    if cur.size <= overlap_samples or overlap_samples <= 0:
        return cur, np.zeros(0, dtype=np.float32)

    if prev_tail is not None and prev_tail.size == overlap_samples:
        fade_out = np.cos(np.linspace(0.0, np.pi / 2.0, overlap_samples, dtype=np.float32)) ** 2
        fade_in = np.cos(np.linspace(np.pi / 2.0, 0.0, overlap_samples, dtype=np.float32)) ** 2
        cur = cur.copy()
        cur[:overlap_samples] = cur[:overlap_samples] * fade_in + prev_tail * fade_out

    new_tail = cur[-overlap_samples:].copy()
    emit = cur[:-overlap_samples]
    return emit, new_tail


def _convert_segmented(
    src: np.ndarray,
    src_sr: int,
    out_sr: int,
    segment_s: float,
    overlap_s: float,
    step_fn: Any,
) -> np.ndarray:
    """Process arbitrarily long clips in overlapping segments so DiT/Whisper sequence limits never overflow."""
    seg_len = max(1, int(segment_s * src_sr))
    if src.size <= seg_len:
        return step_fn(src)

    ov_in = min(int(overlap_s * src_sr), seg_len // 4)
    hop_in = max(1, seg_len - ov_in)

    out_chunks: list[np.ndarray] = []
    prev_tail: np.ndarray | None = None
    pos = 0
    while pos < src.size:
        end = min(src.size, pos + seg_len)
        seg = src[pos:end]
        if seg.size < int(0.15 * src_sr) and pos > 0:
            break
        seg_out = np.asarray(step_fn(seg), dtype=np.float32).squeeze()
        if seg_out.size == 0:
            pos += hop_in
            continue

        is_last = end >= src.size
        ov_out = min(int(overlap_s * out_sr), seg_out.size // 4)
        if prev_tail is not None and ov_out > 0 and prev_tail.size > 0:
            fade_len = min(ov_out, prev_tail.size, seg_out.size)
            t = np.linspace(0.0, np.pi * 0.5, fade_len, endpoint=False, dtype=np.float32)
            fade_in = np.sin(t) ** 2
            fade_out = 1.0 - fade_in
            seg_out = seg_out.copy()
            seg_out[:fade_len] = prev_tail[-fade_len:] * fade_out + seg_out[:fade_len] * fade_in

        if not is_last and ov_out > 0 and seg_out.size > ov_out:
            prev_tail = seg_out[-ov_out:].copy()
            out_chunks.append(seg_out[:-ov_out])
        else:
            prev_tail = None
            out_chunks.append(seg_out)

        if is_last:
            break
        pos += hop_in

    if not out_chunks:
        return np.zeros(0, dtype=np.float32)
    merged = np.concatenate(out_chunks).astype(np.float32)
    peak = float(np.max(np.abs(merged))) if merged.size else 0.0
    if peak > 0.98:
        merged = merged * (0.95 / peak)
    return merged


class VCBackend(ABC):
    """Abstract voice conversion backend managed by VramLifecycleManager."""

    name: str = "base"
    sample_rate: int = 24000

    @property
    @abstractmethod
    def is_loaded(self) -> bool: ...

    @abstractmethod
    def load(self) -> None: ...

    @abstractmethod
    def unload(self) -> None: ...

    @abstractmethod
    def set_target(self, target_wav_path: str | Path) -> None: ...

    @abstractmethod
    def convert_clip(
        self,
        source_audio: np.ndarray,
        source_sr: int,
        target_wav_path: str | Path,
        cfg: VCConversionConfig,
    ) -> VCResult: ...

    def convert_chunk(
        self,
        chunk_audio: np.ndarray,
        chunk_sr: int,
        cfg: VCConversionConfig,
    ) -> VCResult:
        raise NotImplementedError(f"{self.name} does not implement streaming chunks without target path")


class SeedVCBackend(VCBackend):
    """Seed-VC V1 backend supporting Studio (Whisper F0 44kHz / Whisper Small) and Live (XLSR) profiles."""

    PROFILES = {
        "studio_f0": {
            "ckpt": "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth",
            "cfg": "config_dit_mel_seed_uvit_whisper_base_f0_44k.yml",
            "f0_condition": True,
            "default_steps": 25,
        },
        "studio_whisper": {
            "ckpt": "DiT_seed_v2_uvit_whisper_small_wavenet_bigvgan_pruned.pth",
            "cfg": "config_dit_mel_seed_uvit_whisper_small_wavenet.yml",
            "f0_condition": False,
            "default_steps": 25,
        },
        "live_xlsr": {
            "ckpt": "DiT_uvit_tat_xlsr_ema.pth",
            "cfg": "config_dit_mel_seed_uvit_xlsr_tiny.yml",
            "f0_condition": False,
            "default_steps": 8,
        },
    }

    def __init__(self, profile: str = "studio_f0", device: str | None = None) -> None:
        if profile not in self.PROFILES:
            raise ValueError(f"Unknown Seed-VC profile '{profile}'")
        self.profile = profile
        self.name = f"seed_vc_{profile}"
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.sample_rate = 44100 if self.PROFILES[profile]["f0_condition"] else 22050

        self._model: Any = None
        self._vocoder: Any = None
        self._campplus: Any = None
        self._semantic_fn: Any = None
        self._f0_fn: Any = None
        self._to_mel: Any = None
        self._hop_length: int = 512 if self.sample_rate == 44100 else 256
        self._target_cache: dict[str, Any] = {}
        self._active_target_key: str | None = None
        self._live_ctx_src: np.ndarray | None = None
        self._live_prev_tail: np.ndarray | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self.is_loaded:
            return
        if str(SEED_VC_DIR) not in sys.path:
            sys.path.insert(0, str(SEED_VC_DIR))

        from modules.audio import mel_spectrogram
        from modules.campplus.DTDNN import CAMPPlus
        from modules.commons import build_model, load_checkpoint, recursive_munch

        if torch.cuda.is_available():
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True
            torch.backends.cudnn.benchmark = False
        prof = self.PROFILES[self.profile]
        dit_ckpt, dit_cfg = _hf_get("Plachta/Seed-VC", prof["ckpt"], prof["cfg"])
        config = yaml.safe_load(open(dit_cfg, "r", encoding="utf-8"))
        model_params = recursive_munch(config["model_params"])
        model_params.dit_type = "DiT"
        with _pushd(SEED_VC_DIR):
            model = build_model(model_params, stage="DiT")
            model, _, _, _ = load_checkpoint(
                model, None, dit_ckpt, load_only_params=True, ignore_modules=[], is_distributed=False
            )
        for k in model:
            model[k].eval().to(self.device)
        model.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=8192)

        self.sample_rate = int(config["preprocess_params"]["sr"])
        self._hop_length = int(config["preprocess_params"]["spect_params"]["hop_length"])

        campplus_ckpt = _hf_get("funasr/campplus", "campplus_cn_common.bin")
        campplus = CAMPPlus(feat_dim=80, embedding_size=192)
        campplus.load_state_dict(torch.load(campplus_ckpt, map_location="cpu"))
        campplus.eval().to(self.device)

        if prof["f0_condition"]:
            from modules.rmvpe import RMVPE

            rmvpe_ckpt = _hf_get("lj1995/VoiceConversionWebUI", "rmvpe.pt")
            rmvpe = RMVPE(rmvpe_ckpt, is_half=False, device=self.device)
            self._f0_fn = rmvpe.infer_from_audio
        else:
            self._f0_fn = None

        voc_type = model_params.vocoder.type
        if voc_type == "bigvgan":
            from modules.bigvgan import bigvgan

            ckpt_path, cfg_path = _hf_get(model_params.vocoder.name, "bigvgan_generator.pt", "config.json")
            h = bigvgan.load_hparams_from_json(cfg_path)
            vocoder = bigvgan.BigVGAN(h, use_cuda_kernel=False)
            state = torch.load(ckpt_path, map_location="cpu")
            try:
                vocoder.load_state_dict(state["generator"])
                vocoder.remove_weight_norm()
            except RuntimeError:
                vocoder.remove_weight_norm()
                vocoder.load_state_dict(state["generator"])
            vocoder = vocoder.eval().to(self.device)
        elif voc_type == "hifigan":
            from modules.hifigan.f0_predictor import ConvRNNF0Predictor
            from modules.hifigan.generator import HiFTGenerator

            with _pushd(SEED_VC_DIR):
                hift_cfg = yaml.safe_load(open("configs/hifigan.yml", "r", encoding="utf-8"))
            vocoder = HiFTGenerator(**hift_cfg["hift"], f0_predictor=ConvRNNF0Predictor(**hift_cfg["f0_predictor"]))
            hift_ckpt = _hf_get("FunAudioLLM/CosyVoice-300M", "hift.pt")
            vocoder.load_state_dict(torch.load(hift_ckpt, map_location="cpu"))
            vocoder = vocoder.eval().to(self.device)
        else:
            raise ValueError(f"Unsupported vocoder: {voc_type}")

        st_type = model_params.speech_tokenizer.type
        if st_type == "whisper":
            from transformers import AutoFeatureExtractor, WhisperModel

            w_name = model_params.speech_tokenizer.name
            w_dtype = torch.float16 if self.device.type == "cuda" else torch.float32
            w_model = _from_pretrained_cached(WhisperModel, w_name, torch_dtype=w_dtype).to(self.device)
            del w_model.decoder
            w_feat = _from_pretrained_cached(AutoFeatureExtractor, w_name)

            def semantic_fn(waves_16k):
                ori_inputs = w_feat([waves_16k.squeeze(0).cpu().numpy()], return_tensors="pt", return_attention_mask=True)
                ori_feats = w_model._mask_input_features(
                    ori_inputs.input_features, attention_mask=ori_inputs.attention_mask
                ).to(self.device)
                with torch.no_grad():
                    out = w_model.encoder(ori_feats.to(w_model.encoder.dtype), return_dict=True)
                return out.last_hidden_state.to(torch.float32)[:, : waves_16k.size(-1) // 320 + 1]

            self._semantic_holder = w_model
        elif st_type == "xlsr":
            from transformers import Wav2Vec2Model

            m_name = model_params.speech_tokenizer.name
            out_layer = model_params.speech_tokenizer.output_layer
            w2v = _from_pretrained_cached(Wav2Vec2Model, m_name)
            w2v.encoder.layers = w2v.encoder.layers[:out_layer]
            w2v = w2v.to(self.device).eval()
            if self.device.type == "cuda":
                w2v = w2v.half()

            def semantic_fn(waves_16k):
                # Normalize on-device identically to Wav2Vec2FeatureExtractor(do_normalize=True) without CPU roundtrips or Hub checks
                mean = waves_16k.mean(dim=-1, keepdim=True)
                var = waves_16k.var(dim=-1, unbiased=True, keepdim=True)
                inp_val = (waves_16k - mean) / torch.sqrt(var + 1e-7)
                if self.device.type == "cuda":
                    inp_val = inp_val.half()
                else:
                    inp_val = inp_val.float()
                with torch.no_grad():
                    out = w2v(inp_val)
                return out.last_hidden_state.float()

            self._semantic_holder = w2v
        else:
            raise ValueError(f"Unsupported speech tokenizer: {st_type}")

        mel_args = {
            "n_fft": config["preprocess_params"]["spect_params"]["n_fft"],
            "win_size": config["preprocess_params"]["spect_params"]["win_length"],
            "hop_size": self._hop_length,
            "num_mels": config["preprocess_params"]["spect_params"]["n_mels"],
            "sampling_rate": self.sample_rate,
            "fmin": config["preprocess_params"]["spect_params"].get("fmin", 0),
            "fmax": None if config["preprocess_params"]["spect_params"].get("fmax", "None") in ("None", None) else 8000,
            "center": False,
        }
        self._to_mel = lambda x: mel_spectrogram(x, **mel_args)
        self._model = model
        self._vocoder = vocoder
        self._campplus = campplus
        self._semantic_fn = semantic_fn

    def unload(self) -> None:
        self._model = None
        self._vocoder = None
        self._campplus = None
        self._semantic_fn = None
        self._f0_fn = None
        self._to_mel = None
        self._semantic_holder = None
        self._target_cache.clear()
        self._active_target_key = None
        self._live_ctx_src = None
        self._live_prev_tail = None

    def set_target(self, target_wav_path: str | Path) -> None:
        if not self.is_loaded:
            self.load()
        key = str(Path(target_wav_path).resolve())
        if self._active_target_key != key:
            self._live_ctx_src = None
            self._live_prev_tail = None
        self._active_target_key = key
        if key in self._target_cache:
            return

        max_tgt_samples = int((3.5 if self.profile == "live_xlsr" else 12.0) * self.sample_rate)
        tgt_wav = librosa.load(key, sr=self.sample_rate)[0][:max_tgt_samples]
        tgt_t = torch.tensor(tgt_wav).unsqueeze(0).float().to(self.device)
        with torch.no_grad():
            tgt_16k = torchaudio.functional.resample(tgt_t, self.sample_rate, 16000)
            s_ori = self._semantic_fn(tgt_16k)
            mel2 = self._to_mel(tgt_t)
            tgt2_len = torch.LongTensor([mel2.size(2)]).to(self.device)
            feat2 = torchaudio.compliance.kaldi.fbank(tgt_16k, num_mel_bins=80, dither=0, sample_frequency=16000)
            feat2 = feat2 - feat2.mean(dim=0, keepdim=True)
            style2 = self._campplus(feat2.unsqueeze(0))

            f0_ori = None
            if self._f0_fn is not None:
                f0_ori = torch.from_numpy(self._f0_fn(tgt_16k[0], thred=0.03)).to(self.device)[None]

            prompt_cond, *_ = self._model.length_regulator(s_ori, ylens=tgt2_len, n_quantizers=3, f0=f0_ori)
        self._target_cache[key] = {
            "mel2": mel2,
            "style2": style2,
            "f0_ori": f0_ori,
            "prompt_cond": prompt_cond,
        }

    def _prepare_src(self, audio: np.ndarray, sr: int) -> np.ndarray:
        src = np.asarray(audio, dtype=np.float32).squeeze()
        if src.ndim > 1:
            src = np.mean(src, axis=1)
        if src.size == 0:
            return src
        if sr != self.sample_rate:
            src_t = torch.from_numpy(src).unsqueeze(0).float().to(self.device)
            with torch.no_grad():
                src_t = torchaudio.functional.resample(src_t, int(sr), int(self.sample_rate))
            src = src_t.squeeze(0).detach().cpu().numpy().astype(np.float32)
        return src

    def _infer_target_sr(
        self,
        src: np.ndarray,
        cfg: VCConversionConfig,
        steps: int,
        dit_tail_samples: int | None = None,
        cfg_rate_override: float | None = None,
    ) -> np.ndarray:
        tgt = self._target_cache[self._active_target_key]
        src_t = torch.from_numpy(src).unsqueeze(0).float().to(self.device)
        with torch.no_grad():
            src_16k = torchaudio.functional.resample(src_t, self.sample_rate, 16000)
            s_alt = self._semantic_fn(src_16k)
            if dit_tail_samples is not None and src.size > dit_tail_samples:
                keep_ratio = float(dit_tail_samples) / float(src.size)
                s_frames = max(1, min(s_alt.size(1), int(round(s_alt.size(1) * keep_ratio))))
                s_alt = s_alt[:, -s_frames:]
                mel_src = src_t[:, -dit_tail_samples:]
                src_16k_dit = src_16k[:, -int(round(src_16k.size(1) * keep_ratio)) :]
            else:
                mel_src = src_t
                src_16k_dit = src_16k

            mel = self._to_mel(mel_src)
            target_len = torch.LongTensor([max(1, int(mel.size(2) * cfg.length_adjust))]).to(self.device)

            shifted_f0 = None
            if self._f0_fn is not None:
                f0_alt = torch.from_numpy(self._f0_fn(src_16k_dit[0], thred=0.03)).to(self.device)[None]
                f0_ori = tgt["f0_ori"]
                v_ori = f0_ori[f0_ori > 1]
                v_alt = f0_alt[f0_alt > 1]
                shifted_log = torch.log(f0_alt + 1e-5).clone()
                if cfg.auto_f0_adjust and v_ori.numel() and v_alt.numel():
                    shifted_log[f0_alt > 1] = (
                        shifted_log[f0_alt > 1]
                        - torch.median(torch.log(v_alt + 1e-5))
                        + torch.median(torch.log(v_ori + 1e-5))
                    )
                shifted_f0 = torch.exp(shifted_log)
                if abs(cfg.semi_tone_shift) > 1e-3:
                    shifted_f0[f0_alt > 1] *= 2.0 ** (cfg.semi_tone_shift / 12.0)

            cond, *_ = self._model.length_regulator(s_alt, ylens=target_len, n_quantizers=3, f0=shifted_f0)
            cat_cond = torch.cat([tgt["prompt_cond"], cond], dim=1)
            mel2 = tgt["mel2"]
            eff_cfg_rate = cfg.inference_cfg_rate if cfg_rate_override is None else cfg_rate_override
            with torch.autocast(device_type=self.device.type, dtype=torch.float16 if self.device.type == "cuda" else torch.float32):
                vc_target = self._model.cfm.inference(
                    cat_cond,
                    torch.LongTensor([cat_cond.size(1)]).to(self.device),
                    mel2,
                    tgt["style2"],
                    None,
                    steps,
                    inference_cfg_rate=eff_cfg_rate,
                )
                vc_target = vc_target[:, :, mel2.size(-1) :]
                vc_wave = self._vocoder(vc_target.float()).squeeze()

        out_np = vc_wave.detach().cpu().numpy().astype(np.float32).squeeze()
        peak = float(np.max(np.abs(out_np))) if out_np.size else 0.0
        if peak > 0.98:
            out_np = out_np * (0.95 / peak)
        return out_np

    def convert_clip(
        self,
        source_audio: np.ndarray,
        source_sr: int,
        target_wav_path: str | Path,
        cfg: VCConversionConfig,
    ) -> VCResult:
        self.set_target(target_wav_path)
        src = self._prepare_src(source_audio, source_sr)
        steps = cfg.diffusion_steps or self.PROFILES[self.profile]["default_steps"]
        out_np = _convert_segmented(
            src,
            self.sample_rate,
            self.sample_rate,
            segment_s=18.0,
            overlap_s=0.45,
            step_fn=lambda seg: self._infer_target_sr(seg, cfg, steps),
        )
        return VCResult(audio=out_np, sample_rate=self.sample_rate, backend_name=self.name)

    def convert_chunk(
        self,
        chunk_audio: np.ndarray,
        chunk_sr: int,
        cfg: VCConversionConfig,
    ) -> VCResult:
        if not self.is_loaded or self._active_target_key is None:
            raise RuntimeError("SeedVCBackend must be loaded and have an active target before conversion")

        src = self._prepare_src(chunk_audio, chunk_sr)
        if self.profile != "live_xlsr":
            steps = cfg.diffusion_steps or self.PROFILES[self.profile]["default_steps"]
            out_np = self._infer_target_sr(src, cfg, steps)
            return VCResult(audio=out_np, sample_rate=self.sample_rate, backend_name=self.name)

        hop_len = int(src.size)
        if hop_len == 0:
            return VCResult(audio=np.zeros(0, dtype=np.float32), sample_rate=self.sample_rate, backend_name=self.name)

        rms = float(np.sqrt(np.mean(src**2) + 1e-12))
        if rms >= 0.0008 and rms < 0.06:
            src = np.clip(src * min(0.06 / rms, 5.0), -0.95, 0.95).astype(np.float32)

        ctx_max = int(0.85 * self.sample_rate)
        combined = src if self._live_ctx_src is None else np.concatenate([self._live_ctx_src, src])
        self._live_ctx_src = combined[-ctx_max:].copy()

        if rms < 0.0008:
            emit = np.zeros(hop_len, dtype=np.float32)
            overlap = min(int(0.02 * self.sample_rate), hop_len // 4)
            if self._live_prev_tail is not None and overlap > 0:
                t_fade = np.linspace(1.0, 0.0, overlap, endpoint=False, dtype=np.float32)
                emit[:overlap] = self._live_prev_tail[:overlap] * t_fade
            self._live_prev_tail = None
            return VCResult(audio=emit, sample_rate=self.sample_rate, backend_name=self.name)

        steps = min(cfg.diffusion_steps or 8, 8)
        dit_tail = hop_len + int(0.08 * self.sample_rate)
        full_out = self._infer_target_sr(
            combined,
            cfg,
            steps,
            dit_tail_samples=dit_tail,
            cfg_rate_override=0.55,
        )
        if full_out.size >= hop_len:
            emit = full_out[-hop_len:].astype(np.float32, copy=True)
        else:
            emit = np.zeros(hop_len, dtype=np.float32)
            emit[-full_out.size :] = full_out

        overlap = min(int(0.02 * self.sample_rate), hop_len // 4)
        if overlap > 0:
            if self._live_prev_tail is not None and self._live_prev_tail.size >= overlap:
                t = np.linspace(0.0, np.pi * 0.5, overlap, endpoint=False, dtype=np.float32)
                fade_in = np.sin(t) ** 2
                fade_out = 1.0 - fade_in
                emit[:overlap] = self._live_prev_tail[-overlap:] * fade_out + emit[:overlap] * fade_in
            self._live_prev_tail = emit[-overlap:].copy()

        return VCResult(audio=emit, sample_rate=self.sample_rate, backend_name=self.name)


class ChatterboxVCBackend(VCBackend):
    """MIT-licensed zero-shot Chatterbox VC backend."""

    def __init__(self, device: str | None = None) -> None:
        self.name = "chatterbox_vc"
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.sample_rate = 24000
        self._model: Any = None
        self._active_target_key: str | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self.is_loaded:
            return
        from chatterbox.vc import ChatterboxVC

        self._model = ChatterboxVC.from_pretrained(device=self.device)
        self.sample_rate = int(self._model.sr)

    def unload(self) -> None:
        self._model = None
        self._active_target_key = None

    def set_target(self, target_wav_path: str | Path) -> None:
        if not self.is_loaded:
            self.load()
        key = str(Path(target_wav_path).resolve())
        if self._active_target_key != key:
            self._model.set_target_voice(key)
            self._active_target_key = key

    def convert_clip(
        self,
        source_audio: np.ndarray,
        source_sr: int,
        target_wav_path: str | Path,
        cfg: VCConversionConfig,
    ) -> VCResult:
        self.set_target(target_wav_path)
        src = np.asarray(source_audio, dtype=np.float32).squeeze()
        if src.ndim > 1:
            src = np.mean(src, axis=1)
        out_np = _convert_segmented(
            src,
            source_sr,
            self.sample_rate,
            segment_s=20.0,
            overlap_s=0.45,
            step_fn=lambda seg: self.convert_chunk(seg, source_sr, cfg).audio,
        )
        return VCResult(audio=out_np, sample_rate=self.sample_rate, backend_name=self.name)

    def convert_chunk(
        self,
        chunk_audio: np.ndarray,
        chunk_sr: int,
        cfg: VCConversionConfig,
    ) -> VCResult:
        if not self.is_loaded or self._active_target_key is None:
            raise RuntimeError("ChatterboxVCBackend must be loaded with an active target")

        src = np.asarray(chunk_audio, dtype=np.float32).squeeze()
        if src.ndim > 1:
            src = np.mean(src, axis=1)
        if chunk_sr != 16000:
            src = librosa.resample(src, orig_sr=chunk_sr, target_sr=16000)

        with torch.inference_mode():
            audio_16 = torch.from_numpy(src).float().to(self._model.device)[None,]
            s3_tokens, _ = self._model.s3gen.tokenizer(audio_16)
            wav, _ = self._model.s3gen.inference(speech_tokens=s3_tokens, ref_dict=self._model.ref_dict)
            out_np = wav.squeeze(0).detach().cpu().numpy().astype(np.float32)

        peak = float(np.max(np.abs(out_np))) if out_np.size else 0.0
        if peak > 0.98:
            out_np = out_np * (0.95 / peak)
        return VCResult(audio=out_np, sample_rate=self.sample_rate, backend_name=self.name)
