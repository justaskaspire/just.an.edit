import { useCallback, useEffect, useMemo, useState, type PointerEvent } from "react";

type Project = { id: string; title: string; updated_at?: string };
type Asset = {
  id: string; kind: "video" | "image" | "audio"; original_filename: string;
  size_bytes: number; duration_seconds?: number | null; width?: number | null; height?: number | null;
};
type Clip = {
  id: string; asset_id: string; timeline_start: number; source_in: number;
  source_out: number; playback_rate: number;
  audio_volume: number; audio_muted: boolean;
  audio_fade_in_seconds: number; audio_fade_out_seconds: number;
};
type Track = { id: string; name: string; kind: string; order: number; clips: Clip[] };
type TimelineTransition = { id: string; track_id: string; from_clip_id: string; to_clip_id: string; kind: string; duration_seconds: number };
type Caption = { id: string; text: string; start_seconds: number; end_seconds: number; position: "top" | "center" | "bottom"; font_size: number; text_color: string; background_color: string | null };
type Timeline = { frame_rate: number; duration_seconds: number; tracks: Track[]; transitions: TimelineTransition[]; captions: Caption[] };
type Workspace = { timeline: Timeline; media: Asset[] };
type AIPlanPreview = {
  plan: { intent: Record<string, unknown>; warnings?: string[] };
  ai_provider_used: string | null;
  ai_planning_requested: boolean;
  ai_planning_warnings: string[];
  visual_analysis: { overall_summary?: string; editing_opportunities?: string[] } | null;
  visual_analysis_requested: boolean;
  visual_analysis_warnings: string[];
  storyboards?: Array<{
    filename: string;
    motion_activity?: Array<{
      start_seconds: number;
      end_seconds: number;
      sample_count: number;
      mean_activity: number;
      peak_activity: number;
      level: "low" | "moderate" | "high";
    }>;
  }>;
  creative_decisions?: {
    pace: string;
    estimated_duration_seconds: number;
    decisions: Array<{
      asset_name: string;
      scene_index: number;
      source_in_seconds: number;
      source_out_seconds: number;
      timeline_start_seconds: number;
      duration_seconds: number;
      action: string;
      rationale: string;
      visual_score: number | null;
      diversity_score: number | null;
      suggested_role: "opening" | "development" | "transition" | "ending" | "unspecified";
      continuity_group: string | null;
      motion_activity_level: "low" | "moderate" | "high" | null;
      motion_sample_count: number | null;
    }>;
    transition_suggestions: Array<{
      from_asset_name: string;
      from_scene_index: number;
      to_asset_name: string;
      to_scene_index: number;
      kind: "cut" | "dissolve";
      duration_seconds: number;
      rationale: string;
      requires_overlap: boolean;
      renderer_supported: boolean;
    }>;
    audio_cut_suggestions: Array<{
      after_shot_index: number;
      current_cut_seconds: number;
      suggested_cut_seconds: number;
      marker_strength: number;
      offset_seconds: number;
      rationale: string;
    }>;
    warnings: Array<{ code: string; message: string }>;
    method_note: string;
  };
  saved: boolean;
  render_started: boolean;
};

const api = async (path: string, init: RequestInit = {}) => {
  const initData = window.Telegram?.WebApp?.initData ?? "";
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  headers.set("Authorization", `tma ${initData}`);
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try { const body = await response.json(); detail = body.detail || detail; } catch { /* non-JSON response */ }
    throw new Error(detail);
  }
  if (response.status === 204) return null;
  return response.json();
};

const snapToFrame = (seconds: number, frameRate: number) => {
  const fps = Number.isFinite(frameRate) && frameRate > 0 ? frameRate : 30;
  return Math.max(0, Math.round(seconds * fps) / fps);
};
const formatPreciseTime = (seconds: number, frameRate: number) => {
  const safe = Math.max(0, seconds || 0);
  const fps = Number.isFinite(frameRate) && frameRate > 0 ? frameRate : 30;
  const frames = Math.round((safe - Math.floor(safe)) * fps);
  return `${formatTime(safe)}.${frames.toString().padStart(2, "0")}f`;
};
const formatTime = (seconds: number) => {
  const safe = Math.max(0, seconds || 0);
  return `${Math.floor(safe / 60).toString().padStart(2, "0")}:${Math.floor(safe % 60).toString().padStart(2, "0")}`;
};
const formatSize = (bytes: number) => bytes < 1024 * 1024
  ? `${(bytes / 1024).toFixed(0)} KB`
  : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

