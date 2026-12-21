# just.an.edit

**just.an.edit** is a personal, AI-assisted video editor controlled through Telegram. It is designed for users who want to describe a creative vision in natural language, use precise editing controls when needed, review an editable timeline, and refine the result until it matches their intent.

The product is **mobile-first**: its visual editing workspace will be a Telegram Mini App, with the Telegram bot providing conversation, project commands, previews, and final video delivery.

## Product principles

- **Your creative direction comes first:** the AI interprets and executes your instructions rather than imposing a fixed editing style.
- **Universal editing:** support different video styles and purposes, guided by each project's instructions.
- **Hybrid control:** AI creates a first edit; you can inspect and change any part of it.
- **Two ways to communicate:** natural conversation and precise professional controls.
- **Review before final export:** inspect a storyboard and draft preview before requesting the final render.
- **Resource-aware rendering:** reuse compatible work where possible, while recognizing that some changes require a larger or complete rerender.
- **Privacy-conscious storage:** retain project information, automatically clean temporary files, and give the user control over original media and final outputs.

## Intended workflow

1. Create a project and send videos, photos, and optional audio through Telegram.
2. Automatically collect basic media information.
3. Describe the desired edit in conversation or use detailed controls.
4. Run deeper creative analysis when an edit is requested.
5. Review the AI-generated storyboard and editable multitrack timeline.
6. Request changes or generate a draft preview.
7. Approve the result and render the final video.
8. Run output checks and deliver the video directly in Telegram when Telegram's current limits allow it.

## Planned experience

- Telegram bot for chat-based editing and project actions.
- Telegram Mini App with a mobile-first preview, media library, multitrack timeline, editing tools, AI assistant, and export controls.
- Simple, advanced, and professional editing controls.
- Multiple projects, folders, duplication, autosave, recovery, and revision history.
- User-controlled retention of original media and final videos; automatic cleanup of temporary render files.

## Technical direction

- **Python** for backend and bot application logic.
- **FFmpeg** as the primary media processing and rendering engine.
- A structured, editable timeline as the shared source of truth between the AI planner, Mini App, and renderer.
- Modular, optional AI providers; no provider or paid API has been selected as mandatory.
- Resource monitoring, job cancellation, recovery, output validation, and safe cleanup.

This is the intended architecture, not a claim that these components have already been implemented. Hosting limits, Telegram upload constraints, and supported render profiles must be verified before they are finalized.

## Development roadmap & progress

**Current phase: 5 — Timeline System (in progress)**  
**Overall progress: 4 of 10 phases completed; Phase 5 in progress**  
Phases 1–4 are complete. The private bot and initial FFmpeg renderer were verified on Fadehost. Phase 5 is being developed on `feature/timeline-system`; the currently deployed branch remains `feature/editing-engine` until the timeline branch passes CI and is deliberately deployed.

| # | Phase | What it covers | Status |
|---|---|---|---|
| 1 | Foundation | Establish the project structure, configuration, dependencies, shared data models, and application entry points. | ✅ Completed — implementation and GitHub Actions tests passed |
| 2 | Telegram Integration | Connect the private bot, authenticate the owner, and receive media and editing instructions. | ✅ Completed — deployed on Fadehost; live `/start` response verified |
| 3 | Project Manager | Manage multiple projects, media assets, folders, autosave, recovery, duplication, and revisions. | ✅ Completed — project/media persistence, folders, duplication, autosave, revision restoration, startup recovery, Telegram project commands, and upload intake; GitHub Actions passed (59 tests) |
| 4 | Editing Engine | Build reliable FFmpeg operations for combining, trimming, transforming, and rendering media. | ✅ Completed — FFmpeg, FFprobe, and libx264 verified on Fadehost; user confirmed successful single-clip and two-clip renders; CI passed |
| 5 | Timeline System | Define editable multitrack timelines, clip timing, transitions, dependencies, and timeline revisions. | 🟡 In progress — validated multitrack models, frame-aware editing service, dependency ranges, autosaved revisions, Telegram editing commands, timeline-aware video rendering with ordered video-track compositing, trims, playback rate, clip placement, black gaps, constrained same-track dissolves, and still-image overlays. Push CI on `ebb2d18` passed; the matching pull-request workflow is still running. Image rendering is implemented but awaits the PR workflow result and a live Fadehost test. Audio rendering, broader transition layouts, and the visual Mini App timeline remain incomplete. |
| 6 | Audio & Captions | Handle original audio, music, sound effects, mixing, captions, subtitles, and synchronization. | ⚪ Not started |
| 7 | AI Editing Brain | Interpret instructions, analyze media creatively, plan stories, and generate structured editing timelines. | ⚪ Not started |
| 8 | Creative Controls | Deliver conversational, advanced, and professional controls; support approval, revisions, and hybrid decisions. | ⚪ Not started |
| 9 | Advanced Editing | Add richer effects, color grading, keyframes, visual styles, and advanced creative capabilities. | ⚪ Not started |
| 10 | Optimization & Release | Add intelligent render reuse, resource monitoring, quality checks, recovery, security, testing, and deployment readiness. | ⚪ Not started |


