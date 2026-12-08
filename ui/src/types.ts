export type StudioMode = "recorded" | "live" | "tts";

export type VoiceCategory = "female" | "male" | "child";

export interface AudioDeviceInfo {
  id: string;
  name: string;
  isDefault: boolean;
  kind: "capture" | "playback";
}

export interface InputProfile {
  sampleRate: number;
  durationS: number;
  medianF0Hz: number;
  f0P10Hz: number;
  f0P90Hz: number;
  f0SpreadSt: number;
  speechRmsDb: number;
  noiseFloorDb: number;
  warmthRatioDb: number;
  nasalRatioDb: number;
  presenceRatioDb: number;
  sibilanceRatioDb: number;
  speakingRateSps: number;
  voicedFraction: number;
  voiceClass: string;
}

export interface RackParams {
  highPassHz: number;
  noiseGateDb: number;
  vcAutoF0Adjust: boolean;
  vcSemiToneShift: number;
  vcLengthAdjust: number;
  finePitchSt: number;
  fineFormantSt: number;
  speedRate: number;
  tremorPct: number;
  warmthDb: number;
  nasalControlDb: number;
  presenceDb: number;
  deEsserPct: number;
  breathinessPct: number;
  gritPct: number;
  robotPct: number;
  reverbPct: number;
  compressionPct: number;
  bypass: boolean;
}

export interface VoicePersona {
  id: string;
  category: VoiceCategory;
  label: string;
  path: string;
  sample_rate: number;
  duration_s: number;
  median_f0_hz: number;
  f0_p10_hz?: number;
  f0_p90_hz?: number;
  spectral_centroid_hz?: number;
  target_warmth_db?: number;
  target_presence_db?: number;
  builtin: boolean;
}

export interface SavedPreset {
  id: string;
  name: string;
  targetVoiceId: string;
  params: RackParams;
}

export interface TakeRecord {
  id: string;
  mode: StudioMode;
  title: string;
  created_at: string;
  duration_s: number;
  target_voice_id: string;
  target_label: string;
  output_wav_path: string;
  input_wav_path: string | null;
  input_f0_hz: number;
  output_f0_hz: number;
  tts_text: string;
  rack_params: Partial<RackParams>;
}

export interface AudioTelemetry {
  playing: boolean;
  liveMicActive: boolean;
  positionS: number;
  durationS: number;
  inputRmsDb: number;
  outputRmsDb: number;
  underrunCount: number;
  liveLatencyMs: number;
  liveZeroInput?: boolean;
  hasLiveProfiles?: boolean;
  liveProfileSeq?: number;
}

export interface EngineHealth {
  audioEngineReady: boolean;
  audioVersion?: string;
  workerReady: boolean;
  workerDevice?: string;
  activeVramSlot?: string | null;
  vramAllocatedMb?: number;
  pcmPort?: number;
}

export interface NormalizedTTSPreview {
  original_text: string;
  normalized_text: string;
  detected_mode: "hi" | "en" | "hinglish";
  segments: Array<{ text: string; language_id: string }>;
}

export const DEFAULT_RACK_PARAMS: RackParams = {
  highPassHz: 80,
  noiseGateDb: -56,
  vcAutoF0Adjust: true,
  vcSemiToneShift: 0,
  vcLengthAdjust: 1.0,
  finePitchSt: 0,
  fineFormantSt: 0,
  speedRate: 1.0,
  tremorPct: 0,
  warmthDb: 1.0,
  nasalControlDb: -1.0,
  presenceDb: 1.5,
  deEsserPct: 28,
  breathinessPct: 0,
  gritPct: 0,
  robotPct: 0,
  reverbPct: 6,
  compressionPct: 35,
  bypass: false,
};
