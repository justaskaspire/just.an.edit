# just.an.edit

> **Product vision:** See [AUTONOMOUS_EDITOR_MASTER_VISION.md](AUTONOMOUS_EDITOR_MASTER_VISION.md) for the confirmed target behavior, architecture, strict-free AI policy, acceptance criteria, and implementation roadmap. The vision is a target specification, not a claim that all capabilities are implemented.

**just.an.edit is an autonomous AI video-editing agent**, controlled primarily through Telegram. The user uploads multiple videos (typically 5–10), optionally supplies background music, and describes the desired result. The agent analyzes the actual footage and audio, makes the creative decisions, builds the complete timeline, edits, renders, inspects the result, improves it when worthwhile, and delivers a finished video. The user should not have to manually arrange tracks, cuts, transitions, music, or effects.

The product is **Telegram-only, conversation-first, and autonomous**. There is no browser editor or manual timeline UI. The user gives instructions and receives finished edits entirely in Telegram.

## Product principles

- **Autonomy by default:** the agent makes all routine creative and technical editing decisions; manual timeline construction is never required.
- **Unspecified does not mean omitted:** when the user does not mention music, sound effects, transitions, captions, pacing, clip order, color, or framing, the agent decides what best serves the brief and adds it when appropriate.
- **Director, not button-pusher:** understand the footage and the user's intention, then create a coherent edit independently.
- **User instructions take priority:** explicit constraints and corrections override the agent's inferred choices.
- **Inspect and improve:** examine the actual rendered video and make bounded improvements before delivery.
- **Free-only operation:** no paid AI APIs, credits, subscriptions, trials, or surprise charges. Optional music and sound sources must be genuinely free and suitable for the intended use.
- **No separate editor UI:** all user interaction happens in Telegram; the backend handles planning, timeline construction, and rendering.
- **Preserve originals and versions:** never destroy source media or previous completed edits.

## Intended workflow

1. Upload multiple videos (typically 5–10) and optionally provide background music or other audio.
2. The agent validates and inspects the media, then waits for the user's creative instruction.
3. The user describes the desired result in natural language.
4. The Director Brain coordinates real visual, audio, and story analysis and independently chooses the creative approach.
5. The agent decides whether music, sound effects, transitions, captions, color treatment, reframing, and other techniques would improve the edit—even when the user did not explicitly mention them.
6. The agent creates and validates the complete multitrack timeline automatically; the user does not manually add tracks, clips, cuts, or transitions.
7. The renderer executes the edit. The agent inspects the actual rendered output, fixes worthwhile issues, and rerenders within bounded resource limits.
8. The agent delivers the finished video in Telegram when current platform limits allow it. The user can request changes or alternate versions conversationally.

**Autonomy rule:** Missing detail is a creative decision for the agent, not a reason to stop, ask a checklist of questions, or silently omit a useful element. Ask only when a genuine ambiguity could materially change the user's intended meaning or violate an important constraint. If a genuinely free asset or capability is unavailable, disclose that limitation and continue with the best feasible alternative.

## Planned experience

- Telegram bot for chat-based editing and project actions.
- Telegram chat commands and natural-language instructions for all project, editing, and delivery interactions.
- Simple, advanced, and professional editing controls.
- Multiple projects, folders, duplication, autosave, recovery, and revision history.
- User-controlled retention of original media and final videos; automatic cleanup of temporary render files.

## Technical direction

- **Python** for backend and bot application logic.
- **FFmpeg** as the primary media processing and rendering engine.
- A structured, editable timeline as the shared source of truth between the AI planner, project storage, and renderer.
- Modular, optional AI providers; no provider or paid API has been selected as mandatory.
- Resource monitoring, job cancellation, recovery, output validation, and safe cleanup.

This is the intended architecture, not a claim that these components have already been implemented. Hosting limits, Telegram upload constraints, and supported render profiles must be verified before they are finalized.

## Development roadmap & progress

**Phase 6 — Audio & Captions: implementation complete**  
**Overall progress: Phases 1–7 have implementation milestones complete across their respective feature branches; Phases 8–10 remain. Feature branches are not merged.**

