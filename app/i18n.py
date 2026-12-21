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
    ch_links = " & ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    s1 = "✅" if sub_ok else "⬜"
    s2 = "✅" if repost_ok else "⬜"
    s3 = "✅" if has_link else "🔒"

    if lang == "en":
        return (
            f"👋 Hi, <b>{safe_name}</b>!\n\n"
            f"🎓 Welcome to registration for the <b>FREE SAT Marathon (December 26–28, 2026)</b>!\n"
            f"Your tutors:\n"
            f"• <b>Altair</b> — SAT Math <b>800/800</b>\n"
            f"• <b>Aisana</b> — SAT Verbal <b>800/800</b>\n\n"
            f"📋 <b>Your Registration Checklist:</b>\n"
            f"{s1} <b>Step 1:</b> Subscribe to {ch_links}\n"
            f"{s2} <b>Step 2:</b> Repost our marathon post (to your Telegram/Instagram Story or forward to friends/chat) and <b>send a screenshot right here</b>\n"
            f"{s3} <b>Step 3:</b> Receive your personal <b>1-user</b> invite link to the Marathon Group\n\n"
            f"👇 Use the buttons below to complete registration or send your repost screenshot directly in this chat!"
        )

    return (
        f"👋 Привет, <b>{safe_name}</b>!\n\n"
        f"🎓 Это бот регистрации на <b>БЕСПЛАТНЫЙ SAT Марафон (26–28 декабря 2026)</b>!\n"
        f"Твои преподаватели:\n"
        f"• <b>Altair</b> — SAT Math <b>800/800</b>\n"
        f"• <b>Aisana</b> — SAT Verbal <b>800/800</b>\n\n"
        f"📋 <b>Твой чек-лист регистрации:</b>\n"
        f"{s1} <b>Шаг 1:</b> Подпишись на каналы {ch_links}\n"
        f"{s2} <b>Шаг 2:</b> Сделай репост нашего поста о марафоне (в сторис Telegram/Instagram или перешли друзьям/в чат) и <b>отправь скриншот сюда в бот</b>\n"
        f"{s3} <b>Шаг 3:</b> Получи персональную одноразовую ссылку (<b>лимит: 1 человек</b>) в закрытую группу марафона\n\n"
        f"👇 Нажимай на кнопки ниже или просто отправь скриншот репоста в этот чат!"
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
        "ru": "📸 Как сдать скриншот репоста?",
        "en": "📸 How to submit repost screenshot?",
    },
    "btn_join_group": {
        "ru": "🚀 Войти в группу SAT Марафона",
        "en": "🚀 Join SAT Marathon Group",
    },
    "btn_switch_lang": {
        "ru": "🌐 English",
        "en": "🌐 Русский",
    },
    "btn_manual_review": {
        "ru": "🙋 Запросить ручную проверку",
        "en": "🙋 Request Manual Review",
    },
    "how_repost": {
        "ru": (
            "📸 <b>Как выполнить Шаг 2 (Репост):</b>\n\n"
            "1. Открой пост о марафоне в нашем канале по кнопке <b>«📢 Пост для репоста»</b>.\n"
            "2. Выложи его в <b>Сторис</b> (Telegram или Instagram) <i>или</i> перешли друзьям / в свой канал.\n"
            "3. Сделай <b>скриншот</b>, где видно, что пост опубликован в сторис или переслан.\n"
            "4. Отправь этот скриншот (как фото или файл) прямо в этот чат!\n\n"
            "🤖 Наш ИИ проверяет новые скриншоты каждые <b>10 секунд</b>."
        ),
        "en": (
            "📸 <b>How to complete Step 2 (Repost):</b>\n\n"
            "1. Open the marathon announcement post via <b>“📢 Post to Repost”</b>.\n"
            "2. Share it to your <b>Story</b> (Telegram or Instagram) <i>or</i> forward it to friends / your channel.\n"
            "3. Take a <b>screenshot</b> clearly showing the published story or forwarded post.\n"
            "4. Send that screenshot (as a photo or image file) directly to this chat!\n\n"
            "🤖 Our AI checks queued screenshots every <b>10 seconds</b>."
        ),
    },
    "subs_missing": {
        "ru": (
            "❌ <b>Подписка пока не подтверждена.</b>\n"
            "Пожалуйста, подпишись на недостающие каналы: {missing}\n\n"
            "После подписки снова нажми <b>«🔄 Проверить подписки»</b>."
        ),
        "en": (
            "❌ <b>Subscriptions not complete yet.</b>\n"
            "Please subscribe to the missing channel(s): {missing}\n\n"
            "Once subscribed, tap <b>“🔄 Check Subscriptions”</b> again."
        ),
    },
    "subs_error": {
        "ru": (
            "⚠️ Не удалось проверить список подписчиков канала {channel}. "
            "Организаторам уже отправлено уведомление (боту нужны права администратора в канале). Попробуй чуть позже!"
        ),
        "en": (
            "⚠️ Could not check subscribers of {channel} right now. "
            "Organizers have been notified (the bot needs admin rights in the channel). Please try again shortly!"
        ),
    },
    "subs_ok_need_repost": {
        "ru": (
            "✅ <b>Отлично! Подписка на оба канала подтверждена!</b>\n\n"
            "Остался последний шаг: сделай репост нашего поста (в сторис Telegram/Instagram или перешли друзьям) "
            "и <b>отправь скриншот репоста сюда в чат</b>."
        ),
        "en": (
            "✅ <b>Awesome! Your channel subscriptions are verified!</b>\n\n"
            "One final step left: repost our marathon post (to your Telegram/Instagram Story or forward to friends) "
            "and <b>send the screenshot right here in this chat</b>."
        ),
    },
    "screenshot_queued": {
        "ru": (
            "⏳ <b>Скриншот получен и сохранён!</b>\n"
            "Он добавлен в очередь проверки ИИ (проверка запускается каждые 10 секунд). "
            "Подожди несколько секунд — я сразу пришлю результат!"
        ),
        "en": (
            "⏳ <b>Screenshot received and saved!</b>\n"
            "It has been added to our AI verification queue (checked every 10 seconds). "
            "Hang tight — I will message you with the result in just a moment!"
        ),
    },
    "screenshot_already_pending": {
        "ru": "⏳ Твой предыдущий скриншот уже проверяется! Подожди буквально 10–15 секунд.",
        "en": "⏳ Your previous screenshot is currently being checked! Please wait 10–15 seconds.",
    },
    "screenshot_already_verified": {
        "ru": "✅ Твой репост уже подтверждён! Нажми «🔄 Проверить подписки», если ещё не получил ссылку.",
        "en": "✅ Your repost is already verified! Tap “🔄 Check Subscriptions” if you haven't received your link yet.",
    },
    "screenshot_duplicate": {
        "ru": "🚫 Этот скриншот уже был отправлен другим участником. Пожалуйста, сделай собственный репост и отправь свой оригинальный скриншот.",
        "en": "🚫 This exact screenshot was already submitted by another user. Please make your own repost and send your original screenshot.",
    },
    "not_an_image": {
        "ru": "📎 Пожалуйста, отправь именно изображение (фото или скриншот в формате JPG/PNG/WEBP).",
        "en": "📎 Please send an image file (a photo or JPG/PNG/WEBP screenshot).",
    },
    "repost_approved_need_subs": {
        "ru": (
            "✅ <b>Репост успешно подтверждён!</b>\n\n"
            "Чтобы получить персональную ссылку на марафон, осталось подписаться на: {missing}\n"
            "Подпишись и нажми кнопку ниже!"
        ),
        "en": (
            "✅ <b>Your repost has been verified!</b>\n\n"
            "To unlock your personal marathon invite link, please subscribe to: {missing}\n"
            "Subscribe and tap the button below!"
        ),
    },
    "repost_rejected": {
        "ru": (
            "❌ <b>Скриншот не прошёл проверку.</b>\n"
            "Причина: <i>{reason}</i>\n\n"
            "Пожалуйста, убедись, что на скриншоте виден именно <b>репост в сторис или пересланный пост</b> "
            "о нашем SAT марафоне (26–28 декабря), и отправь новый скриншот сюда!"
        ),
        "en": (
            "❌ <b>Screenshot was not approved.</b>\n"
            "Reason: <i>{reason}</i>\n\n"
            "Please make sure your screenshot clearly shows a <b>published Story or forwarded post</b> "
            "about our SAT Marathon (Dec 26–28), and send a new screenshot here!"
        ),
    },
    "repost_check_error": {
        "ru": (
            "⚠️ Возникла временная техническая ошибка при проверке скриншота ИИ. "
            "Пожалуйста, отправь скриншот ещё раз или нажми кнопку ручной проверки ниже."
        ),
        "en": (
            "⚠️ A temporary error occurred while verifying your screenshot. "
            "Please resend your screenshot or tap the manual review button below."
        ),
    },
    "invite_ready": {
        "ru": (
            "🎉 <b>Поздравляем! Все условия выполнены!</b>\n\n"
            "Ты зарегистрирован(а) на <b>SAT Марафон (26–28 декабря 2026)</b> с <b>Altair (800 Math)</b> и <b>Aisana (800 Verbal)</b>!\n\n"
            "🔐 Твоя персональная ссылка для входа в группу:\n"
            "{link}\n\n"
            "⚠️ <b>ВАЖНО:</b> Эта ссылка создана индивидуально для тебя с лимитом <b>только на 1 человека</b>. "
            "Не пересылай её никому — как только по ней зайдёт 1 участник, она автоматически закроется!"
        ),
        "en": (
            "🎉 <b>Congratulations! All requirements completed!</b>\n\n"
            "You are officially registered for the <b>SAT Marathon (Dec 26–28, 2026)</b> with <b>Altair (800 Math)</b> and <b>Aisana (800 Verbal)</b>!\n\n"
            "🔐 Your personal group invite link:\n"
            "{link}\n\n"
            "⚠️ <b>IMPORTANT:</b> This unique link has a strict <b>1-user limit</b>. "
            "Do NOT share it with anyone — once 1 person joins through it, Telegram permanently deactivates it!"
        ),
    },
    "invite_creation_failed": {
        "ru": (
            "✅ Все твои условия выполнены, но бот пока не смог создать ссылку в группу марафона "
            "(организатору нужно выдать боту право «Приглашать пользователей по ссылке» в группе). "
            "Мы уже уведомили организаторов — нажми «🔄 Проверить подписки» чуть позже, чтобы забрать ссылку!"
        ),
        "en": (
            "✅ All your requirements are complete, but the bot couldn't generate the group link yet "
            "(an admin needs to grant 'Invite Users via Link' permission in the marathon group). "
            "Organizers have been notified — tap “🔄 Check Subscriptions” shortly to claim your link!"
        ),
    },
    "manual_review_sent": {
        "ru": "📨 Твой скриншот отправлен организаторам на ручную проверку! Как только они подтвердят его, бот сразу пришлёт тебе ссылку.",
        "en": "📨 Your screenshot has been sent to the organizers for manual review! As soon as they approve it, I will send your invite link right here.",
    },
    "manual_review_already_sent": {
        "ru": "⏳ Запрос на ручную проверку уже отправлен организаторам. Пожалуйста, ожидай ответа!",
        "en": "⏳ Your manual review request is already with the organizers. Please wait for their response!",
    },
    "manual_rejected_by_admin": {
        "ru": "❌ Организатор проверил скриншот и отклонил его. Пожалуйста, выполни репост поста о марафоне и отправь актуальный скриншот!",
        "en": "❌ An organizer reviewed your screenshot and could not verify the repost. Please repost the marathon announcement and send a clear screenshot!",
    },
    "text_fallback": {
        "ru": "Отправь <b>скриншот репоста</b> (как фото) сюда в чат или используй /start, чтобы открыть меню регистрации.",
        "en": "Please send your <b>repost screenshot</b> (as a photo) here in the chat, or type /start to open the registration menu.",
    },
}


def t(key: str, lang: str, **kwargs) -> str:
    lang_key = "en" if lang == "en" else "ru"
    template = MESSAGES[key][lang_key]
    return template.format(**kwargs) if kwargs else template
