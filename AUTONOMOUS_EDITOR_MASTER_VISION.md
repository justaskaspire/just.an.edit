# just.an.edit — Autonomous Editor Master Vision

**Status:** Approved product direction; implementation gap audit required.
**Repository:** justaskaspire/just.an.edit
**Product:** Personal, Telegram-first, fully autonomous universal video editor.
**AI policy:** Cloud AI only, strictly $0. No paid APIs, credits, trials, subscriptions, or automatic billing.
**Hosting target:** Fadehost, subject to measured resource and capability limits.

> This document defines the intended product. It does not claim that the current application already provides these capabilities. Implementation, automated tests, and live-host verification must be tracked separately.

## 1. Product promise

The user uploads photos, videos, and optional audio, then gives a natural-language creative instruction. just.an.edit understands the media and the user's intention, acts like a professional film director and editing team, creates the edit, inspects the actual output, improves it when worthwhile, and delivers the finished video. The user should not need editing knowledge or manual timeline construction.

## 2. Confirmed product decisions

| Area | Decision |
|---|---|
| Editing | Fully autonomous by default; no manual timeline construction required |
| Understanding | Visual, audio, and cross-clip story understanding |
| Scope | Universal: social, cinematic, travel, music, documentary, advertising, vlog, slideshow, and more |
| Intelligence | Specialized agents coordinated by one central Director Brain |
| Creative authority | Behave like a professional film director; interpret intent and make decisions, including unspecified details |
| Quality | Quality-first; inspect, evaluate, improve, and rerender within limits |
| Memory | Advanced creative memory from preferences, corrections, and prior projects |
| AI infrastructure | Cloud AI only |
| AI cost | Strictly free; never use paid services or silently incur charges |
| Interface | Telegram chat and bot commands only; no Mini App or browser-based editor |
| Active session | One active project at a time |
| Upload behavior | Organize and inspect basic metadata, then wait; no creative editing until instructed |
| After delivery | Keep the project open and editable |
| Versions | Preserve completed versions and allow new variations from the same originals |
| Recovery | Try safe, genuinely free alternatives; disclose blockers honestly |
| Export | Adaptive recommendations with user overrides |

## 3. Project lifecycle and instruction gate

1. Create one active project.
2. Receive videos, photos, and optional audio.
3. Validate files, store originals safely, extract technical metadata, and create thumbnails where feasible.
4. Show the asset inventory and wait for the user's instruction.
5. Interpret the creative brief, destination, style, constraints, and must-keep/must-not-do requirements.
6. Analyze relevant visual, audio, and story information.
7. Direct and plan the edit.
8. Validate the plan and apply it to the editable timeline.
9. Render using controlled FFmpeg operations.
10. Inspect the actual output and make bounded improvements.
11. Deliver the video and keep the project open for further instructions and versions.

Uploads must never trigger creative editing by themselves. Basic intake work is allowed, but no creative timeline changes may occur before an explicit instruction. Persist project states such as collecting media, waiting for instruction, analyzing, planning, validating, editing, rendering, quality check, improving, delivering, completed, blocked, and cancelled. State must survive restarts and repeated Telegram updates must not start duplicate jobs.

## 4. Multi-agent intelligence

Agents are logical responsibilities; separate models or providers are not required. A shared eligible free model may perform multiple roles using structured tasks.

| Agent | Responsibility | Required output |
|---|---|---|
| Intake & Asset | Inventory files, validate metadata, detect unusable assets | Asset inventory and technical facts |
| Vision | Understand sampled frames, scenes, actions, objects, composition, salient moments | Timestamped observations with confidence |
| Audio | Understand speech, transcript, music, ambience, sound events, rhythm where supported | Timestamped audio observations |
| Story | Relate moments across assets and develop a coherent narrative | Story beats and ordering rationale |
| Director Brain | Interpret brief, resolve findings, choose creative treatment, enforce constraints | Versioned brief and decision record |
| Editor | Convert decisions into executable timeline operations | Validated timeline patch |
| Music & Sound | Place music/sounds, balance source audio, synchronize timing | Audio-track operations and provenance |
| Caption | Create accurate timed captions when requested or appropriate | Timed caption operations and transcript provenance |
| Quality | Inspect rendered output against brief and technical requirements | Evidence-backed quality report |
| Recovery Controller | Diagnose failures and select safe alternatives | Bounded retry plan and recorded fallback |

The Director Brain is the final coordinator. Explicit user instructions are binding. Routine, reversible choices should be autonomous by default. Do not ask the user to specify every editing detail. Ask one focused question only when a genuine ambiguity could materially change the user's intended meaning, violate an important constraint, or risk losing something important. Distinguish observed facts, inferred interpretations, and unknowns. Important observations should include asset and timestamp/time range, method, and confidence where available.

## 5. Real media understanding

**Visual:** Analyze actual visual content, not only filenames or technical metadata. Use bounded frame sampling and scene-change-aware sampling to identify, where supported, scenes, people, objects, places, activities, salient moments, composition, lighting, camera movement, blur, and continuity. Preserve timestamp mappings for editing decisions.