| # | Phase | What it covers | Status |
|---|---|---|---|
| 1 | Foundation | Project structure, configuration, dependencies, shared data models, and application entry points. | ✅ Complete — implementation and GitHub Actions tests passed |
| 2 | Telegram Integration | Private bot, owner authentication, media intake, and instruction handling. | ✅ Complete — deployed on Fadehost; live /start response verified |
| 3 | Project Manager | Projects, media assets, folders, autosave, recovery, duplication, and revisions. | ✅ Complete — implementation and 59 tests passed |
| 4 | Editing Engine | Core FFmpeg operations and a reliable first end-to-end render. | ✅ Complete — FFmpeg, FFprobe, and libx264 verified on Fadehost; user confirmed single-clip and two-clip renders; CI passed |
| 5 | Timeline System | Multitrack timeline, clip editing, supported transitions, and rendering. | ✅ Complete — timeline models and operations, video/image compositing, constrained dissolves, Telegram timeline commands; GitHub Actions passed |
| 6 | Audio & Captions | Original audio, music/sound-effect tracks, mixing, timed captions, and synchronization. | ✅ Complete — source audio controls, dedicated audio tracks, volume/mute/fades, timeline-aligned mixing, styled ASS captions, FFmpeg integration coverage; CI run `51165709045` passed 107 Python tests. Fadehost ASS/libass and live Phase 6 render compatibility remain unverified. |
| 7 | AI Editing Brain | Instruction interpretation, scene analysis, visual sampling, shot selection, executable timeline generation, render and delivery. | 🟡 Director integration in progress on `feature/director-brain-execution`; latest branch CI run `51297643286` passed 333 tests. Live Fadehost verification remains pending. |
| 8 | Creative Controls | Conversational and professional controls, approval, revisions, and hybrid decisions. | ⚪ Not started |
| 9 | Advanced Editing | Effects, color grading, keyframes, and richer creative tools. | ⚪ Not started |
| 10 | Optimization & Release | Render reuse, resource monitoring, quality checks, recovery, security, testing, and release readiness. | ⚪ Not started |

### Phase 3 implementation notes

The project manager provides SQLite-backed projects, folders, media metadata, timelines, and revision history. Filesystem media storage uses generated storage keys, streaming writes, size limits, path containment checks, and atomic file operations. Telegram commands support project creation, listing, selection, duplication, archiving, folders, moving media, revisions, and restoration. Photo, video, and audio uploads can be stored in the selected project. Timeline autosaves are stored with numbered revision snapshots; startup recovery restores valid saved state. Temporary upload files older than 24 hours are cleaned at startup; original project media is not automatically deleted.

Telegram project commands: `/new`, `/projects`, `/open`, `/duplicate`, `/archive`, `/folder`, `/folders`, `/move`, `/media`, `/revisions`, and `/restore`.

The configured per-file media cap defaults to 512 MiB and can be changed with `MAX_MEDIA_BYTES`. Actual uploads remain subject to Telegram download restrictions and the hosting provider's disk, memory, and network limits.

### Phase 4 implementation notes

The initial FFmpeg engine detects FFmpeg/FFprobe, inspects media metadata, constructs controlled FFmpeg arguments, and renders video assets in upload order to normalized 1280×720, 30 fps, H.264 MP4 (CRF 26, veryfast). Rendering is sequential, jobs are persisted, and outputs are re-probed before success. Telegram `/ffmpeg` checks FFmpeg, FFprobe, and libx264; `/render` renders and attempts Telegram delivery.

Fadehost was checked live: FFmpeg, FFprobe, and libx264 were reported as FOUND and the render engine as READY. The user confirmed successful single-clip and two-clip renders. This does not verify large-file performance or every codec/profile.

### Phase 5 implementation notes

The `feature/timeline-system` branch delivered:

- A validated multitrack timeline graph with typed tracks, clips, and transitions.
- Frame-rate-aware create, move, trim, split, and remove operations, plus timeline revisions and dependency ranges.
- Owner-only Telegram timeline editing commands.
- Timeline-aware FFmpeg rendering using clip source ranges, playback rate, timeline positions, black gaps, ordered video/image compositing, and constrained same-track dissolves.
- Explicit rejection of unsupported active audio, text, and effect tracks instead of silently ignoring them.
- Owner-only Telegram timeline commands for inspecting and modifying timeline data.

GitHub Actions verified the Python and FFmpeg integration tests on the Phase 5 branch. The live Fadehost timeline-render path has not been separately confirmed. Audio rendering and captions are intentionally Phase 6 work. Only the currently implemented dissolve layout is supported; broader transition types/layouts remain future work.

### Phase 6 implementation notes

The current `feature/audio-captions` branch implements per-clip audio volume, mute, and fades; source audio preservation; dedicated audio tracks; timeline placement and basic mixing; and audio metadata inspection for Telegram audio uploads. Timed captions are persisted in timeline revisions with start/end times, top/center/bottom placement, font size, text color, and optional outline/background treatment. The renderer burns captions using a generated ASS subtitle file and the FFmpeg `ass` filter; temporary caption files are removed after rendering.

