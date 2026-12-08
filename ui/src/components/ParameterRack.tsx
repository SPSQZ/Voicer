import React from "react";
import { RotateCcw, Sliders, Activity } from "lucide-react";
import type { InputProfile, RackParams, StudioMode, VoicePersona } from "../types";

interface ParameterRackProps {
  mode: StudioMode;
  params: RackParams;
  inputProfile: InputProfile | null;
  outputProfile: InputProfile | null;
  selectedVoice: VoicePersona | null;
  computedGapSt: number | null;
  liveActive: boolean;
  onChange: (patch: Partial<RackParams>) => void;
  onResetToAuto: () => void;
}

interface SliderRowProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  scopeBadge?: string;
  disabled?: boolean;
  onChange: (val: number) => void;
}

const SliderRow: React.FC<SliderRowProps> = ({
  label,
  value,
  min,
  max,
  step,
  unit,
  scopeBadge,
  disabled = false,
  onChange,
}) => (
  <label className={`slider-row ${disabled ? "slider-disabled" : ""}`}>
    <div className="slider-header">
      <span className="slider-label">
        {label}
        {scopeBadge && <span className="scope-mini-badge">{scopeBadge}</span>}
      </span>
      <span className="slider-value">
        {Number.isInteger(step) ? value.toFixed(0) : value.toFixed(step < 0.1 ? 2 : 1)} {unit}
      </span>
    </div>
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(parseFloat(e.target.value))}
    />
  </label>
);

