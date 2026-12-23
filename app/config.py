import hashlib
import hmac
import os
from dataclasses import dataclass, field
from typing import List

from dotenv import load_dotenv

load_dotenv()


def _parse_channels(raw: str) -> List[str]:
    channels: List[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        if cleaned.startswith("https://t.me/"):
            cleaned = "@" + cleaned.removeprefix("https://t.me/").strip("/")
        elif cleaned.startswith("t.me/"):
            cleaned = "@" + cleaned.removeprefix("t.me/").strip("/")
        elif not cleaned.startswith("@") and not cleaned.lstrip("-").isdigit():
            cleaned = "@" + cleaned
        channels.append(cleaned)
    return channels


def _parse_admin_ids(raw: str) -> List[int]:
    ids: List[int] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if cleaned and cleaned.lstrip("-").isdigit():
            ids.append(int(cleaned))
    return ids


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    gemini_api_key: str
    marathon_group_id: int
    required_channels: List[str] = field(default_factory=list)
    repost_post_url: str = "https://t.me/upswithaltair"
    repost_verification_criteria: str = (
        "The screenshot must show that the user shared, reposted, or forwarded "
        "an announcement post about the SAT Marathon (Dec 26-28, tutors Altair & Aisana, "
        "or from @upswithaltair / @yourSATbuddy) to a Telegram Story, Instagram Story, "
        "WhatsApp/social status, or forwarded it to friends/chats/channels. "
        "Merely opening and screenshotting the @upswithaltair or @yourSATbuddy channel feed "
        "without reposting/forwarding/sharing it to a story or another chat does NOT count."
    )
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: List[str] = field(
        default_factory=lambda: [
            "gemini-3.1-flash-lite",
            "gemini-4-hydrogen",
            "gemini-4-neon",
        ]
    )
    check_interval_seconds: int = 12
    admin_ids: List[int] = field(default_factory=list)
    database_url: str = ""
    db_path: str = "marathon.db"
    bot_mode: str = "auto"  # 'auto', 'webhook', or 'polling'
    webhook_url: str = ""
    webhook_secret: str = ""
    port: int = 10000
    keep_image_after_check: bool = False

    @property
    def use_webhook(self) -> bool:
        mode = self.bot_mode.lower().strip()
        if mode == "polling":
            return False
        if mode == "webhook":
            return bool(self.webhook_url)
        return bool(self.webhook_url)


def load_settings() -> Settings:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    raw_group_id = os.getenv("MARATHON_GROUP_ID", "0").strip()

    if not raw_group_id.lstrip("-").isdigit():
        raise ValueError(
            f"MARATHON_GROUP_ID must be an integer chat ID (e.g. -1001234567890), got: {raw_group_id!r}"
        )

    raw_channels = os.getenv("REQUIRED_CHANNELS", "@yourSATbuddy,@upswithaltair")
    channels = _parse_channels(raw_channels)

    webhook_base = (
        os.getenv("WEBHOOK_URL", "").strip()
        or os.getenv("RENDER_EXTERNAL_URL", "").strip()
    ).rstrip("/")

    explicit_secret = os.getenv("WEBHOOK_SECRET", "").strip()
    if explicit_secret:
        secret = explicit_secret
    elif token:
        secret = hmac.new(
            token.encode("utf-8"), b"satmarathon-webhook", hashlib.sha256
        ).hexdigest()[:32]
    else:
        secret = "dev-webhook-secret"

    interval = max(3, int(os.getenv("CHECK_INTERVAL_SECONDS", "12").strip() or "12"))
    port = int(os.getenv("PORT", "10000").strip() or "10000")
    keep_img = os.getenv("KEEP_IMAGE_AFTER_CHECK", "false").lower() in ("1", "true", "yes")

    raw_fallbacks = os.getenv(
        "GEMINI_FALLBACK_MODELS",
        "gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-4-hydrogen,gemini-4-neon",
    )
    fallback_models = [m.strip() for m in raw_fallbacks.split(",") if m.strip()]

    criteria = os.getenv("REPOST_VERIFICATION_CRITERIA", "").strip()
    default_criteria = Settings.__dataclass_fields__["repost_verification_criteria"].default

    return Settings(
        telegram_bot_token=token,
        gemini_api_key=gemini_key,
        marathon_group_id=int(raw_group_id),
        required_channels=channels,
        repost_post_url=os.getenv("REPOST_POST_URL", "https://t.me/upswithaltair").strip(),
        repost_verification_criteria=criteria or default_criteria,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
        gemini_fallback_models=fallback_models,
        check_interval_seconds=interval,
        admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "")),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        db_path=os.getenv("DB_PATH", "marathon.db").strip() or "marathon.db",
        bot_mode=os.getenv("BOT_MODE", "auto").strip() or "auto",
        webhook_url=webhook_base,
        webhook_secret=secret,
        port=port,
        keep_image_after_check=keep_img,
    )
