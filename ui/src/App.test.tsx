import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import type { VoicerBridge } from "./bridge";
import { DEFAULT_RACK_PARAMS } from "./types";

function makeMockBridge(): VoicerBridge {
  return {
    getHealth: vi.fn().mockResolvedValue({
      audioEngineReady: true,
      audioVersion: "4.0.0",
      workerReady: true,
      workerDevice: "NVIDIA GeForce RTX 5050 Laptop GPU",
      activeVramSlot: "seed_vc_studio_f0",
      vramAllocatedMb: 2150,
      pcmPort: 50001,
    }),
    listDevices: vi.fn().mockResolvedValue([
      { id: "mic1", name: "Studio Mic", isDefault: true, kind: "capture" },
      { id: "spk1", name: "Speakers", isDefault: true, kind: "playback" },
      { id: "vbc1", name: "CABLE Input (VB-Audio Virtual Cable)", isDefault: false, kind: "playback" },
    ]),
    listVoices: vi.fn().mockResolvedValue([
      {
        id: "female_hindi_clean",
        category: "female",
        label: "Natural Hindi Female",
        path: "female_hindi_clean.wav",
        sample_rate: 24000,
        duration_s: 6.9,
        median_f0_hz: 192.2,
        builtin: true,
      },
      {
        id: "male_trump_deep",
        category: "male",
        label: "Deep Authoritative Male",
        path: "male_trump_deep.wav",
        sample_rate: 24000,
        duration_s: 7.0,
        median_f0_hz: 160.1,
        builtin: true,
      },
      {
        id: "child_teio_youthful",
        category: "child",
        label: "Youthful Kid Style",
        path: "child_teio_youthful.wav",
        sample_rate: 24000,
        duration_s: 8.4,
        median_f0_hz: 342.9,
        builtin: true,
      },
    ]),
    importVoice: vi.fn().mockResolvedValue({
      id: "custom_my_voice",
      category: "male",
      label: "Custom Male Clip",
      path: "custom_my_voice.wav",
      sample_rate: 24000,
      duration_s: 8.0,
      median_f0_hz: 125.0,
      builtin: false,
    }),
    loadClip: vi.fn().mockResolvedValue({
      inputProfile: {
        sampleRate: 48000,
        durationS: 6.1,
        medianF0Hz: 118.4,
        f0P10Hz: 98.0,
        f0P90Hz: 145.0,
        f0SpreadSt: 6.8,
        speechRmsDb: -21.0,
        noiseFloorDb: -60.0,
        warmthRatioDb: 1.5,
        nasalRatioDb: 2.0,
        presenceRatioDb: -1.0,
        sibilanceRatioDb: -14.0,
        speakingRateSps: 4.1,
        voicedFraction: 0.65,
        voiceClass: "Deep Male",
      },
      waveformPeaks: new Array(64).fill(0.4),
      calibration: {
        computedF0GapSt: 8.4,
        params: { ...DEFAULT_RACK_PARAMS, vcSemiToneShift: 8.5, nasalControlDb: -2.0 },
      },
    }),
    setConvertedClip: vi.fn().mockResolvedValue({
      loaded: true,
      outputProfile: {
        sampleRate: 48000,
        durationS: 6.1,
        medianF0Hz: 210.2,
        f0P10Hz: 185.0,
        f0P90Hz: 245.0,
        f0SpreadSt: 5.0,
        speechRmsDb: -19.0,
        noiseFloorDb: -65.0,
        warmthRatioDb: 1.0,
        nasalRatioDb: 0.5,
        presenceRatioDb: 1.2,
        sibilanceRatioDb: -12.0,
        speakingRateSps: 4.1,
        voicedFraction: 0.65,
        voiceClass: "Crisp Female",
      },
    }),
    calibrate: vi.fn().mockResolvedValue({
      computedF0GapSt: 8.4,
      params: { ...DEFAULT_RACK_PARAMS, vcSemiToneShift: 8.5, nasalControlDb: -2.0 },
    }),
    setParams: vi.fn().mockImplementation(async (p) => ({ ...DEFAULT_RACK_PARAMS, ...p })),
    setTransport: vi.fn().mockResolvedValue(undefined),
    startPlayback: vi.fn().mockResolvedValue(undefined),
    stopPlayback: vi.fn().mockResolvedValue(undefined),
    startLiveMic: vi.fn().mockResolvedValue(undefined),
    stopLiveMic: vi.fn().mockResolvedValue({
      stopped: true,
      durationS: 4.2,
      waveformPeaks: new Array(64).fill(0.35),
      inputProfile: {
        sampleRate: 48000,
        durationS: 4.2,
        medianF0Hz: 118.0,
        f0P10Hz: 95.0,
        f0P90Hz: 140.0,
        f0SpreadSt: 6.0,
        speechRmsDb: -20.0,
        noiseFloorDb: -58.0,
        warmthRatioDb: 1.0,
        nasalRatioDb: 1.2,
        presenceRatioDb: 0.0,
        sibilanceRatioDb: -14.0,
        speakingRateSps: 4.0,
        voicedFraction: 0.7,
        voiceClass: "Deep Male",
      },
      outputProfile: {
        sampleRate: 48000,
        durationS: 4.2,
        medianF0Hz: 205.0,
        f0P10Hz: 180.0,
        f0P90Hz: 235.0,
        f0SpreadSt: 5.0,
        speechRmsDb: -18.0,
        noiseFloorDb: -62.0,
        warmthRatioDb: 1.0,
        nasalRatioDb: 0.2,
        presenceRatioDb: 1.5,
        sibilanceRatioDb: -11.0,
        speakingRateSps: 4.0,
        voicedFraction: 0.7,
        voiceClass: "Natural Female",
      },
      savedPair: true,
    }),
    getLiveProfiles: vi.fn().mockResolvedValue({
      hasLiveProfiles: false,
      liveProfileSeq: 0,
      inputProfile: {} as never,
      outputProfile: {} as never,
    }),
    setLiveTarget: vi.fn().mockResolvedValue(undefined),
    getTelemetry: vi.fn().mockResolvedValue({
      playing: false,
      liveMicActive: false,
      positionS: 0,
      durationS: 6.1,
      inputRmsDb: -48,
      outputRmsDb: -45,
      underrunCount: 0,
      liveLatencyMs: 0,
    }),
    convertClip: vi.fn().mockResolvedValue({ output_path: "out.wav", inference_ms: 1200, duration_s: 6.1 }),
    normalizeTTS: vi.fn().mockResolvedValue({
      original_text: "bhai aaj meeting hai",
      normalized_text: "भाई आज meeting है",
      detected_mode: "hinglish",
      segments: [
        { text: "भाई आज", language_id: "hi" },
        { text: "meeting", language_id: "en" },
        { text: "है", language_id: "hi" },
      ],
    }),
    synthesizeTTS: vi.fn().mockResolvedValue({ output_path: "tts.wav", inference_ms: 900, duration_s: 3.2 }),
    listTakes: vi.fn().mockResolvedValue([
      {
        id: "take_live_1",
        mode: "live",
        title: "LIVE · Natural Hindi Female",
        created_at: "2026-12-08T12:00:00Z",
        duration_s: 4.5,
        target_voice_id: "female_hindi_clean",
        target_label: "Natural Hindi Female",
        output_wav_path: "C:\\app\\takes\\take_live_1_op.wav",
        input_wav_path: "C:\\app\\takes\\take_live_1_ip.wav",
        input_f0_hz: 118,
        output_f0_hz: 205,
        tts_text: "",
        rack_params: {},
      },
    ]),
    saveLiveTake: vi.fn().mockResolvedValue({
      id: "take_live_2",
      mode: "live",
      title: "LIVE · Natural Hindi Female",
      created_at: "2026-12-08T12:05:00Z",
      duration_s: 4.2,
      target_voice_id: "female_hindi_clean",
      target_label: "Natural Hindi Female",
      output_wav_path: "C:\\app\\takes\\live_2_op.wav",
      input_wav_path: "C:\\app\\takes\\live_2_ip.wav",
      input_f0_hz: 118,
      output_f0_hz: 205,
      tts_text: "",
      rack_params: {},
    }),
    deleteTake: vi.fn().mockResolvedValue(undefined),
    promoteTake: vi.fn().mockResolvedValue({
      id: "custom_take_live_1",
      category: "female",
      label: "Take Natural Hindi Female",
      path: "custom_take_live_1.wav",
      sample_rate: 24000,
      duration_s: 4.5,
      median_f0_hz: 205.0,
      builtin: false,
    }),
    listPresets: vi.fn().mockResolvedValue([
      {
        id: "preset_hinglish_female",
        name: "Crisp Hinglish Female",
        targetVoiceId: "female_hindi_clean",
        params: { ...DEFAULT_RACK_PARAMS, deEsserPct: 32, presenceDb: 2.0 },
      },
    ]),
    savePreset: vi.fn().mockImplementation(async (p) => ({
      id: "preset_saved_1",
      name: p.name,
      targetVoiceId: p.targetVoiceId,
      params: p.params,
    })),
    deletePreset: vi.fn().mockResolvedValue(undefined),
    exportAudio: vi.fn().mockResolvedValue(undefined),
    pickAudioFile: vi.fn().mockResolvedValue("C:\\audio\\sample_hinglish.wav"),
    pickExportFile: vi.fn().mockResolvedValue("C:\\audio\\export.mp3"),
    getWorkspacePaths: vi.fn().mockResolvedValue({
      workspaceRoot: "C:\\Voicer",
      userDataDir: "C:\\Voicer\\app-data",
      takesDir: "C:\\Voicer\\app-data\\takes",
      tempOutputDir: "C:\\Voicer\\app-data\\scratch",
    }),
  };
}

