"""Health-check endpoint."""

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health", tags=["health"])
async def health(request: Request) -> dict[str, str]:
    """Report API readiness and Telegram polling state."""
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        return {"status": "starting", "telegram": "unknown"}
    return {
        "status": "ok",
        "telegram": getattr(request.app.state, "telegram_status", "unknown"),
    }
