import React from "react";
import { Download, Pause, Play, Repeat, RotateCcw, RotateCw, ArrowLeftRight } from "lucide-react";
import type { StudioMode } from "../types";

interface AudioPlayerBarProps {
  mode: StudioMode;
  hasClip: boolean;
  hasInputTrack: boolean;
  playing: boolean;
  positionS: number;
  durationS: number;
  bypassDry: boolean;
  loopEnabled: boolean;
  loopStartS: number;
  loopEndS: number;
  activeLabel?: string;
  onTogglePlay: () => void;
  onSeek: (seekS: number) => void;
  onSelectCompare: (dry: boolean) => void;
  onToggleLoop: () => void;
  onLoopRangeChange: (startS: number, endS: number) => void;
  onExportOutput: (format: "wav" | "mp3") => void;
  onExportInput: (format: "wav" | "mp3") => void;
}

function formatTime(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0));
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export const AudioPlayerBar: React.FC<AudioPlayerBarProps> = ({
  mode,
  hasClip,
  hasInputTrack,
  playing,
  positionS,
  durationS,
  bypassDry,
  loopEnabled,
  loopStartS,
  loopEndS,
  activeLabel,
  onTogglePlay,
  onSeek,
  onSelectCompare,
  onToggleLoop,
  onLoopRangeChange,
  onExportOutput,
  onExportInput,
}) => {
  const safeDur = Math.max(durationS || 0, 0);
  const clampedPos = Math.min(safeDur, Math.max(0, positionS || 0));

  return (
    <div className="player-bar" aria-label="Unified Audio Player and A/B Compare">
      <div className="player-bar-top">
        <div className="player-compare-group">
          {mode !== "tts" && hasInputTrack ? (
            <div className="ab-segmented" role="group" aria-label="A/B Compare Track">
              <span className="ab-prefix">
                <ArrowLeftRight size={12} />
                Compare:
              </span>
              <button
                type="button"
                className={`ab-seg-btn ${!bypassDry ? "active-out" : ""}`}
                disabled={!hasClip}
                onClick={() => onSelectCompare(false)}
              >
                A · Output (Converted + FX)
              </button>
              <button
                type="button"
                className={`ab-seg-btn ${bypassDry ? "active-dry" : ""}`}
                disabled={!hasClip}
                onClick={() => onSelectCompare(true)}
              >
                B · Input (Original Dry)
              </button>
            </div>
          ) : (
            <span className="player-track-tag">
              {activeLabel || (mode === "tts" ? "TTS Output Preview" : "No take loaded")}
            </span>
          )}
        </div>

        <div className="player-transport-center">
          <button
            type="button"
            className="btn-icon-step"
            title="Back 5 seconds"
            disabled={!hasClip}
            onClick={() => onSeek(Math.max(0, clampedPos - 5))}
          >
            <RotateCcw size={14} />
            <span>5s</span>
          </button>

          <button
            type="button"
            className="btn-play-main"
            title={playing ? "Pause" : "Play"}
            aria-label={playing ? "Pause" : "Play"}
            disabled={!hasClip}
            onClick={onTogglePlay}
          >
            {playing ? <Pause size={18} /> : <Play size={18} />}
          </button>

          <button
            type="button"
            className="btn-icon-step"
            title="Forward 5 seconds"
            disabled={!hasClip}
            onClick={() => onSeek(Math.min(safeDur, clampedPos + 5))}
          >
            <span>5s</span>
            <RotateCw size={14} />
          </button>
        </div>

        <div className="player-export-group">
          <button
            type="button"
            className={`btn-toggle btn-sm ${loopEnabled ? "active" : ""}`}
            disabled={!hasClip}
            onClick={onToggleLoop}
          >
            <Repeat size={13} />
            <span>Loop</span>
          </button>

          <button
            type="button"
            className="btn-secondary btn-sm"
            disabled={!hasClip}
            title="Always exports Converted + Tone FX audio"
            onClick={() => onExportOutput("mp3")}
          >
            <Download size={13} />
            <span>Output MP3</span>
          </button>

          <button
            type="button"
            className="btn-secondary btn-sm"
            disabled={!hasClip}
            title="Always exports Converted + Tone FX WAV"
            onClick={() => onExportOutput("wav")}
          >
            <Download size={13} />
            <span>Output WAV</span>
          </button>

          {mode !== "tts" && hasInputTrack && (
            <button
              type="button"
              className="btn-ghost btn-sm"
              disabled={!hasClip}
              title="Export raw original input (dry mic/clip)"
              onClick={() => onExportInput("wav")}
            >
              <Download size={13} />
              <span>Input WAV</span>
            </button>
          )}
        </div>
      </div>

      <div className="player-timeline-row">
        <span className="player-time" aria-label="Current Position">
          {formatTime(clampedPos)}
        </span>
        <input
          type="range"
          className="player-scrubber"
          aria-label="Seek timeline"
          min={0}
          max={Math.max(safeDur, 0.01)}
          step={0.02}
          value={clampedPos}
          disabled={!hasClip || safeDur <= 0}
          onChange={(e) => onSeek(parseFloat(e.target.value) || 0)}
        />
        <span className="player-time" aria-label="Total Duration">
          {formatTime(safeDur)}
        </span>
      </div>

      {loopEnabled && safeDur > 0 && (
        <div className="player-loop-row">
          <span>Loop Region:</span>
          <label>
            Start (s)
            <input
              type="number"
              step={0.1}
              min={0}
              max={safeDur}
              value={Number(loopStartS.toFixed(1))}
              onChange={(e) => onLoopRangeChange(parseFloat(e.target.value) || 0, loopEndS)}
            />
          </label>
          <label>
            End (s)
            <input
              type="number"
              step={0.1}
              min={0}
              max={safeDur}
              value={Number(loopEndS.toFixed(1))}
              onChange={(e) => onLoopRangeChange(loopStartS, parseFloat(e.target.value) || safeDur)}
            />
          </label>
        </div>
      )}
    </div>
  );
};
