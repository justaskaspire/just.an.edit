# just.an.edit

**just.an.edit** is a personal, AI-assisted video editor controlled through Telegram. It is designed for users who want to describe a creative vision in natural language, use precise editing controls when needed, review an editable timeline, and refine the result until it matches their intent.

The product is **mobile-first**: its visual editing workspace is a Telegram Mini App, with the Telegram bot providing conversation, project commands, previews, and final video delivery.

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

**Current focus: Phase 6 — Audio & Captions (in progress)**  
**Phase 7 — AI Editing Brain: implementation milestone complete (review-only scope); 6 of 10 phases are complete.**

| # | Phase | What it covers | Status |
|---|---|---|---|
| 1 | Foundation | Project structure, configuration, dependencies, shared data models, and application entry points. | ✅ Complete — implementation and GitHub Actions tests passed |
| 2 | Telegram Integration | Private bot, owner authentication, media intake, and instruction handling. | ✅ Complete — private Telegram bot and owner authentication implemented; deployment host must be checked against the current dashboard |
| 3 | Project Manager | Projects, media assets, folders, autosave, recovery, duplication, and revisions. | ✅ Complete — implementation and 59 tests passed |
| 4 | Editing Engine | Core FFmpeg operations and a reliable first end-to-end render. | ✅ Complete — FFmpeg, FFprobe, and libx264 verified; user confirmed single-clip and two-clip renders; CI passed |
| 5 | Timeline System | Multitrack timeline, clip editing, supported transitions, rendering, and Mini App timeline controls. | ✅ Complete — timeline models and operations, video/image compositing, constrained dissolves, authenticated Mini App API, mobile-first timeline UI, touch drag/trim, zoom, frame-aware editing, transition create/delete controls; GitHub Actions passed and user confirmed the Mini App loads on the tested host |
| 6 | Audio & Captions | Original audio, music, sound effects, mixing, captions, subtitles, and synchronization. | 🟡 In progress — audio mixing and timed caption implementation; 106 tests pass and Mini App build succeeds |
| 7 | AI Editing Brain | Instruction interpretation, bounded media analysis, creative planning, and reviewable edit proposals. | ✅ Complete — bounded review-only planning, four-provider $0-only text routing, separately consented OpenRouter vision, storyboard/keyframes, motion/audio evidence, shot sequencing, cut/transition advice, balanced six-frame sampling, privacy/identity validation, and no-save/no-render guarantees. Latest CI `51164353591`: 332 Python tests passed; Mini App production build passed. Semantic story understanding and applying proposals to the editable timeline are explicitly outside this milestone. |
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
- An authenticated Telegram Mini App API with server-side `initData` validation and owner-only access.
- A mobile-first React/TypeScript Mini App with project/media views, video/image tracks, clip selection, touch drag/trim, split/delete, zoom, frame-aware editing, and dissolve creation/deletion controls.

GitHub Actions verified the Python tests, FFmpeg integration tests, and frontend build on the Phase 5 branch. The user deployed the branch to Fadehost and confirmed that the Mini App loads. The live Fadehost timeline-render path has not been separately confirmed. Audio rendering and captions are intentionally Phase 6 work. Only the currently implemented dissolve layout is supported; broader transition types/layouts remain future work.

### Phase 7 current checkpoint — 23 December 2026

**Working branch:** `feature/ai-editing-brain`  
**Latest verified commit:** `f2c6e48b5cec6c5fc63e12a373636be75d7124b5` (23 December 2026).

The latest verified checkpoint clarifies automatic routing to an eligible configured free text provider and keeps text and visual opt-ins independent. The planner safely ignores malformed audio-evidence collections and objects with ambiguous truth values, and reports why beat-alignment suggestions were skipped. Shot rationales are now composed compactly instead of being silently sliced at 240 characters; the tie-break explanation and weak-evidence caveat are preserved. A regression assertion checks that the complete explanation remains present and the rationale stays within its schema limit.