export default function App() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [selectedAsset, setSelectedAsset] = useState("");
  const [selectedTrackId, setSelectedTrackId] = useState("");
  const [selectedClip, setSelectedClip] = useState<Clip | null>(null);
  const [selectedTransitionId, setSelectedTransitionId] = useState("");
  const [transitionFromId, setTransitionFromId] = useState("");
  const [transitionToId, setTransitionToId] = useState("");
  const [transitionDuration, setTransitionDuration] = useState("1");
  const [clipGesture, setClipGesture] = useState<{id:string;mode:"move"|"left"|"right";startX:number;laneWidth:number;startTimeline:number;sourceIn:number;sourceOut:number;draftTimeline:number;draftIn:number;draftOut:number}|null>(null);
  const [timelineZoom, setTimelineZoom] = useState(1);
  const [newTitle, setNewTitle] = useState("");
  const [trackName, setTrackName] = useState("Video 1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [aiInstruction, setAiInstruction] = useState("");
  const [aiConsent, setAiConsent] = useState(false);
  const [visualConsent, setVisualConsent] = useState(false);
  const [aiPreview, setAiPreview] = useState<AIPlanPreview | null>(null);

  const loadProjects = useCallback(async () => {
    const data = await api("/api/miniapp/projects");
    setProjects(data);
    if (!projectId && data.length) setProjectId(data[0].id);
  }, [projectId]);

  const loadWorkspace = useCallback(async (id: string) => {
    if (!id) { setWorkspace(null); return; }
    const data = await api(`/api/miniapp/projects/${id}/timeline`);
    setWorkspace(data);
    setSelectedClip(null);
    setSelectedTrackId((current) => data.timeline.tracks.some((track: Track) => track.id === current)
      ? current : (data.timeline.tracks[0]?.id ?? ""));
  }, []);

  useEffect(() => {
    window.Telegram?.WebApp?.ready();
    window.Telegram?.WebApp?.expand();
    loadProjects().catch((e: Error) => setError(e.message));
  }, [loadProjects]);

  useEffect(() => {
    if (projectId) loadWorkspace(projectId).catch((e: Error) => setError(e.message));
  }, [projectId, loadWorkspace]);

  const duration = Math.max(10, workspace?.timeline.duration_seconds ?? 0);
  const transitionClips = useMemo(() => workspace?.timeline.tracks
    .filter((track) => track.kind === "video")
    .flatMap((track) => track.clips.map((clip) => ({
      ...clip, trackName: track.name, assetName: workspace.media.find((asset) => asset.id === clip.asset_id)?.original_filename || "Clip"
    }))) ?? [], [workspace]);
  const transitionDetails = useMemo(() => (workspace?.timeline.transitions ?? []).map((transition) => {
    const track = workspace?.timeline.tracks.find((item) => item.id === transition.track_id);
    const from = track?.clips.find((clip) => clip.id === transition.from_clip_id);
    const to = track?.clips.find((clip) => clip.id === transition.to_clip_id);
    if (!track || !from || !to) return null;
    const start = Math.max(from.timeline_start, to.timeline_start);
    const end = Math.min(
      from.timeline_start + (from.source_out - from.source_in) / from.playback_rate,
      to.timeline_start + (to.source_out - to.source_in) / to.playback_rate
    );
    return { ...transition, trackId: track.id, start, end };
  }).filter((item): item is NonNullable<typeof item> => item !== null), [workspace]);
  const selectedTransition = transitionDetails.find((item) => item.id === selectedTransitionId) ?? null;
  const selectedAssetData = useMemo(
    () => workspace?.media.find((asset) => asset.id === selectedAsset),
    [workspace, selectedAsset]
  );

  const run = async (task: () => Promise<void>, success?: string) => {
    setBusy(true); setError(""); setNotice("");
    try { await task(); if (success) setNotice(success); }
    catch (e) { setError(e instanceof Error ? e.message : "Something went wrong"); }
    finally { setBusy(false); }
  };

  const requestAIPlan = () => run(async () => {
    if (!projectId) throw new Error("Choose a project first.");
    if (!aiInstruction.trim()) throw new Error("Describe the edit you want first.");
    if (!aiConsent && !visualConsent) throw new Error("Choose at least one AI data-sharing consent before continuing.");
    const result = await api(`/api/miniapp/projects/${projectId}/ai/plan`, {
      method: "POST",
      body: JSON.stringify({ instruction: aiInstruction.trim(), use_ai: aiConsent, analyze_visuals: visualConsent })
    });
    setAiPreview(result);
  }, "AI editing plan preview generated.");

  const createProject = () => run(async () => {
    if (!newTitle.trim()) throw new Error("Enter a project name first.");
    const created = await api("/api/miniapp/projects", {
      method: "POST", body: JSON.stringify({ title: newTitle.trim() })
    });
    setNewTitle("");
    await loadProjects();
    setProjectId(created.id);
  }, "Project created.");

  const addTrack = (kind: "video" | "image" | "audio") => run(async () => {
    if (!projectId) throw new Error("Choose a project first.");
    const name = trackName.trim() || (kind === "video" ? "Video track" : kind === "image" ? "Image track" : "Audio track");
    const created = await api(`/api/miniapp/projects/${projectId}/tracks`, {
      method: "POST", body: JSON.stringify({ name, kind })
    });
    await loadWorkspace(projectId);
    setSelectedTrackId(created.id);
  }, "Track added.");

  const addSelectedMedia = () => run(async () => {
    if (!workspace || !selectedAssetData) throw new Error("Select a media item first.");
    const selectedTrack = workspace.timeline.tracks.find((track) => track.id === selectedTrackId);
    const compatible = selectedTrack?.kind === selectedAssetData.kind
      ? selectedTrack
      : workspace.timeline.tracks.find((track) => track.kind === selectedAssetData.kind);
    if (!compatible) throw new Error(`Create a ${selectedAssetData.kind} track first.`);
    const sourceOut = selectedAssetData.duration_seconds ??
      (selectedAssetData.kind === "image" ? 5 : 0);
    if (sourceOut <= 0) throw new Error("This asset has no usable duration metadata yet.");
    await api(`/api/miniapp/projects/${projectId}/clips`, {
      method: "POST",
      body: JSON.stringify({
        asset_id: selectedAssetData.id, track_id: compatible.id,
        timeline_start: workspace.timeline.duration_seconds,
        source_in: 0, source_out: sourceOut, playback_rate: 1
      })
    });
    await loadWorkspace(projectId);
  }, "Clip added to timeline.");

  const updateSelectedClipAudio = (settings: Record<string, number | boolean>, success: string) => run(async () => {
    if (!selectedClip) return;
    await api(`/api/miniapp/projects/${projectId}/clips/${selectedClip.id}/audio`, {
      method: "PATCH", body: JSON.stringify(settings)
    });
    await loadWorkspace(projectId);
  }, success);

  const setSelectedClipVolume = () => {
    if (!selectedClip) return;
    const value = Number(prompt("Clip volume (0 = silent, 1 = original, 2 = double)", String(selectedClip.audio_volume ?? 1)));
    if (!Number.isFinite(value) || value < 0 || value > 2) {
      setError("Volume must be between 0 and 2.");
      return;
    }
    updateSelectedClipAudio({ audio_volume: value }, "Clip volume updated.");
  };

  const setSelectedClipFades = () => {
    if (!selectedClip) return;
    const fadeIn = Number(prompt("Fade-in duration (seconds)", String(selectedClip.audio_fade_in_seconds ?? 0)));
    const fadeOut = Number(prompt("Fade-out duration (seconds)", String(selectedClip.audio_fade_out_seconds ?? 0)));
    if (!Number.isFinite(fadeIn) || !Number.isFinite(fadeOut) || fadeIn < 0 || fadeOut < 0) {
      setError("Enter valid non-negative fade durations.");
      return;
    }
    updateSelectedClipAudio({
      audio_fade_in_seconds: fadeIn,
      audio_fade_out_seconds: fadeOut
    }, "Audio fades updated.");
  };

  const addCaption = () => run(async () => {
    if (!workspace) throw new Error("Open a project first.");
    const text = prompt("Caption text");
    if (!text?.trim()) return;
    const start = Number(prompt("Start time in seconds", "0"));
    const end = Number(prompt("End time in seconds", String(Math.min(3, workspace.timeline.duration_seconds))));
    const position = (prompt("Position: top, center, or bottom", "bottom") || "bottom").toLowerCase();
    if (!["top", "center", "bottom"].includes(position)) throw new Error("Position must be top, center, or bottom.");
    if (!Number.isFinite(start) || !Number.isFinite(end)) throw new Error("Enter valid caption times.");
    await api(`/api/miniapp/projects/${projectId}/captions`, {
      method: "POST",
      body: JSON.stringify({
        text: text.trim(),
        start_seconds: snapToFrame(start, workspace.timeline.frame_rate),
        end_seconds: snapToFrame(end, workspace.timeline.frame_rate),
        position,
        font_size: 28,
        text_color: "#FFFFFF",
        background_color: "#000000"
      })
    });
    await loadWorkspace(projectId);
  }, "Caption added to timeline.");

  const editCaption = (caption: Caption) => run(async () => {
    const text = prompt("Caption text", caption.text);
    if (text === null) return;
    const startValue = prompt("Start time in seconds", String(caption.start_seconds));
    const endValue = prompt("End time in seconds", String(caption.end_seconds));
    if (startValue === null || endValue === null) return;
    const start = Number(startValue);
    const end = Number(endValue);
    const position = (prompt("Position: top, center, or bottom", caption.position) || caption.position).toLowerCase();
    if (!["top", "center", "bottom"].includes(position)) throw new Error("Position must be top, center, or bottom.");
    if (!Number.isFinite(start) || !Number.isFinite(end)) throw new Error("Enter valid caption times.");
    await api(`/api/miniapp/projects/${projectId}/captions/${caption.id}`, {
      method: "PATCH",
      body: JSON.stringify({
        text: text.trim(),
        start_seconds: snapToFrame(start, workspace?.timeline.frame_rate ?? 30),
        end_seconds: snapToFrame(end, workspace?.timeline.frame_rate ?? 30),
        position
      })
    });
    await loadWorkspace(projectId);
  }, "Caption updated.");

  const deleteCaption = (captionId: string) => run(async () => {
    await api(`/api/miniapp/projects/${projectId}/captions/${captionId}`, { method: "DELETE" });
    await loadWorkspace(projectId);
  }, "Caption removed.");

  const removeSelectedClip = () => run(async () => {
    if (!selectedClip) return;
    await api(`/api/miniapp/projects/${projectId}/clips/${selectedClip.id}`, { method: "DELETE" });
    await loadWorkspace(projectId);
  }, "Clip removed.");

  const moveSelectedClip = (seconds: number) => run(async () => {
    if (!selectedClip) return;
    await api(`/api/miniapp/projects/${projectId}/clips/${selectedClip.id}/position`, {
      method: "PATCH", body: JSON.stringify({ timeline_start: snapToFrame(seconds, workspace?.timeline.frame_rate ?? 30) })
    });
    await loadWorkspace(projectId);
  }, "Clip position updated.");

  const splitSelectedClip = () => run(async () => {
    if (!selectedClip) return;
    const splitAt = snapToFrame(selectedClip.timeline_start +
      ((selectedClip.source_out - selectedClip.source_in) / selectedClip.playback_rate) / 2,
      workspace?.timeline.frame_rate ?? 30);
    await api(`/api/miniapp/projects/${projectId}/clips/${selectedClip.id}/split`, {
      method: "POST", body: JSON.stringify({ timeline_position: splitAt })
    });
    await loadWorkspace(projectId);
  }, "Clip split at its midpoint.");

  const createDissolve = () => run(async () => {
    if (!transitionFromId || !transitionToId) throw new Error("Choose both clips for the dissolve.");
    const seconds = Number(transitionDuration);
    if (!Number.isFinite(seconds) || seconds <= 0) throw new Error("Enter a transition duration greater than zero.");
    await api(`/api/miniapp/projects/${projectId}/transitions`, {
      method: "POST", body: JSON.stringify({ from_clip_id: transitionFromId, to_clip_id: transitionToId, kind: "dissolve", duration_seconds: seconds })
    });
    await loadWorkspace(projectId);
  }, "Dissolve transition added.");

  const removeSelectedTransition = () => run(async () => {
    if (!selectedTransition) return;
    await api(`/api/miniapp/projects/${projectId}/transitions/${selectedTransition.id}`, { method: "DELETE" });
    setSelectedTransitionId("");
    await loadWorkspace(projectId);
  }, "Transition removed.");

  const trimSelectedClip = () => run(async () => {
    if (!selectedClip) return;
    const sourceIn = Number(prompt("New source-in time (seconds)", String(selectedClip.source_in)));
    const sourceOut = Number(prompt("New source-out time (seconds)", String(selectedClip.source_out)));
    if (!Number.isFinite(sourceIn) || !Number.isFinite(sourceOut)) throw new Error("Enter valid times.");
    await api(`/api/miniapp/projects/${projectId}/clips/${selectedClip.id}/trim`, {
      method: "PATCH", body: JSON.stringify({ source_in: snapToFrame(sourceIn, workspace?.timeline.frame_rate ?? 30), source_out: snapToFrame(sourceOut, workspace?.timeline.frame_rate ?? 30) })
    });
    await loadWorkspace(projectId);
  }, "Clip trimmed.");

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand-mark">✳</div>
        <div><strong>just.an.edit</strong><span>Mobile editing studio</span></div>
        <div className="connection"><i /> PRIVATE</div>
      </header>

      <section className="project-panel">
        <div className="section-kicker">WORKSPACE</div>
        <div className="project-row">
          <select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="Choose project">
            <option value="">Choose a project</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
          </select>
          <button className="icon-button" onClick={() => loadProjects().catch((e: Error) => setError(e.message))} title="Refresh projects">↻</button>
        </div>
        <div className="create-row">
          <input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="New project name" maxLength={160} />
          <button className="primary-button" disabled={busy} onClick={createProject}>Create</button>
        </div>
      </section>

      {error && <div className="alert error">{error}</div>}
      {notice && <div className="alert success">{notice}</div>}

      {!projectId ? (
        <section className="empty-state"><div className="empty-icon">▧</div><h2>Your next edit starts here</h2><p>Create a project or select one to open its timeline.</p></section>
      ) : workspace ? (
        <>
          <section className="preview-card">
            <div className="preview-screen">
              <div className="play-symbol">▶</div>
              <span>PREVIEW</span>
              <small>Draft preview will appear here</small>
            </div>
            <div className="preview-meta"><div><b>{formatTime(workspace.timeline.duration_seconds)}</b><span>Timeline length</span></div><div><b>{workspace.timeline.frame_rate} fps</b><span>Frame rate</span></div><div><b>{workspace.media.length}</b><span>Media items</span></div></div>
          </section>

          <section className="panel ai-brain-panel">
            <div className="panel-heading">
              <div><div className="section-kicker">AI EDITING BRAIN</div><h2>Plan this edit</h2></div>
              <span className="count-pill">PREVIEW</span>
            </div>
            <p className="muted">Describe the result you want. Text planning and visual analysis have separate consent controls. Text planning is automatically routed to an eligible configured free provider; visual analysis uses OpenRouter only when separately enabled.</p>
            <textarea
              value={aiInstruction}
              onChange={(event) => setAiInstruction(event.target.value)}
              maxLength={4000}
              rows={3}
              placeholder="Example: Make a cinematic 30-second travel video, slow pace, soft transitions…"
              aria-label="AI editing instructions"
            />
            <label className="ai-consent">
              <input
                type="checkbox"
                checked={aiConsent}
                onChange={(event) => setAiConsent(event.target.checked)}
              />
              <span>I agree to send my instruction and basic technical media details (type, duration, dimensions and audio presence) to an eligible configured free text provider. Video files, photos, thumbnails and filenames are not sent for this text-planning request.</span>
            </label>
            <label className="ai-consent visual-consent">
              <input
                type="checkbox"
                checked={visualConsent}
                onChange={(event) => setVisualConsent(event.target.checked)}
              />
              <span>Optional visual analysis: I separately agree to send up to 6 small storyboard thumbnails and my instruction to OpenRouter using a free model. This sends image content outside this app. It stays off unless I check this box.</span>
            </label>
            <button className="wide-button" disabled={busy || (!aiConsent && !visualConsent) || !aiInstruction.trim()} onClick={requestAIPlan}>
              ✳ Generate AI editing plan
            </button>
            {aiPreview && (
              <div className="ai-preview-result">
                <b>Plan preview</b>
                <small>Text interpretation: {aiPreview.ai_provider_used || (aiPreview.ai_planning_requested ? "Local rule-based fallback" : "Local rule-based · no text provider used")}</small>
                <small>Visual analysis: {aiPreview.visual_analysis ? "OpenRouter" : aiPreview.visual_analysis_requested ? "Not completed · see warning below" : "Not requested"}</small>
                <pre>{JSON.stringify(aiPreview.plan.intent, null, 2)}</pre>
                {(aiPreview.ai_planning_warnings ?? []).map((warning, index) => <small className="muted" key={`text-${index}`}>{warning}</small>)}
                {aiPreview.visual_analysis && <div className="visual-preview"><b>Visual analysis</b><p>{aiPreview.visual_analysis.overall_summary || "Visual observations returned."}</p>{(aiPreview.visual_analysis.editing_opportunities ?? []).map((item, index) => <small key={index}>{item}</small>)}</div>}
                {aiPreview.storyboards?.some((item) => (item.motion_activity ?? []).length > 0) && <div className="subpanel">
                  <b>Local motion activity · measured locally</b>
                  <small>Frame-difference signal only. Camera movement, cuts, flicker, and compression noise can affect it; it does not identify actions or understand scene meaning.</small>
                  {(aiPreview.storyboards ?? []).flatMap((storyboard) => (storyboard.motion_activity ?? []).map((item, index) => (
                    <small key={`${storyboard.filename}-${index}`}>
                      {storyboard.filename} · {item.start_seconds.toFixed(1)}–{item.end_seconds.toFixed(1)}s · {item.level} activity · {item.sample_count} samples · mean {(item.mean_activity * 100).toFixed(1)}%
                    </small>
                  )))}
                </div>}
                {aiPreview.creative_decisions && <div className="visual-preview">
                  <b>Shot proposal · {aiPreview.creative_decisions.pace} pace</b>
                  <p>Estimated sequence: {aiPreview.creative_decisions.estimated_duration_seconds.toFixed(1)}s</p>
                  {aiPreview.creative_decisions.decisions.map((decision, index) => <small key={index}>
                    {decision.asset_name} · Scene {decision.scene_index} · {decision.action.replace(/_/g, " ")} · {decision.suggested_role} · {decision.continuity_group ? `visual group ${decision.continuity_group}` : "no continuity match"} · {decision.motion_activity_level ? `${decision.motion_activity_level} local activity (${decision.motion_sample_count} samples)` : "motion unscored"} · {decision.visual_score === null ? "unscored" : `visual score ${(decision.visual_score * 100).toFixed(0)}%`} · {decision.diversity_score === null ? "diversity unscored" : `descriptor diversity ${(decision.diversity_score * 100).toFixed(0)}%`} · source {decision.source_in_seconds.toFixed(1)}–{decision.source_out_seconds.toFixed(1)}s · timeline {decision.timeline_start_seconds.toFixed(1)}s · {decision.duration_seconds.toFixed(1)}s
                    <br />{decision.rationale}
                  </small>)}
                  {aiPreview.creative_decisions.transition_suggestions?.length > 0 && <div className="subpanel">
                    <b>Transition suggestions · preview only</b>
                    {aiPreview.creative_decisions.transition_suggestions.map((item, index) => <small key={index}>
                      Scene {item.from_scene_index} → Scene {item.to_scene_index}: {item.kind}
                      {item.kind === "dissolve" ? ` · ${item.duration_seconds.toFixed(2)}s · requires overlapping clips` : ""}
                      <br />{item.rationale}
                    </small>)}
                  </div>}
                  {aiPreview.creative_decisions.audio_cut_suggestions?.length > 0 && <div className="subpanel">
                    <b>Music timing suggestions · preview only</b>
                    <small>Energy-transient candidates, not confirmed beats. Soundtrack start is assumed to be 0s. No cuts were moved.</small>
                    {aiPreview.creative_decisions.audio_cut_suggestions.map((item) => <small key={item.after_shot_index}>
                      After shot {item.after_shot_index}: {item.current_cut_seconds.toFixed(2)}s → candidate {item.suggested_cut_seconds.toFixed(2)}s
                      · offset {item.offset_seconds.toFixed(2)}s
                      <br />{item.rationale}
                    </small>)}
                  </div>}
                  <small>{aiPreview.creative_decisions.method_note}</small>
                  {aiPreview.creative_decisions.warnings.map((warning, index) => <small className="muted" key={index}>{warning.message}</small>)}
                </div>}
                {(aiPreview.visual_analysis_warnings ?? []).map((warning, index) => <small className="muted" key={`visual-${index}`}>{warning}</small>)}
                <small>Preview only · Not saved · No render started</small>
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-heading"><div><div className="section-kicker">PROJECT ASSETS</div><h2>Media library</h2></div><span className="count-pill">{workspace.media.length}</span></div>
            {workspace.media.length === 0 ? <p className="muted">Send videos or photos to your Telegram bot first. They'll appear here when added to this project.</p> : (
              <div className="media-list">
                {workspace.media.map((asset) => (
                  <button key={asset.id} className={`media-item ${selectedAsset === asset.id ? "selected" : ""}`} onClick={() => setSelectedAsset(asset.id)}>
                    <span className={`media-icon ${asset.kind}`}>{asset.kind === "video" ? "▶" : asset.kind === "image" ? "▧" : "♫"}</span>
                    <span className="media-copy"><b>{asset.original_filename}</b><small>{asset.kind.toUpperCase()} · {formatSize(asset.size_bytes)}{asset.duration_seconds ? ` · ${formatTime(asset.duration_seconds)}` : ""}</small></span>
                    <span className="select-dot">{selectedAsset === asset.id ? "✓" : "+"}</span>
                  </button>
                ))}
              </div>
            )}
            <button className="wide-button" disabled={busy || !selectedAssetData} onClick={addSelectedMedia}>＋ Add selected media to timeline</button>
          </section>

          <section className="panel timeline-panel">
            <div className="panel-heading"><div><div className="section-kicker">EDITING</div><h2>Timeline</h2></div><span className="count-pill">{workspace.timeline.tracks.length} tracks</span></div>
            <p className="timeline-hint">Tap a track to target it, then add compatible media from the library.</p>
            <div className="timeline-zoom"><span>Timeline zoom</span><div><button onClick={() => setTimelineZoom((value) => Math.max(1, Number((value - 0.5).toFixed(1))))} disabled={timelineZoom <= 1}>−</button><b>{Math.round(timelineZoom * 100)}%</b><button onClick={() => setTimelineZoom((value) => Math.min(4, Number((value + 0.5).toFixed(1))))} disabled={timelineZoom >= 4}>＋</button><button onClick={() => setTimelineZoom(1)} disabled={timelineZoom === 1}>Reset</button></div></div>
            <div className="timeline-scroll">
              <div className="timeline-ruler" style={{ width: `${timelineZoom * 100}%` }}>{Array.from({ length: 5 }, (_, index) => <span key={index}>{formatTime(duration * index / 4)}</span>)}</div>
              {workspace.timeline.tracks.length === 0 ? <div className="timeline-empty">Add a video or image track to start arranging clips.</div> : (
              <div className="track-list" style={{ width: `${timelineZoom * 100}%` }}>
              {[...workspace.timeline.tracks].sort((a,b) => a.order-b.order).map((track) => (
                <div className={`track-row ${selectedTrackId === track.id ? "selected-track" : ""}`} key={track.id} onClick={() => setSelectedTrackId(track.id)}>
                  <div className="track-label"><b>{track.name}</b><small>{track.kind}</small></div>
                  <div className="track-lane">
                    {transitionDetails.filter((item) => item.trackId === track.id).map((transition) => (
                      <button
                        key={transition.id}
                        className={`transition-marker ${selectedTransitionId === transition.id ? "active" : ""}`}
                        style={{
                          left: `${transition.start / duration * 100}%`,
                          width: `${Math.max(2, (transition.end - transition.start) / duration * 100)}%`
                        }}
                        onClick={(event) => { event.stopPropagation(); setSelectedTransitionId(transition.id); setSelectedClip(null); setSelectedTrackId(track.id); }}
                        title={`Dissolve · ${transition.duration_seconds.toFixed(2)}s`}
                      >DISSOLVE</button>
                    ))}
                    {track.clips.map((clip) => {
                      const asset = workspace.media.find((item) => item.id === clip.asset_id);
                      const gesture = clipGesture?.id === clip.id ? clipGesture : null;
                      const clipStart = gesture?.draftTimeline ?? clip.timeline_start;
                      const clipIn = gesture?.draftIn ?? clip.source_in;
                      const clipOut = gesture?.draftOut ?? clip.source_out;
                      const left = clipStart / duration * 100;
                      const width = Math.max(2, ((clipOut-clipIn)/clip.playback_rate) / duration * 100);
                      const beginGesture = (event: PointerEvent<HTMLElement>, mode: "move"|"left"|"right") => {
                        event.preventDefault(); event.stopPropagation();
                        setSelectedClip(clip); setSelectedTrackId(track.id);
                        setClipGesture({id:clip.id,mode,startX:event.clientX,laneWidth:(event.currentTarget.closest(".track-lane") as HTMLElement)?.clientWidth || 1,startTimeline:clip.timeline_start,sourceIn:clip.source_in,sourceOut:clip.source_out,draftTimeline:clip.timeline_start,draftIn:clip.source_in,draftOut:clip.source_out});
                        (event.currentTarget.closest(".clip-block") as HTMLElement)?.setPointerCapture(event.pointerId);
                      };
                      return <button key={clip.id} className={`clip-block ${track.kind} ${selectedClip?.id === clip.id ? "active" : ""} ${gesture ? "dragging" : ""}`} style={{left:`${left}%`,width:`${Math.min(width,100-left)}%`}} onClick={() => {setSelectedClip(clip);setSelectedTrackId(track.id);}} onPointerDown={(event) => beginGesture(event,"move")} onPointerMove={(event) => {
                        if (!gesture) return;
                        const delta=(event.clientX-gesture.startX)/gesture.laneWidth*duration;
                        const rate=clip.playback_rate || 1;
                        if(gesture.mode==="move") setClipGesture(g=>g?{...g,draftTimeline:snapToFrame(g.startTimeline+delta,workspace.timeline.frame_rate)}:g);
                        if(gesture.mode==="left") {
                          const nextIn=snapToFrame(Math.max(0,Math.min(gesture.sourceOut-1/workspace.timeline.frame_rate,gesture.sourceIn+delta*rate)),workspace.timeline.frame_rate);
                          setClipGesture(g=>g?{...g,draftIn:nextIn,draftTimeline:snapToFrame(g.startTimeline+(nextIn-g.sourceIn)/rate,workspace.timeline.frame_rate)}:g);
                        }
                        if(gesture.mode==="right") {
                          const maxOut=asset?.duration_seconds ?? Number.POSITIVE_INFINITY;
                          const nextOut=snapToFrame(Math.max(gesture.sourceIn+1/workspace.timeline.frame_rate,Math.min(maxOut,gesture.sourceOut+delta*rate)),workspace.timeline.frame_rate);
                          setClipGesture(g=>g?{...g,draftOut:nextOut}:g);
                        }
                      }} onPointerUp={() => {
                        if(!gesture) return;
                        setClipGesture(null);
                        run(async()=>{
                          if(Math.abs(gesture.draftTimeline-gesture.startTimeline)>0.001) {
                            await api(`/api/miniapp/projects/${projectId}/clips/${clip.id}/position`,{method:"PATCH",body:JSON.stringify({timeline_start:gesture.draftTimeline})});
                          }
                          if(gesture.mode!=="move" && (Math.abs(gesture.draftIn-gesture.sourceIn)>0.001 || Math.abs(gesture.draftOut-gesture.sourceOut)>0.001)) {
                            await api(`/api/miniapp/projects/${projectId}/clips/${clip.id}/trim`,{method:"PATCH",body:JSON.stringify({source_in:gesture.draftIn,source_out:gesture.draftOut})});
                          }
                          await loadWorkspace(projectId);
                        },"Timeline clip updated.");
                      }} onPointerCancel={()=>setClipGesture(null)} title={asset?.original_filename || "Timeline clip"}>
                        <span className="clip-handle left" onPointerDown={(event)=>beginGesture(event,"left")} />
                        <span className="clip-title">{asset?.original_filename || "Clip"}</span>
                        <span className="clip-handle right" onPointerDown={(event)=>beginGesture(event,"right")} />
                      </button>;
                    })}
                  </div>
                </div>
              ))}
            </div>
            )}
            </div>
            {selectedTrackId && <div className="selected-track-note">Target track: {workspace.timeline.tracks.find((track) => track.id === selectedTrackId)?.name || "None"}</div>}
            <div className="track-tools">
              <input value={trackName} onChange={(e) => setTrackName(e.target.value)} aria-label="Track name" />
              <button onClick={() => addTrack("video")} disabled={busy}>＋ Video</button>
              <button onClick={() => addTrack("image")} disabled={busy}>＋ Image</button>
              <button onClick={() => addTrack("audio")} disabled={busy}>＋ Audio</button>
            </div>
            <div className="transition-panel caption-panel">
              <div><b>Timed captions</b><small>Burned into the rendered video. Use seconds on the project timeline.</small></div>
              <button className="wide-button" onClick={addCaption} disabled={busy || workspace.timeline.duration_seconds <= 0}>＋ Add caption</button>
              {(workspace.timeline.captions ?? []).length === 0
                ? <small className="muted">No captions yet.</small>
                : <div className="caption-list">{workspace.timeline.captions.map((caption) => (
                    <div className="caption-row" key={caption.id}>
                      <div><b>{caption.text}</b><small>{caption.start_seconds.toFixed(2)}s → {caption.end_seconds.toFixed(2)}s · {caption.position}</small></div>
                      <div className="caption-actions">
                        <button onClick={() => editCaption(caption)} disabled={busy}>Edit</button>
                        <button className="danger-button" onClick={() => deleteCaption(caption.id)} disabled={busy}>Delete</button>
                      </div>
                    </div>
                  ))}</div>}
            </div>
            <div className="transition-panel">
              <div><b>Clip transition</b><small>Only dissolve is currently supported by the renderer. Choose two overlapping clips on the same video track.</small></div>
              <label>Outgoing clip
                <select value={transitionFromId} onChange={(event) => setTransitionFromId(event.target.value)}>
                  <option value="">Choose first clip</option>
                  {transitionClips.map((clip) => <option key={clip.id} value={clip.id}>{clip.trackName} · {clip.assetName}</option>)}
                </select>
              </label>
              <label>Incoming clip
                <select value={transitionToId} onChange={(event) => setTransitionToId(event.target.value)}>
                  <option value="">Choose second clip</option>
                  {transitionClips.map((clip) => <option key={clip.id} value={clip.id}>{clip.trackName} · {clip.assetName}</option>)}
                </select>
              </label>
              <label>Duration (seconds)
                <input type="number" min="0.01" max="10" step="0.1" value={transitionDuration} onChange={(event) => setTransitionDuration(event.target.value)} />
              </label>
              <button className="wide-button" disabled={busy || transitionClips.length < 2} onClick={createDissolve}>＋ Add dissolve transition</button>
            </div>
            {selectedTransition && <div className="clip-inspector transition-inspector">
              <div><b>Selected transition</b><small>Dissolve · {selectedTransition.duration_seconds.toFixed(2)} seconds</small><small>Overlap: {formatPreciseTime(selectedTransition.start, workspace.timeline.frame_rate)} → {formatPreciseTime(selectedTransition.end, workspace.timeline.frame_rate)}</small></div>
              <div className="inspector-actions"><button className="danger-button" onClick={removeSelectedTransition} disabled={busy}>Delete transition</button></div>
            </div>}
            {selectedClip && (() => {
              const selectedTrack = workspace.timeline.tracks.find((track) => track.clips.some((clip) => clip.id === selectedClip.id));
              const selectedMedia = workspace.media.find((asset) => asset.id === selectedClip.asset_id);
              const hasAudioSource = selectedTrack?.kind === "audio" || (selectedTrack?.kind === "video" && selectedMedia?.kind === "video");
              return <div className="clip-inspector">
              <div><b>Selected clip</b><small>{workspace.media.find((a) => a.id === selectedClip.asset_id)?.original_filename}</small><small>Timeline: {formatPreciseTime(selectedClip.timeline_start, workspace.timeline.frame_rate)} → {formatPreciseTime(selectedClip.timeline_start + (selectedClip.source_out - selectedClip.source_in) / selectedClip.playback_rate, workspace.timeline.frame_rate)}</small><small>Source: {formatPreciseTime(selectedClip.source_in, workspace.timeline.frame_rate)} → {formatPreciseTime(selectedClip.source_out, workspace.timeline.frame_rate)} · {workspace.timeline.frame_rate} fps</small></div>
              <div className="inspector-actions">
                <button onClick={() => moveSelectedClip(Math.max(0, selectedClip.timeline_start - 1))} disabled={busy}>−1s</button>
                <button onClick={() => moveSelectedClip(selectedClip.timeline_start + 1)} disabled={busy}>＋1s</button>
                <button onClick={splitSelectedClip} disabled={busy}>Split</button>
                <button onClick={trimSelectedClip} disabled={busy}>Trim</button>
                <button className="danger-button" onClick={removeSelectedClip} disabled={busy}>Delete</button>
              </div>
              {hasAudioSource && <div className="inspector-actions audio-actions">
                <button onClick={() => updateSelectedClipAudio({ audio_muted: !selectedClip.audio_muted }, selectedClip.audio_muted ? "Clip audio unmuted." : "Clip audio muted.")} disabled={busy}>{selectedClip.audio_muted ? "Unmute audio" : "Mute audio"}</button>
                <button onClick={setSelectedClipVolume} disabled={busy}>Volume: {(selectedClip.audio_volume ?? 1).toFixed(2)}×</button>
                <button onClick={setSelectedClipFades} disabled={busy}>Set fades</button>
                <small>Fade in: {(selectedClip.audio_fade_in_seconds ?? 0).toFixed(2)}s · Fade out: {(selectedClip.audio_fade_out_seconds ?? 0).toFixed(2)}s</small>
              </div>}
            </div>;
            })()}
          </section>
        </>
      ) : <div className="loading-state">Opening project…</div>}

      <footer><span>just.an.edit</span><span>Phase 6 · Audio & captions</span></footer>
      {busy && <div className="busy-indicator">Saving changes…</div>}
    </main>
  );
}