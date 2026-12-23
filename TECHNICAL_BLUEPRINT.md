# just.an.edit — Technical Blueprint

> **Authoritative product direction:** [AUTONOMOUS_EDITOR_MASTER_VISION.md](AUTONOMOUS_EDITOR_MASTER_VISION.md) supersedes earlier product choices in this document wherever they conflict. In particular: one active project at a time; wait for an explicit editing instruction after uploads; fully autonomous director-led editing; actual visual, audio, and cross-clip story understanding; strictly free cloud AI; persistent project versions; advanced user-controlled creative memory; and bounded quality-improvement loops. This is a target specification, not a claim of current implementation.

**Document status:** Product and architecture direction  
**Implementation status:** Phases 1–6 have implementation milestones on `feature/audio-captions`; Phase 7 AI brain and `/ai` → saved timeline integration are on `main`; image-only timeline render routing hardening is in progress on `fix/ai-render-image-only-and-status`; Phases 8–10 remain  
**Repository:** `justaskaspire/just.an.edit`  
**Current integration branch:** `fix/ai-render-image-only-and-status` (image-only timeline routing fix; not merged or deployed)

This document records the decisions made for the first version of just.an.edit. It describes the intended product, not features that already exist.

## 1. Product vision

Build a personal, professional AI-assisted video editor controlled through Telegram. The user supplies media and a creative brief. The system interprets the brief, analyzes the media, proposes an edit, renders it, and supports iterative revisions.

The editor must follow the user's creative direction. AI should make routine decisions independently but ask before consequential creative choices that could substantially change the requested result.

### Confirmed product choices

| Area | Decision |
|---|---|
| Primary purpose | Follow detailed user editing instructions like a professional editor |
| Content scope | Universal; style depends on the user's request |
| Editing approach | Hybrid: AI creates a first edit and the user can revise it |
| Interaction | Natural conversation plus professional editing controls |
| Media analysis | Full creative analysis, performed in stages |
| Analysis trigger | Hybrid: basic analysis on upload, deeper analysis when editing is requested |
| Timeline | Editable multitrack timeline |
| Timeline access | Telegram messages and a visual editor |
| Visual editor platform | Telegram Mini App |
| Visual editor design | Mobile-first, touch-friendly |
| AI decision policy | Make reasonable routine decisions; ask about consequential ambiguity |
| Review flow | Storyboard followed by a draft preview before final render |
| Rendering strategy | Intelligent reuse where dependencies and technical constraints permit |
| Export controls | Simple presets plus professional settings |
| Final delivery | Direct Telegram delivery as the primary path |
| Storage | Hybrid retention with automatic temporary-file cleanup and user control |
| Project management | Multiple projects, folders, duplication, autosave, recovery, and revision history |
| Rendering engine | FFmpeg |
| AI providers | Modular and optional; provider not selected |

## 2. User workflow

1. **Create or select a project.** Each project has its own settings, media references, timeline, and revision history.
2. **Upload media.** Receive videos, photos, and optional music through the Telegram bot.
3. **Basic intake analysis.** Extract technical metadata such as duration, dimensions, frame rate, streams, and basic scene information where feasible.
4. **Describe the edit.** The user can chat naturally or specify precise parameters.
5. **Creative analysis.** Analyze relevant visual and audio content more deeply for the requested edit.
6. **Plan.** Generate an editable timeline from the instruction and available analysis. The current integration branch connects `/ai` to the provider-backed planner with a deterministic local fallback, then validates and saves the generated timeline as a project revision.
7. **Inspect and revise.** The user can inspect the saved timeline with `/timeline` and revise it. A fully interactive approval/revision flow is still part of the later Creative Controls phase.
8. **Render.** `/render` consumes the persisted timeline. A dedicated draft-preview and approval workflow is still planned; saving an AI-generated timeline is not the same as semantic visual understanding or final user approval.
9. **Revise.** Apply changes to the timeline and preserve revision history.
10. **Final render and checks.** Render the approved edit, validate the output, and send it in Telegram when platform limits allow.

