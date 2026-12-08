import React, { useState } from "react";
import { Bookmark, FolderPlus, Mic2, Trash2, UserCheck } from "lucide-react";
import type { SavedPreset, VoiceCategory, VoicePersona } from "../types";

interface VoiceBankPanelProps {
  voices: VoicePersona[];
  selectedVoiceId: string;
  onSelectVoice: (voice: VoicePersona) => void;
  onImportVoice: (sourcePath: string, label: string, category: VoiceCategory) => Promise<void>;
  onPickAudioFile: () => Promise<string | null>;
  presets: SavedPreset[];
  onSavePreset: (name: string) => void;
  onLoadPreset: (preset: SavedPreset) => void;
  onDeletePreset: (id: string) => void;
}

export const VoiceBankPanel: React.FC<VoiceBankPanelProps> = ({
  voices,
  selectedVoiceId,
  onSelectVoice,
  onImportVoice,
  onPickAudioFile,
  presets,
  onSavePreset,
  onLoadPreset,
  onDeletePreset,
}) => {
  const [filter, setFilter] = useState<"all" | VoiceCategory>("all");
  const [showImport, setShowImport] = useState(false);
  const [importPath, setImportPath] = useState("");
  const [importLabel, setImportLabel] = useState("");
  const [importCategory, setImportCategory] = useState<VoiceCategory>("male");
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState("");
  const [presetName, setPresetName] = useState("");

  const filtered = filter === "all" ? voices : voices.filter((v) => v.category === filter);

  const handleBrowseImport = async () => {
    const picked = await onPickAudioFile();
    if (picked) {
      setImportPath(picked);
      if (!importLabel) {
        const base = picked.split(/[\\/]/).pop()?.replace(/\.[^.]+$/, "") || "Custom Voice";
        setImportLabel(base);
      }
    }
  };

  const handleImportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importPath.trim() || !importLabel.trim()) return;
    setImporting(true);
    setImportError("");
    try {
      await onImportVoice(importPath.trim(), importLabel.trim(), importCategory);
      setShowImport(false);
      setImportPath("");
      setImportLabel("");
    } catch (err) {
      setImportError(err instanceof Error ? err.message : "Failed to import voice clip");
    } finally {
      setImporting(false);
    }
  };

  return (
    <aside className="panel voice-bank-panel" aria-label="Voice Bank and Presets">
      <div className="panel-header">
        <div className="panel-title">
          <Mic2 size={16} />
          <span>Voice Bank</span>
        </div>
        <button
          type="button"
          className="btn-secondary btn-sm"
          onClick={() => setShowImport((s) => !s)}
          title="Import 5–30s target reference clip"
        >
          <FolderPlus size={14} />
          <span>Import</span>
        </button>
      </div>

      {showImport && (
        <form className="import-box" onSubmit={handleImportSubmit}>
          <div className="import-row">
            <input
              type="text"
              placeholder="Reference WAV/MP3 path (5–30s)"
              value={importPath}
              onChange={(e) => setImportPath(e.target.value)}
              aria-label="Import clip path"
            />
            <button type="button" className="btn-secondary btn-sm" onClick={handleBrowseImport}>
              Browse
            </button>
          </div>
          <div className="import-row">
            <input
              type="text"
              placeholder="Persona name (e.g. Studio Narrator)"
              value={importLabel}
              onChange={(e) => setImportLabel(e.target.value)}
              aria-label="Persona name"
            />
            <select
              value={importCategory}
              onChange={(e) => setImportCategory(e.target.value as VoiceCategory)}
              aria-label="Persona category"
            >
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="child">Child</option>
            </select>
          </div>
          {importError && <div className="error-text">{importError}</div>}
          <div className="import-actions">
            <button type="submit" className="btn-primary btn-sm" disabled={importing}>
              {importing ? "Analyzing..." : "Add to Voice Bank"}
            </button>
          </div>
        </form>
      )}

      <div className="category-tabs" role="tablist" aria-label="Voice Category Filter">
        {(["all", "female", "male", "child"] as const).map((cat) => (
          <button
            key={cat}
            type="button"
            role="tab"
            aria-selected={filter === cat}
            className={`tab-pill ${filter === cat ? "active" : ""}`}
            onClick={() => setFilter(cat)}
          >
            {cat === "all" ? `All (${voices.length})` : `${cat[0].toUpperCase()}${cat.slice(1)}`}
          </button>
        ))}
      </div>

      <div className="voice-list">
        {filtered.map((voice) => {
          const active = voice.id === selectedVoiceId;
          return (
            <button
              key={voice.id}
              type="button"
              className={`voice-card ${active ? "selected" : ""}`}
              onClick={() => onSelectVoice(voice)}
            >
              <div className="voice-card-main">
                <span className="voice-name">{voice.label}</span>
                <div className="voice-badges">
                  {!voice.builtin && <span className="badge badge-custom">custom</span>}
                  <span className={`badge badge-${voice.category}`}>{voice.category}</span>
                </div>
              </div>
              <div className="voice-card-meta">
                <span>F0 ~{Math.round(voice.median_f0_hz)} Hz</span>
                <span>{voice.duration_s.toFixed(1)}s</span>
                {active && <UserCheck size={13} className="active-check" />}
              </div>
            </button>
          );
        })}
        {filtered.length === 0 && <p className="muted-hint">No voices in this category yet.</p>}
      </div>

      <div className="presets-section">
        <div className="panel-subtitle">
          <Bookmark size={14} />
          <span>Saved Presets</span>
        </div>
        <div className="preset-save-row">
          <input
            type="text"
            placeholder="Save current target + rack..."
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
            aria-label="New preset name"
          />
          <button
            type="button"
            className="btn-secondary btn-sm"
            onClick={() => {
              if (presetName.trim()) {
                onSavePreset(presetName.trim());
                setPresetName("");
              }
            }}
          >
            Save
          </button>
        </div>
        <div className="preset-list">
          {presets.map((preset) => (
            <div key={preset.id} className="preset-item">
              <button type="button" className="preset-load-btn" onClick={() => onLoadPreset(preset)}>
                {preset.name}
              </button>
              <button
                type="button"
                className="icon-btn"
                aria-label={`Delete preset ${preset.name}`}
                onClick={() => onDeletePreset(preset.id)}
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
};