A new balanced visual-frame selector distributes the OpenRouter six-frame request budget round-robin across analyzed source videos. This prevents the first video from consuming all six slots and leaving later videos without visual evidence. The selected timestamps are spread across each asset's available range, frame order is preserved, input groups are not mutated, and the existing six-frame hard cap remains in force. The Mini App integration test verifies an alternating three-plus-three allocation for two videos, with each video's selected timestamps spread across its available early, middle, and later samples. This changes only which already-extracted thumbnails are selected after the user explicitly opts into visual analysis; it does not broaden consent or transmit frames by default.


The planner now treats model-generated continuity labels as source-asset-local: a label reused in two different videos cannot make the transition planner assume those shots are continuous. Cross-asset transitions therefore keep the conservative default unless there is evidence within the same source asset. Shot rationale composition was also shortened at the source and no longer slices completed text; tests verify the full motion caveats remain inside the 240-character schema limit.

**Latest CI:** [run `51164353591`](https://github.com/justaskaspire/just.an.edit/actions/runs/51164353591) for commit `f2c6e48` completed successfully. **332 Python tests passed**, with one Starlette/httpx deprecation warning; the Mini App TypeScript/Vite production build also passed. The suite also verifies that neither text nor vision providers are called without explicit opt-in, and that filenames, storage paths, and Base64 media data are excluded from text-provider prompts. The rationale, continuity, frame-identity, timestamp, and thumbnail-response privacy regressions remain covered.

**Acceptance result:** the current branch head `f2c6e48b5cec6c5fc63e12a373636be75d7124b5` passed CI run `51164353591` (332 tests and Mini App production build). The latest consent regressions verify that text and vision providers are not invoked by default and that private filenames, storage paths, and Base64 media data do not enter text-provider prompts; storyboard thumbnail bytes also remain excluded from Mini App responses. **Phase 7 exit boundary:** consent separation, provider routing, frame-reference integrity, and preview-only behavior are covered by automated tests. Phase 7 does not claim semantic story understanding, live-provider availability, automatic timeline application, saving, or rendering. Those capabilities require later phases and explicit user approval.

**Provider and safety state:** The initial testing set remains Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI; this is not a permanent provider limit. Maintain the strict $0-only rule and no paid fallback. No provider credentials are configured on hosting and no live provider calls or external media transmissions have been confirmed. Text and visual analysis require separate explicit consent. No merge or deployment has been performed.

### Phase 7 implementation notes

The `feature/ai-editing-brain` branch is based on `feature/audio-captions`. The AI-planning foundation includes a conservative instruction interpreter, technical metadata analyzer, draft timeline generator, bounded FFmpeg scene-boundary detection, storyboard generation, and temporary low-resolution keyframe extraction. The Telegram `/ai <instruction>` command and authenticated Mini App `POST /api/miniapp/projects/{project_id}/ai/plan` endpoint return a preview only; they do not save the timeline or start rendering.

The initial provider scope is limited to Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI. Structured-text adapters, explicit free-only model/account gates, a provider router, and a factory are implemented. Automatic fallback is allowed only for explicit route-unavailable or free-quota errors; generic errors stop the operation. No paid fallback exists. Groq and Gemini remain conditional on account-specific Free-tier eligibility and approved model IDs; Gemini additionally requires acknowledgement of Google's Free-tier data-use terms. Cloudflare requires confirmation of Workers Free eligibility and no paid billing. These flags are configuration assertions, not independent verification of provider account billing state.

A deterministic creative shot planner now turns detected storyboard intervals and the requested pace/target duration into a separate review-only shot sequence. It proposes source trims centered on representative keyframes, uses initial pace heuristics (fast 2.5s, normal 4s, slow 6s), caps proposals at 24 decisions, and reports when detected scenes cannot meet the requested duration. Visual-model summaries and opportunities are attached as context only; they do not prove story meaning or automatically alter the editable timeline. The Mini App displays each proposed source asset, scene, source in/out range, proposed timeline position, duration, and rationale. The existing editable timeline remains unchanged and no render is started.\n\nThe Mini App has separate consent controls for text planning and visual analysis. Text consent sends the instruction and coarse technical media metadata only; it excludes filenames, original media, thumbnails, and frames. Visual consent separately requests that up to six bounded storyboard thumbnails and the instruction be sent to OpenRouter using a free-only model route. Visual analysis is blocked when OpenRouter paid billing is marked enabled. The vision adapter also rejects non-finite response timestamps and references to frames that were not submitted. Both results remain preview-only. If no eligible free text provider is available, the preview uses the local deterministic interpreter and shows a warning. The provider adapters, separate visual-consent UI, paid-billing hard stop, and validation hardening passed GitHub Actions at commit `b4ebe2884ce19b0bb72bfa2958af06783f5d4541` (run `51095729666`): **230 Python tests passed**, with one Starlette/httpx deprecation warning, and the Mini App TypeScript/Vite production build succeeded. No provider credentials have been added to hosting and no external provider calls have been made.

The authenticated Mini App preview also uses a balanced visual-frame selector: its six-frame OpenRouter request budget is allocated round-robin across the analyzed source videos, preserving timestamp order within each asset. This avoids allowing the first video's extracted thumbnails to consume the complete project-wide vision budget. It does not increase the six-frame limit, change the separate visual-consent requirement, or send any frame when visual analysis is not explicitly requested. A route-level regression test verifies that two videos receive three selected frames each.

### Phase 6 implementation notes

The current `feature/audio-captions` branch implements per-clip audio volume, mute, and fades; source audio preservation; dedicated audio tracks; timeline placement and basic mixing; and audio metadata inspection for Telegram audio uploads. Timed captions are persisted in timeline revisions with start/end times, top/center/bottom placement, font size, text color, and optional outline/background treatment. The authenticated Mini App API supports caption create/update/delete, and the Mini App exposes add/edit/delete controls. The renderer burns captions using a generated ASS subtitle file and the FFmpeg `ass` filter; temporary caption files are removed after rendering.

GitHub Actions on the current implementation passed the Mini App production build and **106 Python tests**, including real FFmpeg audio-mix and caption-render integration tests. This is CI verification, not a live deployment test. The active host's FFmpeg build must still be checked for the ASS/libass filter before Phase 6 can be considered deployment-ready.

### Phase 6 scope

Implement audio and caption capabilities on top of the Phase 5 timeline:

- Preserve or remove source audio per clip.
- Add music and sound-effect assets as timeline audio clips.
- Support per-clip volume, mute, fades, and basic mixing.
- Keep audio aligned with video timing, trims, and playback duration.
- Add text/caption and subtitle data with timing and styling.
- Render captions/subtitles and mix supported audio tracks through controlled FFmpeg filter graphs.
- Expose usable audio/caption controls through the Telegram bot and Mini App where practical.
- Add tests for audio presence, mixing, timing, fades, caption rendering, and unsupported cases.

Phase 6 must remain usable without a paid AI provider. Start with deterministic editing controls and validated timeline data; AI-generated captions or audio decisions can be added in later phases.

### Status key

- ⚪ Not started
- 🟡 In progress
- ✅ Completed

A phase is marked complete after its scoped implementation and relevant automated tests pass, with deployment checks recorded separately. See [TECHNICAL_BLUEPRINT.md](TECHNICAL_BLUEPRINT.md) for the detailed product and architecture plan.

## Deployment configuration

The deployment host and deployment configuration must be confirmed against the current hosting dashboard before release. The Phase 6 baseline branch is `feature/audio-captions`; Phase 7 work is isolated on `feature/ai-editing-brain`. The completed Phase 5 baseline remains on `feature/timeline-system`. The Mini App is served by the FastAPI application when the frontend build output exists. Use `python main.py` as the start command and build the frontend with:

```sh
cd miniapp && npm install --no-package-lock && npm run build
```

Configure secrets in the hosting dashboard, never in source control:

- `BOT_TOKEN`: Telegram bot token.
- `OWNER_TELEGRAM_ID`: numeric Telegram user ID authorized to use the bot.
- `MINIAPP_URL`: public HTTPS Mini App URL used by the bot's Web App button.

Persistent data paths should point to the host's persistent storage area, not the checked-out application source directory. Confirm the actual mount path and limits in the current hosting dashboard before configuring them.


### Zero-cost provider policy

The AI provider layer now includes a curated provider catalogue and a fail-closed cost policy. The catalogue distinguishes currently documented free allowances from providers whose eligibility depends on the user's account and selected model. Only verified offers are returned by default for automatic routing.

- **Cloudflare Workers AI:** documented Workers Free allocation of 10,000 Neurons/day. Requests beyond the free allowance fail on Workers Free; models that require paid billing are blocked by the policy.
- **OpenRouter:** only `openrouter/free` or explicit `:free` model routes pass the policy.
- **Groq and Google Gemini:** listed as conditional, not automatically routed. The account must be confirmed to remain on its unpaid Free tier and the selected model must have an active free quota.
- **Mistral API and Hugging Face Inference Providers:** excluded from automatic routing under the strict $0 rule because the reviewed offers do not satisfy the no-paid-usage/no-pay-as-you-go requirement.

This catalogue is intentionally conservative, not an exhaustive claim that every AI service has been discovered. Provider terms, model availability, region support, quotas, and privacy policies can change. Recheck official provider pages before enabling an adapter. No provider is activated by this catalogue, no API key is configured, and no media is sent externally by these changes.


### Capability-aware routing

The provider router now filters configured adapters by task capability, provider catalogue support, explicit enablement, model eligibility, account Free-tier confirmation, and billing state. It supports a preferred-provider order without enabling providers automatically. It only falls back when an adapter raises the explicit `ProviderRouteUnavailable` or `FreeQuotaExceeded` signal; generic errors are surfaced immediately. There is no paid fallback path. Conditional providers such as Groq and Gemini additionally require an explicit per-account model allowlist. This router is infrastructure only: no production adapter is registered by default, and no provider call is made unless application code explicitly supplies enabled targets and executes a task.


### Initial four-provider adapter set

The initial implementation and test scope is intentionally limited to **Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI**. Each has a structured-text adapter, and the factory applies provider-specific Free-tier, billing, model-allowlist, and consent gates. OpenRouter accepts only free routes. Groq and Gemini require account confirmation and exact model allowlists; Gemini also requires explicit acknowledgement of Google's Free-tier data-use terms. Cloudflare requires confirmation of Workers Free eligibility and no paid billing. Adapter and factory tests are passing in GitHub Actions; the latest verified run passed 230 Python tests and the Mini App production build. No credentials are configured and no live provider request has been made.

### Cloudflare Workers AI adapter

A first Cloudflare Workers AI **text-only** adapter is implemented on `feature/ai-editing-brain`. It uses the OpenAI-compatible Chat Completions endpoint and validates responses against the requested Pydantic model. The adapter accepts only the three model IDs currently confirmed by Cloudflare's official Free-plan changelog: `@cf/zai-org/glm-4.7-flash`, `@cf/google/gemma-4-26b-a4b-it`, and `@cf/nvidia/nemotron-3-120b-a12b`. The adapter defaults to GLM 4.7 Flash.

Cloudflare documents a 10,000-Neuron daily Free allocation; when exhausted, Free-plan requests fail rather than automatically upgrading. The adapter maps that quota error to a safe no-paid-fallback signal. It also maps temporary capacity errors to a safe fallback signal. It does not create a Worker, enable billing, add credits, register itself automatically, or send project data unless application code explicitly instantiates and calls it with credentials.

Only text capability is currently exposed for Cloudflare in the provider catalogue. Although Workers AI has other vision, audio, and embedding models, this adapter does not claim those are eligible under the verified Free model allowlist. Cloudflare's public pricing docs do not confirm whether every account can activate the Free plan without a payment method. The adapter therefore requires explicit confirmation that the account is on Workers Free, has no paid billing enabled, and can use the service without adding a card. No Cloudflare API key or account ID has been added to hosting. The adapter tests are included in the passing Phase 7 GitHub Actions test suite; no live Cloudflare request has been made.


### Explicit provider router construction

`build_text_provider_router(settings)` now constructs only the four initially approved text adapters when their individual configuration gates are satisfied. No credentials means no enabled routes. Groq and Gemini require exact comma-separated account-approved model IDs in addition to Free-tier confirmation; Gemini also requires explicit acknowledgement of Google's Free-tier data-use terms. OpenRouter accepts only its free route and can be disabled when paid billing is enabled. Cloudflare requires account credentials, explicit Workers Free confirmation, and the paid-billing flag to remain false. The factory does not make provider calls or transmit media; callers must still explicitly execute a router operation. Vision remains a separate consent-gated capability and is not automatically registered as a text route.


### Consent-gated text AI planning

The authenticated Mini App AI-plan request accepts `use_ai: true` to explicitly request text-based interpretation through the configured four-provider free-only router. This consent sends the user's instruction and coarse technical media metadata (asset index, kind, duration, dimensions, audio presence) only. It does not send filenames, media bytes, thumbnails, or frames. If no eligible provider is configured or free routes are unavailable, the preview falls back to the local deterministic interpreter and returns a warning. AI output is validated as `EditingIntent`, and the original instruction is preserved. The result remains preview-only: no timeline save and no render. The Mini App includes a separate explicit text-planning consent control; visual-frame analysis remains independently opt-in.


The Mini App now includes an explicit AI text-planning consent checkbox. The user must enter an instruction and check the notice before the app sends the instruction plus coarse technical media details to the configured text provider. The notice states that files, photos, thumbnails, and filenames are not sent for this request. The result is displayed as a preview and remains unsaved/unrendered. Visual-frame analysis remains a separate feature and is not activated by this checkbox.

### Review-only transition suggestions

The AI editing preview now proposes a conservative transition between each adjacent shot. Normal/fast pacing defaults to a direct cut; slow pacing may suggest a short dissolve unless adjacent frames share the same tentative visual-continuity label. These are editorial suggestions only: they do not create timeline transitions, change clip positions, save, or render. A suggested dissolve requires overlapping clips; the current timeline renderer supports dissolve only, and the generated shot sequence is not automatically overlapped. Visual labels are model suggestions, not proof of identity or continuity. Tests cover the default cut, slow-pace dissolve advice, and same-group cut preference.


### Visual sequence evidence warnings

The review-only shot planner now reports incomplete visual narrative evidence instead of silently implying a complete story arc. It warns when frame analysis covers only part of the detected scenes, when fewer than two distinct narrative roles are suggested, and when no opening or ending role is available. Missing roles are never fabricated; the planner retains its documented fallback ordering and displays the warnings in the existing preview. These warnings do not prove that the suggested roles are correct, and the proposal remains unsaved and unrendered.


### Repetition review in shot proposals

When optional visual analysis returns identical normalized frame-description wording for multiple scenes, the planner adds a repetition-review warning. This is only a wording match, not proof that the footage is identical. The planner keeps every shot and does not silently remove or reorder scenes based on this signal. The Mini App displays the warning in the existing preview warning list.

### Advisory shot-diversity signal

The shot proposal now includes an optional descriptor-diversity score for each shot after the first when adjacent analyzed frames share comparable metadata. It compares only model-provided visible-subject labels, activity, setting, and composition. The score is the fraction of comparable descriptor categories that differ; it is not a quality score, proof of visual variety, or a reason to reorder/remove shots. Missing descriptors produce an unscored result. The Mini App labels it as descriptor diversity. This remains preview-only.

### Role-aware shot pacing

When optional visual analysis supplies a scene role, the preview varies the baseline pace target modestly: opening and ending shots use 1.15×, transition shots 0.85×, and development/unspecified shots 1.0×. Each duration remains capped by the source scene and any requested total duration. Without a visual role, the original fast/normal/slow baseline is unchanged. This is a transparent editorial heuristic, not motion-aware timing or a claim about the scene's true importance; it remains preview-only.


The Phase 7 preview now has a bounded local audio-energy analyzer for a selected music asset when the instruction explicitly requests music. It extracts a low-rate mono energy envelope with FFmpeg, limits analysis to ten minutes, and returns up to 120 transient candidates for review. These are energy changes only—not verified beats, BPM, or musical downbeats—and the original audio is not sent to an AI provider. The analysis does not modify the timeline or start a render.

### Preview-only music timing suggestions

When local audio-energy analysis returns transient candidates, the shot planner checks whether any fall within 0.35 seconds of proposed internal cuts. It displays nearby candidates as optional timing suggestions and leaves every original shot duration and timeline position unchanged. Each marker can support at most one cut. The preview explicitly assumes the soundtrack starts at timeline zero; if that assumption is wrong, the suggestions are not synchronized. Energy transients are not confirmed beats or downbeats. Weak or missing matches retain the original pace-based timing and produce a warning. No timeline edits or renders are performed.


### Local scene motion-activity measurements

The AI preview now measures coarse frame-to-frame luminance differences locally for each detected video scene. FFmpeg samples at 2 frames per second, uses a difference blend and signal statistics, and aggregates the samples into low/moderate/high activity bands. Analysis is bounded to ten minutes, at most 1,200 samples, and a 20-second timeout. This signal is affected by camera movement, cuts, flicker, and compression noise; it does not identify actions, understand scene meaning, or prove that a scene is truly static. The shot planner now uses a deliberately small pacing adjustment only when a scene has at least three valid local samples: low activity adds 5% to the pace target, moderate leaves it unchanged, and high activity reduces it by 10%. When two scenes have the same non-null visual score and the same suggested narrative role, higher measured activity is used only as a tie-breaker; the visual score remains primary. This is a weak timing heuristic, not action recognition, a quality score, or proof of meaningful movement. Missing/sparse measurements retain the original pace and produce a warning. The Mini App shows the evidence used for each shot. The proposal remains preview-only: no timeline state changes, saves, or renders occur, and no frames are uploaded to an AI provider.

#### Visual confidence and conflicting observations

- Visual frames with model-reported confidence below 0.50 are excluded from editorial role ranking, visual-score ranking, diversity comparison, and continuity suggestions. The planner emits a warning instead of treating low-confidence observations as reliable evidence.
- The 0.50 cutoff is an explicit conservative engineering heuristic, not a statistically calibrated confidence threshold.
- When story-relevance and visual-interest scores for one frame differ by at least 0.50, the combined visual score is withheld and a warning is shown; the planner does not average away a large disagreement.
- These safeguards do not prove that higher-confidence observations are correct. All model-provided descriptions, roles, and scores remain subjective suggestions for human review.

- **Tentative continuity variance check:** within one source video and one model-assigned continuity group, differing non-empty activity or setting descriptions now produce a review warning. The planner does not assume the group is wrong, claim the observations are contradictory facts, or automatically split/reorder shots. Real scenes can change over time.

- **Tentative subject-label variance check:** within one source video and one model-assigned continuity group, frames with non-empty visible-subject labels that have no normalized label overlap now produce a review warning. Different labels may reflect subjects entering/leaving or alternate wording; this is not identity recognition and does not prove a continuity break. The planner does not reorder or remove shots.
- Continuity checks are scoped to a single source asset. Reusing the same continuity-group text in another uploaded video never causes cross-video comparisons.
- **Visual frame-reference integrity:** AI visual results are matched only to frame IDs generated for the current preview. Unknown IDs are ignored with a warning. Duplicate results for the same expected ID are all excluded as ambiguous rather than selecting one arbitrarily.
- **Thumbnail response privacy:** extracted storyboard JPEGs remain server-side for the optional, separately consented OpenRouter vision request. Their base64 image bytes are not included in the Mini App preview response, avoiding unnecessary media transfer to the browser.
- **Visual timestamp integrity:** a result must reference a storyboard frame generated for this preview and its reported timestamp must be within 50 ms of that frame's timestamp. Mismatched results are ignored with a warning, even if the frame ID itself is valid.
- **Vision request identity preflight:** before any thumbnail is transmitted, the OpenRouter adapter requires either a stable frame ID on every submitted thumbnail or no IDs on any thumbnail (legacy timestamp-only mode). Mixed ID modes and duplicate submitted IDs are rejected locally before the HTTP request, preventing ambiguous image-to-result matching and avoiding unnecessary media transmission. Timestamp-only mode is accepted only when submitted timestamps are separated by more than the 100 ms combined matching window; duplicate or near-colliding timestamps and blank/mixed IDs are rejected before upload. Unique timestamp-only legacy requests remain supported.