describe("Voicer Studio UI", () => {
  it("renders green engine health status, Voice Bank personas, dual diagnostics, Player A/B compare, and mode scoping", async () => {
    const bridge = makeMockBridge();
    render(<App bridgeOverride={bridge} />);

    await waitFor(() => {
      expect(screen.getByText(/C\+\+ Audio Host \(RB 4\.0\.0\)/i)).toBeInTheDocument();
      expect(screen.getByText(/GPU Worker \(NVIDIA GeForce RTX 5050/i)).toBeInTheDocument();
    });

    // Voice Bank & in-app Takes Library loaded from persistent storage
    expect(screen.getByText("Natural Hindi Female")).toBeInTheDocument();
    expect(screen.getByText("LIVE · Natural Hindi Female")).toBeInTheDocument();

    // Load clip -> populates Dual Input Diagnostics HUD & auto-calibration
    fireEvent.click(screen.getByText(/Open WAV \/ MP3 Clip/i));
    await waitFor(() => {
      expect(screen.getByText(/Deep Male \(118 Hz\)/i)).toBeInTheDocument();
      expect(screen.getByText("+8.4 st")).toBeInTheDocument();
    });

    // Real-time slider tweak streams to audio host
    const warmthSlider = screen.getByLabelText(/Warmth \(140 Hz\)/i);
    fireEvent.change(warmthSlider, { target: { value: "4.5" } });
    await waitFor(() => {
      expect(bridge.setParams).toHaveBeenCalledWith(expect.objectContaining({ warmthDb: 4.5 }));
    });

    // Player A/B compare & Export safety: even if previewing B (Dry), Output MP3 exports "converted"
    fireEvent.click(screen.getByText(/B · Input \(Original Dry\)/i));
    expect(screen.getByText(/Previewing B · Original Input/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Output MP3/i }));
    await waitFor(() => {
      expect(bridge.exportAudio).toHaveBeenCalledWith("C:\\audio\\export.mp3", "mp3", "converted");
    });

    fireEvent.click(screen.getByText(/Reset to Auto/i));
    await waitFor(() => {
      expect(bridge.calibrate).toHaveBeenCalled();
    });

    // Switch to TTS mode: hides Input Voice Diagnostics & A/B Compare, normalizes Hinglish text
    fireEvent.click(screen.getByRole("tab", { name: /Hindi \/ Hinglish TTS/i }));
    expect(screen.queryByText(/B · Input \(Original Dry\)/i)).not.toBeInTheDocument();
    expect(screen.getByText(/TTS Target & Synthesized Output/i)).toBeInTheDocument();

    fireEvent.click(screen.getByText(/Normalize Preview/i));
    await waitFor(() => {
      expect(screen.getByDisplayValue("भाई आज meeting है")).toBeInTheDocument();
    });

    // Switch to Live Mic mode -> Refresh Devices + Mic Check + virtual cable option visible
    fireEvent.click(screen.getByRole("tab", { name: /Live Mic/i }));
    expect(screen.getByText(/CABLE Input \(VB-Audio Virtual Cable\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Refresh Devices/i }));
    await waitFor(() => {
      expect(bridge.listDevices).toHaveBeenCalledTimes(2);
    });
  });

  it("imports custom reference clips, saves/recalls persistent presets, and instant-saves/promotes live takes", async () => {
    const bridge = makeMockBridge();
    render(<App bridgeOverride={bridge} />);

    await waitFor(() => {
      expect(screen.getByText("Natural Hindi Female")).toBeInTheDocument();
    });

    // Save a preset for current target + rack
    const presetInput = screen.getByLabelText("New preset name");
    fireEvent.change(presetInput, { target: { value: "Hindi Warm Preset" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/i }));
    await waitFor(() => {
      expect(screen.getByText("Hindi Warm Preset")).toBeInTheDocument();
    });

    // Switch persona to Male
    fireEvent.click(screen.getByText("Deep Authoritative Male"));
    expect(screen.getByText(/Target: Deep Authoritative Male/i)).toBeInTheDocument();

    // Recall preset -> switches back to saved target persona
    fireEvent.click(screen.getByText("Hindi Warm Preset"));
    await waitFor(() => {
      expect(document.querySelector(".target-pill")).toHaveTextContent(/Natural Hindi Female/i);
      expect(bridge.setParams).toHaveBeenCalled();
    });

    // Live Mic Start + Zero-Signal Privacy alert + Instant-Save Stop
    fireEvent.click(screen.getByRole("tab", { name: /Live Mic/i }));
    vi.mocked(bridge.getTelemetry).mockResolvedValue({
      playing: false,
      liveMicActive: true,
      positionS: 0,
      durationS: 0,
      inputRmsDb: -90,
      outputRmsDb: -90,
      underrunCount: 0,
      liveLatencyMs: 0,
      liveZeroInput: true,
    });
    fireEvent.click(screen.getByRole("button", { name: /Start Live Conversion/i }));
    await waitFor(() => {
      expect(bridge.setLiveTarget).toHaveBeenCalledWith(expect.objectContaining({ preload: true }));
      expect(bridge.startLiveMic).toHaveBeenCalled();
      expect(screen.getByText(/Microphone is sending pure silence/i)).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Stop & Instant-Save Take/i }));
    await waitFor(() => {
      expect(bridge.stopLiveMic).toHaveBeenCalled();
      expect(bridge.saveLiveTake).toHaveBeenCalled();
    });

    // Promote saved take to Voice Bank
    fireEvent.click(screen.getByRole("button", { name: /\+ Voice/i }));
    await waitFor(() => {
      expect(bridge.promoteTake).toHaveBeenCalled();
      expect(screen.getByText("Take Natural Hindi Female")).toBeInTheDocument();
    });

    // Import custom Voice Bank clip
    fireEvent.click(screen.getByRole("button", { name: /Import/i }));
    fireEvent.click(screen.getByRole("button", { name: /Browse/i }));
    await waitFor(() => {
      expect(bridge.pickAudioFile).toHaveBeenCalled();
    });
    fireEvent.click(screen.getByRole("button", { name: /Add to Voice Bank/i }));
    await waitFor(() => {
      expect(bridge.importVoice).toHaveBeenCalledWith("C:\\audio\\sample_hinglish.wav", "sample_hinglish", "male");
      expect(screen.getByText("Custom Male Clip")).toBeInTheDocument();
    });
  });
});
