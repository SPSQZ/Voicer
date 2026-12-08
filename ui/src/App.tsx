import React, { useEffect, useMemo, useRef, useState } from "react";
import { Cpu, Volume2 } from "lucide-react";
import { createBrowserBridge, type VoicerBridge } from "./bridge";
import { ParameterRack } from "./components/ParameterRack";
import { StudioWorkspace } from "./components/StudioWorkspace";
import { TakesLibrary } from "./components/TakesLibrary";
import { VoiceBankPanel } from "./components/VoiceBankPanel";
import {
  DEFAULT_RACK_PARAMS,
  type AudioDeviceInfo,
  type AudioTelemetry,
  type EngineHealth,
  type InputProfile,
  type NormalizedTTSPreview,
  type RackParams,
  type SavedPreset,
  type StudioMode,
  type TakeRecord,
  type VoiceCategory,
  type VoicePersona,
} from "./types";

const FALLBACK_PRESETS: SavedPreset[] = [
  {
    id: "preset_hinglish_female",
    name: "Crisp Hinglish Female",
    targetVoiceId: "female_hindi_clean",
    params: { ...DEFAULT_RACK_PARAMS, deEsserPct: 32, presenceDb: 2.0 },
  },
  {
    id: "preset_deep_podcast_male",
    name: "Deep Podcast Male",
    targetVoiceId: "male_trump_deep",
    params: { ...DEFAULT_RACK_PARAMS, warmthDb: 3.0, compressionPct: 45 },
  },
];

interface AppProps {
  bridgeOverride?: VoicerBridge;
}

