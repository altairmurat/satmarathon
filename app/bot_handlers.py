import base64
import hashlib
import html
import logging
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

from app.config import Settings
from app.database import Database
from app.i18n import channel_url, detect_initial_lang, render_welcome, t

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}


@dataclass
class SubscriptionCheckResult:
    all_subscribed: bool
    missing_channels: List[str]
    error_channel: Optional[str] = None
    error_detail: Optional[str] = None


class MarathonBotService:
    def __init__(self, bot: telebot.TeleBot, db: Database, settings: Settings):
        self.bot = bot
        self.db = db
        self.settings = settings
        self._invite_locks: Dict[int, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self.pending_admin_compose: set[int] = set()
        # Maps admin_id -> target user dict when waiting for a 1-on-1 DM media/message
        self.pending_admin_dm: Dict[int, dict] = {}
        # Maps admin_id -> {"mode": "copy", "chat_id": int, "message_id": int} or {"mode": "text", "text": str}
        self.staged_admin_broadcast: Dict[int, dict] = {}
        self.on_new_screenshot_callback = None
        self.force_recheck_callback = None

    def _get_user_lock(self, user_id: int) -> threading.Lock:
        with self._locks_guard:
            if user_id not in self._invite_locks:
                self._invite_locks[user_id] = threading.Lock()
            return self._invite_locks[user_id]

    def notify_admins(self, text: str, reply_markup=None) -> None:
        for admin_id in self.settings.admin_ids:
            try:
                self.bot.send_message(
                    admin_id, text, parse_mode="HTML", reply_markup=reply_markup
                )
            except Exception as exc:
                logger.warning("Failed to notify admin %s: %s", admin_id, exc)

    def send_screenshot_to_admins_for_review(
        self,
        user_id: int,
        telegram_file_id: str,
        note: str,
    ) -> bool:
        """Forwards a screenshot to all configured admins with 1-tap Approve / Reject buttons."""
        if not self.settings.admin_ids:
            return False

        user = self.db.get_user(user_id) or {"user_id": user_id}
        self.db.set_manual_review_requested(user_id, True)

        adm_markup = types.InlineKeyboardMarkup()
        adm_markup.row(
            types.InlineKeyboardButton("✅ Approve", callback_data=f"adm_app:{user_id}"),
            types.InlineKeyboardButton("❌ Reject", callback_data=f"adm_rej:{user_id}"),
        )

        uname_display = f"@{user['username']}" if user.get("username") else "no username"
        first_name = user.get("first_name") or ""
        short_note = (note or "N/A")[:350]
        caption = (
            f"🙋 <b>Проверка репоста (Admin Panel)</b>\n"
            f"Ученик: <b>{html.escape(first_name)}</b> ({html.escape(uname_display)})\n"
            f"ID: <code>{user_id}</code>\n"
            f"Причина: <i>{html.escape(short_note)}</i>"
        )

        delivered = False
        for admin_id in self.settings.admin_ids:
            try:
                self.bot.send_photo(
                    admin_id,
                    telegram_file_id,
                    caption=caption,
                    parse_mode="HTML",
                    reply_markup=adm_markup,
                )
                delivered = True
            except Exception:
                try:
                    self.bot.send_document(
                        admin_id,
                        telegram_file_id,
                        caption=caption,
                        parse_mode="HTML",
                        reply_markup=adm_markup,
                    )
                    delivered = True
                except Exception:
                    try:
                        self.bot.send_message(
                            admin_id,
                            caption,
                            parse_mode="HTML",
                            reply_markup=adm_markup,
                        )
                        delivered = True
                    except Exception as exc:
                        logger.warning(
                            "Failed sending review card to admin %s: %s", admin_id, exc
                        )
        return delivered

    def build_main_keyboard(
        self, lang: str, missing_channels: Optional[List[str]] = None, invite_link: Optional[str] = None
    ) -> types.InlineKeyboardMarkup:
        markup = types.InlineKeyboardMarkup()
        lang_options = [
            ("kk", "🇰🇿 Қазақша"),
            ("ru", "🇷🇺 Русский"),
            ("en", "🇬🇧 English"),
        ]
        lang_buttons = [
            types.InlineKeyboardButton(label, callback_data=f"set_lang:{code}")
            for code, label in lang_options
            if code != lang
        ]

        if invite_link:
            markup.row(
                types.InlineKeyboardButton(t("btn_join_group", lang), url=invite_link)
            )
            markup.row(*lang_buttons)
            return markup

        channels_to_show = missing_channels if missing_channels is not None else self.settings.required_channels
        for ch in channels_to_show:
            label = f"📲 {ch}"
            markup.row(types.InlineKeyboardButton(label, url=channel_url(ch)))

        if self.settings.repost_post_url:
            markup.row(
                types.InlineKeyboardButton(
                    t("btn_post", lang), url=self.settings.repost_post_url
                )
            )

        markup.row(
            types.InlineKeyboardButton(t("btn_check_subs", lang), callback_data="check_subs")
        )
        markup.row(
            types.InlineKeyboardButton(t("btn_how_repost", lang), callback_data="how_repost")
        )
        markup.row(*lang_buttons)
        return markup

    def check_subscriptions(self, user_id: int) -> SubscriptionCheckResult:
        missing: List[str] = []
        for ch in self.settings.required_channels:
            try:
                member = self.bot.get_chat_member(ch, user_id)
                status = getattr(member, "status", "")
                is_member = status in ("member", "administrator", "creator") or (
                    status == "restricted" and bool(getattr(member, "is_member", False))
                )
                if not is_member:
                    missing.append(ch)
            except ApiTelegramException as exc:
                logger.error("Telegram error checking channel %s for user %s: %s", ch, user_id, exc)
                self.notify_admins(
                    f"⚠️ <b>Channel permission error:</b> Bot could not check subscriber list in "
                    f"<code>{html.escape(ch)}</code>.\nMake sure the bot is added as an <b>Administrator</b> there.\n"
                    f"Error: <code>{html.escape(str(exc))}</code>"
                )
                return SubscriptionCheckResult(
                    all_subscribed=False,
                    missing_channels=[ch],
                    error_channel=ch,
                    error_detail=str(exc),
                )
            except Exception as exc:
                logger.exception("Unexpected error checking channel %s: %s", ch, exc)
                return SubscriptionCheckResult(
                    all_subscribed=False,
                    missing_channels=[ch],
                    error_channel=ch,
                    error_detail=str(exc),
                )

        all_ok = len(missing) == 0
        self.db.set_subscription_verified(user_id, all_ok)
        return SubscriptionCheckResult(all_subscribed=all_ok, missing_channels=missing)

    def try_issue_invite_link(self, user_id: int) -> Tuple[bool, Optional[str], Optional[SubscriptionCheckResult]]:
        """
        Verifies both conditions (live subscription check + DB repost_verified).
        If both pass, atomically creates (or returns existing) 1-user group invite link.
        Returns (issued_ok, invite_link, sub_result).
        """
        lock = self._get_user_lock(user_id)
        with lock:
            user = self.db.get_user(user_id)
            if not user:
                return False, None, None

            if user.get("invite_link"):
                return True, str(user["invite_link"]), None

            if not user.get("repost_verified"):
                return False, None, None

            sub_res = self.check_subscriptions(user_id)
            if not sub_res.all_subscribed:
                return False, None, sub_res

            # Re-fetch inside lock to ensure idempotency
            user = self.db.get_user(user_id)
            if user and user.get("invite_link"):
                return True, str(user["invite_link"]), sub_res

            uname = (user.get("username") or "") if user else ""
            link_label = f"sat26_{user_id}_{uname}".strip("_")[:32]
            candidate_ids = [self.settings.marathon_group_id]
            abs_str = str(abs(self.settings.marathon_group_id))
            if not abs_str.startswith("100"):
                candidate_ids.append(int(f"-100{abs_str}"))
            elif self.settings.marathon_group_id > 0:
                candidate_ids.append(-self.settings.marathon_group_id)

            last_exc: Optional[Exception] = None
            created = None
            used_chat_id = self.settings.marathon_group_id
            for cid in candidate_ids:
                try:
                    created = self.bot.create_chat_invite_link(
                        chat_id=cid,
                        name=link_label,
                        member_limit=1,
                    )
                    used_chat_id = cid
                    break
                except Exception as exc:
                    last_exc = exc

            if created is not None:
                saved_link = self.db.save_invite_link_if_absent(user_id, created.invite_link)
                if saved_link != created.invite_link:
                    # Another worker raced; revoke redundant link
                    try:
                        self.bot.revoke_chat_invite_link(used_chat_id, created.invite_link)
                    except Exception:
                        pass
                logger.info("Issued 1-user invite link for user_id=%s in chat_id=%s", user_id, used_chat_id)
                return True, saved_link, sub_res

            logger.error(
                "Failed to create invite link in group %s for user %s: %s",
                self.settings.marathon_group_id,
                user_id,
                last_exc,
            )
            self.notify_admins(
                f"🚨 <b>Group Invite Link Error!</b>\n"
                f"Could not create a 1-user invite link in chat <code>{self.settings.marathon_group_id}</code> "
                f"(also tried <code>{candidate_ids[-1]}</code>) for user <code>{user_id}</code>.\n"
                f"Ensure the bot is an <b>Administrator</b> in the marathon group/channel with "
                f"<b>Invite Users via Link</b> enabled!\n"
                f"Error: <code>{html.escape(str(last_exc))}</code>"
            )
            return False, None, sub_res

    def send_invite_message(self, chat_id: int, lang: str, invite_link: str) -> None:
        markup = types.InlineKeyboardMarkup()
        markup.row(types.InlineKeyboardButton(t("btn_join_group", lang), url=invite_link))
        self.bot.send_message(
            chat_id,
            t("invite_ready", lang, link=html.escape(invite_link)),
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=True,
        )


def register_handlers(bot: telebot.TeleBot, service: MarathonBotService) -> None:
    db = service.db
    settings = service.settings

    def _ensure_user(tg_user: types.User) -> dict:
        default_lang = detect_initial_lang(getattr(tg_user, "language_code", None))
        return db.upsert_user(
            user_id=tg_user.id,
            username=tg_user.username,
            first_name=tg_user.first_name,
            last_name=tg_user.last_name,
            default_lang=default_lang,
        )

    def _start_admin_compose(chat_id: int, admin_id: int) -> None:
        service.pending_admin_compose.add(admin_id)
        kb = types.InlineKeyboardMarkup()
        kb.row(types.InlineKeyboardButton("✖️ Отмена", callback_data="adm_custom_cancel"))
        bot.send_message(
            chat_id,
            "✍️ <b>Режим рассылки (/sendMessage)</b>\n\n"
            "Отправь сюда своё сообщение — можно обычный текст, фото с подписью, видео, голосовое или кружочек.\n"
            "Перед отправкой я спрошу подтверждение.",
            parse_mode="HTML",
            reply_markup=kb,
        )

    def _prompt_custom_broadcast_confirm(chat_id: int, admin_id: int) -> None:
        total_all = len(db.get_all_user_ids())
        errored_count = len(db.get_users_with_screenshot_error("2026-12-20"))
        kb = types.InlineKeyboardMarkup()
        if total_all > 0:
            kb.row(
                types.InlineKeyboardButton(
                    f"✅ Отправить ВСЕМ ({total_all} чел.)",
                    callback_data="adm_custom_send:all",
                )
            )
        if errored_count > 0:
            kb.row(
                types.InlineKeyboardButton(
                    f"⚠️ Только получившим Error при фото ({errored_count} чел.)",
                    callback_data="adm_custom_send:errored",
                )
            )
        kb.row(types.InlineKeyboardButton("✖️ Отмена", callback_data="adm_custom_cancel"))
        bot.send_message(
            chat_id,
            f"📨 <b>Сообщение готово к рассылке!</b>\n"
            f"Выбери, кому отправить (или нажми Отмена):",
            parse_mode="HTML",
            reply_markup=kb,
        )

    @bot.message_handler(commands=["cancel"], chat_types=["private"])
    def cmd_cancel(message: types.Message) -> None:
        uid = message.from_user.id
        if (
            uid in service.pending_admin_compose
            or uid in service.staged_admin_broadcast
            or uid in service.pending_admin_dm
        ):
            service.pending_admin_compose.discard(uid)
            service.staged_admin_broadcast.pop(uid, None)
            service.pending_admin_dm.pop(uid, None)
            bot.reply_to(message, "✖️ Отправка отменена.")

    @bot.message_handler(
        commands=["sendMessagePerson", "sendmessageperson"], chat_types=["private"]
    )
    def cmd_send_message_person(message: types.Message) -> None:
        admin_id = message.from_user.id
        if admin_id not in settings.admin_ids:
            return

        raw_text = message.text or ""
        # Split off command token while preserving newlines in message body
        after_cmd = raw_text.split(None, 1)
        if len(after_cmd) < 2 or not after_cmd[1].strip():
            bot.reply_to(
                message,
                "👤 <b>Личное сообщение пользователю:</b>\n\n"
                "Напиши в формате:\n"
                "<code>/sendMessagePerson @username привет, отправь скрин ещё раз!</code>\n\n"
                "<i>(Вместо @username можно указать числовой ID. Если написать только "
                "<code>/sendMessagePerson @username</code> без текста, следующим сообщением можно скинуть фото/голосовое).</i>",
                parse_mode="HTML",
            )
            return

        rest = after_cmd[1].strip()
        target_parts = rest.split(None, 1)
        target_handle = target_parts[0]
        body_text = target_parts[1].strip() if len(target_parts) > 1 else ""

        target_user = db.get_user_by_username_or_id(target_handle)
        if not target_user:
            bot.reply_to(
                message,
                f"❌ Пользователь <code>{html.escape(target_handle)}</code> не найден в базе бота.\n"
                f"<i>Убедись, что он уже запускал бота (/start) и ник написан без опечаток, либо укажи его числовой ID.</i>",
                parse_mode="HTML",
            )
            return

        target_uid = int(target_user["user_id"])
        uname_disp = (
            f"@{target_user['username']}"
            if target_user.get("username")
            else target_user.get("first_name") or str(target_uid)
        )

        if not body_text:
            service.pending_admin_compose.discard(admin_id)
            service.pending_admin_dm[admin_id] = target_user
            kb = types.InlineKeyboardMarkup()
            kb.row(types.InlineKeyboardButton("✖️ Отмена", callback_data="adm_custom_cancel"))
            bot.reply_to(
                message,
                f"✍️ Отправь сообщение (текст, фото, голосовое и т.д.) для <b>{html.escape(uname_disp)}</b> "
                f"(ID: <code>{target_uid}</code>):",
                parse_mode="HTML",
                reply_markup=kb,
            )
            return

        try:
            try:
                bot.send_message(target_uid, body_text, parse_mode="HTML")
            except Exception:
                bot.send_message(target_uid, body_text)
            bot.reply_to(
                message,
                f"✅ Сообщение доставлено пользователю <b>{html.escape(uname_disp)}</b> (ID: <code>{target_uid}</code>)!",
                parse_mode="HTML",
            )
        except Exception as exc:
            bot.reply_to(
                message,
                f"❌ Не удалось отправить сообщение <b>{html.escape(uname_disp)}</b> (возможно, заблокировал бота):\n"
                f"<code>{html.escape(str(exc))}</code>",
                parse_mode="HTML",
            )

    @bot.message_handler(
        func=lambda m: m.from_user is not None
        and m.from_user.id in service.pending_admin_dm
        and not ((m.text or "").startswith("/")),
        chat_types=["private"],
        content_types=[
            "text",
            "photo",
            "video",
            "audio",
            "voice",
            "video_note",
            "document",
            "animation",
            "sticker",
        ],
    )
    def handle_admin_direct_dm(message: types.Message) -> None:
        admin_id = message.from_user.id
        target_user = service.pending_admin_dm.pop(admin_id, None)
        if not target_user:
            return
        target_uid = int(target_user["user_id"])
        uname_disp = (
            f"@{target_user['username']}"
            if target_user.get("username")
            else target_user.get("first_name") or str(target_uid)
        )
        try:
            bot.copy_message(
                chat_id=target_uid,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            bot.reply_to(
                message,
                f"✅ Отправлено пользователю <b>{html.escape(uname_disp)}</b> (ID: <code>{target_uid}</code>)!",
                parse_mode="HTML",
            )
        except Exception as exc:
            bot.reply_to(
                message,
                f"❌ Не удалось доставить <b>{html.escape(uname_disp)}</b>:\n<code>{html.escape(str(exc))}</code>",
                parse_mode="HTML",
            )

    @bot.message_handler(
        commands=["sendMessage", "sendmessage"], chat_types=["private"]
    )
    def cmd_send_message(message: types.Message) -> None:
        admin_id = message.from_user.id
        if admin_id not in settings.admin_ids:
            return
        inline_text = (message.text or "").partition(" ")[2].strip()
        if inline_text:
            service.pending_admin_compose.discard(admin_id)
            service.staged_admin_broadcast[admin_id] = {
                "mode": "text",
                "text": inline_text,
            }
            _prompt_custom_broadcast_confirm(message.chat.id, admin_id)
        else:
            _start_admin_compose(message.chat.id, admin_id)

    @bot.message_handler(
        func=lambda m: m.from_user is not None
        and m.from_user.id in service.pending_admin_compose
        and not ((m.text or "").startswith("/")),
        chat_types=["private"],
        content_types=[
            "text",
            "photo",
            "video",
            "audio",
            "voice",
            "video_note",
            "document",
            "animation",
            "sticker",
        ],
    )
    def handle_admin_composed_message(message: types.Message) -> None:
        admin_id = message.from_user.id
        service.pending_admin_compose.discard(admin_id)
        service.staged_admin_broadcast[admin_id] = {
            "mode": "copy",
            "chat_id": message.chat.id,
            "message_id": message.message_id,
        }
        _prompt_custom_broadcast_confirm(message.chat.id, admin_id)

    @bot.message_handler(commands=["start", "status", "help"], chat_types=["private"])
    def cmd_start(message: types.Message) -> None:
        user = _ensure_user(message.from_user)
        lang = user["lang"]
        invite_link = user.get("invite_link")

        welcome_html = render_welcome(
            lang=lang,
            first_name=message.from_user.first_name,
            channels=settings.required_channels,
            sub_ok=bool(user.get("subscribed_verified")),
            repost_ok=bool(user.get("repost_verified")),
            has_link=bool(invite_link),
        )
        markup = service.build_main_keyboard(lang=lang, invite_link=invite_link)
        bot.send_message(
            message.chat.id,
            welcome_html,
            parse_mode="HTML",
            reply_markup=markup,
            disable_web_page_preview=True,
        )
        if invite_link:
            service.send_invite_message(message.chat.id, lang, invite_link)

    @bot.message_handler(commands=["stats", "admin"], chat_types=["private"])
    def cmd_stats(message: types.Message) -> None:
        if message.from_user.id not in settings.admin_ids:
            bot.reply_to(
                message,
                f"⛔ Нет доступа к админ-панели.\nВаш Telegram ID: <code>{message.from_user.id}</code> (должен быть в <code>ADMIN_IDS</code>).",
                parse_mode="HTML",
            )
            return
        try:
            stats = db.get_stats()
            errored_users = db.get_users_with_screenshot_error("2026-12-20")
            errored_count = len(errored_users)
            text = (
                "📊 <b>SAT Marathon Bot — Admin Panel</b>\n\n"
                f"👥 Total users started: <b>{stats['total_users']}</b>\n"
                f"📢 Subscriptions verified: <b>{stats['subscribed_verified']}</b>\n"
                f"📸 Reposts verified: <b>{stats['repost_verified']}</b>\n"
                f"⏳ Pending Gemini queue: <b>{stats['pending_queue']}</b>\n"
                f"🔗 1-user invite links issued: <b>{stats['links_issued']}</b>\n"
                f"✅ Joined marathon group: <b>{stats['joined_group']}</b>\n\n"
                f"⚠️ <b>Получили Error при отправке фото (с 20 дек):</b> <b>{errored_count}</b>\n\n"
                "<b>Admin commands:</b>\n"
                "• <code>/sendMessage</code> — написать своё сообщение всем\n"
                "• <code>/sendMessagePerson @nick текст</code> — написать одному человеку\n"
                "• <code>/approve &lt;user_id&gt;</code> — вручную одобрить репост"
            )
            adm_kb = types.InlineKeyboardMarkup()
            adm_kb.row(
                types.InlineKeyboardButton(
                    f"⚡ Перепроверить очередь сейчас ({stats['pending_queue']})",
                    callback_data="adm_force_recheck",
                )
            )
            adm_kb.row(
                types.InlineKeyboardButton(
                    f"🔄 «Попробуйте ещё раз» получившим Error ({errored_count})",
                    callback_data="adm_retry_ask:errored",
                )
            )
            adm_kb.row(
                types.InlineKeyboardButton(
                    "✍️ Написать своё сообщение всем (/sendMessage)",
                    callback_data="adm_compose_start",
                )
            )
            bot.send_message(message.chat.id, text, parse_mode="HTML", reply_markup=adm_kb)
        except Exception as exc:
            logger.exception("Error in /stats command: %s", exc)
            bot.reply_to(
                message,
                f"⚠️ Ошибка при загрузке статистики: <code>{html.escape(str(exc))}</code>",
                parse_mode="HTML",
            )

    @bot.message_handler(commands=["recheck"], chat_types=["private"])
    def cmd_recheck(message: types.Message) -> None:
        if message.from_user.id not in settings.admin_ids:
            return
        recovered = db.reset_all_processing_to_pending()
        if service.force_recheck_callback:
            service.force_recheck_callback()
        stats = db.get_stats()
        bot.reply_to(
            message,
            f"⚡ Запущена мгновенная перепроверка!\n"
            f"Возвращено из processing в очередь: <b>{recovered}</b>\n"
            f"Всего в очереди сейчас: <b>{stats['pending_queue']}</b>",
            parse_mode="HTML",
        )

    @bot.message_handler(commands=["approve"], chat_types=["private"])
    def cmd_approve(message: types.Message) -> None:
        if message.from_user.id not in settings.admin_ids:
            return
        parts = (message.text or "").split()
        if len(parts) < 2 or not parts[1].isdigit():
            bot.reply_to(message, "Usage: /approve <telegram_user_id>")
            return
        target_id = int(parts[1])
        target_user = db.get_user(target_id)
        if not target_user:
            bot.reply_to(message, f"User {target_id} not found in database.")
            return

        db.set_repost_verified(target_id, True)
        db.set_latest_screenshot_admin_decision(target_id, approved=True)
        db.set_manual_review_requested(target_id, False)
        lang = target_user["lang"]

        issued, link, sub_res = service.try_issue_invite_link(target_id)
        if issued and link:
            service.send_invite_message(target_id, lang, link)
            bot.reply_to(message, f"✅ Approved user {target_id} and sent their 1-user invite link!")
        elif sub_res and not sub_res.all_subscribed:
            missing_html = ", ".join(
                f'<a href="{channel_url(c)}">{html.escape(c)}</a>' for c in sub_res.missing_channels
            )
            markup = service.build_main_keyboard(lang=lang, missing_channels=sub_res.missing_channels)
            bot.send_message(
                target_id,
                t("repost_approved_need_subs", lang, missing=missing_html),
                parse_mode="HTML",
                reply_markup=markup,
                disable_web_page_preview=True,
            )
            bot.reply_to(
                message,
                f"✅ Repost marked verified for {target_id}. Prompted them to finish subscribing to: {', '.join(sub_res.missing_channels)}.",
            )
        else:
            bot.send_message(target_id, t("invite_creation_failed", lang), parse_mode="HTML")
            bot.reply_to(
                message,
                f"⚠️ Repost marked verified for {target_id}, but creating group invite link failed (check bot admin rights in group).",
            )

    @bot.message_handler(commands=["broadcast"], chat_types=["private"])
    def cmd_broadcast(message: types.Message) -> None:
        if message.from_user.id not in settings.admin_ids:
            return
        payload = (message.text or "").partition(" ")[2].strip()
        if not payload:
            bot.reply_to(message, "Usage: /broadcast <announcement message>")
            return
        user_ids = db.get_all_user_ids()
        sent = 0
        failed = 0
        for uid in user_ids:
            try:
                bot.send_message(uid, payload, parse_mode="HTML")
                sent += 1
            except Exception:
                failed += 1
        bot.reply_to(message, f"📣 Broadcast complete: sent={sent}, failed={failed}")

    @bot.callback_query_handler(func=lambda call: True)
    def handle_callbacks(call: types.CallbackQuery) -> None:
        data = call.data or ""
        user = _ensure_user(call.from_user)
        lang = user["lang"]

        if data == "toggle_lang" or data.startswith("set_lang:"):
            if data.startswith("set_lang:"):
                requested = data.partition(":")[2]
                new_lang = requested if requested in ("ru", "kk", "en") else "ru"
            else:
                cycle = {"ru": "kk", "kk": "en", "en": "ru"}
                new_lang = cycle.get(lang, "ru")
            db.set_user_lang(user["user_id"], new_lang)
            invite_link = user.get("invite_link")
            welcome_html = render_welcome(
                lang=new_lang,
                first_name=call.from_user.first_name,
                channels=settings.required_channels,
                sub_ok=bool(user.get("subscribed_verified")),
                repost_ok=bool(user.get("repost_verified")),
                has_link=bool(invite_link),
            )
            markup = service.build_main_keyboard(lang=new_lang, invite_link=invite_link)
            try:
                bot.edit_message_text(
                    welcome_html,
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    parse_mode="HTML",
                    reply_markup=markup,
                    disable_web_page_preview=True,
                )
            except Exception:
                bot.send_message(
                    call.message.chat.id,
                    welcome_html,
                    parse_mode="HTML",
                    reply_markup=markup,
                    disable_web_page_preview=True,
                )
            bot.answer_callback_query(call.id)
            return

        if data == "how_repost":
            markup = types.InlineKeyboardMarkup()
            if settings.repost_post_url:
                markup.row(
                    types.InlineKeyboardButton(
                        t("btn_post", lang), url=settings.repost_post_url
                    )
                )
            bot.send_message(
                call.message.chat.id,
                t("how_repost", lang),
                parse_mode="HTML",
                reply_markup=markup,
            )
            bot.answer_callback_query(call.id)
            return

        if data == "check_subs":
            bot.answer_callback_query(call.id)
            if user.get("invite_link"):
                service.send_invite_message(call.message.chat.id, lang, str(user["invite_link"]))
                return

            sub_res = service.check_subscriptions(user["user_id"])
            if sub_res.error_channel:
                bot.send_message(
                    call.message.chat.id,
                    t("subs_error", lang, channel=html.escape(sub_res.error_channel)),
                    parse_mode="HTML",
                )
                return

            if not sub_res.all_subscribed:
                missing_html = ", ".join(
                    f'<a href="{channel_url(c)}">{html.escape(c)}</a>'
                    for c in sub_res.missing_channels
                )
                markup = service.build_main_keyboard(
                    lang=lang, missing_channels=sub_res.missing_channels
                )
                bot.send_message(
                    call.message.chat.id,
                    t("subs_missing", lang, missing=missing_html),
                    parse_mode="HTML",
                    reply_markup=markup,
                    disable_web_page_preview=True,
                )
                return

            # Subscriptions passed! Check if repost is ALSO already verified:
            fresh_user = db.get_user(user["user_id"]) or user
            if fresh_user.get("repost_verified"):
                issued, link, _ = service.try_issue_invite_link(user["user_id"])
                if issued and link:
                    service.send_invite_message(call.message.chat.id, lang, link)
                else:
                    bot.send_message(
                        call.message.chat.id,
                        t("invite_creation_failed", lang),
                        parse_mode="HTML",
                    )
            else:
                markup = types.InlineKeyboardMarkup()
                if settings.repost_post_url:
                    markup.row(
                        types.InlineKeyboardButton(
                            t("btn_post", lang), url=settings.repost_post_url
                        )
                    )
                markup.row(
                    types.InlineKeyboardButton(
                        t("btn_how_repost", lang), callback_data="how_repost"
                    )
                )
                bot.send_message(
                    call.message.chat.id,
                    t("subs_ok_need_repost", lang),
                    parse_mode="HTML",
                    reply_markup=markup,
                )
            return

        if data == "manual_review":
            if not settings.admin_ids:
                bot.answer_callback_query(call.id)
                return
            if user.get("manual_review_requested"):
                bot.answer_callback_query(call.id, t("manual_review_already_sent", lang), show_alert=True)
                return
            latest = db.get_latest_screenshot_for_user(user["user_id"])
            if not latest:
                bot.answer_callback_query(call.id)
                return

            service.send_screenshot_to_admins_for_review(
                user_id=user["user_id"],
                telegram_file_id=latest["telegram_file_id"],
                note=latest.get("rejection_reason") or "Manual review requested",
            )
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, t("manual_review_sent", lang), parse_mode="HTML")
            return

        if data.startswith(("adm_app:", "adm_rej:")):
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            action, _, raw_uid = data.partition(":")
            if not raw_uid.isdigit():
                bot.answer_callback_query(call.id)
                return
            target_id = int(raw_uid)
            target_user = db.get_user(target_id)
            if not target_user:
                bot.answer_callback_query(call.id, "User not found")
                return
            if target_user.get("invite_link"):
                bot.answer_callback_query(call.id, "ℹ️ User already received their link!")
                try:
                    bot.edit_message_reply_markup(
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id,
                        reply_markup=None,
                    )
                except Exception:
                    pass
                return
            target_lang = target_user["lang"]
            db.set_manual_review_requested(target_id, False)

            if action == "adm_app":
                db.set_repost_verified(target_id, True)
                db.set_latest_screenshot_admin_decision(target_id, approved=True)
                issued, link, sub_res = service.try_issue_invite_link(target_id)
                if issued and link:
                    service.send_invite_message(target_id, target_lang, link)
                    status_note = "✅ Approved & 1-user link sent!"
                elif sub_res and not sub_res.all_subscribed:
                    missing_html = ", ".join(
                        f'<a href="{channel_url(c)}">{html.escape(c)}</a>'
                        for c in sub_res.missing_channels
                    )
                    markup = service.build_main_keyboard(
                        lang=target_lang, missing_channels=sub_res.missing_channels
                    )
                    bot.send_message(
                        target_id,
                        t("repost_approved_need_subs", target_lang, missing=missing_html),
                        parse_mode="HTML",
                        reply_markup=markup,
                        disable_web_page_preview=True,
                    )
                    status_note = "✅ Repost approved (waiting on user channel subscription)."
                else:
                    bot.send_message(
                        target_id, t("invite_creation_failed", target_lang), parse_mode="HTML"
                    )
                    status_note = "⚠️ Approved, but group link creation failed (check bot permissions)."
            else:
                db.set_latest_screenshot_admin_decision(target_id, approved=False)
                bot.send_message(
                    target_id, t("manual_rejected_by_admin", target_lang), parse_mode="HTML"
                )
                status_note = "❌ Rejected by admin."

            bot.answer_callback_query(call.id, status_note)
            try:
                bot.edit_message_reply_markup(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    reply_markup=None,
                )
            except Exception:
                pass
            bot.send_message(call.message.chat.id, f"User <code>{target_id}</code>: {status_note}", parse_mode="HTML")
            return

        if data.startswith("adm_retry_ask:"):
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            targets = db.get_users_with_screenshot_error("2026-12-20")
            count = len(targets)
            confirm_kb = types.InlineKeyboardMarkup()
            if count > 0:
                confirm_kb.row(
                    types.InlineKeyboardButton(
                        f"✅ Отправить только им ({count} чел.)",
                        callback_data="adm_retry_send:errored",
                    ),
                    types.InlineKeyboardButton("✖️ Отмена", callback_data="adm_retry_cancel"),
                )
            else:
                confirm_kb.row(
                    types.InlineKeyboardButton("✖️ Закрыть", callback_data="adm_retry_cancel")
                )

            sample_lines = []
            for u in targets[:20]:
                uname = f"@{u['username']}" if u.get("username") else f"id:{u['user_id']}"
                sample_lines.append(html.escape(uname))
            recipients_preview = (
                ("\nПолучатели: " + ", ".join(sample_lines) + (" …" if count > 20 else ""))
                if sample_lines
                else ""
            )

            preview_text = (
                f"📨 <b>Подтверждение рассылки по ошибкам фото</b>\n\n"
                f"Кому: <b>только тем, кто получил Error при отправке скриншота</b> (с 20 декабря и ещё без ссылки)\n"
                f"Найдено пользователей: <b>{count}</b>"
                f"{recipients_preview}\n\n"
                f"<b>Пример текста (RU):</b>\n{t('retry_broadcast', 'ru')}"
            )
            bot.answer_callback_query(call.id)
            bot.send_message(
                call.message.chat.id,
                preview_text,
                parse_mode="HTML",
                reply_markup=confirm_kb,
            )
            return

        if data == "adm_retry_cancel":
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            bot.answer_callback_query(call.id, "Отменено")
            try:
                bot.edit_message_text(
                    "✖️ Рассылка отменена.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                )
            except Exception:
                pass
            return

        if data.startswith("adm_retry_send:"):
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            targets = db.get_users_with_screenshot_error("2026-12-20")
            bot.answer_callback_query(call.id, f"Запущена рассылка ({len(targets)} чел.)...")
            try:
                bot.edit_message_text(
                    f"⏳ Отправляю сообщение <b>{len(targets)}</b> пользователям с ошибкой проверки фото...",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    parse_mode="HTML",
                )
            except Exception:
                pass

            admin_chat_id = call.message.chat.id

            def _run_retry_broadcast() -> None:
                sent = 0
                failed = 0
                for u in targets:
                    uid = int(u["user_id"])
                    u_lang = u.get("lang") or "ru"
                    db.set_manual_review_requested(uid, False)
                    kb = service.build_main_keyboard(lang=u_lang, invite_link=None)
                    try:
                        bot.send_message(
                            uid,
                            t("retry_broadcast", u_lang),
                            parse_mode="HTML",
                            reply_markup=kb,
                        )
                        sent += 1
                    except Exception:
                        failed += 1
                    time.sleep(0.05)
                try:
                    bot.send_message(
                        admin_chat_id,
                        f"✅ <b>Рассылка завершена!</b>\n"
                        f"Доставлено пользователям с Error: <b>{sent}</b>\n"
                        f"Не доставлено (заблокировали бота): <b>{failed}</b>",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass

            threading.Thread(
                target=_run_retry_broadcast, name="retry-broadcast", daemon=True
            ).start()
            return

        if data == "adm_force_recheck":
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            recovered = db.reset_all_processing_to_pending()
            if service.force_recheck_callback:
                service.force_recheck_callback()
            stats = db.get_stats()
            bot.answer_callback_query(
                call.id, f"⚡ Перепроверка запущена! В очереди: {stats['pending_queue']}"
            )
            bot.send_message(
                call.message.chat.id,
                f"⚡ <b>Запущена мгновенная перепроверка скриншотов!</b>\n"
                f"Сброшено из processing: <b>{recovered}</b> | Сейчас проверяется: <b>{stats['pending_queue']}</b>",
                parse_mode="HTML",
            )
            return

        if data == "adm_compose_start":
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            _start_admin_compose(call.message.chat.id, call.from_user.id)
            return

        if data == "adm_custom_cancel":
            if call.from_user.id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            service.pending_admin_compose.discard(call.from_user.id)
            service.staged_admin_broadcast.pop(call.from_user.id, None)
            service.pending_admin_dm.pop(call.from_user.id, None)
            bot.answer_callback_query(call.id, "Отменено")
            try:
                bot.edit_message_text(
                    "✖️ Рассылка отменена.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                )
            except Exception:
                pass
            return

        if data.startswith("adm_custom_send:"):
            admin_id = call.from_user.id
            if admin_id not in settings.admin_ids:
                bot.answer_callback_query(call.id, "Unauthorized", show_alert=True)
                return
            staged = service.staged_admin_broadcast.pop(admin_id, None)
            if not staged:
                bot.answer_callback_query(call.id, "Сообщение не найдено, нажми /sendMessage заново", show_alert=True)
                return

            scope = data.partition(":")[2]
            if scope == "errored":
                recipient_ids = [
                    int(u["user_id"])
                    for u in db.get_users_with_screenshot_error("2026-12-20")
                ]
            else:
                recipient_ids = db.get_all_user_ids()

            bot.answer_callback_query(call.id, f"Отправляю ({len(recipient_ids)} чел.)...")
            try:
                bot.edit_message_text(
                    f"⏳ Отправляю твоё сообщение <b>{len(recipient_ids)}</b> пользователям...",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    parse_mode="HTML",
                )
            except Exception:
                pass

            admin_chat_id = call.message.chat.id

            def _run_custom_broadcast() -> None:
                sent = 0
                failed = 0
                for uid in recipient_ids:
                    try:
                        if staged["mode"] == "copy":
                            bot.copy_message(
                                chat_id=uid,
                                from_chat_id=staged["chat_id"],
                                message_id=staged["message_id"],
                            )
                        else:
                            bot.send_message(uid, staged["text"], parse_mode="HTML")
                        sent += 1
                    except Exception:
                        failed += 1
                    time.sleep(0.05)
                try:
                    bot.send_message(
                        admin_chat_id,
                        f"✅ <b>Твоё сообщение разослано!</b>\n"
                        f"Доставлено: <b>{sent}</b>\n"
                        f"Не доставлено (заблокировали бота): <b>{failed}</b>",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass

            threading.Thread(
                target=_run_custom_broadcast, name="custom-broadcast", daemon=True
            ).start()
            return

        bot.answer_callback_query(call.id)

    @bot.message_handler(commands=["chatid"])
    def cmd_chatid(message: types.Message) -> None:
        title = html.escape(message.chat.title or message.chat.type)
        bot.reply_to(
            message,
            f"🆔 <b>Chat:</b> {title}\n"
            f"<b>Chat ID:</b> <code>{message.chat.id}</code>\n"
            f"<b>Your User ID:</b> <code>{message.from_user.id}</code>",
            parse_mode="HTML",
        )

    @bot.channel_post_handler(commands=["chatid"])
    def cmd_channel_chatid(message: types.Message) -> None:
        title = html.escape(message.chat.title or "Channel")
        info = (
            f"🆔 <b>Channel:</b> {title}\n"
            f"<b>MARATHON_GROUP_ID:</b> <code>{message.chat.id}</code>"
        )
        if settings.admin_ids:
            service.notify_admins(info)
            try:
                bot.delete_message(message.chat.id, message.message_id)
                return
            except Exception:
                pass
        bot.reply_to(message, info, parse_mode="HTML")

    @bot.my_chat_member_handler()
    def handle_bot_added_or_promoted(update: types.ChatMemberUpdated) -> None:
        chat = update.chat
        if chat.type == "private":
            # Ignore private DM block/unblock events from regular users
            return
        new_member = update.new_chat_member
        status = getattr(new_member, "status", "")
        can_invite = getattr(new_member, "can_invite_users", None)
        info = (
            f"🤖 <b>Bot membership updated!</b>\n"
            f"Chat: <b>{html.escape(chat.title or chat.type)}</b> ({html.escape(chat.type)})\n"
            f"<b>MARATHON_GROUP_ID:</b> <code>{chat.id}</code>\n"
            f"Bot role: <code>{html.escape(str(status))}</code>\n"
            f"Can invite users via link: <code>{can_invite}</code>"
        )
        logger.info("Bot chat_member update: chat_id=%s title=%r status=%s can_invite=%s", chat.id, chat.title, status, can_invite)
        service.notify_admins(info)

    @bot.message_handler(
        func=lambda m: getattr(m, "forward_from_chat", None) is not None
        or getattr(m, "forward_origin", None) is not None,
        chat_types=["private"],
        content_types=["text", "photo", "video", "document", "animation"],
    )
    def handle_forwarded_from_channel(message: types.Message) -> None:
        # Only inspect forwarded chat IDs for admins (or if ADMIN_IDS is not configured yet)
        if settings.admin_ids and message.from_user.id not in settings.admin_ids:
            if message.content_type in ("photo", "document"):
                handle_screenshot(message)
            else:
                handle_text_fallback(message)
            return

        fwd_chat = getattr(message, "forward_from_chat", None)
        if fwd_chat is None:
            origin = getattr(message, "forward_origin", None)
            fwd_chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)

        if fwd_chat is not None:
            title = html.escape(getattr(fwd_chat, "title", None) or "Chat")
            bot.reply_to(
                message,
                f"🆔 <b>Forwarded from:</b> {title}\n"
                f"<b>Numeric ID (MARATHON_GROUP_ID):</b> <code>{fwd_chat.id}</code>",
                parse_mode="HTML",
            )
            return

        if message.content_type in ("photo", "document"):
            handle_screenshot(message)
        else:
            handle_text_fallback(message)

    @bot.message_handler(content_types=["photo", "document"], chat_types=["private"])
    def handle_screenshot(message: types.Message) -> None:
        user = _ensure_user(message.from_user)
        user_id = user["user_id"]
        lang = user["lang"]

        if user.get("invite_link"):
            service.send_invite_message(message.chat.id, lang, str(user["invite_link"]))
            return

        if user.get("repost_verified"):
            bot.reply_to(message, t("screenshot_already_verified", lang), parse_mode="HTML")
            return

        if db.has_active_screenshot(user_id):
            bot.reply_to(message, t("screenshot_already_pending", lang), parse_mode="HTML")
            return

        file_id: Optional[str] = None
        file_unique_id: Optional[str] = None
        mime_type = "image/jpeg"

        if message.content_type == "photo" and message.photo:
            sized = [p for p in message.photo if getattr(p, "width", 0) <= 1280]
            best_photo = sized[-1] if sized else message.photo[-1]
            file_id = best_photo.file_id
            file_unique_id = best_photo.file_unique_id
            mime_type = "image/jpeg"
        elif message.content_type == "document" and message.document:
            doc_mime = (message.document.mime_type or "").lower()
            if doc_mime not in ALLOWED_IMAGE_MIMES:
                bot.reply_to(message, t("not_an_image", lang), parse_mode="HTML")
                return
            if (getattr(message.document, "file_size", 0) or 0) > 5 * 1024 * 1024:
                bot.reply_to(message, t("not_an_image", lang), parse_mode="HTML")
                return
            file_id = message.document.file_id
            file_unique_id = message.document.file_unique_id
            mime_type = doc_mime

        if not file_id:
            bot.reply_to(message, t("not_an_image", lang), parse_mode="HTML")
            return

        try:
            file_info = bot.get_file(file_id)
            image_bytes = bot.download_file(file_info.file_path)
        except Exception as exc:
            logger.exception("Failed downloading screenshot from Telegram: %s", exc)
            bot.reply_to(message, t("repost_check_error", lang), parse_mode="HTML")
            return

        sha256_hash = hashlib.sha256(image_bytes).hexdigest()
        if db.is_duplicate_screenshot_from_other_user(user_id, sha256_hash, file_unique_id):
            bot.reply_to(message, t("screenshot_duplicate", lang), parse_mode="HTML")
            return

        image_b64 = base64.b64encode(image_bytes).decode("utf-8")
        db.enqueue_screenshot(
            user_id=user_id,
            telegram_file_id=file_id,
            file_unique_id=file_unique_id,
            sha256_hash=sha256_hash,
            mime_type=mime_type,
            image_b64=image_b64,
        )
        if service.on_new_screenshot_callback:
            try:
                service.on_new_screenshot_callback()
            except Exception:
                pass
        bot.reply_to(message, t("screenshot_queued", lang), parse_mode="HTML")

    @bot.message_handler(content_types=["new_chat_members"])
    def handle_group_join(message: types.Message) -> None:
        if message.chat.id != settings.marathon_group_id:
            return
        for member in message.new_chat_members or []:
            db.mark_joined_group(member.id)

    @bot.chat_member_handler()
    def handle_chat_member_update(update: types.ChatMemberUpdated) -> None:
        if update.chat.id != settings.marathon_group_id:
            return
        new_status = getattr(update.new_chat_member, "status", "")
        if new_status in ("member", "administrator", "creator"):
            db.mark_joined_group(update.new_chat_member.user.id)

    @bot.message_handler(content_types=["text"], chat_types=["private"])
    def handle_text_fallback(message: types.Message) -> None:
        user = _ensure_user(message.from_user)
        lang = user["lang"]
        if user.get("invite_link"):
            service.send_invite_message(message.chat.id, lang, str(user["invite_link"]))
            return
        bot.reply_to(message, t("text_fallback", lang), parse_mode="HTML")
