import hmac
import logging
import threading
import time
from contextlib import asynccontextmanager
from typing import Optional

import telebot
from fastapi import FastAPI, Header, HTTPException, Request

from app.bot_handlers import MarathonBotService, register_handlers
from app.config import Settings, load_settings
from app.database import Database
from app.verifier import GeminiRepostVerifier
from app.worker import ScreenshotVerificationWorker

logger = logging.getLogger(__name__)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    cfg = settings or load_settings()
    if not cfg.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is required.")
    if not cfg.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is required.")
    if cfg.marathon_group_id == 0:
        raise RuntimeError("MARATHON_GROUP_ID environment variable is required.")

    db = Database(database_url=cfg.database_url, sqlite_path=cfg.db_path)
    bot = telebot.TeleBot(cfg.telegram_bot_token, threaded=True)
    verifier = GeminiRepostVerifier(
        api_key=cfg.gemini_api_key,
        model=cfg.gemini_model,
        fallback_models=cfg.gemini_fallback_models,
        required_channels=cfg.required_channels,
        extra_criteria=cfg.repost_verification_criteria,
    )
    service = MarathonBotService(bot=bot, db=db, settings=cfg)
    register_handlers(bot=bot, service=service)
    worker = ScreenshotVerificationWorker(
        db=db, verifier=verifier, service=service, settings=cfg
    )
    service.on_new_screenshot_callback = worker.wake
    service.force_recheck_callback = lambda: worker.wake(force_reset_processing=True)

    polling_stop = threading.Event()
    polling_thread: Optional[threading.Thread] = None

    def _run_polling() -> None:
        allowed_updates = [
            "message",
            "callback_query",
            "chat_member",
            "my_chat_member",
            "channel_post",
        ]
        while not polling_stop.is_set():
            try:
                bot.infinity_polling(
                    timeout=25,
                    long_polling_timeout=25,
                    allowed_updates=allowed_updates,
                    logger_level=logging.WARNING,
                )
            except Exception as exc:
                logger.error("Polling interrupted, retrying in 5s: %s", exc)
                time.sleep(5)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal polling_thread
        try:
            db.init_db()
        except Exception as exc:
            logger.error("init_db error on startup (worker will retry): %s", exc)
        worker.start()

        def _configure_telegram_async() -> None:
            try:
                bot.set_my_commands(
                    [telebot.types.BotCommand("start", "Регистрация на SAT Марафон")]
                )
                for adm_id in cfg.admin_ids:
                    try:
                        bot.set_my_commands(
                            [
                                telebot.types.BotCommand("sendmessage", "Написать своё сообщение всем"),
                                telebot.types.BotCommand("sendmessageperson", "Написать конкретному человеку"),
                                telebot.types.BotCommand("admin", "Админ-панель и рассылки"),
                                telebot.types.BotCommand("recheck", "Перепроверить зависшие скрины"),
                                telebot.types.BotCommand("start", "Стартовое меню"),
                            ],
                            scope=telebot.types.BotCommandScopeChat(adm_id),
                        )
                    except Exception:
                        pass
            except Exception as exc:
                logger.warning("Could not register bot menu commands: %s", exc)

            if cfg.use_webhook:
                webhook_target = f"{cfg.webhook_url}/webhook"
                try:
                    bot.remove_webhook()
                    time.sleep(0.3)
                    bot.set_webhook(
                        url=webhook_target,
                        secret_token=cfg.webhook_secret,
                        allowed_updates=[
                            "message",
                            "callback_query",
                            "chat_member",
                            "my_chat_member",
                            "channel_post",
                        ],
                    )
                    logger.info("Configured Telegram webhook at %s", webhook_target)
                except Exception as exc:
                    logger.error("Failed configuring Telegram webhook: %s", exc)
            else:
                nonlocal polling_thread
                try:
                    bot.remove_webhook()
                except Exception:
                    pass
                polling_stop.clear()
                polling_thread = threading.Thread(
                    target=_run_polling, name="telegram-polling", daemon=True
                )
                polling_thread.start()
                logger.info("Started Telegram bot in long-polling mode")

        threading.Thread(
            target=_configure_telegram_async, name="telegram-init", daemon=True
        ).start()

        yield

        polling_stop.set()
        if not cfg.use_webhook:
            try:
                bot.stop_polling()
            except Exception:
                pass
        worker.stop()

    api = FastAPI(title="SAT Marathon Dec 26-28 Registration Bot", lifespan=lifespan)
    api.state.db = db
    api.state.bot = bot
    api.state.worker = worker
    api.state.settings = cfg

    @api.get("/")
    @api.get("/health")
    async def health():
        pending_cnt = -1
        try:
            pending_cnt = db.get_stats()["pending_queue"]
        except Exception:
            pass
        return {
            "status": "ok",
            "version": "2026.12.22-rt1",
            "mode": "webhook" if cfg.use_webhook else "polling",
            "worker_alive": worker.is_alive,
            "last_worker_tick": worker.last_tick_at,
            "last_worker_error": worker.last_error,
            "pending_queue": pending_cnt,
            "database": "postgres" if db.is_postgres else "sqlite",
        }

    @api.post("/webhook")
    async def telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
    ):
        if not x_telegram_bot_api_secret_token or not hmac.compare_digest(
            x_telegram_bot_api_secret_token, cfg.webhook_secret
        ):
            raise HTTPException(status_code=403, detail="Invalid webhook secret token")

        payload = await request.body()
        update = telebot.types.Update.de_json(payload.decode("utf-8"))
        if update:
            bot.process_new_updates([update])
        return {"ok": True}

    return api
