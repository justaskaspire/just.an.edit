# just.an.edit — Technical Blueprint

**Document status:** Product and architecture direction  
**Implementation status:** Phases 1–5 complete; Phase 6 audio and caption work in progress; Phase 7 bounded review-only AI planning milestone complete, with consent-gated text/visual planning and 332 passing CI tests plus a successful Mini App production build  
**Repository:** `justaskaspire/just.an.edit`  
**Phase 6 baseline branch:** `feature/audio-captions`  
**Phase 7 working branch:** `feature/ai-editing-brain`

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
6. **Plan.** Generate a storyboard and structured editable timeline.
7. **Review.** The user can approve the plan or request changes.
8. **Draft preview.** Render a review copy to check pacing, scene order, audio, captions, and visual treatment.
9. **Revise.** Apply changes to the timeline and preserve revision history.
10. **Final render and checks.** Render the approved edit, validate the output, and send it in Telegram when platform limits allow.

## 3. AI editing brain

The AI planner should be modular. Its responsibilities are separated so that analysis, creative decisions, and rendering do not become one opaque operation. The completed Phase 7 milestone adds a deterministic, review-only shot proposal from detected storyboard scenes, requested pace, and target duration, supported by consent-gated optional text/vision analysis and local technical/audio/motion evidence. It is a bounded editing-director foundation, not semantic story understanding and not an applied timeline edit. The milestone is closed at this explicitly limited boundary; semantic narrative understanding and applying approved proposals to the editable timeline remain future work.

| Component | Responsibility |
|---|---|
| Instruction Interpreter | Convert conversational or technical requests into explicit editing requirements and constraints. |
| Media Analyzer | Inspect media metadata and, when requested, visual and audio content. |
| Story Planner | Propose narrative structure, scene order, pacing, and useful moments. |
| Editing Director | Plan cuts, transitions, framing, speed changes, effects, and visual treatment. |
| Audio Director | Plan music placement, source-audio handling, levels, sound effects, and synchronization. |
| Timeline Generator | Produce a validated, structured timeline that can be edited and rendered. |
| Quality Controller | Check rendered output for technical and planned-content problems. |

### Provider adapter contract

The current implementation defines an asynchronous, provider-neutral structured-output interface and an explicit registry. The initial provider test scope is restricted to Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI; no other providers should be added until this group has been evaluated. Provider implementations must return data validated against the requested Pydantic model. A separate vision-provider contract and optional OpenRouter vision adapter accept at most six bounded JPEG storyboard frames and return validated visual-analysis models. The vision adapter rejects non-finite response timestamps and references to frames that were not submitted. The adapter is restricted to `openrouter/free` or explicit model IDs ending in `:free`; paid model IDs are rejected. The authenticated `/ai/plan` endpoint now exposes `analyze_visuals`, which defaults to `false`. Only when the request explicitly sets it to `true`, an API key is configured through `OPENROUTER_API_KEY`, and thumbnails exist does the endpoint instantiate the provider and send up to six thumbnails to OpenRouter. The default model is `openrouter/free`; `OPENROUTER_VISION_MODEL` can select another `:free` model. Missing configuration or frames produces a warning and no transmission. Telegram `/ai` does not call the vision provider. No secret has been committed or added to the hosting environment. The Mini App has separate controls for text planning and visual analysis. Text consent covers the instruction and coarse technical media metadata only; it does not authorize sending thumbnails or frames. Visual consent separately sets `analyze_visuals: true` and may send up to six bounded storyboard thumbnails plus the instruction to OpenRouter using a free-only model route. The API blocks visual provider construction when `OPENROUTER_PAID_BILLING_ENABLED` is true; missing credentials or frames also means no transmission. Visual consent does not authorize text-provider use, and text consent does not authorize visual-frame transmission. Both paths remain preview-only. OpenRouter free-model availability and rate limits can change; the free router is not a production availability guarantee. Provider adapters must not save project state or start render jobs. Review credentials, quotas, privacy behavior, and provider terms before enabling external media analysis.

The scene-analysis foundation uses FFmpeg's scene-change filter to return candidate boundary timestamps. The authenticated `/ai/plan` preview runs this analysis asynchronously for at most two stored videos, then builds compact storyboard intervals. It also extracts up to six low-resolution JPEG keyframes per video at representative scene midpoints. Each extraction has a timeout and maximum output-byte limit; temporary files are deleted after use. Encoded thumbnail bytes remain server-side for the optional, separately consented OpenRouter vision request and are not included in the Mini App preview response. Missing media, FFmpeg failures, and unavailable frames become preview warnings. No original media or timeline is modified, and no render is started. Scene-change detection is deterministic visual-change detection, not semantic understanding of people, objects, activities, or story meaning.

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