## 3. AI editing brain

The AI planner should be modular. Its responsibilities are separated so that analysis, creative decisions, and rendering do not become one opaque operation.

| Component | Responsibility |
|---|---|
| Instruction Interpreter | Convert conversational or technical requests into explicit editing requirements and constraints. |
| Media Analyzer | Inspect media metadata and, when requested, visual and audio content. |
| Story Planner | Propose narrative structure, scene order, pacing, and useful moments. |
| Editing Director | Plan cuts, transitions, framing, speed changes, effects, and visual treatment. |
| Audio Director | Plan music placement, source-audio handling, levels, sound effects, and synchronization. |
| Timeline Generator | Produce a validated, structured timeline that can be edited and rendered. |
| Quality Controller | Check rendered output for technical and planned-content problems. |

### Analysis levels

**Automatic intake analysis**
- File type, duration, dimensions, frame rate, codecs, and stream information.
- Basic scene-change or thumbnail sampling where practical.
- Audio-track presence and technical properties.

**Deeper creative analysis on request**
- People, objects, settings, and activities where supported by the chosen model or analysis method.
- Scene meaning, interesting moments, mood, and storytelling potential.
- Composition, lighting, and camera movement where reliably detectable.
- Audio characteristics, music mood, and rhythm/beat information where supported.

The system must distinguish detected facts from AI interpretations. It must not claim to recognize an element or event when the analysis is uncertain.

### Decision policy

- Make reversible, low-impact editing choices without interrupting the user.
- Ask before high-impact choices such as removing a likely important scene, replacing user-selected music, or applying a crop that may discard important content.
- Explain consequential assumptions in the storyboard.
- Keep project-level decisions and revision history available for later edits. Persistent cross-project preferences should be optional and user-controlled.

## 4. Timeline and project model

The timeline is the shared source of truth for the Mini App, AI planner, and renderer. AI output must be converted into validated timeline data before execution. On `fix/ai-to-render-integration`, the `/ai` handler saves the generated timeline through the timeline editor as a revision; `/render` then uses the persisted timeline when it contains visible video or image clips. This integration is still awaiting CI and live-host verification.

### Conceptual track types

- Main and overlay video
- Images and stills
- Original/source audio
- Background music
- Sound effects
- Text and subtitles
- Visual adjustments and effects

The implementation may represent these as typed tracks, clips, and effect nodes rather than literal fixed track names.

### Timeline capabilities

- Clip order, in/out points, duration, and position.
- Split, trim, move, replace, and remove operations.
- Transitions and overlapping clips.
- Audio levels, fades, and synchronization.
- Text, subtitles, overlays, and visual effects.
- Frame/time precision appropriate to the project's frame rate.
- Undo, redo, and revision history.
- Dependency information so the renderer can determine what a change affects.

### Project management

- Multiple independent projects and project folders.
- Duplicate a project to create a variation.
- Autosave timeline and project metadata.
- Recover interrupted work where persisted state is valid.
- Track revisions and allow restoration of earlier states.
- Keep project metadata separate from physical media files.
- Prevent deletion of a shared asset while another project still references it.

## 5. Telegram Mini App

The visual editor will live inside Telegram and be designed for phone screens first.

### Main areas

1. **Preview:** playback and navigation of the current edit.
2. **Timeline:** touch-friendly multitrack arrangement, trimming, splitting, and moving clips.
3. **Media library:** project assets and their availability.
4. **Editing tools:** transitions, speed, audio, color, text, and effects.
5. **AI assistant:** conversational instructions and explanations.
6. **Export:** presets, advanced settings, job progress, and delivery status.

The Mini App is a control and review interface. Heavy media processing happens on the backend, not in the phone browser. The Mini App and Telegram bot must read and update the same project state through an authenticated backend API.

## 6. Rendering architecture

FFmpeg is the primary execution engine. The AI planner creates a timeline; it does not directly execute arbitrary shell commands.

Conceptual flow:

