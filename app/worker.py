import html
import logging
import threading
from typing import Optional

from telebot import types

from app.bot_handlers import MarathonBotService
from app.config import Settings
from app.database import Database, utc_now_iso
from app.i18n import channel_url, t
from app.verifier import GeminiRepostVerifier

logger = logging.getLogger(__name__)


class ScreenshotVerificationWorker:
    """
    Polls the database every `settings.check_interval_seconds` (default 10s),
    verifies queued screenshots with Gemini, and issues the 1-user group link
    once all conditions are satisfied.
    """

    def __init__(
        self,
        db: Database,
        verifier: GeminiRepostVerifier,
        service: MarathonBotService,
        settings: Settings,
    ):
        self.db = db
        self.verifier = verifier
        self.service = service
        self.settings = settings
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._force_reset_flag = False
        self._thread: Optional[threading.Thread] = None
        self.last_tick_at: Optional[str] = None
        self.last_error: Optional[str] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._force_reset_flag = True
        self._wake_event.set()
        self._thread = threading.Thread(
            target=self._run_loop, name="gemini-screenshot-worker", daemon=True
        )
        self._thread.start()
        logger.info(
            "Started Gemini screenshot verification worker (interval=%ss, model=%s)",
            self.settings.check_interval_seconds,
            self.settings.gemini_model,
        )

    def wake(self, force_reset_processing: bool = False) -> None:
        """Wakes the worker immediately in real time (and optionally resets all 'processing' rows)."""
        if force_reset_processing:
            self._force_reset_flag = True
        self._wake_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5.0)

    @property
    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._wake_event.clear()
            self.last_tick_at = utc_now_iso()
            try:
                if self._force_reset_flag:
                    self._force_reset_flag = False
                    recovered = self.db.reset_all_processing_to_pending()
                    if recovered:
                        logger.info(
                            "Reset %s stuck 'processing' screenshots back to 'pending' for immediate recheck",
                            recovered,
                        )
                self.drain_queue()
                self.last_error = None
            except Exception as exc:
                self.last_error = str(exc)[:300]
                logger.exception("Error in screenshot verification worker loop: %s", exc)
            # Wait either for check_interval_seconds OR an instant wake() trigger
            self._wake_event.wait(self.settings.check_interval_seconds)

    def drain_queue(self, max_items_per_cycle: int = 50) -> int:
        """Processes all pending screenshots one-by-one in real time until the queue is empty."""
        total = 0
        while not self._stop_event.is_set() and total < max_items_per_cycle:
            claimed = self.db.claim_pending_screenshots(limit=1)
            if not claimed:
                break
            if total > 0:
                self._stop_event.wait(1.0)
            try:
                self._process_one(claimed[0])
            except Exception as exc:
                # Guarantee a single bad row NEVER leaves status='processing'
                logger.exception("Unhandled error processing screenshot %s: %s", claimed[0].get("id"), exc)
                try:
                    self.db.complete_screenshot_check(
                        screenshot_id=int(claimed[0]["id"]),
                        approved=False,
                        ai_verdict_json='{"error": true}',
                        rejection_reason=f"Worker error: {exc}"[:500],
                        keep_image=self.settings.keep_image_after_check,
                    )
                except Exception:
                    pass
            total += 1
        return total

    def process_batch(self, batch_size: int = 3) -> int:
        return self.drain_queue(max_items_per_cycle=batch_size)

    def _process_one(self, item: dict) -> None:
        screenshot_id = int(item["id"])
        user_id = int(item["user_id"])
        telegram_file_id = item.get("telegram_file_id") or ""
        mime_type = item.get("mime_type") or "image/jpeg"
        image_b64 = item.get("image_b64") or ""

        user = self.db.get_user(user_id)
        lang = user["lang"] if user else "ru"

        if user and user.get("invite_link"):
            self.db.complete_screenshot_check(
                screenshot_id=screenshot_id,
                approved=True,
                ai_verdict_json='{"note":"already_had_link"}',
                keep_image=self.settings.keep_image_after_check,
            )
            return

        try:
            verdict = self.verifier.verify_screenshot(
                image_b64=image_b64, mime_type=mime_type
            )
        except Exception as exc:
            err_detail = str(exc).strip() or type(exc).__name__
            logger.error(
                "Gemini verification error for screenshot_id=%s user_id=%s: %s",
                screenshot_id,
                user_id,
                err_detail,
            )
            err_note = f"AI technical error: {err_detail}"
            self.db.complete_screenshot_check(
                screenshot_id=screenshot_id,
                approved=False,
                ai_verdict_json='{"error": true}',
                rejection_reason=err_note[:500],
                keep_image=self.settings.keep_image_after_check,
            )
            self.db.increment_failed_attempts(user_id)
            sent_to_admins = self.service.send_screenshot_to_admins_for_review(
                user_id=user_id,
                telegram_file_id=telegram_file_id,
                note=err_note,
            )
            if not sent_to_admins:
                try:
                    self.service.bot.send_message(
                        user_id,
                        t("repost_check_error", lang),
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            return

        verdict_json = verdict.model_dump_json()
        if lang == "en":
            reason = verdict.reason_en
        elif lang == "kk":
            reason = verdict.reason_kk or verdict.reason_ru
        else:
            reason = verdict.reason_ru

        if verdict.is_valid_repost:
            self.db.complete_screenshot_check(
                screenshot_id=screenshot_id,
                approved=True,
                ai_verdict_json=verdict_json,
                keep_image=self.settings.keep_image_after_check,
            )
            self.db.set_repost_verified(user_id, True)

            issued, link, sub_res = self.service.try_issue_invite_link(user_id)
            try:
                if issued and link:
                    self.service.send_invite_message(user_id, lang, link)
                elif sub_res and not sub_res.all_subscribed:
                    missing_html = ", ".join(
                        f'<a href="{channel_url(c)}">{html.escape(c)}</a>'
                        for c in sub_res.missing_channels
                    )
                    markup = self.service.build_main_keyboard(
                        lang=lang, missing_channels=sub_res.missing_channels
                    )
                    self.service.bot.send_message(
                        user_id,
                        t("repost_approved_need_subs", lang, missing=missing_html),
                        parse_mode="HTML",
                        reply_markup=markup,
                        disable_web_page_preview=True,
                    )
                else:
                    self.service.bot.send_message(
                        user_id, t("invite_creation_failed", lang), parse_mode="HTML"
                    )
            except Exception as exc:
                logger.warning("Failed sending approval response to user %s: %s", user_id, exc)
        else:
            self.db.complete_screenshot_check(
                screenshot_id=screenshot_id,
                approved=False,
                ai_verdict_json=verdict_json,
                rejection_reason=reason,
                keep_image=self.settings.keep_image_after_check,
            )
            self.db.increment_failed_attempts(user_id)
            sent_to_admins = self.service.send_screenshot_to_admins_for_review(
                user_id=user_id,
                telegram_file_id=telegram_file_id,
                note=f"AI rejected ({verdict.detected_share_type}): {reason}",
            )
            markup = types.InlineKeyboardMarkup()
            if self.settings.repost_post_url:
                markup.row(
                    types.InlineKeyboardButton(
                        t("btn_post", lang), url=self.settings.repost_post_url
                    )
                )
            try:
                if sent_to_admins:
                    text = t("repost_rejected_sent_to_admin", lang, reason=html.escape(reason))
                else:
                    text = t("repost_rejected", lang, reason=html.escape(reason))
                self.service.bot.send_message(
                    user_id,
                    text,
                    parse_mode="HTML",
                    reply_markup=markup,
                )
            except Exception as exc:
                logger.warning("Failed sending rejection response to user %s: %s", user_id, exc)
