import html
from typing import Dict, List


def detect_initial_lang(language_code: str | None) -> str:
    if not language_code:
        return "ru"
    code = language_code.lower()
    if code.startswith(("ru", "kk", "uk", "be", "uz", "ky")):
        return "ru"
    return "en"


def channel_url(handle: str) -> str:
    clean = handle.lstrip("@")
    return f"https://t.me/{clean}"


def render_welcome(
    lang: str,
    first_name: str | None,
    channels: List[str],
    sub_ok: bool,
    repost_ok: bool,
    has_link: bool,
) -> str:
    safe_name = html.escape(first_name or ("друг" if lang == "ru" else "there"))
    ch_links = " и ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    ch_links_en = " & ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    s1 = "✅" if sub_ok else "⬜"
    s2 = "✅" if repost_ok else "⬜"
    s3 = "✅" if has_link else "🔒"

    if lang == "en":
        return (
            f"👋 Hi, <b>{safe_name}</b>!\n\n"
            f"🎓 Registration for the <b>FREE SAT Marathon (Dec 26–28, 2026)</b>\n"
            f"Tutors: <b>Altair</b> (800 Math) & <b>Aisana</b> (800 Verbal)\n\n"
            f"📋 <b>Steps to join:</b>\n"
            f"{s1} <b>Step 1:</b> Subscribe to {ch_links_en}\n"
            f"{s2} <b>Step 2:</b> Repost our post and send a screenshot here\n"
            f"{s3} <b>Step 3:</b> Get the link to the Marathon Group\n\n"
            f"💬 If any errors or questions come up: @taltrm"
        )

    return (
        f"👋 Привет, <b>{safe_name}</b>!\n\n"
        f"🎓 Регистрация на <b>БЕСПЛАТНЫЙ SAT Марафон (26–28 декабря 2026)</b>\n"
        f"Преподаватели: <b>Altair</b> (800 Math) и <b>Aisana</b> (800 Verbal)\n\n"
        f"📋 <b>Что нужно сделать:</b>\n"
        f"{s1} <b>Шаг 1:</b> Подпишись на {ch_links}\n"
        f"{s2} <b>Шаг 2:</b> Сделай репост нашего поста и отправь скриншот сюда\n"
        f"{s3} <b>Шаг 3:</b> Получи ссылку на группу марафона\n\n"
        f"💬 Если возникнут ошибки или вопросы: @taltrm"
    )