`Telegram Bot / Mini App → Backend API → Project & Timeline → AI Planner → Validated Render Plan → FFmpeg Job → Quality Checks → Telegram Delivery`

### Rendering services

- **Render Job Manager:** queue, start, cancel, and report jobs.
- **Timeline Dependency Tracker:** determine which outputs are affected by an edit.
- **Render Cache:** retain reusable intermediate results only when their inputs and settings match.
- **Segment Renderer:** render independent sections when the timeline and effects permit.
- **Assembler:** combine rendered sections and audio into the final output.
- **Resource Monitor:** track CPU, memory, disk, and job state.
- **Recovery Manager:** detect interrupted jobs and clean up or resume safely where possible.
- **Quality Controller:** verify file readability, duration, streams, synchronization, and other feasible checks.

### Important limits

Partial rendering is conditional, not guaranteed. A change to global color treatment, frame size, frame rate, music synchronization, or a transition that spans segment boundaries may require rerendering a larger region or the entire output. Cache entries must be invalidated when their dependencies change.

Draft previews can use lower-cost settings, but must remain representative enough to review timing, sequence, transitions, and audio.

## 7. Export and delivery

### User controls

Provide simple quality presets and an advanced panel for resolution, frame rate, codec, quality/bitrate, audio settings, and container format.

Preset names must map to documented settings. The system should adapt recommendations to source media and actual hosting capacity rather than promising unsupported combinations.

### Delivery

Direct Telegram delivery is the primary user experience. Before rendering or uploading, check the current Telegram Bot API and hosting constraints. If the output exceeds an applicable limit, report the problem clearly and offer a supported alternative rather than silently failing. A download-link fallback is not part of the currently selected primary workflow and would require a separate product decision.

## 8. Storage, privacy, and security

### Retention policy

- Keep project metadata, timeline, and revision history so work can continue.
- Automatically clean temporary frames, intermediate files, failed-job artifacts, and expired draft renders according to a defined cleanup policy.
- Let the user decide whether to retain or delete original media.
- Let the user decide whether to retain or delete final videos after delivery.
- Make deletion behavior explicit and avoid deleting assets referenced by other projects.

### Security requirements

- Restrict bot and project actions to the authorized owner for the personal-use deployment.
- Validate Telegram Mini App authentication data on the backend; never trust client-provided identity alone.
- Keep bot tokens, API keys, and session secrets out of source control and logs.
- Validate uploaded files and use safe generated paths.
- Avoid executing AI-generated shell commands. Convert validated timeline operations into controlled FFmpeg arguments or filter graphs.
- Apply resource and duration limits to protect the host.

## 9. Resource and hosting constraints

The application is intended to be resource-aware. Actual hosting limits must be measured and verified before choosing concurrency, file-size limits, preview settings, or supported output profiles.

Do not assume that a low-memory shared host can perform heavy visual AI analysis or long, high-resolution renders. Keep AI services modular and optional. Prefer lightweight metadata and sampling locally, and use an optional external analysis provider only when configured and approved.

No paid AI service is mandatory by design. Provider choice, pricing, privacy terms, and free-tier availability must be verified before integration.

## 10. Approved technology stack

The following stack has been approved as the initial implementation direction. It is a design decision, not evidence that these components have already been implemented or tested on the deployment host.

| Layer | Approved technology | Role |
|---|---|---|
| Runtime language | Python 3.12 | Backend and bot application |
| Telegram bot | aiogram | Asynchronous Telegram Bot API integration |
| Backend API | FastAPI | Authenticated API shared by the bot and Mini App |
| Mini App frontend | React + TypeScript | Mobile-first editing interface |
| Frontend tooling | Vite | Frontend development and production builds |
| Database | SQLite | Initial persistence for projects, timelines, revisions, and render jobs |
| Media processing | FFmpeg | Controlled media inspection, editing, and rendering |
| Data validation | Pydantic | Validated configuration, API payloads, and domain data |
| Render queue | Lightweight sequential queue | Start with one heavy render at a time to limit resource pressure |
| AI integration | Optional modular providers | Core editing must remain usable without a paid AI provider |
| Hosting target | Fadehost | Active deployment; live FFmpeg/FFprobe/libx264 availability and a basic render have been verified |

