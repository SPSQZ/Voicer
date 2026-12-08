import type {
  AudioDeviceInfo,
  AudioTelemetry,
  EngineHealth,
  InputProfile,
  NormalizedTTSPreview,
  RackParams,
  SavedPreset,
  TakeRecord,
  VoiceCategory,
  VoicePersona,
} from "./types";

export interface StopLiveMicResult {
  stopped: boolean;
  durationS: number;
  waveformPeaks: number[];
  inputProfile: InputProfile;
  outputProfile: InputProfile;
  savedPair: boolean;
}

export interface LiveProfilesResult {
  hasLiveProfiles: boolean;
  liveProfileSeq: number;
  inputProfile: InputProfile;
  outputProfile: InputProfile;
  calibration?: { computedF0GapSt: number; params: RackParams };
}

export interface VoicerBridge {
  getHealth(): Promise<EngineHealth>;
  listDevices(): Promise<AudioDeviceInfo[]>;
  listVoices(): Promise<VoicePersona[]>;
  importVoice(sourcePath: string, label: string, category: VoiceCategory): Promise<VoicePersona>;
  loadClip(
    dryPath: string,
    target?: VoicePersona
  ): Promise<{
    inputProfile: InputProfile;
    outputProfile?: InputProfile;
    waveformPeaks: number[];
    calibration?: { computedF0GapSt: number; params: RackParams };
  }>;
  setConvertedClip(convertedPath: string): Promise<{ loaded: boolean; outputProfile?: InputProfile }>;
  calibrate(
    inputProfile: InputProfile,
    target: VoicePersona,
    apply?: boolean
  ): Promise<{ computedF0GapSt: number; params: RackParams }>;
  setParams(params: Partial<RackParams>): Promise<RackParams>;
  setTransport(args: {
    playing: boolean;
    loopEnabled: boolean;
    loopStartS: number;
    loopEndS: number;
    seekS?: number;
  }): Promise<void>;
  startPlayback(playbackDeviceId?: string): Promise<void>;
  stopPlayback(): Promise<void>;
  startLiveMic(args: {
    captureDeviceId: string;
    playbackDeviceId: string;
    workerPcmPort: number;
    loopbackTestMode?: boolean;
  }): Promise<void>;
  stopLiveMic(args?: { dryOutPath?: string; convertedOutPath?: string; bins?: number }): Promise<StopLiveMicResult>;
  getLiveProfiles(target?: VoicePersona, apply?: boolean): Promise<LiveProfilesResult>;
  setLiveTarget(args: {
    target_voice_id: string;
    backend: string;
    auto_f0_adjust: boolean;
    semi_tone_shift: number;
    length_adjust: number;
    preload?: boolean;
  }): Promise<void>;
  getTelemetry(): Promise<AudioTelemetry>;
  convertClip(args: {
    source_path: string;
    target_voice_id: string;
    output_path: string;
    backend: string;
    auto_f0_adjust: boolean;
    semi_tone_shift: number;
    length_adjust: number;
    save_take?: boolean;
    input_f0_hz?: number;
    rack_params?: Partial<RackParams>;
  }): Promise<{ output_path: string; inference_ms: number; duration_s: number; take?: TakeRecord | null }>;
  normalizeTTS(text: string, forceMode?: string): Promise<NormalizedTTSPreview>;
  synthesizeTTS(args: {
    text: string;
    target_voice_id: string;
    output_path: string;
    normalized_override?: string;
    exaggeration: number;
    speed: number;
    apply_vc_pass: boolean;
    vc_backend: string;
    auto_f0_adjust: boolean;
    semi_tone_shift: number;
    save_take?: boolean;
    rack_params?: Partial<RackParams>;
  }): Promise<{ output_path: string; inference_ms: number; duration_s: number; take?: TakeRecord | null }>;
  listTakes(mode?: string): Promise<TakeRecord[]>;
  saveLiveTake(args: {
    target_voice_id: string;
    output_path: string;
    input_path?: string;
    title?: string;
    input_f0_hz?: number;
    output_f0_hz?: number;
    rack_params?: Partial<RackParams>;
  }): Promise<TakeRecord>;
  deleteTake(takeId: string): Promise<void>;
  promoteTake(takeId: string, label: string, category: VoiceCategory, useInput?: boolean): Promise<VoicePersona>;
  listPresets(): Promise<SavedPreset[]>;
  savePreset(preset: { id?: string; name: string; targetVoiceId: string; params: RackParams }): Promise<SavedPreset>;
  deletePreset(presetId: string): Promise<void>;
  exportAudio(outputPath: string, format: "wav" | "mp3", sourceKind?: "converted" | "dry"): Promise<void>;
  pickAudioFile(): Promise<string | null>;
  pickExportFile(format: "wav" | "mp3", defaultName?: string): Promise<string | null>;
  getWorkspacePaths(): Promise<{ workspaceRoot: string; userDataDir?: string; takesDir?: string; tempOutputDir: string }>;
}