The current `CreativeDecisionPlanner` proposes a bounded shot sequence from scene intervals. Its initial guidelines are fast 2.5 seconds, normal 4 seconds, and slow 6 seconds per shot; trims are centered around each scene's representative keyframe and constrained to that scene's source range. The target duration caps the final shot, and a warning is returned when detected scenes cannot meet the target. These are explicit starter heuristics, not universal editorial rules. The proposal is returned separately from the editable timeline and displayed in the Mini App with source asset, scene, source range, timeline position, duration, and rationale. It is not saved or rendered. Optional vision-model summary/opportunities are attached as context only; they do not establish story meaning or change shot selection. Semantic moment ranking, motion/blur quality, audio beat alignment, and user approval/application remain future work.

- Make reversible, low-impact editing choices without interrupting the user.
- Ask before high-impact choices such as removing a likely important scene, replacing user-selected music, or applying a crop that may discard important content.
- Explain consequential assumptions in the storyboard.
- Keep project-level decisions and revision history available for later edits. Persistent cross-project preferences should be optional and user-controlled.

## 4. Timeline and project model

The timeline is the shared source of truth for the Mini App, AI planner, and renderer. AI output must be converted into validated timeline data before execution.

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
| Hosting target | current host | Active deployment; live FFmpeg/FFprobe/libx264 availability and a basic render have been verified |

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

**Progress:** Phases 1–5 complete. Phase 6 (Audio & Captions) remains in progress on `feature/audio-captions`. Phase 7 (AI Editing Brain) remains in progress on `feature/ai-editing-brain`. Implemented Phase 7 components include deterministic instruction interpretation, technical metadata analysis, preview-only bot/API planning, FFmpeg scene detection, storyboard/keyframe extraction, the initial four-provider free-only text adapter set and router, separate text/visual consent, optional OpenRouter vision, deterministic shot proposals, role-aware sequencing and pacing, visual-score ranking, bounded local audio-energy and frame-difference motion analysis, preview-only audio cut/transition suggestions, balanced six-frame visual sampling across analyzed videos, and numeric/input validation hardening. The planner's visual and motion signals are advisory and do not mutate the timeline or render. Motion can make a small pacing adjustment and breaks ties only when role and visual score are equal; visual score remains primary. Audio energy candidates are not verified musical beats. No provider credentials are configured and no live provider calls or external media transmissions have been confirmed. Current checkpoint (23 December 2026): tested implementation commit `d9deb894fa384a628b35be96a8042a36454681cc`. Latest CI run `51161619327` succeeded: **315 Python tests passed**, one warning, and the Mini App production build passed. Storyboard thumbnail bytes remain server-side for separately consented OpenRouter vision and are excluded from Mini App preview responses. The previously failing motion tie-break rationale assertion is fixed; rationale text is now composed compactly without silent truncation. The latest visual-analysis change allocates the six-frame budget round-robin across videos and is covered by unit and route-level tests. No merge or deployment has been performed.

### Phase 7 handoff checkpoint — 23 December 2026

