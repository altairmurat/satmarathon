import html
from typing import Dict, List


def detect_initial_lang(language_code: str | None) -> str:
    if not language_code:
        return "ru"
    code = language_code.lower()
    if code.startswith("kk"):
        return "kk"
    if code.startswith(("ru", "uk", "be", "uz", "ky")):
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
    fallback_name = {"kk": "дос", "en": "there"}.get(lang, "друг")
    safe_name = html.escape(first_name or fallback_name)
    ch_links_ru = " и ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    ch_links_kk = " және ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    ch_links_en = " & ".join(
        f'<a href="{channel_url(ch)}">{html.escape(ch)}</a>' for ch in channels
    )
    s1 = "✅" if sub_ok else "⬜"
    s2 = "✅" if repost_ok else "⬜"
    s3 = "✅" if has_link else "🔒"

    if lang == "kk":
        return (
            f"👋 Сәлем, <b>{safe_name}</b>!\n\n"
            f"🎓 <b>ТЕГІН SAT Марафонына (26–28 желтоқсан 2026)</b> тіркелу\n"
            f"Оқытушылар: <b>Altair</b> (800 Math) және <b>Aisana</b> (800 Verbal)\n\n"
            f"📋 <b>Қатысу шарттары:</b>\n"
            f"{s1} <b>1-қадам:</b> {ch_links_kk} арналарына жазыл\n"
            f"{s2} <b>2-қадам:</b> Постымызды репост жасап, скриншотын осында жібер\n"
            f"{s3} <b>3-қадам:</b> Марафон тобына сілтеме ал\n\n"
            f"💬 Қателер немесе сұрақтар туындаса: @taltrm"
        )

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
        f"{s1} <b>Шаг 1:</b> Подпишись на {ch_links_ru}\n"
        f"{s2} <b>Шаг 2:</b> Сделай репост нашего поста и отправь скриншот сюда\n"
        f"{s3} <b>Шаг 3:</b> Получи ссылку на группу марафона\n\n"
        f"💬 Если возникнут ошибки или вопросы: @taltrm"
    )