export const App: React.FC<AppProps> = ({ bridgeOverride }) => {
  const bridge = useMemo(() => bridgeOverride ?? createBrowserBridge(), [bridgeOverride]);

  const [health, setHealth] = useState<EngineHealth>({ audioEngineReady: false, workerReady: false });
  const [voices, setVoices] = useState<VoicePersona[]>([]);
  const [selectedVoiceId, setSelectedVoiceId] = useState<string>("");
  const [devices, setDevices] = useState<AudioDeviceInfo[]>([]);
  const voicesLoadedRef = useRef(false);
  const devicesLoadedRef = useRef(false);
  const workerCatalogsLoadedRef = useRef(false);
  const lastLiveProfileSeqRef = useRef(0);

  const [mode, setMode] = useState<StudioMode>("recorded");

  const [inputProfile, setInputProfile] = useState<InputProfile | null>(null);
  const [outputProfile, setOutputProfile] = useState<InputProfile | null>(null);
  const [computedGapSt, setComputedGapSt] = useState<number | null>(null);
  const [params, setParams] = useState<RackParams>(DEFAULT_RACK_PARAMS);

  const [clipPath, setClipPath] = useState<string>("");
  const [hasClip, setHasClip] = useState<boolean>(false);
  const [hasInputTrack, setHasInputTrack] = useState<boolean>(false);
  const [activePlayerLabel, setActivePlayerLabel] = useState<string>("");
  const [activeTakeId, setActiveTakeId] = useState<string | null>(null);
  const [waveformPeaks, setWaveformPeaks] = useState<number[]>([]);
  const [loopEnabled, setLoopEnabled] = useState<boolean>(false);
  const [loopStartS, setLoopStartS] = useState<number>(0);
  const [loopEndS, setLoopEndS] = useState<number>(0);
  const [convertingClip, setConvertingClip] = useState<boolean>(false);

  const [liveActive, setLiveActive] = useState<boolean>(false);
  const [startingLive, setStartingLive] = useState<boolean>(false);
  const [liveError, setLiveError] = useState<string>("");

  const [ttsText, setTtsText] = useState<string>(
    "bhai aaj ki meeting thoda late ho gayi hai, please 5 minutes me call karna."
  );
  const [ttsPreview, setTtsPreview] = useState<NormalizedTTSPreview | null>(null);
  const [ttsNormalizedOverride, setTtsNormalizedOverride] = useState<string>("");
  const [synthesizingTts, setSynthesizingTts] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<string>("");

  const [takes, setTakes] = useState<TakeRecord[]>([]);
  const [presets, setPresets] = useState<SavedPreset[]>(FALLBACK_PRESETS);

  const [telemetry, setTelemetry] = useState<AudioTelemetry>({
    playing: false,
    liveMicActive: false,
    positionS: 0,
    durationS: 0,
    inputRmsDb: -90,
    outputRmsDb: -90,
    underrunCount: 0,
    liveLatencyMs: 0,
    hasLiveProfiles: false,
    liveProfileSeq: 0,
  });

  const selectedVoice = useMemo(
    () => voices.find((v) => v.id === selectedVoiceId) ?? voices[0] ?? null,
    [voices, selectedVoiceId]
  );

  const refreshTakes = async () => {
    try {
      const list = await bridge.listTakes();
      setTakes(list);
    } catch {
      // ignore if worker starting
    }
  };

  const refreshDevices = async () => {
    const devList = await bridge.listDevices().catch(() => []);
    if (devList.length > 0) {
      devicesLoadedRef.current = true;
      setDevices(devList);
    }
  };

  // Initial load & health polling
  useEffect(() => {
    let mounted = true;
    const syncCatalogs = async (h: EngineHealth) => {
      if (h.workerReady && !voicesLoadedRef.current) {
        const vList = await bridge.listVoices().catch(() => []);
        if (mounted && vList.length > 0) {
          voicesLoadedRef.current = true;
          setVoices(vList);
          setSelectedVoiceId((cur) => cur || (vList.find((v) => v.category === "female") ?? vList[0]).id);
        }
      }
      if (h.workerReady && !workerCatalogsLoadedRef.current) {
        workerCatalogsLoadedRef.current = true;
        const [pList, tList] = await Promise.all([
          bridge.listPresets().catch(() => FALLBACK_PRESETS),
          bridge.listTakes().catch(() => []),
        ]);
        if (mounted) {
          if (pList.length > 0) setPresets(pList);
          setTakes(tList);
        }
      }
      if (h.audioEngineReady && !devicesLoadedRef.current) {
        const devList = await bridge.listDevices().catch(() => []);
        if (mounted && devList.length > 0) {
          devicesLoadedRef.current = true;
          setDevices(devList);
        }
      }
    };

    const init = async () => {
      try {
        const h = await bridge.getHealth();
        if (!mounted) return;
        setHealth(h);
        await syncCatalogs(h);
      } catch {
        // retry on interval
      }
    };
    init();
    const timer = setInterval(async () => {
      try {
        const h = await bridge.getHealth();
        if (!mounted) return;
        setHealth(h);
        await syncCatalogs(h);
      } catch {
        // ignore
      }
    }, 1500);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [bridge]);

  // Poll audio telemetry & live rolling calibration
  useEffect(() => {
    const t = setInterval(async () => {
      try {
        const tel = await bridge.getTelemetry();
        setTelemetry(tel);
        if (
          tel.liveMicActive &&
          typeof tel.liveProfileSeq === "number" &&
          tel.liveProfileSeq > lastLiveProfileSeqRef.current
        ) {
          const isFirstDetection = lastLiveProfileSeqRef.current === 0;
          lastLiveProfileSeqRef.current = tel.liveProfileSeq;
          const lp = await bridge
            .getLiveProfiles(selectedVoice ?? undefined, isFirstDetection)
            .catch(() => null);
          if (lp && lp.hasLiveProfiles) {
            setInputProfile(lp.inputProfile);
            setOutputProfile(lp.outputProfile);
            if (lp.calibration) {
              setComputedGapSt(lp.calibration.computedF0GapSt);
              if (isFirstDetection) {
                setParams(lp.calibration.params);
              }
            }
          }
        }
      } catch {
        // ignore
      }
    }, 150);
    return () => clearInterval(t);
  }, [bridge, selectedVoice]);

  const handleModeChange = (nextMode: StudioMode) => {
    setMode(nextMode);
    if (nextMode === "tts" && params.bypass) {
      const next = { ...params, bypass: false };
      setParams(next);
      bridge.setParams({ bypass: false }).catch(() => {});
    }
  };

  const handleSelectVoice = async (voice: VoicePersona) => {
    setSelectedVoiceId(voice.id);
    if (inputProfile && inputProfile.medianF0Hz > 20) {
      try {
        const cal = await bridge.calibrate(inputProfile, voice, true);
        setComputedGapSt(cal.computedF0GapSt);
        setParams(cal.params);
      } catch {
        // fallback if offline
      }
    }
    if (liveActive) {
      await bridge
        .setLiveTarget({
          target_voice_id: voice.id,
          backend: "seed_vc_live_xlsr",
          auto_f0_adjust: params.vcAutoF0Adjust,
          semi_tone_shift: params.vcSemiToneShift,
          length_adjust: params.vcLengthAdjust,
          preload: true,
        })
        .catch(() => {});
    }
  };

  const handleImportVoice = async (sourcePath: string, label: string, category: VoiceCategory) => {
    const created = await bridge.importVoice(sourcePath, label, category);
    setVoices((prev) => [...prev, created]);
    setSelectedVoiceId(created.id);
    setStatusMessage(`Added "${created.label}" (${created.median_f0_hz} Hz) to custom Voice Bank.`);
  };

  const handleRackChange = async (patch: Partial<RackParams>) => {
    const next = { ...params, ...patch };
    setParams(next);
    try {
      await bridge.setParams(next);
    } catch {
      // ignore if audio daemon offline
    }
  };

  const handleResetToAuto = async () => {
    if (mode === "tts" || !inputProfile || inputProfile.medianF0Hz <= 20 || !selectedVoice) {
      setParams(DEFAULT_RACK_PARAMS);
      await bridge.setParams(DEFAULT_RACK_PARAMS).catch(() => {});
      setStatusMessage("Reset tone controls to studio defaults.");
      return;
    }
    const cal = await bridge.calibrate(inputProfile, selectedVoice, true);
    setComputedGapSt(cal.computedF0GapSt);
    setParams(cal.params);
    setStatusMessage("Reset parameter rack to input-calibrated baseline.");
  };

  const handleLoadClip = async () => {
    const picked = await bridge.pickAudioFile();
    if (!picked) return;
    setClipPath(picked);
    setActiveTakeId(null);
    const res = await bridge.loadClip(picked, selectedVoice ?? undefined);
    setInputProfile(res.inputProfile);
    setOutputProfile(res.outputProfile ?? null);
    setWaveformPeaks(res.waveformPeaks);
    setLoopStartS(0);
    setLoopEndS(res.inputProfile.durationS);
    setHasClip(true);
    setHasInputTrack(true);
    setActivePlayerLabel(picked.split(/[\\/]/).pop() || "Loaded Clip");
    if (res.calibration) {
      setComputedGapSt(res.calibration.computedF0GapSt);
      setParams({ ...res.calibration.params, bypass: false });
    }
    await bridge.startPlayback().catch(() => {});
    setStatusMessage(`Loaded clip (${res.inputProfile.voiceClass}, ${res.inputProfile.medianF0Hz.toFixed(1)} Hz).`);
  };

  const handleConvertClip = async (backend: string) => {
    if (!clipPath || !selectedVoice) return;
    setConvertingClip(true);
    setStatusMessage(`Converting to "${selectedVoice.label}" on RTX GPU...`);
    try {
      const paths = await bridge.getWorkspacePaths();
      const outPath = `${paths.tempOutputDir}\\studio_converted_${Date.now()}.wav`;
      const res = await bridge.convertClip({
        source_path: clipPath,
        target_voice_id: selectedVoice.id,
        output_path: outPath,
        backend,
        auto_f0_adjust: params.vcAutoF0Adjust,
        semi_tone_shift: params.vcSemiToneShift,
        length_adjust: params.vcLengthAdjust,
        save_take: true,
        input_f0_hz: inputProfile?.medianF0Hz ?? 0,
        rack_params: params,
      });
      const loadedOut = await bridge.setConvertedClip(res.output_path);
      if (loadedOut.outputProfile) {
        setOutputProfile(loadedOut.outputProfile);
      }
      setHasClip(true);
      setHasInputTrack(true);
      setActiveTakeId(res.take?.id ?? null);
      setActivePlayerLabel(`REC · ${selectedVoice.label}`);
      if (params.bypass) {
        await handleRackChange({ bypass: false });
      }
      await refreshTakes();
      setStatusMessage(`Converted in ${(res.inference_ms / 1000).toFixed(2)}s and saved to Takes Library.`);
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Conversion failed";
      setStatusMessage(raw.replace(/^Error invoking remote method '[^']+':\s*(Error:\s*)?/i, ""));
    } finally {
      setConvertingClip(false);
    }
  };

  const handleTogglePlay = async () => {
    const nextPlay = !telemetry.playing;
    if (nextPlay) {
      await bridge.startPlayback().catch(() => {});
    }
    await bridge.setTransport({
      playing: nextPlay,
      loopEnabled,
      loopStartS,
      loopEndS,
    });
  };

  const handleSeek = async (seekS: number) => {
    await bridge.setTransport({
      playing: telemetry.playing,
      loopEnabled,
      loopStartS,
      loopEndS,
      seekS: Math.max(0, seekS),
    });
  };

  const handleSelectCompare = async (dry: boolean) => {
    await handleRackChange({ bypass: dry });
  };

  const handleToggleLoop = async () => {
    const nextLoop = !loopEnabled;
    setLoopEnabled(nextLoop);
    await bridge.setTransport({
      playing: telemetry.playing,
      loopEnabled: nextLoop,
      loopStartS,
      loopEndS,
    });
  };

  const handleLoopRangeChange = async (startS: number, endS: number) => {
    setLoopStartS(startS);
    setLoopEndS(endS);
    await bridge.setTransport({
      playing: telemetry.playing,
      loopEnabled,
      loopStartS: startS,
      loopEndS: endS,
    });
  };

  const handleExportOutput = async (format: "wav" | "mp3") => {
    const outPath = await bridge.pickExportFile(format, `voicer_output.${format}`);
    if (!outPath) return;
    await bridge.exportAudio(outPath, format, "converted");
    setStatusMessage(`Exported Converted Output ${format.toUpperCase()} to ${outPath}`);
  };

  const handleExportInput = async (format: "wav" | "mp3") => {
    const outPath = await bridge.pickExportFile(format, `voicer_input.${format}`);
    if (!outPath) return;
    await bridge.exportAudio(outPath, format, "dry");
    setStatusMessage(`Exported Raw Input ${format.toUpperCase()} to ${outPath}`);
  };

  const handleStartLiveMic = async (
    captureId: string,
    playbackId: string,
    backend: string,
    directMonitor: boolean
  ) => {
    setLiveError("");
    setStartingLive(true);
    lastLiveProfileSeqRef.current = 0;
    try {
      await bridge.setParams(params).catch(() => {});
      if (!directMonitor && selectedVoice) {
        setStatusMessage(`Loading GPU live model for "${selectedVoice.label}"...`);
        await bridge.setLiveTarget({
          target_voice_id: selectedVoice.id,
          backend,
          auto_f0_adjust: params.vcAutoF0Adjust,
          semi_tone_shift: params.vcSemiToneShift,
          length_adjust: params.vcLengthAdjust,
          preload: true,
        });
      }
      await bridge.startLiveMic({
        captureDeviceId: captureId,
        playbackDeviceId: playbackId,
        workerPcmPort: health.pcmPort || 0,
        loopbackTestMode: directMonitor,
      });
      setLiveActive(true);
      setStatusMessage(
        directMonitor
          ? "Mic Check active (0ms direct hardware monitor). Speak & click Stop to save/audition."
          : `Live AI Conversion streaming into "${selectedVoice?.label || "Target"}".`
      );
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Failed to start Live Mic audio streams";
      const msg = raw.replace(/^Error invoking remote method '[^']+':\s*(Error:\s*)?/i, "");
      setLiveError(msg);
      setStatusMessage(msg);
    } finally {
      setStartingLive(false);
    }
  };

  const handleStopLiveMic = async () => {
    setLiveActive(false);
    try {
      const paths = await bridge.getWorkspacePaths();
      const stamp = Date.now();
      const dryOut = `${paths.tempOutputDir}\\live_dry_${stamp}.wav`;
      const convOut = `${paths.tempOutputDir}\\live_conv_${stamp}.wav`;
      const res = await bridge.stopLiveMic({
        dryOutPath: dryOut,
        convertedOutPath: convOut,
        bins: 200,
      });
      if (res.durationS > 0.05) {
        setHasClip(true);
        setHasInputTrack(true);
        setWaveformPeaks(res.waveformPeaks);
        setLoopStartS(0);
        setLoopEndS(res.durationS);
        if (res.inputProfile?.medianF0Hz > 20) setInputProfile(res.inputProfile);
        if (res.outputProfile?.medianF0Hz > 20) setOutputProfile(res.outputProfile);
        setActivePlayerLabel(`LIVE · ${selectedVoice?.label || "Mic Check"}`);
        if (res.savedPair && selectedVoice) {
          const take = await bridge.saveLiveTake({
            target_voice_id: selectedVoice.id,
            input_path: dryOut,
            output_path: convOut,
            input_f0_hz: res.inputProfile?.medianF0Hz ?? 0,
            output_f0_hz: res.outputProfile?.medianF0Hz ?? 0,
            rack_params: params,
          });
          setActiveTakeId(take.id);
          await refreshTakes();
        }
        setStatusMessage(
          `Live Take auto-saved (${res.durationS.toFixed(1)}s ip + op) — Play A/B or Export MP3 below.`
        );
      } else {
        setStatusMessage("Live Mic stopped (too short to save a take).");
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Live Mic stopped.");
    }
  };

  const handleNormalizeTts = async () => {
    if (!ttsText.trim()) return;
    const prev = await bridge.normalizeTTS(ttsText);
    setTtsPreview(prev);
    setTtsNormalizedOverride(prev.normalized_text);
  };

  const handleSynthesizeTts = async (opts: { exaggeration: number; speed: number; applyVcPass: boolean }) => {
    if (!ttsText.trim() || !selectedVoice) return;
    setSynthesizingTts(true);
    setStatusMessage(`Synthesizing Hindi/English/Hinglish speech as "${selectedVoice.label}"...`);
    try {
      const paths = await bridge.getWorkspacePaths();
      const outPath = `${paths.tempOutputDir}\\tts_${Date.now()}.wav`;
      const res = await bridge.synthesizeTTS({
        text: ttsText,
        target_voice_id: selectedVoice.id,
        output_path: outPath,
        normalized_override: ttsNormalizedOverride || undefined,
        exaggeration: opts.exaggeration,
        speed: opts.speed,
        apply_vc_pass: opts.applyVcPass,
        vc_backend: "seed_vc_studio_f0",
        auto_f0_adjust: params.vcAutoF0Adjust,
        semi_tone_shift: params.vcSemiToneShift,
        save_take: true,
        rack_params: params,
      });
      const loaded = await bridge.loadClip(res.output_path, selectedVoice);
      setClipPath(res.output_path);
      setOutputProfile(loaded.inputProfile);
      setWaveformPeaks(loaded.waveformPeaks);
      setLoopStartS(0);
      setLoopEndS(loaded.inputProfile.durationS);
      setHasClip(true);
      setHasInputTrack(false);
      setActiveTakeId(res.take?.id ?? null);
      setActivePlayerLabel(`TTS · ${selectedVoice.label}`);
      await bridge.setParams({ ...params, bypass: false }).catch(() => {});
      setParams((p) => ({ ...p, bypass: false }));
      await refreshTakes();
      await bridge.startPlayback().catch(() => {});
      await bridge.setTransport({
        playing: true,
        loopEnabled: false,
        loopStartS: 0,
        loopEndS: loaded.inputProfile.durationS,
        seekS: 0,
      });
      setStatusMessage(
        `TTS synthesized (${res.duration_s}s in ${(res.inference_ms / 1000).toFixed(2)}s), saved to Takes, and playing.`
      );
    } catch (err) {
      const raw = err instanceof Error ? err.message : "TTS synthesis failed";
      setStatusMessage(raw.replace(/^Error invoking remote method '[^']+':\s*(Error:\s*)?/i, ""));
    } finally {
      setSynthesizingTts(false);
    }
  };

  const handleLoadTake = async (take: TakeRecord) => {
    try {
      setMode(take.mode);
      const targetVoice = voices.find((v) => v.id === take.target_voice_id) ?? selectedVoice ?? undefined;
      if (targetVoice) setSelectedVoiceId(targetVoice.id);

      const drySource = take.input_wav_path || take.output_wav_path;
      const res = await bridge.loadClip(drySource, targetVoice);
      let outProf = res.outputProfile ?? res.inputProfile;
      if (take.input_wav_path) {
        const convRes = await bridge.setConvertedClip(take.output_wav_path);
        if (convRes.outputProfile) outProf = convRes.outputProfile;
        setInputProfile(res.inputProfile);
        setOutputProfile(outProf);
        setHasInputTrack(true);
      } else {
        setOutputProfile(res.inputProfile);
        setHasInputTrack(false);
      }

      const mergedParams: RackParams = {
        ...DEFAULT_RACK_PARAMS,
        ...(take.rack_params || {}),
        bypass: false,
      };
      setParams(mergedParams);
      await bridge.setParams(mergedParams).catch(() => {});
      setClipPath(drySource);
      setWaveformPeaks(res.waveformPeaks);
      setLoopStartS(0);
      setLoopEndS(outProf.durationS || take.duration_s);
      setHasClip(true);
      setActiveTakeId(take.id);
      setActivePlayerLabel(take.title);
      await bridge.startPlayback().catch(() => {});
      await bridge.setTransport({
        playing: true,
        loopEnabled: false,
        loopStartS: 0,
        loopEndS: outProf.durationS || take.duration_s,
        seekS: 0,
      });
      setStatusMessage(`Loaded "${take.title}" into Player.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Failed to load saved take");
    }
  };

  const handleDeleteTake = async (takeId: string) => {
    await bridge.deleteTake(takeId);
    if (activeTakeId === takeId) setActiveTakeId(null);
    await refreshTakes();
    setStatusMessage("Deleted take from in-app Takes Library.");
  };

  const handlePromoteTake = async (take: TakeRecord, category: VoiceCategory) => {
    const label = `Take ${take.target_label || take.id.slice(-4)}`;
    const persona = await bridge.promoteTake(take.id, label, category, false);
    setVoices((prev) => [...prev, persona]);
    setSelectedVoiceId(persona.id);
    setStatusMessage(`Promoted "${persona.label}" (${persona.median_f0_hz} Hz) into persistent Voice Bank.`);
  };

  const handleSavePreset = async (name: string) => {
    if (!selectedVoice) return;
    const saved = await bridge
      .savePreset({ name, targetVoiceId: selectedVoice.id, params })
      .catch(() => ({ id: `preset_${Date.now()}`, name, targetVoiceId: selectedVoice.id, params }));
    setPresets((prev) => [...prev.filter((p) => p.id !== saved.id), saved]);
    setStatusMessage(`Saved preset "${saved.name}" to persistent app storage.`);
  };

  const handleLoadPreset = async (preset: SavedPreset) => {
    setSelectedVoiceId(preset.targetVoiceId);
    const nextParams = { ...DEFAULT_RACK_PARAMS, ...preset.params };
    setParams(nextParams);
    bridge.setParams(nextParams).catch(() => {});
    const targetVoice = voices.find((v) => v.id === preset.targetVoiceId);
    if (targetVoice && inputProfile && inputProfile.medianF0Hz > 20) {
      const cal = await bridge.calibrate(inputProfile, targetVoice, false).catch(() => null);
      if (cal) setComputedGapSt(cal.computedF0GapSt);
    }
    if (liveActive || mode === "live") {
      bridge
        .setLiveTarget({
          target_voice_id: preset.targetVoiceId,
          backend: "seed_vc_live_xlsr",
          auto_f0_adjust: nextParams.vcAutoF0Adjust,
          semi_tone_shift: nextParams.vcSemiToneShift,
          length_adjust: nextParams.vcLengthAdjust,
          preload: liveActive,
        })
        .catch(() => {});
    }
    setStatusMessage(`Loaded preset "${preset.name}".`);
  };

  const handleDeletePreset = async (id: string) => {
    await bridge.deletePreset(id).catch(() => {});
    setPresets((prev) => prev.filter((p) => p.id !== id));
  };

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <Volume2 size={20} className="brand-icon" />
          <div>
            <h1>Voicer Studio</h1>
            <span className="brand-sub">Human-Fidelity Hindi · English · Hinglish Voice Editor</span>
          </div>
        </div>

        <div className="health-strip" aria-label="Engine Health Status">
          <div className={`health-pill ${health.audioEngineReady ? "ok" : "warn"}`}>
            <span className="dot" />
            <span>C++ Audio Host {health.audioEngineReady ? `(RB ${health.audioVersion || "4"})` : "(Offline)"}</span>
          </div>
          <div className={`health-pill ${health.workerReady ? "ok" : "warn"}`}>
            <Cpu size={13} />
            <span>
              GPU Worker {health.workerReady ? `(${health.workerDevice || "CUDA"} · ${health.vramAllocatedMb ?? 0} MB)` : "(Starting...)"}
            </span>
          </div>
        </div>
      </header>

      <main className="studio-layout">
        <VoiceBankPanel
          voices={voices}
          selectedVoiceId={selectedVoice?.id || ""}
          onSelectVoice={handleSelectVoice}
          onImportVoice={handleImportVoice}
          onPickAudioFile={() => bridge.pickAudioFile()}
          presets={presets}
          onSavePreset={handleSavePreset}
          onLoadPreset={handleLoadPreset}
          onDeletePreset={handleDeletePreset}
        />

        <div className="main-column">
          <StudioWorkspace
            mode={mode}
            onModeChange={handleModeChange}
            selectedVoice={selectedVoice}
            devices={devices}
            onRefreshDevices={refreshDevices}
            telemetry={telemetry}
            clipPath={clipPath}
            hasClip={hasClip}
            hasInputTrack={hasInputTrack}
            activePlayerLabel={activePlayerLabel}
            waveformPeaks={waveformPeaks}
            bypassDry={params.bypass}
            loopEnabled={loopEnabled}
            loopStartS={loopStartS}
            loopEndS={loopEndS}
            convertingClip={convertingClip}
            onLoadClip={handleLoadClip}
            onConvertClip={handleConvertClip}
            onTogglePlay={handleTogglePlay}
            onSeek={handleSeek}
            onSelectCompare={handleSelectCompare}
            onToggleLoop={handleToggleLoop}
            onLoopRangeChange={handleLoopRangeChange}
            onExportOutput={handleExportOutput}
            onExportInput={handleExportInput}
            liveActive={liveActive}
            startingLive={startingLive}
            liveError={liveError}
            onStartLiveMic={handleStartLiveMic}
            onStopLiveMic={handleStopLiveMic}
            ttsText={ttsText}
            ttsPreview={ttsPreview}
            ttsNormalizedOverride={ttsNormalizedOverride}
            synthesizingTts={synthesizingTts}
            onTtsTextChange={setTtsText}
            onTtsNormalizedOverrideChange={setTtsNormalizedOverride}
            onNormalizeTts={handleNormalizeTts}
            onSynthesizeTts={handleSynthesizeTts}
            statusMessage={statusMessage}
          />

          <ParameterRack
            mode={mode}
            params={params}
            inputProfile={inputProfile}
            outputProfile={outputProfile}
            selectedVoice={selectedVoice}
            computedGapSt={computedGapSt}
            liveActive={liveActive}
            onChange={handleRackChange}
            onResetToAuto={handleResetToAuto}
          />

          <TakesLibrary
            takes={takes}
            activeTakeId={activeTakeId}
            onLoadTake={handleLoadTake}
            onDeleteTake={handleDeleteTake}
            onPromoteTake={handlePromoteTake}
          />
        </div>
      </main>
    </div>
  );
};

export default App;