interface ElectronVoicerApi {
  audioRpc: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
  getHealth: () => Promise<EngineHealth>;
  workerRequest: (endpoint: string, method?: string, body?: unknown) => Promise<unknown>;
  pickAudioFile: () => Promise<string | null>;
  pickExportFile: (format: "wav" | "mp3", defaultName?: string) => Promise<string | null>;
  getWorkspacePaths: () => Promise<{ workspaceRoot: string; userDataDir?: string; takesDir?: string; tempOutputDir: string }>;
}

declare global {
  interface Window {
    voicer?: ElectronVoicerApi;
  }
}

export function createBrowserBridge(): VoicerBridge {
  const api = window.voicer;
  if (api) {
    return {
      getHealth: () => api.getHealth(),
      listDevices: async () => {
        const res = (await api.audioRpc("list_devices")) as { devices: AudioDeviceInfo[] };
        return res.devices;
      },
      listVoices: async () => {
        const res = (await api.workerRequest("/voices", "GET")) as { voices: VoicePersona[] };
        return res.voices;
      },
      importVoice: async (sourcePath, label, category) => {
        const res = (await api.workerRequest("/voices/import", "POST", {
          source_path: sourcePath,
          label,
          category,
        })) as { voice: VoicePersona };
        return res.voice;
      },
      loadClip: async (dryPath, target) => {
        return (await api.audioRpc("load_clip", {
          dryPath,
          bins: 200,
          target: target
            ? {
                id: target.id,
                category: target.category,
                medianF0Hz: target.median_f0_hz,
                targetWarmthDb: target.target_warmth_db ?? 1.5,
                targetPresenceDb: target.target_presence_db ?? 1.5,
              }
            : undefined,
        })) as {
          inputProfile: InputProfile;
          waveformPeaks: number[];
          calibration?: { computedF0GapSt: number; params: RackParams };
        };
      },
      setConvertedClip: async (convertedPath) => {
        return (await api.audioRpc("set_converted_clip", { convertedPath })) as {
          loaded: boolean;
          outputProfile?: InputProfile;
        };
      },
      calibrate: async (inputProfile, target, apply = true) => {
        return (await api.audioRpc("calibrate", {
          inputProfile,
          apply,
          target: {
            id: target.id,
            category: target.category,
            medianF0Hz: target.median_f0_hz,
            targetWarmthDb: target.target_warmth_db ?? 1.5,
            targetPresenceDb: target.target_presence_db ?? 1.5,
          },
        })) as { computedF0GapSt: number; params: RackParams };
      },
      setParams: async (params) => {
        const res = (await api.audioRpc("set_params", params as Record<string, unknown>)) as { params: RackParams };
        return res.params;
      },
      setTransport: async (args) => {
        await api.audioRpc("set_transport", args);
      },
      startPlayback: async (playbackDeviceId = "") => {
        await api.audioRpc("start_playback", { playbackDeviceId });
      },
      stopPlayback: async () => {
        await api.audioRpc("stop_playback", {});
      },
      startLiveMic: async (args) => {
        await api.audioRpc("start_live_mic", args);
      },
      stopLiveMic: async (args = {}) => {
        return (await api.audioRpc("stop_live_mic", args)) as StopLiveMicResult;
      },
      getLiveProfiles: async (target, apply = false) => {
        return (await api.audioRpc("get_live_profiles", {
          apply,
          target: target
            ? {
                id: target.id,
                category: target.category,
                medianF0Hz: target.median_f0_hz,
                targetWarmthDb: target.target_warmth_db ?? 1.5,
                targetPresenceDb: target.target_presence_db ?? 1.5,
              }
            : undefined,
        })) as LiveProfilesResult;
      },
      setLiveTarget: async (args) => {
        await api.workerRequest("/live/target", "POST", args);
      },
      getTelemetry: async () => {
        return (await api.audioRpc("get_telemetry", {})) as AudioTelemetry;
      },
      convertClip: async (args) => {
        return (await api.workerRequest("/vc/convert", "POST", args)) as {
          output_path: string;
          inference_ms: number;
          duration_s: number;
        };
      },
      normalizeTTS: async (text, forceMode) => {
        return (await api.workerRequest("/tts/normalize", "POST", { text, force_mode: forceMode })) as NormalizedTTSPreview;
      },
      synthesizeTTS: async (args) => {
        return (await api.workerRequest("/tts/synthesize", "POST", args)) as {
          output_path: string;
          inference_ms: number;
          duration_s: number;
        };
      },
      listTakes: async (mode) => {
        const q = mode ? `?mode=${encodeURIComponent(mode)}` : "";
        const res = (await api.workerRequest(`/takes${q}`, "GET")) as { takes: TakeRecord[] };
        return res.takes;
      },
      saveLiveTake: async (args) => {
        const res = (await api.workerRequest("/takes/live", "POST", args)) as { take: TakeRecord };
        return res.take;
      },
      deleteTake: async (takeId) => {
        await api.workerRequest(`/takes/${encodeURIComponent(takeId)}`, "DELETE");
      },
      promoteTake: async (takeId, label, category, useInput = false) => {
        const res = (await api.workerRequest(`/takes/${encodeURIComponent(takeId)}/promote`, "POST", {
          label,
          category,
          use_input: useInput,
        })) as { voice: VoicePersona };
        return res.voice;
      },
      listPresets: async () => {
        const res = (await api.workerRequest("/presets", "GET")) as { presets: SavedPreset[] };
        return res.presets;
      },
      savePreset: async (preset) => {
        const res = (await api.workerRequest("/presets", "POST", preset)) as { preset: SavedPreset };
        return res.preset;
      },
      deletePreset: async (presetId) => {
        await api.workerRequest(`/presets/${encodeURIComponent(presetId)}`, "DELETE");
      },
      exportAudio: async (outputPath, format, sourceKind = "converted") => {
        await api.audioRpc("export_audio", { outputPath, format, sourceKind });
      },
      pickAudioFile: () => api.pickAudioFile(),
      pickExportFile: (format, defaultName) => api.pickExportFile(format, defaultName),
      getWorkspacePaths: () => api.getWorkspacePaths(),
    };
  }

  // Fallback HTTP-only stub for Vite browser preview outside Electron
  return {
    getHealth: async () => {
      try {
        const r = await fetch("http://127.0.0.1:8765/health");
        const j = await r.json();
        return {
          audioEngineReady: false,
          workerReady: r.ok && j.status === "ok",
          workerDevice: j.vram?.device_name,
          activeVramSlot: j.vram?.active_slot,
          vramAllocatedMb: j.vram?.allocated_mb,
          pcmPort: j.pcm_port,
        };
      } catch {
        return { audioEngineReady: false, workerReady: false };
      }
    },
    listDevices: async () => [],
    listVoices: async () => {
      try {
        const r = await fetch("http://127.0.0.1:8765/voices");
        const j = await r.json();
        return j.voices || [];
      } catch {
        return [];
      }
    },
    importVoice: async (sourcePath, label, category) => {
      const r = await fetch("http://127.0.0.1:8765/voices/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_path: sourcePath, label, category }),
      });
      return (await r.json()).voice;
    },
    loadClip: async () => {
      throw new Error("Audio engine requires Electron desktop shell");
    },
    setConvertedClip: async () => ({ loaded: false }),
    calibrate: async () => {
      throw new Error("Audio engine requires Electron desktop shell");
    },
    setParams: async (p) => ({ ...p } as RackParams),
    setTransport: async () => {},
    startPlayback: async () => {},
    stopPlayback: async () => {},
    startLiveMic: async () => {},
    stopLiveMic: async () => ({
      stopped: true,
      durationS: 0,
      waveformPeaks: [],
      inputProfile: {} as InputProfile,
      outputProfile: {} as InputProfile,
      savedPair: false,
    }),
    getLiveProfiles: async () => ({
      hasLiveProfiles: false,
      liveProfileSeq: 0,
      inputProfile: {} as InputProfile,
      outputProfile: {} as InputProfile,
    }),
    setLiveTarget: async () => {},
    getTelemetry: async () => ({
      playing: false,
      liveMicActive: false,
      positionS: 0,
      durationS: 0,
      inputRmsDb: -90,
      outputRmsDb: -90,
      underrunCount: 0,
      liveLatencyMs: 0,
    }),
    convertClip: async (args) => {
      const r = await fetch("http://127.0.0.1:8765/vc/convert", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
      return r.json();
    },
    normalizeTTS: async (text, forceMode) => {
      const r = await fetch("http://127.0.0.1:8765/tts/normalize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, force_mode: forceMode }),
      });
      return r.json();
    },
    synthesizeTTS: async (args) => {
      const r = await fetch("http://127.0.0.1:8765/tts/synthesize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
      return r.json();
    },
    listTakes: async () => {
      try {
        const r = await fetch("http://127.0.0.1:8765/takes");
        const j = await r.json();
        return j.takes || [];
      } catch {
        return [];
      }
    },
    saveLiveTake: async (args) => {
      const r = await fetch("http://127.0.0.1:8765/takes/live", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(args),
      });
      return (await r.json()).take;
    },
    deleteTake: async (takeId) => {
      await fetch(`http://127.0.0.1:8765/takes/${encodeURIComponent(takeId)}`, { method: "DELETE" });
    },
    promoteTake: async (takeId, label, category, useInput = false) => {
      const r = await fetch(`http://127.0.0.1:8765/takes/${encodeURIComponent(takeId)}/promote`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label, category, use_input: useInput }),
      });
      return (await r.json()).voice;
    },
    listPresets: async () => {
      try {
        const r = await fetch("http://127.0.0.1:8765/presets");
        const j = await r.json();
        return j.presets || [];
      } catch {
        return [];
      }
    },
    savePreset: async (preset) => {
      const r = await fetch("http://127.0.0.1:8765/presets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(preset),
      });
      return (await r.json()).preset;
    },
    deletePreset: async (presetId) => {
      await fetch(`http://127.0.0.1:8765/presets/${encodeURIComponent(presetId)}`, { method: "DELETE" });
    },
    exportAudio: async () => {},
    pickAudioFile: async () => null,
    pickExportFile: async () => null,
    getWorkspacePaths: async () => ({ workspaceRoot: ".", tempOutputDir: "./app-data/scratch" }),
  };
}
