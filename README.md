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

**Current focus: Phase 7 — AI Editing Brain (in progress)**  
**Phase 6 — Audio & Captions remains in progress; 5 of 10 phases are fully complete.**

| # | Phase | What it covers | Status |
|---|---|---|---|
| 1 | Foundation | Project structure, configuration, dependencies, shared data models, and application entry points. | ✅ Complete — implementation and GitHub Actions tests passed |
| 2 | Telegram Integration | Private bot, owner authentication, media intake, and instruction handling. | ✅ Complete — private Telegram bot and owner authentication implemented; deployment host must be checked against the current dashboard |
| 3 | Project Manager | Projects, media assets, folders, autosave, recovery, duplication, and revisions. | ✅ Complete — implementation and 59 tests passed |
| 4 | Editing Engine | Core FFmpeg operations and a reliable first end-to-end render. | ✅ Complete — FFmpeg, FFprobe, and libx264 verified; user confirmed single-clip and two-clip renders; CI passed |
| 5 | Timeline System | Multitrack timeline, clip editing, supported transitions, rendering, and Mini App timeline controls. | ✅ Complete — timeline models and operations, video/image compositing, constrained dissolves, authenticated Mini App API, mobile-first timeline UI, touch drag/trim, zoom, frame-aware editing, transition create/delete controls; GitHub Actions passed and user confirmed the Mini App loads on the tested host |
| 6 | Audio & Captions | Original audio, music, sound effects, mixing, captions, subtitles, and synchronization. | 🟡 In progress — audio mixing and timed caption implementation; 106 tests pass and Mini App build succeeds |
| 7 | AI Editing Brain | Instruction interpretation, media analysis, creative planning, and structured timeline generation. | 🟡 In progress — deterministic planner, storyboard/keyframes, free-only provider router, text adapters for Groq/OpenRouter/Gemini/Cloudflare, and optional OpenRouter vision; provider tests and Mini App consent UI remain unfinished |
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

### Phase 7 implementation notes

The `feature/ai-editing-brain` branch is based on `feature/audio-captions`. The first AI-planning foundation includes a conservative instruction interpreter, technical metadata analyzer, and draft timeline generator. The `/ai <instruction>` Telegram command and authenticated Mini App `POST /api/miniapp/projects/{project_id}/ai/plan` endpoint return a preview only: they do not save the timeline or start rendering. The initial interpreter is rule-based and extracts only explicit preferences; it is not yet connected to a language model. A provider-neutral structured-output interface and explicit provider registry now define how optional AI services can be added; no provider is registered or enabled by default, and no API key or paid service is required for the current baseline. Media analysis reports stored technical metadata and the authenticated Mini App AI-planning preview now runs bounded, low-memory FFmpeg scene-boundary detection asynchronously for up to two stored videos. It returns compact storyboard intervals and up to six low-resolution JPEG keyframe thumbnails per analyzed video (up to two videos). Extraction runs locally through FFmpeg with per-frame time and byte limits; temporary files are deleted after extraction. Thumbnail data is included in the authenticated preview response, and no original media, timeline, or render job is changed. Missing media and FFmpeg failures appear as preview warnings. Scene boundaries are visual-change candidates only; they do not identify people, objects, actions, or story meaning. The optional OpenRouter vision adapter is wired to the authenticated AI-plan API behind the explicit request field `analyze_visuals: true`. It remains off by default. When enabled, the server sends at most six extracted JPEG thumbnails to OpenRouter using `OPENROUTER_API_KEY` and the configured `OPENROUTER_VISION_MODEL` (default `openrouter/free`); the adapter rejects paid model IDs. If the key or frames are missing, the preview returns a warning and sends nothing. The provider is not called by Telegram `/ai`, no key has been added to hosting, and no video frames are sent unless a user explicitly opts in on the API request. The Mini App consent control is not yet implemented, so the feature is not exposed as a UI toggle yet. External free-model availability and rate limits can change. The planner still returns a preview only and does not save the timeline or start a render. Automated test and frontend build results must be checked before treating this work as verified.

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

