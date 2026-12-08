import React, { useState } from "react";
import { FileAudio, Mic, Radio, RefreshCw, Sparkles, Square, Volume2 } from "lucide-react";
import type {
  AudioDeviceInfo,
  AudioTelemetry,
  NormalizedTTSPreview,
  StudioMode,
  VoicePersona,
} from "../types";
import { AudioPlayerBar } from "./AudioPlayerBar";

interface StudioWorkspaceProps {
  mode: StudioMode;
  onModeChange: (mode: StudioMode) => void;
  selectedVoice: VoicePersona | null;
  devices: AudioDeviceInfo[];
  onRefreshDevices: () => Promise<void>;
  telemetry: AudioTelemetry;
  // Shared Player / Clip props
  clipPath: string;
  hasClip: boolean;
  hasInputTrack: boolean;
  activePlayerLabel?: string;
  waveformPeaks: number[];
  bypassDry: boolean;
  loopEnabled: boolean;
  loopStartS: number;
  loopEndS: number;
  convertingClip: boolean;
  onLoadClip: () => Promise<void>;
  onConvertClip: (backend: string) => Promise<void>;
  onTogglePlay: () => Promise<void>;
  onSeek: (seekS: number) => Promise<void>;
  onSelectCompare: (dry: boolean) => Promise<void>;
  onToggleLoop: () => Promise<void>;
  onLoopRangeChange: (startS: number, endS: number) => Promise<void>;
  onExportOutput: (format: "wav" | "mp3") => Promise<void>;
  onExportInput: (format: "wav" | "mp3") => Promise<void>;
  // Live mic props
  liveActive: boolean;
  startingLive: boolean;
  liveError: string;
  onStartLiveMic: (
    captureId: string,
    playbackId: string,
    backend: string,
    directMonitor: boolean
  ) => Promise<void>;
  onStopLiveMic: () => Promise<void>;
  // TTS props
  ttsText: string;
  ttsPreview: NormalizedTTSPreview | null;
  ttsNormalizedOverride: string;
  synthesizingTts: boolean;
  onTtsTextChange: (text: string) => void;
  onTtsNormalizedOverrideChange: (text: string) => void;
  onNormalizeTts: () => Promise<void>;
  onSynthesizeTts: (args: { exaggeration: number; speed: number; applyVcPass: boolean }) => Promise<void>;
  statusMessage: string;
}

