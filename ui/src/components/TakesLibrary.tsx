import React, { useState } from "react";
import { Archive, Play, PlusCircle, Trash2 } from "lucide-react";
import type { StudioMode, TakeRecord, VoiceCategory } from "../types";

interface TakesLibraryProps {
  takes: TakeRecord[];
  activeTakeId: string | null;
  onLoadTake: (take: TakeRecord) => void;
  onDeleteTake: (takeId: string) => void;
  onPromoteTake: (take: TakeRecord, category: VoiceCategory) => Promise<void>;
}

export const TakesLibrary: React.FC<TakesLibraryProps> = ({
  takes,
  activeTakeId,
  onLoadTake,
  onDeleteTake,
  onPromoteTake,
}) => {
  const [filter, setFilter] = useState<"all" | StudioMode>("all");
  const [promoteCat, setPromoteCat] = useState<VoiceCategory>("female");
  const [promotingId, setPromotingId] = useState<string | null>(null);

  const visible = filter === "all" ? takes : takes.filter((t) => t.mode === filter);

  return (
    <section className="panel takes-panel" aria-label="In-App Takes Library">
      <div className="panel-header">
        <div className="panel-title">
          <Archive size={16} />
          <span>Saved Takes Library (In-App Storage)</span>
        </div>
        <div className="takes-filter-group">
          {(["all", "live", "recorded", "tts"] as const).map((k) => (
            <button
              key={k}
              type="button"
              className={`cat-btn ${filter === k ? "active" : ""}`}
              onClick={() => setFilter(k)}
            >
              {k === "all" ? `All (${takes.length})` : k === "live" ? "Live Mic" : k === "recorded" ? "Recorded" : "TTS"}
            </button>
          ))}
        </div>
      </div>

      {visible.length === 0 ? (
        <p className="muted-hint">
          Live recordings (ip + op), Converted clips, and TTS outputs auto-save instantly here for A/B playback, export, or promotion into your Voice Bank.
        </p>
      ) : (
        <div className="takes-list">
          {visible.map((t) => {
            const isSelected = activeTakeId === t.id;
            const modeTag = t.mode === "live" ? "LIVE" : t.mode === "tts" ? "TTS" : "REC";
            return (
              <div key={t.id} className={`take-row ${isSelected ? "selected" : ""}`}>
                <div className="take-main" onClick={() => onLoadTake(t)} role="button" tabIndex={0}>
                  <div className="take-head">
                    <span className={`mode-badge mode-${t.mode}`}>{modeTag}</span>
                    <strong className="take-title">{t.title}</strong>
                    {t.input_wav_path ? (
                      <span className="pair-tag">ip + op</span>
                    ) : (
                      <span className="pair-tag">op</span>
                    )}
                  </div>
                  <div className="take-sub">
                    <span>{t.duration_s.toFixed(1)}s</span>
                    <span>Target: {t.target_label || t.target_voice_id}</span>
                    {t.input_f0_hz > 0 && t.output_f0_hz > 0 ? (
                      <span>{t.input_f0_hz.toFixed(0)} → {t.output_f0_hz.toFixed(0)} Hz</span>
                    ) : t.output_f0_hz > 0 ? (
                      <span>{t.output_f0_hz.toFixed(0)} Hz</span>
                    ) : null}
                  </div>
                </div>

                <div className="take-actions">
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    title="Load into Player"
                    onClick={() => onLoadTake(t)}
                  >
                    <Play size={13} />
                    <span>Load</span>
                  </button>

                  {t.duration_s >= 3.0 && (
                    <div className="promote-inline">
                      <select
                        aria-label={`Category for ${t.title}`}
                        value={promoteCat}
                        onChange={(e) => setPromoteCat(e.target.value as VoiceCategory)}
                      >
                        <option value="female">Female</option>
                        <option value="male">Male</option>
                        <option value="child">Child</option>
                      </select>
                      <button
                        type="button"
                        className="btn-ghost btn-sm"
                        disabled={promotingId === t.id}
                        title="Promote output take into reusable Voice Bank"
                        onClick={async () => {
                          setPromotingId(t.id);
                          try {
                            await onPromoteTake(t, promoteCat);
                          } finally {
                            setPromotingId(null);
                          }
                        }}
                      >
                        <PlusCircle size={13} />
                        <span>{promotingId === t.id ? "..." : "+ Voice"}</span>
                      </button>
                    </div>
                  )}

                  <button
                    type="button"
                    className="icon-btn danger"
                    title="Delete take permanently from app storage"
                    aria-label={`Delete ${t.title}`}
                    onClick={() => onDeleteTake(t.id)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