MESSAGES: Dict[str, Dict[str, str]] = {
    "btn_post": {
        "ru": "📢 Пост для репоста",
        "en": "📢 Post to Repost",
    },
    "btn_check_subs": {
        "ru": "🔄 Проверить подписки",
        "en": "🔄 Check Subscriptions",
    },
    "btn_how_repost": {
        "ru": "📸 Как сделать репост?",
        "en": "📸 How to repost?",
    },
    "btn_join_group": {
        "ru": "🚀 Войти в группу марафона",
        "en": "🚀 Join Marathon Group",
    },
    "btn_switch_lang": {
        "ru": "🌐 English",
        "en": "🌐 Русский",
    },
    "btn_manual_review": {
        "ru": "🙋 Ручная проверка",
        "en": "🙋 Manual Review",
    },
    "how_repost": {
        "ru": (
            "📸 <b>Как сдать репост:</b>\n"
            "1. Открой пост по кнопке ниже и репостни его в сторис или перешли друзьям.\n"
            "2. Отправь скриншот репоста в этот чат.\n\n"
            "🤖 ИИ проверит скриншот и откроет доступ."
        ),
        "en": (
            "📸 <b>How to submit your repost:</b>\n"
            "1. Open the post below and share it to your Story or forward it to friends.\n"
            "2. Send a screenshot of your repost to this chat.\n\n"
            "🤖 AI will check your screenshot and unlock access."
        ),
    },
    "subs_missing": {
        "ru": "❌ Подпишись на: {missing}\nЗатем снова нажми <b>«🔄 Проверить подписки»</b>.",
        "en": "❌ Please subscribe to: {missing}\nThen tap <b>“🔄 Check Subscriptions”</b> again.",
    },
    "subs_error": {
        "ru": "⚠️ Сейчас не удалось проверить подписку на {channel}. Попробуй чуть позже!",
        "en": "⚠️ Could not check subscription to {channel} right now. Please try again shortly!",
    },
    "subs_ok_need_repost": {
        "ru": "✅ <b>Подписки подтверждены!</b>\nТеперь сделай репост поста и отправь скриншот сюда.",
        "en": "✅ <b>Subscriptions verified!</b>\nNow repost our post and send the screenshot here.",
    },
    "screenshot_queued": {
        "ru": (
            "⏳ <b>Скриншот принят!</b>\n"
            "Из-за большого количества заявок проверка может занять <b>от 1 до 20 минут</b> — как только всё проверим, я пришлю ответ сюда."
        ),
        "en": (
            "⏳ <b>Screenshot received!</b>\n"
            "Due to a high volume of requests, verification may take <b>1 to 20 minutes</b> — I'll message you right here once it's checked."
        ),
    },
    "screenshot_already_pending": {
        "ru": "⏳ Твой скриншот уже на проверке (из-за большого потока заявок это может занять от 1 до 20 минут).",
        "en": "⏳ Your screenshot is already being checked (due to high request volume, this may take 1 to 20 minutes).",
    },
    "screenshot_already_verified": {
        "ru": "✅ Репост уже подтверждён! Нажми «🔄 Проверить подписки», чтобы получить ссылку.",
        "en": "✅ Repost already verified! Tap “🔄 Check Subscriptions” to get the link.",
    },
    "screenshot_duplicate": {
        "ru": "🚫 Такой скриншот уже отправляли. Сделай свой репост и отправь оригинальный скриншот.",
        "en": "🚫 This screenshot was already used. Please make your own repost and send an original screenshot.",
    },
    "not_an_image": {
        "ru": "📎 Отправь, пожалуйста, скриншот картинкой (JPG/PNG/WEBP).",
        "en": "📎 Please send the screenshot as an image (JPG/PNG/WEBP).",
    },
    "repost_approved_need_subs": {
        "ru": "✅ <b>Репост подтверждён!</b>\nОсталось подписаться на: {missing} и нажать кнопку проверки.",
        "en": "✅ <b>Repost verified!</b>\nJust subscribe to: {missing} and tap the check button.",
    },
    "repost_rejected": {
        "ru": (
            "❌ <b>Репост не засчитан.</b>\n"
            "<i>{reason}</i>\n\n"
            "Отправь новый скриншот, где виден репост поста о марафоне."
        ),
        "en": (
            "❌ <b>Repost not approved.</b>\n"
            "<i>{reason}</i>\n\n"
            "Please send a new screenshot clearly showing your repost."
        ),
    },
    "repost_rejected_sent_to_admin": {
        "ru": (
            "⚠️ Автоматически подтвердить репост не удалось (<i>{reason}</i>), "
            "поэтому скриншот передан организатору на проверку (это может занять <b>от 1 до 20 минут</b> из-за большого количества заявок).\n\n"
            "Можешь дождаться ответа или сразу отправить другой скриншот сюда."
        ),
        "en": (
            "⚠️ Couldn't confirm the repost automatically (<i>{reason}</i>), "
            "so your screenshot was sent to an organizer for review (may take <b>1 to 20 minutes</b> due to high request volume).\n\n"
            "You can wait for approval or send another screenshot right away."
        ),
    },
    "auto_sent_to_admin_on_error": {
        "ru": "📨 Скриншот передан организатору на проверку — скоро пришлю ссылку!",
        "en": "📨 Your screenshot was forwarded to an organizer for review — I'll send the link shortly!",
    },
    "repost_check_error": {
        "ru": "⚠️ Не удалось проверить скриншот. Отправь его ещё раз, пожалуйста.",
        "en": "⚠️ Could not check the screenshot. Please send it again.",
    },
    "invite_ready": {
        "ru": (
            "🎉 <b>Готово! Ты зарегистрирован(а) на SAT Марафон (26–28 декабря)!</b>\n\n"
            "🔗 Ссылка на группу марафона:\n"
            "{link}"
        ),
        "en": (
            "🎉 <b>All set! You're registered for the SAT Marathon (Dec 26–28)!</b>\n\n"
            "🔗 Link to the Marathon Group:\n"
            "{link}"
        ),
    },
    "invite_creation_failed": {
        "ru": "⚠️ Все условия выполнены, но ссылка временно недоступна. Нажми «🔄 Проверить подписки» чуть позже!",
        "en": "⚠️ All steps completed, but the link is temporarily unavailable. Tap “🔄 Check Subscriptions” shortly!",
    },
    "manual_review_sent": {
        "ru": "📨 Скриншот отправлен организаторам на проверку. Скоро вернёмся с ответом!",
        "en": "📨 Screenshot sent to organizers for review. We'll get back to you soon!",
    },
    "manual_review_already_sent": {
        "ru": "⏳ Скриншот уже на проверке у организаторов.",
        "en": "⏳ Your screenshot is already being reviewed by organizers.",
    },
    "manual_rejected_by_admin": {
        "ru": "❌ Репост не подтверждён. Сделай репост поста о марафоне и отправь новый скриншот.",
        "en": "❌ Repost not approved. Please repost the marathon post and send a new screenshot.",
    },
    "text_fallback": {
        "ru": "Отправь скриншот репоста сюда или нажми /start.",
        "en": "Send your repost screenshot here or tap /start.",
    },
}


def t(key: str, lang: str, **kwargs) -> str:
    lang_key = "en" if lang == "en" else "ru"
    template = MESSAGES[key][lang_key]
    return template.format(**kwargs) if kwargs else template