export const StudioWorkspace: React.FC<StudioWorkspaceProps> = ({
  mode,
  onModeChange,
  selectedVoice,
  devices,
  onRefreshDevices,
  telemetry,
  clipPath,
  hasClip,
  hasInputTrack,
  activePlayerLabel,
  waveformPeaks,
  bypassDry,
  loopEnabled,
  loopStartS,
  loopEndS,
  convertingClip,
  onLoadClip,
  onConvertClip,
  onTogglePlay,
  onSeek,
  onSelectCompare,
  onToggleLoop,
  onLoopRangeChange,
  onExportOutput,
  onExportInput,
  liveActive,
  startingLive,
  liveError,
  onStartLiveMic,
  onStopLiveMic,
  ttsText,
  ttsPreview,
  ttsNormalizedOverride,
  synthesizingTts,
  onTtsTextChange,
  onTtsNormalizedOverrideChange,
  onNormalizeTts,
  onSynthesizeTts,
  statusMessage,
}) => {
  const captureDevices = devices.filter((d) => d.kind === "capture");
  const playbackDevices = devices.filter((d) => d.kind === "playback");

  const [selectedCaptureId, setSelectedCaptureId] = useState("");
  const [selectedPlaybackId, setSelectedPlaybackId] = useState("");
  const [vcBackend, setVcBackend] = useState("seed_vc_studio_f0");
  const [liveBackend, setLiveBackend] = useState("seed_vc_live_xlsr");
  const [directMonitor, setDirectMonitor] = useState(false);
  const [refreshingDevices, setRefreshingDevices] = useState(false);

  const [ttsExaggeration, setTtsExaggeration] = useState(0.55);
  const [ttsSpeed, setTtsSpeed] = useState(1.0);
  const [ttsApplyVc, setTtsApplyVc] = useState(false);

  const dur = Math.max(telemetry.durationS || 0, 0.01);
  const playPct = Math.min(100, Math.max(0, (telemetry.positionS / dur) * 100));
  const loopStartPct = Math.min(100, Math.max(0, (loopStartS / dur) * 100));
  const loopEndPct = Math.min(100, Math.max(loopStartPct, (loopEndS / dur) * 100));

  const handleWaveformClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!hasClip || (telemetry.durationS || 0) <= 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    onSeek(ratio * telemetry.durationS);
  };

  const handleRefresh = async () => {
    setRefreshingDevices(true);
    try {
      await onRefreshDevices();
    } finally {
      setRefreshingDevices(false);
    }
  };

  return (
    <section className="panel studio-panel" aria-label="Multi-Input Studio Workspace">
      <div className="studio-topbar">
        <div className="mode-tabs" role="tablist" aria-label="Input Modes">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "recorded"}
            className={`mode-tab ${mode === "recorded" ? "active" : ""}`}
            onClick={() => onModeChange("recorded")}
          >
            <FileAudio size={15} />
            <span>Recorded Clip</span>
            <span className="mode-sub-pill">FILE ip→op</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "live"}
            className={`mode-tab ${mode === "live" ? "active" : ""}`}
            onClick={() => onModeChange("live")}
          >
            <Mic size={15} />
            <span>Live Mic</span>
            <span className="mode-sub-pill">MIC ip→op</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "tts"}
            className={`mode-tab ${mode === "tts" ? "active" : ""}`}
            onClick={() => onModeChange("tts")}
          >
            <Sparkles size={15} />
            <span>Hindi / Hinglish TTS</span>
            <span className="mode-sub-pill">TEXT→op</span>
          </button>
        </div>

        <div className="level-meters">
          {mode !== "tts" && <span className="meter-chip">In: {telemetry.inputRmsDb.toFixed(0)} dBFS</span>}
          <span className="meter-chip">Out: {telemetry.outputRmsDb.toFixed(0)} dBFS</span>
        </div>
      </div>

      {mode === "recorded" && (
        <div className="studio-body">
          <div className="toolbar-row">
            <button type="button" className="btn-secondary" onClick={onLoadClip}>
              <FileAudio size={15} />
              <span>{clipPath ? "Change Audio Clip" : "Open WAV / MP3 Clip"}</span>
            </button>

            <select
              aria-label="Conversion quality backend"
              value={vcBackend}
              onChange={(e) => setVcBackend(e.target.value)}
            >
              <option value="seed_vc_studio_f0">Seed-VC Studio F0 44kHz (Highest Quality)</option>
              <option value="seed_vc_studio_whisper">Seed-VC Whisper 22kHz</option>
              <option value="chatterbox_vc">Chatterbox VC (Zero-Shot Expressive)</option>
            </select>

            <button
              type="button"
              className="btn-primary"
              disabled={!clipPath || !selectedVoice || convertingClip}
              onClick={() => onConvertClip(vcBackend)}
            >
              <Sparkles size={15} />
              <span>{convertingClip ? "Converting on GPU..." : "Convert Voice"}</span>
            </button>
          </div>

          <div className="clip-meta-line">
            <span>{clipPath || "No clip loaded — open a Hindi, English, or Hinglish recording to begin."}</span>
          </div>
        </div>
      )}

      {mode === "live" && (
        <div className="studio-body live-body">
          <div className="live-header-actions">
            <span className="muted-hint">
              Pick separate Input Mic and Output Speaker / AirPods / VB-Cable (independent WASAPI clocks supported).
            </span>
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={handleRefresh}
              disabled={refreshingDevices || liveActive}
              title="Re-scan connected headsets, AirPods, and virtual audio cables"
            >
              <RefreshCw size={13} />
              <span>{refreshingDevices ? "Refreshing..." : "Refresh Devices"}</span>
            </button>
          </div>

          <div className="live-grid">
            <label className="field-block">
              <span>Input Microphone</span>
              <select
                value={selectedCaptureId}
                onChange={(e) => setSelectedCaptureId(e.target.value)}
                disabled={liveActive}
              >
                <option value="">System Default Microphone</option>
                {captureDevices.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} {d.isDefault ? "(Default)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>Output Speaker / AirPods / Virtual Mic</span>
              <select
                value={selectedPlaybackId}
                onChange={(e) => setSelectedPlaybackId(e.target.value)}
                disabled={liveActive}
              >
                <option value="">System Default Playback</option>
                {playbackDevices.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} {d.isDefault ? "(Default)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <label className="field-block">
              <span>Live Streaming Profile</span>
              <select
                value={liveBackend}
                onChange={(e) => setLiveBackend(e.target.value)}
                disabled={liveActive || directMonitor}
              >
                <option value="seed_vc_live_xlsr">Seed-VC XLSR-Tiny (Fast Real-Time VC)</option>
                <option value="chatterbox_vc">Chatterbox VC (Expressive Chunked)</option>
              </select>
            </label>
          </div>

          <div className="live-controls">
            {!liveActive ? (
              <button
                type="button"
                className="btn-primary"
                disabled={startingLive || (!directMonitor && !selectedVoice)}
                onClick={() => onStartLiveMic(selectedCaptureId, selectedPlaybackId, liveBackend, directMonitor)}
              >
                <Radio size={15} />
                <span>
                  {startingLive
                    ? "Warming up GPU live model..."
                    : directMonitor
                    ? "Start Mic Check (0ms Bypass)"
                    : "Start Live Conversion"}
                </span>
              </button>
            ) : (
              <button type="button" className="btn-danger" onClick={onStopLiveMic}>
                <Square size={15} />
                <span>Stop &amp; Instant-Save Take</span>
              </button>
            )}

            <label className="checkbox-row" title="Uncheck this to enable AI voice conversion">
              <input
                type="checkbox"
                checked={directMonitor}
                disabled={liveActive}
                onChange={(e) => setDirectMonitor(e.target.checked)}
              />
              <span>Mic Check Mode (Direct DSP only — disables AI Voice Changer)</span>
            </label>

            <div className="live-telemetry">
              <span>Status: {liveActive ? "Streaming Live (Auto-recording ip + op)" : "Idle"}</span>
              <span>Chunk Latency: {telemetry.liveLatencyMs.toFixed(0)} ms</span>
              <span>Underruns: {telemetry.underrunCount}</span>
            </div>
          </div>

          {liveError && <div className="live-error-banner">{liveError}</div>}

          {liveActive && telemetry.liveZeroInput && (
            <div className="live-error-banner" role="alert">
              Microphone is sending pure silence (-90 dBFS). Windows Microphone Privacy is likely turned OFF: open{" "}
              <strong>Settings → Privacy &amp; security → Microphone</strong> and enable{" "}
              <strong>Microphone access</strong> &amp; <strong>Let desktop apps access your microphone</strong>, or check if your headset mic is muted.
            </div>
          )}

          <p className="muted-hint">
            When you click Stop, both your untouched Input (ip) and Converted Output (op) auto-save into Takes Library for instant A/B compare &amp; MP3/WAV export.
          </p>
        </div>
      )}

      {mode === "tts" && (
        <div className="studio-body tts-body">
          <div className="tts-quick-prompts">
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => onTtsTextChange("bhai aaj ki meeting thoda late ho gayi hai, please 5 minutes me call karna.")}
            >
              Sample Hinglish
            </button>
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => onTtsTextChange("नमस्ते दोस्तों, आज हम एक बिल्कुल प्राकृतिक आवाज़ की जाँच कर रहे हैं।")}
            >
              Sample Hindi
            </button>
            <button
              type="button"
              className="btn-secondary btn-sm"
              onClick={() => onTtsTextChange("Hey everyone, welcome back to the studio! Let's sound natural and crisp.")}
            >
              Sample English
            </button>
          </div>

          <textarea
            className="tts-textarea"
            rows={3}
            placeholder="Type Hindi (Devanagari), English, or Roman Hinglish text..."
            value={ttsText}
            onChange={(e) => onTtsTextChange(e.target.value)}
            aria-label="TTS input text"
          />

          <div className="tts-controls">
            <button type="button" className="btn-secondary btn-sm" onClick={onNormalizeTts}>
              Normalize Preview
            </button>
            <label className="inline-slider">
              <span>Expressiveness ({ttsExaggeration.toFixed(2)})</span>
              <input
                type="range"
                min={0.2}
                max={1.0}
                step={0.05}
                value={ttsExaggeration}
                onChange={(e) => setTtsExaggeration(parseFloat(e.target.value))}
              />
            </label>
            <label className="inline-slider">
              <span>TTS Speed ({ttsSpeed.toFixed(2)}x)</span>
              <input
                type="range"
                min={0.8}
                max={1.25}
                step={0.05}
                value={ttsSpeed}
                onChange={(e) => setTtsSpeed(parseFloat(e.target.value))}
              />
            </label>
            <label className="checkbox-row">
              <input type="checkbox" checked={ttsApplyVc} onChange={(e) => setTtsApplyVc(e.target.checked)} />
              <span>Extra Seed-VC Timbre Pass</span>
            </label>
            <button
              type="button"
              className="btn-primary"
              disabled={!ttsText.trim() || !selectedVoice || synthesizingTts}
              onClick={() =>
                onSynthesizeTts({ exaggeration: ttsExaggeration, speed: ttsSpeed, applyVcPass: ttsApplyVc })
              }
            >
              <Volume2 size={15} />
              <span>{synthesizingTts ? "Synthesizing..." : "Synthesize & Auto-Save"}</span>
            </button>
          </div>

          {ttsPreview && (
            <div className="normalized-preview-box">
              <div className="preview-header">
                <span>Detected Language Mode: <strong>{ttsPreview.detected_mode.toUpperCase()}</strong></span>
                <span className="muted-hint">Editable pronunciation preview before synthesis:</span>
              </div>
              <input
                type="text"
                value={ttsNormalizedOverride}
                onChange={(e) => onTtsNormalizedOverrideChange(e.target.value)}
                aria-label="Normalized TTS preview"
              />
            </div>
          )}
        </div>
      )}

      {/* Waveform + Unified Audio Player Bar */}
      {!liveActive && (hasClip || mode === "recorded") && (
        <>
          <div
            className={`waveform-box ${hasClip ? "clickable-waveform" : ""}`}
            aria-label="Interactive Waveform — click to seek"
            onClick={handleWaveformClick}
            title={hasClip ? "Click anywhere on waveform to seek" : undefined}
          >
            {loopEnabled && (
              <div
                className="loop-highlight"
                style={{ left: `${loopStartPct}%`, width: `${Math.max(1, loopEndPct - loopStartPct)}%` }}
              />
            )}
            <div className="playhead" style={{ left: `${playPct}%` }} />
            <div className="waveform-bars">
              {(() => {
                const bars = waveformPeaks.length > 0 ? waveformPeaks : new Array(80).fill(0.08);
                const maxPk = waveformPeaks.length > 0 ? Math.max(0.02, ...waveformPeaks) : 0.7;
                const gain = waveformPeaks.length > 0 ? Math.min(12.0, 0.85 / maxPk) : 1.0;
                return bars.map((pk, i) => (
                  <div
                    key={i}
                    className="wf-bar"
                    style={{ height: `${Math.max(6, Math.min(100, pk * gain * 100))}%` }}
                  />
                ));
              })()}
            </div>
          </div>

          <AudioPlayerBar
            mode={mode}
            hasClip={hasClip}
            hasInputTrack={hasInputTrack}
            playing={telemetry.playing}
            positionS={telemetry.positionS}
            durationS={telemetry.durationS || 0}
            bypassDry={bypassDry}
            loopEnabled={loopEnabled}
            loopStartS={loopStartS}
            loopEndS={loopEndS}
            activeLabel={activePlayerLabel}
            onTogglePlay={onTogglePlay}
            onSeek={onSeek}
            onSelectCompare={onSelectCompare}
            onToggleLoop={onToggleLoop}
            onLoopRangeChange={onLoopRangeChange}
            onExportOutput={onExportOutput}
            onExportInput={onExportInput}
          />
        </>
      )}

      {statusMessage && <div className="status-footer">{statusMessage}</div>}
    </section>
  );
};