export const ParameterRack: React.FC<ParameterRackProps> = ({
  mode,
  params,
  inputProfile,
  outputProfile,
  selectedVoice,
  computedGapSt,
  liveActive,
  onChange,
  onResetToAuto,
}) => {
  const isTts = mode === "tts";
  const isLive = mode === "live";

  return (
    <section className="panel rack-panel" aria-label="Input Diagnostics and Adaptive Parameter Rack">
      <div className="panel-header">
        <div className="panel-title">
          <Sliders size={16} />
          <span>{isTts ? "TTS Output Tone & Polish Rack" : "Input-Aware Parameter Rack"}</span>
          {selectedVoice && <span className="target-pill">Target: {selectedVoice.label}</span>}
          {!isTts && params.bypass && (
            <span className="bypass-pill">Previewing B · Original Input (FX paused in Player)</span>
          )}
        </div>
        <div className="rack-actions">
          <button type="button" className="btn-secondary btn-sm" onClick={onResetToAuto}>
            <RotateCcw size={14} />
            <span>{isTts ? "Reset Tone Defaults" : "Reset to Auto"}</span>
          </button>
        </div>
      </div>

      {/* Mode-aware Acoustics HUD */}
      <div className="diagnostics-hud" aria-label={isTts ? "TTS Output Voice Metrics" : "Detected Input and Output Voice Metrics"}>
        <div className="diag-title">
          <Activity size={14} />
          <span>
            {isTts
              ? "TTS Target & Synthesized Output"
              : isLive
              ? "Live Rolling Input → Output Calibration"
              : "Detected Input → Converted Output"}
          </span>
        </div>

        {isTts ? (
          <div className="diag-grid">
            <div className="diag-chip">
              <span className="diag-k">Target Persona</span>
              <span className="diag-v">{selectedVoice ? selectedVoice.label : "None selected"}</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Target Baseline F0</span>
              <span className="diag-v">{selectedVoice ? `${selectedVoice.median_f0_hz.toFixed(0)} Hz` : "—"}</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Synthesized F0</span>
              <span className="diag-v">
                {outputProfile && outputProfile.medianF0Hz > 40 ? `${outputProfile.medianF0Hz.toFixed(1)} Hz` : "Waiting for TTS"}
              </span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Output Class</span>
              <span className="diag-v">{outputProfile ? outputProfile.voiceClass : selectedVoice?.category || "—"}</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Pace</span>
              <span className="diag-v">
                {outputProfile && outputProfile.speakingRateSps > 0
                  ? `${outputProfile.speakingRateSps.toFixed(1)} syl/s`
                  : "—"}
              </span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">De-Esser / Polish</span>
              <span className="diag-v">{params.deEsserPct.toFixed(0)}% · {params.compressionPct.toFixed(0)}% comp</span>
            </div>
          </div>
        ) : inputProfile && inputProfile.medianF0Hz > 20 ? (
          <div className="diag-grid">
            <div className="diag-chip">
              <span className="diag-k">Input Voice</span>
              <span className="diag-v">
                {inputProfile.voiceClass} ({inputProfile.medianF0Hz.toFixed(0)} Hz)
              </span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Output Voice</span>
              <span className="diag-v">
                {outputProfile && outputProfile.medianF0Hz > 40
                  ? `${outputProfile.voiceClass} (${outputProfile.medianF0Hz.toFixed(0)} Hz)`
                  : selectedVoice
                  ? `Target ~${selectedVoice.median_f0_hz.toFixed(0)} Hz`
                  : "Awaiting output"}
              </span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Noise Floor</span>
              <span className="diag-v">{inputProfile.noiseFloorDb.toFixed(1)} dBFS</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Pace</span>
              <span className="diag-v">{inputProfile.speakingRateSps.toFixed(1)} syl/s</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Nasal (380 Hz)</span>
              <span className="diag-v">{inputProfile.nasalRatioDb.toFixed(1)} dB</span>
            </div>
            <div className="diag-chip">
              <span className="diag-k">Auto Pitch Gap</span>
              <span className="diag-v">
                {computedGapSt !== null ? `${computedGapSt >= 0 ? "+" : ""}${computedGapSt.toFixed(1)} st` : "—"}
              </span>
            </div>
          </div>
        ) : (
          <p className="muted-hint">
            {isLive
              ? "Speak into your microphone during Live Mic to calibrate input F0, noise gate, and output tracking every 1.5s."
              : "Load an audio clip to auto-analyze input pitch, noise floor, and cadence."}
          </p>
        )}
      </div>

      {/* Three-column adaptive rack */}
      <div className="rack-columns">
        <div className="rack-col">
          <h4>
            VOICE IDENTITY &amp; ALIGNMENT <span className="col-badge">{isTts ? "TTS + DSP" : "REC · LIVE"}</span>
          </h4>
          <label className={`checkbox-row ${isTts ? "slider-disabled" : ""}`}>
            <input
              type="checkbox"
              disabled={isTts}
              checked={params.vcAutoF0Adjust}
              onChange={(e) => onChange({ vcAutoF0Adjust: e.target.checked })}
            />
            <span>Neural Auto-F0 Target Match</span>
          </label>
          <SliderRow
            label="VC Pitch Offset"
            scopeBadge="REC · LIVE"
            value={params.vcSemiToneShift}
            min={-12}
            max={14}
            step={0.5}
            unit="st"
            disabled={isTts}
            onChange={(v) => onChange({ vcSemiToneShift: v })}
          />
          <SliderRow
            label="VC Cadence (Child/Pace)"
            scopeBadge="REC"
            value={params.vcLengthAdjust}
            min={0.8}
            max={1.25}
            step={0.01}
            unit="x"
            disabled={isTts || isLive}
            onChange={(v) => onChange({ vcLengthAdjust: v })}
          />
          <SliderRow
            label="Live Micro-Pitch Trim"
            scopeBadge="ALL DSP"
            value={params.finePitchSt}
            min={-3}
            max={3}
            step={0.1}
            unit="st"
            onChange={(v) => onChange({ finePitchSt: v })}
          />
          <SliderRow
            label="Live Formant Trim"
            scopeBadge="ALL DSP"
            value={params.fineFormantSt}
            min={-3}
            max={3}
            step={0.1}
            unit="st"
            onChange={(v) => onChange({ fineFormantSt: v })}
          />
          <SliderRow
            label="Clip / Playback Speed"
            scopeBadge="PLAYER"
            value={params.speedRate}
            min={0.75}
            max={1.35}
            step={0.01}
            unit="x"
            disabled={liveActive}
            onChange={(v) => onChange({ speedRate: v })}
          />
        </div>

        <div className="rack-col">
          <h4>
            HINDI, ENGLISH &amp; HINGLISH TONE <span className="col-badge">ALL MODES · LIVE DSP</span>
          </h4>
          <SliderRow
            label="Warmth (140 Hz)"
            value={params.warmthDb}
            min={-6}
            max={8}
            step={0.5}
            unit="dB"
            onChange={(v) => onChange({ warmthDb: v })}
          />
          <SliderRow
            label="Nasal Control (380 Hz)"
            value={params.nasalControlDb}
            min={-8}
            max={6}
            step={0.5}
            unit="dB"
            onChange={(v) => onChange({ nasalControlDb: v })}
          />
          <SliderRow
            label="Presence (3 kHz)"
            value={params.presenceDb}
            min={-6}
            max={8}
            step={0.5}
            unit="dB"
            onChange={(v) => onChange({ presenceDb: v })}
          />
          <SliderRow
            label="De-Esser (श/स/s)"
            value={params.deEsserPct}
            min={0}
            max={100}
            step={1}
            unit="%"
            onChange={(v) => onChange({ deEsserPct: v })}
          />
          <SliderRow
            label="Adaptive Noise Gate"
            scopeBadge={isTts ? "REC · LIVE" : undefined}
            value={params.noiseGateDb}
            min={-75}
            max={-25}
            step={1}
            unit="dB"
            disabled={isTts}
            onChange={(v) => onChange({ noiseGateDb: v })}
          />
          <SliderRow
            label="Rumble High-Pass"
            value={params.highPassHz}
            min={40}
            max={160}
            step={5}
            unit="Hz"
            onChange={(v) => onChange({ highPassHz: v })}
          />
        </div>

        <div className="rack-col">
          <h4>
            NATURAL POLISH &amp; DYNAMICS <span className="col-badge">ALL MODES · LIVE DSP</span>
          </h4>
          <SliderRow
            label="Broadcast Compression"
            value={params.compressionPct}
            min={0}
            max={100}
            step={1}
            unit="%"
            onChange={(v) => onChange({ compressionPct: v })}
          />
          <SliderRow
            label="Breathiness (Air)"
            value={params.breathinessPct}
            min={0}
            max={60}
            step={1}
            unit="%"
            onChange={(v) => onChange({ breathinessPct: v })}
          />
          <SliderRow
            label="Warmth Grit"
            value={params.gritPct}
            min={0}
            max={50}
            step={1}
            unit="%"
            onChange={(v) => onChange({ gritPct: v })}
          />
          <SliderRow
            label="Vocal Tremor"
            value={params.tremorPct}
            min={0}
            max={50}
            step={1}
            unit="%"
            onChange={(v) => onChange({ tremorPct: v })}
          />
          <SliderRow
            label="Studio Room Reverb"
            value={params.reverbPct}
            min={0}
            max={60}
            step={1}
            unit="%"
            onChange={(v) => onChange({ reverbPct: v })}
          />
          <SliderRow
            label="Creative Robot FX (Off=0%)"
            value={params.robotPct}
            min={0}
            max={100}
            step={1}
            unit="%"
            onChange={(v) => onChange({ robotPct: v })}
          />
        </div>
      </div>
    </section>
  );
};