**Audio:** When audio is available and permitted, analyze speech and timestamps, music, silence, ambience, salient sounds, rhythm, mood, and synchronization where supported. Mood is an interpretation, not an objective fact. Do not infer speaker identity without reliable support.

**Story:** Relate evidence across clips and create a narrative structure appropriate to the brief. Do not force a conventional story onto a montage, abstract music edit, or documentary.

If semantic analysis is unavailable, say so. Offer a clearly labelled reduced-capability edit only if it can genuinely satisfy the request. Never pretend metadata-only planning is visual understanding.

## 6. Creative direction

The Director Brain may decide clip selection/order, story structure, pacing, cut points, transitions, framing, aspect ratio, speed changes, color treatment, music, sound effects, audio balance, captions, typography, overlays, and effects. Do not add effects merely to demonstrate capability. Every operation needs a reason connected to the brief. Preserve the user's intended meaning and important moments. Explicit instructions outrank inferred preferences.

### Autonomy default: unspecified choices are delegated to the agent

The user should be able to upload approximately 5–10 videos, optionally provide a music track, describe the desired result, and let just.an.edit do the complete edit. The agent—not the user—must select usable moments, decide clip order and cut points, create all tracks, place audio, choose transitions, and configure effects. Manual timeline construction is not part of the required user workflow.

If the user does not mention a creative element, that is **not** an instruction to omit it and **not** a reason to stop and ask. The Director Brain evaluates whether the element would improve this particular edit and makes the decision:

- **Background music:** If the user supplied music, analyze and use it when it fits the brief. If no music was supplied, decide whether music would improve the edit; use a genuinely free, appropriately licensed source only when one is actually available and verified. If no suitable free source is available, continue without it and disclose the limitation rather than blocking the edit.
- **Sound effects and ambience:** Add only when they support the scene, action, rhythm, or emotional intent. Avoid arbitrary or excessive effects.
- **Transitions, pacing, clip order, cuts, framing, color, captions, typography, and overlays:** Choose independently according to the footage and brief. Add captions or other elements when useful and appropriate; do not add them merely to fill space.
- **Audio balance:** Preserve meaningful source sound, mix music and effects appropriately, and avoid clipping or masking important speech.

The user may explicitly request, forbid, or constrain any of these choices; those instructions always override autonomous defaults. The agent should ask only about consequential ambiguity, not routine creative decisions. It must continue with the best feasible free alternative when an optional capability or asset is unavailable, and accurately report any limitation.

## 7. Executable timeline contract

The editable timeline is the single source of truth shared by AI planning, project persistence, and renderer. AI must emit typed, versioned timeline patches, never shell commands. Validate project and asset ownership, asset existence/type, source ranges, timeline positions, track compatibility, supported operations, frame precision, resource limits, and user-locked settings.

Apply changes transactionally. Save a revision with source revision, brief version, decisions, agent/provider metadata, warnings, and operations. Reject or safely repair invalid plans. Never silently ignore unsupported operations. The renderer must record which planned operations were executed, skipped, or degraded. A feature is not complete because it appears in a plan; it must be implemented and verified in the output.

## 8. Rendering and adaptive export

FFmpeg is the controlled execution engine and consumes validated timeline data. Recommend export settings using destination, source dimensions/frame rate/orientation, effects, available encoders/filters/fonts, host CPU/RAM/disk, and Telegram delivery constraints. Recommend the highest practical quality within measured capacity. Allow overrides but validate feasibility. Never promise unsupported resolutions or profiles. Keep originals immutable and preserve each version's timeline and export settings. Reuse cached work only when every relevant dependency and setting matches.

## 9. Quality-first bounded improvement

The quality loop must have explicit attempt, time, storage, and compute limits; it must never render forever. Technical checks should verify, where feasible, that output exists, can be probed/decoded, has expected duration and streams, includes required audio/captions, has no unexpected silent/black gaps, and can be delivered.

Creative evaluation compares the actual output with the brief: story coherence, key moments, pacing, music balance, caption accuracy, purposeful transitions, and ending. Creative scores are estimates; reports must explain evidence and reasons.

When a defect is found, rank it, map it to the responsible operation/agent, change only affected areas where safe, revalidate, rerender within limits, reinspect, and keep the better valid result. Stop when acceptance criteria pass, improvements are marginal, or a limit is reached. Never claim a check passed if it was not run.

## 10. Advanced creative memory

Maintain three scopes: (1) personal creative profile with user-approved preferences; (2) project memory containing observations, brief, decisions, corrections, revisions, and versions; (3) learning from explicit feedback and repeated corrections. Keep project memory separate from personal preferences. Ask before turning a one-off instruction into a lasting preference. Memory must be inspectable, editable, and deletable. Do not store secrets or sensitive personal information. Do not claim model training: learning means retrieving and applying stored preferences and outcomes. Current instructions always outrank memory.

## 11. Strictly free cloud AI