MESSAGES: Dict[str, Dict[str, str]] = {
    "btn_post": {
        "ru": "📢 Пост для репоста",
        "kk": "📢 Репостқа арналған пост",
        "en": "📢 Post to Repost",
    },
    "btn_check_subs": {
        "ru": "🔄 Проверить подписки",
        "kk": "🔄 Жазылымды тексеру",
        "en": "🔄 Check Subscriptions",
    },
    "btn_how_repost": {
        "ru": "📸 Как сделать репост?",
        "kk": "📸 Репостты қалай жасайды?",
        "en": "📸 How to repost?",
    },
    "btn_join_group": {
        "ru": "🚀 Войти в группу марафона",
        "kk": "🚀 Марафон тобына кіру",
        "en": "🚀 Join Marathon Group",
    },
    "btn_manual_review": {
        "ru": "🙋 Ручная проверка",
        "kk": "🙋 Қолмен тексеру",
        "en": "🙋 Manual Review",
    },
    "how_repost": {
        "ru": (
            "📸 <b>Как сдать репост:</b>\n"
            "1. Открой пост по кнопке ниже и репостни его в сторис или перешли друзьям.\n"
            "2. Отправь скриншот репоста в этот чат.\n\n"
            "🤖 ИИ проверит скриншот и откроет доступ."
        ),
        "kk": (
            "📸 <b>Репостты қалай тапсырады:</b>\n"
            "1. Төмендегі батырма арқылы постты ашып, сториске сал немесе достарыңа жібер.\n"
            "2. Репосттың скриншотын осы чатқа жібер.\n\n"
            "🤖 ЖИ скриншотты тексеріп, сілтемені ашады."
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
        "kk": "❌ Мына арналарға жазыл: {missing}\nСодан кейін <b>«🔄 Жазылымды тексеру»</b> батырмасын қайта бас.",
        "en": "❌ Please subscribe to: {missing}\nThen tap <b>“🔄 Check Subscriptions”</b> again.",
    },
    "subs_error": {
        "ru": "⚠️ Сейчас не удалось проверить подписку на {channel}. Попробуй чуть позже!",
        "kk": "⚠️ Қазір {channel} арнасына жазылымды тексеру мүмкін болмады. Сәл кейінірек қайталап көр!",
        "en": "⚠️ Could not check subscription to {channel} right now. Please try again shortly!",
    },
    "subs_ok_need_repost": {
        "ru": "✅ <b>Подписки подтверждены!</b>\nТеперь сделай репост поста и отправь скриншот сюда.",
        "kk": "✅ <b>Жазылым расталды!</b>\nЕнді постты репост жасап, скриншотын осында жібер.",
        "en": "✅ <b>Subscriptions verified!</b>\nNow repost our post and send the screenshot here.",
    },
    "screenshot_queued": {
        "ru": (
            "⏳ <b>Скриншот принят!</b>\n"
            "Из-за большого количества заявок проверка может занять <b>от 1 до 20 минут</b> — как только всё проверим, я пришлю ответ сюда."
        ),
        "kk": (
            "⏳ <b>Скриншот қабылданды!</b>\n"
            "Өтінімдердің көп болуына байланысты тексеру <b>1-ден 20 минутқа дейін</b> созылуы мүмкін — тексеріліп біткен бойда жауабын осында жіберемін."
        ),
        "en": (
            "⏳ <b>Screenshot received!</b>\n"
            "Due to a high volume of requests, verification may take <b>1 to 20 minutes</b> — I'll message you right here once it's checked."
        ),
    },
    "screenshot_already_pending": {
        "ru": "⏳ Твой скриншот уже на проверке (из-за большого потока заявок это может занять от 1 до 20 минут).",
        "kk": "⏳ Скриншотың тексеріліп жатыр (өтінімдердің көптігіне байланысты бұл 1–20 минут алуы мүмкін).",
        "en": "⏳ Your screenshot is already being checked (due to high request volume, this may take 1 to 20 minutes).",
    },
    "screenshot_already_verified": {
        "ru": "✅ Репост уже подтверждён! Нажми «🔄 Проверить подписки», чтобы получить ссылку.",
        "kk": "✅ Репост расталған! Сілтемені алу үшін «🔄 Жазылымды тексеру» батырмасын бас.",
        "en": "✅ Repost already verified! Tap “🔄 Check Subscriptions” to get the link.",
    },
    "screenshot_duplicate": {
        "ru": "🚫 Такой скриншот уже отправляли. Сделай свой репост и отправь оригинальный скриншот.",
        "kk": "🚫 Бұл скриншот бұрын жіберілген. Өз репостыңды жасап, түпнұсқа скриншот жібер.",
        "en": "🚫 This screenshot was already used. Please make your own repost and send an original screenshot.",
    },
    "not_an_image": {
        "ru": "📎 Отправь, пожалуйста, скриншот картинкой (JPG/PNG/WEBP).",
        "kk": "📎 Скриншотты сурет ретінде жіберші (JPG/PNG/WEBP).",
        "en": "📎 Please send the screenshot as an image (JPG/PNG/WEBP).",
    },
    "repost_approved_need_subs": {
        "ru": "✅ <b>Репост подтверждён!</b>\nОсталось подписаться на: {missing} и нажать кнопку проверки.",
        "kk": "✅ <b>Репост расталды!</b>\nЕнді тек мына арналарға жазылып, тексеру батырмасын бас: {missing}",
        "en": "✅ <b>Repost verified!</b>\nJust subscribe to: {missing} and tap the check button.",
    },
    "repost_rejected": {
        "ru": (
            "❌ <b>Репост не засчитан.</b>\n"
            "<i>{reason}</i>\n\n"
            "Отправь новый скриншот, где виден репост поста о марафоне."
        ),
        "kk": (
            "❌ <b>Репост қабылданбады.</b>\n"
            "<i>{reason}</i>\n\n"
            "Марафон туралы посттың репосты анық көрінетін жаңа скриншот жібер."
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
        "kk": (
            "⚠️ Репостты автоматты түрде растау мүмкін болмады (<i>{reason}</i>), "
            "сондықтан скриншот ұйымдастырушыға тексеруге жіберілді (өтінімдердің көптігіне байланысты бұл <b>1-ден 20 минутқа дейін</b> алуы мүмкін).\n\n"
            "Жауапты күте тұрсаң болады немесе бірден басқа скриншот жібере аласың."
        ),
        "en": (
            "⚠️ Couldn't confirm the repost automatically (<i>{reason}</i>), "
            "so your screenshot was sent to an organizer for review (may take <b>1 to 20 minutes</b> due to high request volume).\n\n"
            "You can wait for approval or send another screenshot right away."
        ),
    },
    "auto_sent_to_admin_on_error": {
        "ru": "📨 Скриншот передан организатору на проверку — скоро пришлю ссылку!",
        "kk": "📨 Скриншот ұйымдастырушыға тексеруге жіберілді — жақында сілтемені жіберемін!",
        "en": "📨 Your screenshot was forwarded to an organizer for review — I'll send the link shortly!",
    },
    "repost_check_error": {
        "ru": "⚠️ Не удалось проверить скриншот. Отправь его ещё раз, пожалуйста.",
        "kk": "⚠️ Скриншотты тексеру мүмкін болмады. Қайтадан жіберіп көрші.",
        "en": "⚠️ Could not check the screenshot. Please send it again.",
    },
    "invite_ready": {
        "ru": (
            "🎉 <b>Готово! Ты зарегистрирован(а) на SAT Марафон (26–28 декабря)!</b>\n\n"
            "🔗 Ссылка на группу марафона:\n"
            "{link}"
        ),
        "kk": (
            "🎉 <b>Дайын! Сен SAT Марафонына (26–28 желтоқсан) тіркелдің!</b>\n\n"
            "🔗 Марафон тобына сілтеме:\n"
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
        "kk": "⚠️ Барлық шарттар орындалды, бірақ сілтеме уақытша қолжетімсіз. Сәл кейінірек «🔄 Жазылымды тексеру» батырмасын бас!",
        "en": "⚠️ All steps completed, but the link is temporarily unavailable. Tap “🔄 Check Subscriptions” shortly!",
    },
    "manual_review_sent": {
        "ru": "📨 Скриншот отправлен организаторам на проверку. Скоро вернёмся с ответом!",
        "kk": "📨 Скриншот ұйымдастырушыларға тексеруге жіберілді. Жақында жауабын береміз!",
        "en": "📨 Screenshot sent to organizers for review. We'll get back to you soon!",
    },
    "manual_review_already_sent": {
        "ru": "⏳ Скриншот уже на проверке у организаторов.",
        "kk": "⏳ Скриншот ұйымдастырушылардың тексеруінде.",
        "en": "⏳ Your screenshot is already being reviewed by organizers.",
    },
    "manual_rejected_by_admin": {
        "ru": "❌ Репост не подтверждён. Сделай репост поста о марафоне и отправь новый скриншот.",
        "kk": "❌ Репост расталмады. Марафон туралы постты репост жасап, жаңа скриншот жібер.",
        "en": "❌ Repost not approved. Please repost the marathon post and send a new screenshot.",
    },
    "text_fallback": {
        "ru": "Отправь скриншот репоста сюда или нажми /start.",
        "kk": "Репост скриншотын осында жібер немесе /start бас.",
        "en": "Send your repost screenshot here or tap /start.",
    },
    "retry_broadcast": {
        "ru": (
            "⚙️ <b>Небольшое обновление!</b>\n"
            "Ранее в боте возникли технические неполадки, сейчас мы всё исправили.\n\n"
            "Пожалуйста, попробуй ещё раз — нажми кнопку ниже, отправь скриншот репоста заново или введи /start 👇"
        ),
        "kk": (
            "⚙️ <b>Кішігірім жаңарту!</b>\n"
            "Бұрын ботта техникалық ақаулар болған еді, қазір бәрін жөндедік.\n\n"
            "Өтініш, қайтадан байқап көрші — төмендегі батырманы бас, репост скриншотын қайта жібер немесе /start бас 👇"
        ),
        "en": (
            "⚙️ <b>Quick update!</b>\n"
            "We experienced some temporary technical issues earlier, and everything is fixed now.\n\n"
            "Please try again — use the buttons below, resend your repost screenshot, or tap /start 👇"
        ),
    },
}


def t(key: str, lang: str, **kwargs) -> str:
    lang_key = lang if lang in ("ru", "kk", "en") else "ru"
    template = MESSAGES[key][lang_key]
    return template.format(**kwargs) if kwargs else template
