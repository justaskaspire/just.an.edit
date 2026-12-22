# FadeHost deployment

This repository contains a Python API and a separate Vite/React Mini App.
FadeHost must build the Mini App before starting the Python server.

## FadeHost app settings

Keep the app's runtime set to **Python**.

Set **Build command** to:

```sh
cd miniapp && npm install --no-package-lock && npm run build
```

Set **Start command** to:

```sh
python main.py
```

The build command creates `miniapp/dist`. FastAPI serves that directory at `/`.
Without it, the API can start while the Mini App root responds with 404.

The app must have a public web address enabled. FadeHost injects `PORT`;
`main.py` now listens on that port (and on `0.0.0.0`).

## Environment variables

Add these under the app's Environment variables. Do not commit secrets.

Required for the Telegram bot and owner-only Mini App API:

- `BOT_TOKEN` — token from BotFather.
- `OWNER_TELEGRAM_ID` — your numeric Telegram user ID.
- `MINIAPP_URL` — the exact public HTTPS FadeHost app URL, for example
  `https://your-app-name.fadehost.app`.

Recommended production settings:

- `APP_ENV=production`
- `LOG_LEVEL=INFO`
- `DATA_DIR=/data/just_an_edit`
- `DATABASE_PATH=/data/just_an_edit/just_an_edit.sqlite3`
- `MAX_MEDIA_BYTES=536870912`

Create the persistent directory under `/data` if the platform requires it.
Do not store project data under `/data/app`, because deployments replace the
application checkout.

## Verify after redeploy

1. Open `https://your-app-name.fadehost.app/health`. The API should return
   JSON with `"status":"ok"`.
2. Open `https://your-app-name.fadehost.app/`. The React editor should load.
3. Send `/start` to the Telegram bot. It should show the **Open editor**
   button when `MINIAPP_URL` is a valid HTTPS URL.
4. Open the Mini App from Telegram. Authenticated API calls should succeed
   only for the configured owner.

If the build fails, inspect FadeHost's deploy/build log. Do not treat a
successful Python startup as proof that the frontend build succeeded.