No paid APIs, credits, trials, subscriptions, or automatic billing. Verify current pricing, quotas, regional availability, data handling, and terms before enabling a provider. Maintain an explicit provider allowlist and kill switch. Never route to a paid endpoint as fallback. Track quotas and stop before paid usage. Minimize media data sent to providers and document what is transferred. Re-verify provider terms before deployment because free tiers change.

If all eligible free providers are unavailable, explain the limitation. A reduced-capability local workflow may be offered only when it can genuinely perform the task. Do not pretend cloud analysis happened.

## 12. Telegram experience, versions, and memory

Telegram is the only user interface. Natural language is primary, with bot commands for project state, timeline inspection, rendering, cancellation, settings, versions, and help. No browser editor or separate frontend is part of the product. Commands support project state, timeline inspection, rendering, cancellation, settings, versions, and help. After delivery, keep the project open. Follow-up instructions create new revisions or versions without overwriting originals or prior completed outputs. Only one project is active at a time; older projects may remain in history and be reopened sequentially.

## 13. Failure recovery and host limits

For every failure, capture the exact stage and diagnostics; classify it as input, provider, timeline validation, FFmpeg capability, host resource, storage, or Telegram delivery. Try another method only if free, safe, supported, and faithful to the user's intent. Record degradation, verify the alternative, and stop after bounded retries. Start with one heavy render at a time. Enforce file, duration, temporary-storage, and compute limits. Monitor CPU/RAM/disk, support cancellation, and clean temporary artifacts safely.

## 14. Security and privacy

Enforce owner-only Telegram bot authorization server-side. Keep tokens and provider credentials out of source control and logs. Use generated storage keys and path containment. Treat uploaded media and model outputs as untrusted. Never execute AI-generated shell commands. Make retention/deletion explicit. Disclose external AI data transfers and minimize logged content.

## 15. End-to-end acceptance criteria

1. Multiple supported videos/photos can be uploaded and inventoried.
2. The project remains idle until an explicit instruction.
3. A natural-language brief triggers actual visual and audio analysis with timestamped evidence.
4. The Director Brain builds a coherent creative direction from the actual media.
5. The Editor creates a valid timeline patch tied to real asset timestamps.
6. The persisted timeline contains the requested executable operations.
7. The renderer executes those operations and records evidence.
8. The Quality Agent inspects the actual rendered output.
9. A detected defect can trigger a bounded correction and rerender.
10. The final video is delivered or a verified delivery limitation is reported.
11. Follow-up instructions create new versions while preserving prior versions and originals.
12. Explicit feedback updates project memory; lasting preferences remain user-controlled.
13. Provider outage/quota exhaustion never triggers paid usage.
14. Automated tests and a live Fadehost end-to-end test pass under measured resource limits.

## 16. Implementation roadmap

| Workstream | Goal | Exit evidence |
|---|---|---|
| 0. Baseline audit | Map current code, tests, timeline, providers, commands, and render route to this vision | File-by-file gap matrix |
| 1. Instruction gate | Enforce one active project and wait-for-instruction behavior | Tests prove uploads never trigger creative edits |
| 2. Media intelligence | Add real frame/scene and audio understanding with verified free cloud capabilities | Timestamped observations from real test media; quota/privacy checks |
| 3. Director Brain | Combine brief, evidence, story, and memory into structured decisions | Reproducible decision records and constraint tests |
| 4. Executable edit plan | Convert decisions into validated timeline patches | Tests prove required operations execute and unsupported ones are rejected |
| 5. Render evidence | Link every planned operation to renderer behavior | Integration tests verify output and report degradation |
| 6. Quality loop | Inspect actual output and make bounded corrections | Fault-injection and output-inspection tests with hard limits |
| 7. Memory and versions | Preserve project context and user-approved preferences | Version restore and inspect/edit/delete memory tests |
| 8. Conversational controls | Make natural language primary with professional controls | Telegram-only end-to-end tests |
| 9. Host hardening | Verify Fadehost capabilities and optimize to measured limits | Live multi-asset AI-to-render-to-delivery test with resource measurements |

## 17. Current implementation reality and prohibited shortcuts

The Director integration branch now performs local scene-boundary analysis, creates shot decisions, builds a validated timeline, and automatically attempts render and Telegram delivery. External semantic frame analysis is explicitly opt-in per request with `/ai --visual`, is limited to six small sampled frames, and is only attempted through a zero-cost-eligible OpenRouter route with paid billing disabled. Without that flag, local scene boundaries must not be described as semantic understanding. The complete flow still requires CI and live-host verification.

Do not equate metadata-only planning with visual understanding, a generated plan with an executed edit, or a successful FFmpeg exit code with creative quality. Do not silently omit requested operations, start creative editing after upload, overwrite originals or prior versions, use paid AI, or run unbounded quality loops. Do not claim completion without tests and relevant deployment evidence.

Implementation changes should remain on feature branches. Update the README and this document as evidence changes. Do not merge or deploy without explicit user authorization.

**Definition of success:** A user uploads media, gives one natural-language instruction, and receives a coherent, genuinely AI-directed, technically verified video without manual editing or paid AI access.