- **Active branch:** `feature/ai-editing-brain`.
- **Latest tested implementation commit:** `d9deb894fa384a628b35be96a8042a36454681cc`.
- **Latest CI:** [run `51161619327`](https://github.com/justaskaspire/just.an.edit/actions/runs/51161619327) — **success**.
- **Python tests:** 315 passed, 1 warning.
- **Mini App:** TypeScript/Vite production build passed.
- **Rationale regression:** fixed. The full motion tie-break sentence and weak-evidence caveat are retained within the 240-character `ShotDecision.rationale` limit; the regression test checks both required wording and the length bound.
- **Latest verified CI:** run `51161619327` passed **315 Python tests**, with one warning; the Mini App production build passed. Commits `56995a8` and `d9deb89` add malformed audio-evidence collection handling and an ambiguous-truth-value regression test; both are covered by successful CI.
- **Asset-scoped continuity:** planner-generated continuity labels are now compared only when adjacent shots come from the same source asset. Reusing the same model label across two different videos no longer suppresses the conservative slow-pace dissolve suggestion. Regression test covers this cross-asset case.
- **Complete shot rationale:** removed silent slicing of finished rationale strings. Compact text is composed up front, and regression coverage checks that both the motion caveat and full tie-break explanation remain present within the 240-character limit.
- **Balanced vision sampling:** implemented in `ai/frame_selection.py`. The six-frame OpenRouter budget is selected round-robin across analyzed video assets, preserving per-asset order and preventing the first asset from starving later videos. Unit tests cover balanced, uneven, empty, single-asset, and invalid-budget cases. A Mini App route test confirms two videos receive alternating frames (three each) when both provide enough thumbnails. The maximum remains six frames and the visual-analysis opt-in is unchanged.

**Current validation:** branch head `d9deb894fa384a628b35be96a8042a36454681cc` passed CI run `51161619327`. The latest regressions confirm that storyboard JPEG bytes are not returned to the Mini App, neither text nor vision providers are invoked without explicit opt-in, and filenames, storage paths, and Base64 media data are excluded from text-provider prompts; thumbnails remain available only to the separately consented vision request. Complete the Phase 7 acceptance review for consent boundaries, provider routing, visual evidence quality, and preview-only behavior. Keep all AI proposals review-only: no automatic timeline mutation, save, or render.

The initial provider test set remains Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI; this is a testing scope, not a permanent four-provider ceiling. Maintain the strict $0-only rule: no paid models, paid fallback, payment cards, or hidden charges. Provider account eligibility is not independently verified by configuration flags. No provider credentials have been configured and no live provider requests or external media transmissions have been confirmed. Do not merge or deploy without an explicit request.


1. **Foundation:** project structure, configuration, dependencies, shared models, and application entry points.
2. **Telegram Integration:** private bot, owner authentication, media intake, and instruction handling.
3. **Project Manager:** multiple projects, media organization, persistence, autosave, recovery, and revisions.
4. **Editing Engine:** core FFmpeg operations and a reliable first end-to-end render.
5. **Timeline System:** multitrack data model, editing operations, transitions, and dependency tracking.
6. **Audio & Captions:** music, source audio, mixing, captions, subtitles, and synchronization.
7. **AI Editing Brain:** staged media analysis, instruction interpretation, creative planning, and timeline generation.
8. **Creative Controls:** conversational and professional editing controls, storyboard approval, draft previews, and revisions.
9. **Advanced Editing:** effects, color grading, keyframes, and richer creative tools.
10. **Optimization & Release:** render reuse, resource monitoring, quality checks, cleanup, recovery, security, tests, and deployment readiness.

### Milestones

- After Phase 4: a basic working editor that can render a project.
- After Phase 6: a fuller traditional editing workflow.
- After Phase 8: an AI-assisted editing workflow with review and revision.
- After Phase 10: a tested, optimized first stable release.

A phase is complete only after its implementation and relevant tests pass. Roadmap status is tracked in the repository README.

## 13. Open technical questions to resolve during implementation

These are deliberately not treated as settled facts:

- Actual hosting CPU, RAM, disk, process, and timeout behavior under sustained rendering.
- Current Telegram Bot API upload/download limits applicable to the deployment.
- AI provider(s), if any, and their cost/privacy trade-offs.
- Supported codecs and render profiles on the host.
- Whether the host can support a web API and background render workers reliably.
- Cache size, retention periods, and concurrency limits.

Resolve these through small prototypes and tests before committing to production behavior.


## Zero-cost provider catalogue and enforcement

A curated provider catalogue records supported capabilities, free-access status, payment-method conditions, free-limit behavior, notes, and official documentation links. It distinguishes verified free allowances from conditional account-specific eligibility and excluded services. The default routing view exposes only verified offers; conditional providers require a separate account eligibility confirmation.

The fail-closed policy currently:
- permits OpenRouter only through `openrouter/free` or explicit `:free` model IDs;
- permits Cloudflare Workers AI model IDs only when they are not on the documented paid-billing-only blocklist;
- requires explicit Free-tier confirmation for Groq and Google Gemini;
- rejects unknown providers, empty model IDs, paid billing-enabled accounts, and excluded providers.

This is a policy foundation, not an automatic router or proof that an individual account is eligible. No adapter is activated, no credentials are configured, and no media is transmitted by catalogue checks. Provider terms and exact model eligibility must be revalidated before adding each adapter.


### Initial four-provider adapters

Groq and OpenRouter use the shared OpenAI-compatible structured-text transport. Groq requires explicit Free-tier confirmation and an exact account-approved model ID; its current Free Plan Limits page lists the gpt-oss and Qwen models, but exact limits remain account-specific. OpenRouter permits only `openrouter/free` or `:free` model IDs. Gemini uses the `generateContent` REST API, defaults to `gemini-3.8-flash` (currently listed as Free of charge for Standard input/output), rejects a project with Cloud Billing enabled, and requires explicit acknowledgement of Google's Free-tier data-use terms. Cloudflare remains a separate text adapter. These are optional adapters only: they are not automatically instantiated or routed, and no credentials are configured. No fifth provider is in scope until these four are tested.

### Capability-aware provider router

`ProviderRouter` accepts only explicitly configured targets. For each task it checks the requested capability against both the provider catalogue and the target, then applies the zero-cost model policy, account Free-tier confirmation, model allowlist, enablement, and billing checks. Provider preference order is supported. Fallback is permitted only for explicit `ProviderRouteUnavailable` / `FreeQuotaExceeded` exceptions; generic provider failures are not silently retried. This prevents invalid output or programming errors from being hidden by fallback. No adapters are registered or called by default, and there is no paid route.


### Cloudflare Workers AI text adapter

The optional `CloudflareWorkersAIProvider` implements the provider-neutral structured-text contract using Cloudflare's OpenAI-compatible Chat Completions endpoint. It accepts only the exact model IDs confirmed as available on Workers Free in Cloudflare's official changelog. The current free-model allowlist is three text-generation models; the Cloudflare catalogue therefore exposes only `TEXT` capability until a vision, speech, or embedding model is separately verified for Free-plan eligibility. The adapter validates the returned JSON against the requested Pydantic model, limits prompt sizes and request duration, and does not retry indefinitely. Cloudflare's documented daily free-allocation exhaustion error becomes `FreeQuotaExceeded`; temporary capacity/network failures become `ProviderRouteUnavailable`; paid-plan-required errors are surfaced as hard failures. No paid upgrade, AI Gateway credits, or fallback to a paid model is attempted. The official pricing page confirms the free daily allocation but does not establish whether every account can activate it without a payment method. The adapter therefore requires an explicit confirmation that the account is on Workers Free, paid billing is disabled, and access is available without adding a card. Credentials are optional settings only and the adapter is not auto-instantiated or connected to a project endpoint. No Cloudflare credentials have been added to the hosting environment. Adapter tests are included in the passing Phase 7 GitHub Actions suite; no live Cloudflare request has been made.


### Explicit four-provider router factory

`build_text_provider_router(settings)` is the explicit construction boundary for the initial four providers. It only creates a target when the relevant API credential, model eligibility, Free-plan confirmation, data-use consent (Gemini), and disabled-billing flags are present. Groq and Gemini require an exact comma-separated model allowlist supplied per account; an empty allowlist enables neither. OpenRouter is restricted to `openrouter/free` or a `:free` model ID. Cloudflare remains limited to its reviewed Free model allowlist and requires a confirmed card-free Workers Free account. The factory only constructs adapters; it performs no network calls and sends no project data. The returned router applies capability matching and safe fallback when a caller explicitly invokes it. These controls are configuration assertions, not independent verification of provider account billing state.


### Consent-gated AI Editing Brain entry point

`AIEditingBrain` interprets an explicit user instruction into the validated `EditingIntent` model using the four-provider free-only text router. The authenticated Mini App preview request requires `use_ai: true` before this remote text interpretation is attempted. The request sends the instruction and coarse technical asset metadata only; filenames, media bytes, keyframes, and thumbnails are excluded. The model cannot replace the original instruction, and its structured response is validated before deterministic local timeline generation. If no free provider is eligible or all safe routes are unavailable, the route returns a warning and uses the local deterministic interpreter. It remains preview-only and never saves or renders. The Mini App includes a separate explicit text-planning consent control; visual-frame analysis remains independently opt-in.


The Mini App includes separate consent controls for text planning and visual analysis. Text consent sends the instruction and coarse technical metadata only; it excludes filenames, original media, thumbnails, and frames. Visual consent separately sends up to six bounded storyboard thumbnails and the instruction to OpenRouter through a free-only model route. The UI explains that image content leaves the app. Visual analysis is blocked when OpenRouter paid billing is marked enabled. Both outputs remain preview-only and do not save or render the timeline.

### Review-only transition advice

CreativeDecisionPlanner now emits one TransitionSuggestion for each adjacent pair in its proposed shot sequence. Fast and normal pace use a direct-cut recommendation by default. Slow pace may suggest a short dissolve when the pair does not share the same tentative continuity label; a shared label favors a cut. The rationale explicitly distinguishes editorial heuristics from measured visual compatibility. Suggestions are preview metadata only and never create TimelineTransition records, alter clip positions, save, or render. Dissolve suggestions are marked as requiring overlap. The renderer currently supports dissolve only, and the planner does not create the overlap needed to apply one. The UI labels the section “preview only.”


### Visual narrative evidence validation

Before composing a role-aware sequence, CreativeDecisionPlanner now checks the coverage and diversity of frame-level narrative-role suggestions. It emits explicit preview warnings for partially matched scenes, fewer than two distinct non-unspecified roles, and missing opening/ending roles. It never synthesizes missing roles or claims a verified story arc. Existing preview warning rendering surfaces these messages; no timeline mutation or render behavior is added.


### Repetition-review signal

The planner groups exact normalized visual-description strings from matched storyboard frames and warns when multiple scenes share the same wording. This is intentionally a weak, explainable signal: language-model wording equality is not a visual duplicate detector. It never removes, trims, or reorders shots. The warning is preview-only and is rendered by the existing planning-warning UI.

### Advisory shot-diversity signal

Each proposed shot may carry a `diversity_score` relative to the previous proposed shot. The planner compares only descriptor categories present in both analyzed frames: normalized visible-subject sets, activity, setting, and composition. The score is the proportion of comparable categories that differ (0 means all comparable labels match; 1 means all differ). It is omitted when there are no comparable categories, and the first shot is unscored. This is a descriptive model-output comparison, not a visual-quality metric or a guarantee that footage looks different. It never changes sequence order or removes footage. The Mini App presents it as “descriptor diversity” and keeps the feature preview-only.

### Role-aware shot pacing

The review-only creative planner applies modest duration multipliers only when optional visual analysis supplies a suggested role: opening and ending 1.15×, transition 0.85×, development/unspecified 1.0× of the selected fast/normal/slow baseline. The selected range is still bounded by source-scene duration and remaining requested target duration. If a role is unavailable, the baseline duration is unchanged. This is a transparent heuristic, not motion-aware timing, verified narrative importance, or a timeline mutation. The shot rationale reports the adjusted role guideline.


### Local audio-energy candidates (Phase 7)

When the interpreted instruction explicitly requests music and a stored audio asset exists, the preview can analyze the first audio asset locally with FFmpeg. The analyzer downsamples to a 100 Hz mono float stream, calculates 100 ms RMS windows, and returns a bounded list of local energy-transient candidates (maximum 120, ten-minute analysis cap, 20-second process timeout). Candidates are not verified musical beats or BPM. Silence, decode errors, missing files, and timeouts are surfaced as warnings. No audio bytes are sent to providers; no timeline edits or renders are started.

### Preview-only audio cut alignment

The `CreativeDecisionPlanner.plan()` method accepts local audio-energy markers and creates bounded `AudioCutSuggestion` records for internal shot boundaries with a candidate within 0.35 seconds. Candidates are sorted, validated as finite/non-negative, and consumed at most once. The preview assumes the selected soundtrack begins at timeline time zero; this is a visible assumption, not verified synchronization. A weak match set emits a warning and leaves the pace-based shot sequence untouched. Suggestions never modify `ShotDecision` timing, timeline records, or render jobs. Energy peaks remain transient candidates, not confirmed musical beats or BPM.


### Balanced visual-analysis frame budget

The Mini App gathers extracted keyframes by source asset, then calls `select_balanced_keyframes()` before any consented OpenRouter visual request. The selector first allocates slots round-robin across assets, then chooses evenly spaced timestamps within each asset's extracted frame group, and finally interleaves the selected frames. It preserves source order and stops at the existing six-frame request limit. With two videos that each provide enough thumbnails, the request receives three frames from each rather than six from the first video; those three samples span the asset's available early, middle, and later timestamps instead of clustering at the beginning. A single allocated slot uses the group's midpoint. Uneven and empty groups are handled without wasting available slots. The helper does not mutate the source groups, does not perform extraction, and does not send frames itself. Visual analysis remains off by default and requires the separate explicit user opt-in. Unit and Mini App integration tests cover the selection policy.

### Local frame-difference activity signal

A separate local `MotionActivityAnalyzer` samples each analyzed video at 2 fps and computes per-scene mean/peak luminance difference using FFmpeg `tblend=all_mode=difference` and `signalstats`. The run is bounded to ten minutes, 1,200 samples, and 20 seconds. Results are low/moderate/high heuristic display bands plus sample counts and normalized means. This is not semantic motion recognition: camera movement, scene cuts, flicker, compression noise, and lighting changes can affect the signal. The Mini App exposes the measurements and the planner may apply a small pacing heuristic when a scene has at least three valid samples: low activity adds 5% to the pace target, moderate leaves it unchanged, and high activity reduces it by 10%. Sparse/invalid evidence leaves baseline pacing unchanged and emits a warning. When two scenes share the same suggested role and the same non-null visual score, measured activity is only a tie-breaker; visual score remains primary. This is not action recognition, semantic understanding, or a quality score; camera movement and recording artifacts can dominate the measurement. The output remains a review-only preview and never mutates the timeline, saves, renders, or transmits frames to an AI provider.

### Visual confidence and score disagreement safeguards

The Phase 7 creative planner now applies two conservative safeguards:

1. Frames reporting confidence below 0.50 are not used for editorial role ordering, visual-score ordering, diversity comparisons, or continuity suggestions. A warning reports how many frames were excluded. The 0.50 cutoff is an explicit engineering heuristic applied to an uncalibrated model-reported value; it is not a statistical guarantee.
2. If a frame's story-relevance and visual-interest scores differ by at least 0.50, the combined score is withheld and a warning is emitted. The planner does not average a large disagreement into an apparently precise score.

Higher reported confidence does not establish correctness. Remaining visual descriptions, roles, and scores are still subjective model suggestions. These safeguards affect preview planning only; they do not save, render, or apply edits.

#### Variance inside tentative continuity groups

For visual frames that share a model-assigned continuity-group label within the same source asset, the planner compares normalized non-empty activity and setting descriptions. If either descriptor varies across frames, it emits `continuity_observation_variance` for human review. This is deliberately not treated as proof of a contradiction: a continuous sequence can contain changing activities or settings, and the model's group label can itself be unreliable. The warning does not alter shot ordering, remove footage, or establish semantic continuity.

#### Visible-subject label variance inside tentative continuity groups

For frames sharing a model-assigned continuity-group label within one source asset, the planner compares normalized non-empty `visible_subjects` labels. If at least two frames have labels with no overlap, it emits `continuity_subject_variance`. This is only a review signal: subjects may enter or leave a scene, and the vision model may use different wording for the same subject. It is not face recognition, object identity tracking, or proof that continuity is broken. The warning does not change ordering, remove footage, or assert identities.
Continuity-group comparisons are strictly scoped by both source asset ID and the model-assigned group label. Reusing a label in another uploaded video cannot cause cross-asset subject or activity/setting comparisons.
#### Visual frame-reference integrity

The creative planner builds the exact set of frame IDs generated from the current preview's storyboard scenes. Visual results with IDs outside that set are ignored and reported as `unknown_visual_frame_reference`. If an expected frame ID appears more than once, all results for that ID are excluded and `duplicate_visual_frame_reference` is emitted. The planner does not choose the first or last duplicate, preventing response order from silently deciding which contradictory visual description drives editorial decisions. This is preview-only validation; it does not trigger additional provider calls or transmit media. Before the OpenRouter request is made, the adapter also validates submitted thumbnail identity as a complete set: IDs must be present on every frame or absent on every frame, and any supplied IDs must be unique. Mixed or duplicate submitted IDs fail locally before image upload. The all-absent legacy mode retains timestamp-based matching. For that legacy mode, every submitted timestamp must also have a non-overlapping +/-50 ms matching window; duplicate or near-colliding timestamps are rejected before upload. Blank/whitespace-only IDs cannot be mixed with stable IDs, and unique timestamp-only requests remain supported.
Visual frame matching also validates the model-reported timestamp against the timestamp attached to the referenced storyboard frame. A difference greater than 0.05 seconds causes the result to be excluded and emits `visual_frame_timestamp_mismatch`. This is defense-in-depth alongside the provider adapter's submitted-frame validation; the planner does not let a valid ID alone authorize a result describing a different moment.