### Phase 3 implementation notes

The current `feature/project-manager` branch includes:

- SQLite-backed projects, folders, media metadata, timelines, and revision history.
- Filesystem media storage with generated storage keys, streaming writes, size limits, path containment checks, and atomic file operations.
- Telegram commands for creating, listing, selecting, duplicating, archiving, and organizing projects.
- Telegram photo, video, and audio intake into the selected project. Uploads are first downloaded to a temporary file, then atomically moved into project storage to avoid a second full-size disk copy.
- Timeline autosaves stored atomically with numbered revision snapshots; older revisions can be restored without erasing newer history.
- Startup recovery rebuilds missing timeline state from the latest saved revision and creates an initial recovery snapshot for older projects without revisions.
- Temporary upload files left by interrupted process runs are cleaned at startup when older than 24 hours. Original project media is not automatically deleted.

Telegram project commands: `/new`, `/projects`, `/open`, `/duplicate`, `/archive`, `/folder`, `/folders`, `/move`, `/media`, `/revisions`, and `/restore`.

The configured per-file media cap defaults to 512 MiB and can be changed with `MAX_MEDIA_BYTES`. Actual uploads remain subject to Telegram download restrictions and the hosting provider's disk, memory, and network limits; successful local storage does not guarantee every Telegram file can be downloaded on the current host.

### Phase 4 implementation notes

The feature/editing-engine branch now contains an initial FFmpeg engine:

- FFmpeg/FFprobe executable detection and version check.
- Technical video inspection (duration, dimensions, frame rate, codecs, and audio presence).
- Controlled FFmpeg argument construction; no shell execution and no AI-generated commands.
- First render path concatenates the active project's video assets in upload order, normalizes them to 1280×720 at 30 fps, and encodes H.264 MP4 (CRF 26, veryfast). This first milestone is video-only; audio, photos, timeline-based clip selection, transitions, captions, and advanced controls are later phases.
- Sequential rendering protected by a process-local lock, persisted render-job status, and output re-probing before success.
- Telegram /ffmpeg checks FFmpeg, FFprobe, and the required libx264 encoder separately; it reports whether this renderer is ready on the host. /render creates and attempts to deliver the rendered project video.

Fadehost was checked live: the bot reported FFmpeg, FFprobe, and libx264 as FOUND and the render engine as READY. The user then confirmed successful delivery of a short single-clip render and a two-clip combined render. This verifies the basic workflow on Fadehost, not large-file performance or every codec/profile. Telegram delivery can still fail if an output exceeds current platform or host transfer limits.

### Phase 5 implementation notes

The `feature/timeline-system` branch adds:

- A validated multitrack timeline graph with unique track/clip IDs and typed transition records.
- Frame-rate-aware timeline operations: create tracks, add/move/trim/split/remove clips, and add transitions between overlapping clips on the same track.
- Project ownership and media-kind checks before a clip can be placed on a track; source ranges are checked against known media duration.
- Timeline duration recalculation, atomic timeline-plus-revision persistence, and cleanup of transitions when a connected clip is split or removed.
- A dependency-range query that includes both clips participating in a transition.
- Owner-only Telegram commands: `/track add`, `/timeline`, and `/timeline add|move|trim|split|remove|transition`.

The branch now includes an initial timeline-aware FFmpeg path. When a project has video clips on its timeline, `/render` uses their timeline positions, source in/out points, and playback rates; gaps are rendered as black. Projects with no timeline video clips retain the Phase 4 upload-order fallback. The current timeline renderer composites visible, unmuted video and image tracks in ascending track order (higher-order tracks appear above lower-order tracks). Video clips support timeline placement, source trims, playback rate, and black gaps. Still-image clips can be looped for their timeline duration and composited above or below video according to track order. Constrained same-track video dissolves are supported where the incoming clip begins at the overlap start; unsupported transition styles/layouts are rejected explicitly. Active audio, text, and effect clips are rejected rather than silently ignored. Output remains video-only. Audio mixing, broader transition layouts, and the Telegram Mini App visual timeline are still future work. Real FFmpeg integration tests cover timeline positions/trims/gaps, multi-track compositing, dissolve blending, and an image overlay. Push CI on `ebb2d18` passed; the matching pull-request workflow result is pending.

### Status key

- ⚪ Not started
- 🟡 In progress
- ✅ Completed

A phase is only marked complete after its implementation and tests are complete. See [TECHNICAL_BLUEPRINT.md](TECHNICAL_BLUEPRINT.md) for the detailed product and architecture plan.

## Deployment configuration

For the current combined FastAPI and Telegram polling process, the currently verified deployment is on
`feature/editing-engine`. The Phase 5 working branch is `feature/timeline-system` and is not deployed yet. Switch the deployment branch only after CI passes and a controlled deployment is explicitly approved. Run it with `python main.py`.

Configure these environment variables in the hosting dashboard (never commit
their values):

- `BOT_TOKEN`: Telegram bot token.
- `OWNER_TELEGRAM_ID`: numeric Telegram user ID authorized to use the bot.

The host must expose the configured FastAPI port and keep the process running.