The initial test scope is intentionally limited to **Groq, OpenRouter, Google Gemini, and Cloudflare Workers AI**. Groq and OpenRouter use the shared OpenAI-compatible structured-text transport; OpenRouter accepts only `openrouter/free` or `:free` routes. Groq requires the account to be confirmed on its Free plan and the exact model to be present in an explicit per-account allowlist. Google's Gemini adapter uses `generateContent`, defaults to `gemini-3.8-flash` (listed as Free of charge on Google's current pricing page), rejects projects with Cloud Billing enabled, and requires explicit acknowledgement that Free-tier prompts may be used to improve Google's products. Cloudflare uses its separate text adapter and model allowlist. These adapters are exported and configured but are not automatically instantiated, registered, or called. No API credentials have been added to hosting. Provider tests and end-to-end routing are still pending.

### Cloudflare Workers AI adapter

A first Cloudflare Workers AI **text-only** adapter is implemented on `feature/ai-editing-brain`. It uses the OpenAI-compatible Chat Completions endpoint and validates responses against the requested Pydantic model. The adapter accepts only the three model IDs currently confirmed by Cloudflare's official Free-plan changelog: `@cf/zai-org/glm-4.7-flash`, `@cf/google/gemma-4-26b-a4b-it`, and `@cf/nvidia/nemotron-3-120b-a12b`. The adapter defaults to GLM 4.7 Flash.

Cloudflare documents a 10,000-Neuron daily Free allocation; when exhausted, Free-plan requests fail rather than automatically upgrading. The adapter maps that quota error to a safe no-paid-fallback signal. It also maps temporary capacity errors to a safe fallback signal. It does not create a Worker, enable billing, add credits, register itself automatically, or send project data unless application code explicitly instantiates and calls it with credentials.

Only text capability is currently exposed for Cloudflare in the provider catalogue. Although Workers AI has other vision, audio, and embedding models, this adapter does not claim those are eligible under the verified Free model allowlist. Cloudflare's public pricing docs do not confirm whether every account can activate the Free plan without a payment method. The adapter therefore requires explicit confirmation that the account is on Workers Free, has no paid billing enabled, and can use the service without adding a card. No Cloudflare API key or account ID has been added to hosting. The new adapter tests have been written but have not yet been executed by CI or locally.


### Explicit provider router construction

`build_text_provider_router(settings)` now constructs only the four initially approved text adapters when their individual configuration gates are satisfied. No credentials means no enabled routes. Groq and Gemini require exact comma-separated account-approved model IDs in addition to Free-tier confirmation; Gemini also requires explicit acknowledgement of Google's Free-tier data-use terms. OpenRouter accepts only its free route and can be disabled when paid billing is enabled. Cloudflare requires account credentials, explicit Workers Free confirmation, and the paid-billing flag to remain false. The factory does not make provider calls or transmit media; callers must still explicitly execute a router operation. Vision remains a separate consent-gated capability and is not automatically registered as a text route.


### Consent-gated text AI planning

The authenticated Mini App AI-plan request accepts `use_ai: true` to explicitly request text-based interpretation through the configured four-provider free-only router. This consent sends the user's instruction and coarse technical media metadata (asset index, kind, duration, dimensions, audio presence) only. It does not send filenames, media bytes, thumbnails, or frames. If no eligible provider is configured or free routes are unavailable, the preview falls back to the local deterministic interpreter and returns a warning. AI output is validated as `EditingIntent`, and the original instruction is preserved. The result remains preview-only: no timeline save and no render. The Mini App consent control is not yet implemented; API callers must set the flag explicitly.


The Mini App now includes an explicit AI text-planning consent checkbox. The user must enter an instruction and check the notice before the app sends the instruction plus coarse technical media details to the configured text provider. The notice states that files, photos, thumbnails, and filenames are not sent for this request. The result is displayed as a preview and remains unsaved/unrendered. Visual-frame analysis remains a separate feature and is not activated by this checkbox.