### Initial architecture

- Run the aiogram bot and FastAPI API within one backend application initially, provided the host supports the required long-running process and HTTP access.
- Serve the built Mini App frontend as a static web application over HTTPS; confirm the hosting and domain arrangement before implementation.
- Keep SQLite database files and media storage separate. Store project metadata and timeline state in the database; store uploaded media and render artifacts in managed filesystem locations.
- Use a sequential render queue initially. Do not add Redis or a heavyweight task queue until measured workload justifies it.
- Keep AI provider integrations behind interfaces so providers can be added, replaced, or disabled without changing the editing engine.
- Keep validated timeline operations as the only route to FFmpeg execution. Never execute arbitrary commands generated by an AI model.

### Compatibility gates before deployment

Fadehost is the active deployment host. The user has verified a basic render and FFmpeg/FFprobe/libx264 availability there. Remaining compatibility checks include sustained CPU/RAM usage, persistent media storage across redeploys, background work behavior, inbound HTTPS/API routing, and the ability to serve the Mini App securely. Measure Telegram media transfer constraints separately. Adjust deployment topology or supported render profiles if tests show the host cannot support the intended workload.

## 11. Proposed code boundaries

This is a logical starting point, not a commitment to create every file immediately.

```text
just.an.edit/
├── bot/
│   ├── handlers/
│   ├── commands/
│   └── authentication.py
├── api/
│   └── routes/
├── miniapp/
├── core/
│   ├── project_manager.py
│   ├── media_manager.py
│   ├── timeline.py
│   └── models/
├── editor/
│   ├── ffmpeg.py
│   ├── transitions.py
│   ├── audio.py
│   ├── subtitles.py
│   └── effects.py
├── ai/
│   ├── analyzer.py
│   ├── editor_brain.py
│   ├── creative_planner.py
│   └── providers/
├── rendering/
│   ├── jobs.py
│   ├── dependencies.py
│   ├── cache.py
│   └── assembler.py
├── monitoring/
│   ├── resources.py
│   └── quality_control.py
├── config/
├── tests/
├── requirements.txt
├── Dockerfile
└── main.py
```

## 12. Ten-phase development roadmap

**Progress:** Phases 1–6 have implementation milestones complete on `feature/audio-captions`. Phase 7 is complete on the separate `feature/ai-editing-brain` branch; neither feature branch has been merged. Phase 6 CI run `51165709045` passed 107 Python tests and the Mini App production build, including FFmpeg audio-mix/caption-render integration and caption-style/ASS-escaping regression tests. Fadehost's ASS/libass capability and the live Phase 6 render path remain unverified. Phase 5's Mini App loads on Fadehost, as confirmed by the user; its separate live timeline-render test remains unverified.

1. **Foundation:** project structure, configuration, dependencies, shared models, and application entry points.
2. **Telegram Integration:** private bot, owner authentication, media intake, and instruction handling.
3. **Project Manager:** multiple projects, media organization, persistence, autosave, recovery, and revisions.
4. **Editing Engine:** core FFmpeg operations and a reliable first end-to-end render.
5. **Timeline System:** multitrack data model, editing operations, transitions, and dependency tracking.
6. **Audio & Captions:** music, source audio, mixing, captions, subtitles, and synchronization.
7. **AI Editing Brain:** staged media analysis, instruction interpretation, creative planning, timeline generation, and validated application of generated edits to the renderable project timeline. Core AI modules exist on `feature/ai-editing-brain`; production `/ai` → saved timeline → `/render` integration is being fixed on `main`.
8. **Creative Controls:** conversational and professional editing controls, storyboard approval, draft previews, and revisions.
9. **Advanced Editing:** effects, color grading, keyframes, and richer creative tools.
10. **Optimization & Release:** render reuse, resource monitoring, quality checks, cleanup, recovery, security, tests, and deployment readiness.