GitHub Actions on `feature/audio-captions` passed **107 Python tests**, including real FFmpeg audio-mix and caption-render integration tests plus regression coverage for opaque caption backgrounds and safe ASS text escaping. The CI FFmpeg environment supports the ASS filter. This is CI verification, not a live Fadehost deployment test: Fadehost's FFmpeg build must still be checked for ASS/libass and the full Phase 6 render path before deployment readiness can be claimed.

### Phase 6 acceptance result

The scoped Phase 6 implementation is complete on `feature/audio-captions`. CI run `51165709045` passed 107 Python tests. The automated suite exercises real FFmpeg audio mixing and timed caption rendering, and verifies caption background-box styling and ASS escaping. This closes the implementation milestone; it does not certify Fadehost's FFmpeg/libass build or a live hosted render.

### Phase 7 — Director Brain execution (active development)

The new `feature/director-brain-execution` branch connects the AI editing path to a real shot-selection pipeline and automatic Telegram render delivery:

- `/ai <instruction>` interprets the brief, detects local FFmpeg scene boundaries, builds timestamped storyboards, asks the creative planner to select and pace shots, validates and saves the executable timeline, renders it, and sends the result in Telegram.
- `/ai --visual <instruction>` is the explicit per-request consent path for external visual analysis. It sends at most six small (320-pixel-wide, 120 KB each) storyboard JPEGs to the configured OpenRouter vision route, only when the selected route passes the repository's zero-cost gate and paid billing is disabled.
- Without `--visual`, video frames remain on the host. Local scene detection is technical change detection, **not** semantic understanding of people, objects, activities, or story meaning. A separate bounded local sampler compares 64×36 grayscale frames at 1 FPS and uses coarse pixel-change levels only as a weak pacing hint; it does not recognize actions or camera motion.
- When a supplied audio file exists and music was not explicitly excluded, the Director places the first audio asset as a background bed at 30% volume with fades. It does not yet classify whether that file is music, speech, or effects.
- Slow-pace dissolve suggestions become real overlapping timeline transitions. Other shot changes use cuts.
- After rendering, an additional FFprobe-based check inspects the actual output dimensions, frame rate, codec, duration against the planned timeline, and presence of planned audio. It reports mismatches but does not alter the render.
- If render fails, the saved timeline remains available for `/render`. Original source files are not overwritten.

**Still not implemented:** free-music sourcing, speech transcription/caption generation, style-specific effects/color grading, semantic action/camera-motion understanding, rendered-output creative inspection, bounded automatic correction/rerender, and persistent creative memory. The new output check is technical (FFprobe metadata and timeline/audio conformance), not a judgment of story, pacing, visual quality, or whether the edit matches the brief. The current visual cloud analysis is limited to six sampled frames and requires the explicit `--visual` flag.

This branch depends on the Mini App removal branch `remove/miniapp-telegram-only` (PR #9) and is not merged or deployed. CI and live Fadehost verification must pass before this milestone can be called complete.

### Phase 6 scope

Implemented audio and caption capabilities on top of the Phase 5 timeline:

- Preserve or remove source audio per clip.
- Add music and sound-effect assets as timeline audio clips.
- Support per-clip volume, mute, fades, and basic mixing.
- Keep audio aligned with video timing, trims, and playback duration.
- Add text/caption and subtitle data with timing and styling.
- Render captions/subtitles and mix supported audio tracks through controlled FFmpeg filter graphs.
- Expose supported audio/caption operations through Telegram commands where practical.
- Add tests for audio presence, mixing, timing, fades, caption rendering, and unsupported cases.

Phase 6 remains usable without any AI provider or paid API. Audio and caption edits use deterministic controls and validated timeline data; AI-generated captions or audio decisions are later-phase capabilities.

### Status key

- ⚪ Not started
- 🟡 In progress
- ✅ Completed

A phase is marked complete after its scoped implementation and relevant automated tests pass, with deployment checks recorded separately. See [TECHNICAL_BLUEPRINT.md](TECHNICAL_BLUEPRINT.md) for the detailed product and architecture plan.

## Deployment configuration

The active hosting provider is **Fadehost**. The Telegram bot and health API run together in one Python process. Use `python main.py` as the start command; no frontend build is required.

Configure secrets in the hosting dashboard, never in source control:

- `BOT_TOKEN`: Telegram bot token.
- `OWNER_TELEGRAM_ID`: numeric Telegram user ID authorized to use the bot.

Persistent data paths should point to the host's persistent storage area, not the checked-out application source directory. Confirm the actual mount path and limits in the Fadehost dashboard before configuring them.
