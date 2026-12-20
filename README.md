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

**Current phase: 3 — Project Manager**  
**Overall progress: 2 of 10 phases completed**  
Phases 1 and 2 are complete. Phase 2 was verified in the live Bothosting deployment: the private Telegram bot starts and responds to `/start`. Phase 3 implementation is now underway on `feature/project-manager`.

| # | Phase | What it covers | Status |
|---|---|---|---|
| 1 | Foundation | Establish the project structure, configuration, dependencies, shared data models, and application entry points. | ✅ Completed — implementation and GitHub Actions tests passed |
| 2 | Telegram Integration | Connect the private bot, authenticate the owner, and receive media and editing instructions. | ✅ Completed — deployed on Bothosting; live `/start` response verified |
| 3 | Project Manager | Manage multiple projects, media assets, folders, autosave, recovery, duplication, and revisions. | 🟡 In progress — project/media persistence, folders, autosave, revision recovery, and independent-media project duplication implemented; Phase 3 CI verification pending |
| 4 | Editing Engine | Build reliable FFmpeg operations for combining, trimming, transforming, and rendering media. | ⚪ Not started |
| 5 | Timeline System | Define editable multitrack timelines, clip timing, transitions, dependencies, and timeline revisions. | ⚪ Not started |
| 6 | Audio & Captions | Handle original audio, music, sound effects, mixing, captions, subtitles, and synchronization. | ⚪ Not started |
| 7 | AI Editing Brain | Interpret instructions, analyze media creatively, plan stories, and generate structured editing timelines. | ⚪ Not started |
| 8 | Creative Controls | Deliver conversational, advanced, and professional controls; support approval, revisions, and hybrid decisions. | ⚪ Not started |
| 9 | Advanced Editing | Add richer effects, color grading, keyframes, visual styles, and advanced creative capabilities. | ⚪ Not started |
| 10 | Optimization & Release | Add intelligent render reuse, resource monitoring, quality checks, recovery, security, testing, and deployment readiness. | ⚪ Not started |

### Status key

- ⚪ Not started
- 🟡 In progress
- ✅ Completed

A phase is only marked complete after its implementation and tests are complete. See [TECHNICAL_BLUEPRINT.md](TECHNICAL_BLUEPRINT.md) for the detailed product and architecture plan.

## Deployment configuration

For the current combined FastAPI and Telegram polling process, keep the currently verified deployment on
`feature/telegram-integration` until the Phase 3 branch passes CI and is ready for a controlled deployment as a Python web application and start it
with `python main.py`.

Configure these environment variables in the hosting dashboard (never commit
their values):

- `BOT_TOKEN`: Telegram bot token.
- `OWNER_TELEGRAM_ID`: numeric Telegram user ID authorized to use the bot.

The host must expose the configured FastAPI port and keep the process running.