### Phase 7 integration checkpoint — 2026-12-23

**Merged integration:** PR #6 is merged to `main` (merge commit `f1056ccd`). GitHub Actions main workflow run `51272733310` completed successfully.  
**Current hardening branch:** `fix/ai-render-image-only-and-status` — image-only timeline routing fix; not merged or deployed.

The previous production gap was that `/ai` created a preview-only plan and did not persist it as the project's active timeline. The merged integration changes this behavior:

- `/ai` invokes the structured AI editing brain through the configured provider path; it falls back to the deterministic local instruction interpreter when an eligible provider is unavailable or fails.
- Only coarse technical metadata (media kind, duration, dimensions, and audio presence) is supplied to the text-planning path. Media bytes and filenames are not included in that metadata payload.
- The generated timeline is validated against the active project's media and track kinds, then saved as a timeline revision.
- `/render` can consume that persisted timeline through the existing timeline-render route when the timeline contains visible video or image clips.
- Regression tests were added for saving the generated timeline and rejecting a timeline associated with another project.

**Known limitations — do not describe Phase 7 as fully complete yet:**

- This is not semantic visual understanding of the footage. The planner uses the instruction and technical metadata; it does not yet reliably identify scene meaning, objects, people, or story moments from frames.
- A generated timeline is applied automatically by `/ai`; a separate user approval/draft-preview workflow remains a product requirement for a later phase.
- Intent such as captions, visual style, and music must not be described as rendered unless the timeline and renderer actually implement those operations.
- The merged integration's main CI workflow run `51272733310` completed successfully. The new image-only routing regression test is awaiting CI on the current hardening branch.
- The complete `/ai` → `/timeline` → `/render` flow has not yet been verified on Fadehost.

**Exit criteria:** CI passes; the integration is reviewed; a test project with multiple supported media assets produces a persisted timeline; `/render` demonstrably renders that exact timeline; provider failure correctly falls back without enabling paid services; and Fadehost verification succeeds. Do not merge or deploy until explicitly authorized.

### Phase 6 acceptance result

Phase 6 is complete at the implementation and CI-verified level on `feature/audio-captions`. The implementation includes:

- Source-video audio preservation and per-clip mute, volume, and fades.
- Dedicated audio tracks for music and sound effects, with timeline placement, playback-rate handling, and basic FFmpeg mixing.
- Timed captions with position, font size, text color, and optional opaque background boxes.
- Authenticated Mini App controls for audio settings and caption create/edit/delete.
- Controlled FFmpeg audio and ASS subtitle filter generation, with temporary ASS cleanup after rendering.
- Automated API, timeline validation, audio-mix, caption-render, caption-style, and ASS text-escaping coverage.

CI run `51165709045` passed **107 Python tests** and the Mini App production build. The CI environment successfully ran the ASS/libass caption-render integration test. Fadehost's FFmpeg ASS/libass support and a live hosted Phase 6 render have not been verified, so deployment compatibility remains an open check and is not implied by this implementation completion.

### Milestones

- After Phase 4: a basic working editor that can render a project.
- After Phase 6: a fuller traditional editing workflow.
- After Phase 8: an AI-assisted editing workflow with review and revision.
- After Phase 10: a tested, optimized first stable release.

A phase is complete only after its implementation and relevant tests pass. Roadmap status is tracked in the repository README.

## 13. Open technical questions to resolve during implementation

These are deliberately not treated as settled facts:

- Actual Fadehost CPU, RAM, disk, process, and timeout behavior under sustained rendering.
- Current Telegram Bot API upload/download limits applicable to the deployment.
- AI provider(s), if any, and their cost/privacy trade-offs.
- Supported codecs and render profiles on the host.
- Whether the host can support a web API and background render workers reliably.
- Cache size, retention periods, and concurrency limits.

Resolve these through small prototypes and tests before committing to production behavior.
