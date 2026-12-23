import logging
import time
from typing import Dict, List

import httpx
from google import genai
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

MODEL_COOLDOWN_SEC = 300.0
REQUEST_HTTPX_TIMEOUT = httpx.Timeout(25.0, connect=8.0)

TRANSIENT_ERROR_MARKERS = (
    "503",
    "429",
    "500",
    "502",
    "504",
    "service_unavailable",
    "resource_exhausted",
    "high demand",
    "overloaded",
    "rate limit",
    "quota",
    "timed out",
    "timeout",
    "connecterror",
    "readtimeout",
)


def _is_transient_model_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx.TransportError)):
        return True
    msg = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in msg for marker in TRANSIENT_ERROR_MARKERS)


class RepostVerificationResult(BaseModel):
    is_valid_repost: bool = Field(
        description=(
            "True ONLY if the screenshot clearly proves the user reposted, shared to a Story "
            "(Telegram Story, Instagram Story, WhatsApp Status, etc.), or forwarded/sent the SAT Marathon "
            "announcement post to another chat/channel. False if it is just a plain view of the "
            "original channel without sharing/reposting, or an unrelated/fake/blank image."
        )
    )
    confidence: float = Field(
        description="Confidence score between 0.0 and 1.0."
    )
    detected_share_type: str = Field(
        description=(
            "Where the post was shared, e.g. 'telegram_story', 'instagram_story', "
            "'forwarded_message', 'personal_channel', 'not_shared_original_channel', or 'unrelated'."
        )
    )
    reason_ru: str = Field(
        description=(
            "Short, polite 1-2 sentence explanation in Russian for the student. "
            "If rejected, clearly explain what is missing so they can send a valid screenshot."
        )
    )
    reason_kk: str = Field(
        default="",
        description=(
            "Short, polite 1-2 sentence explanation in Kazakh for the student. "
            "If rejected, clearly explain what is missing so they can send a valid screenshot."
        ),
    )
    reason_en: str = Field(
        description=(
            "Short, polite 1-2 sentence explanation in English for the student. "
            "If rejected, clearly explain what is missing so they can send a valid screenshot."
        )
    )


def _build_fast_genai_client(api_key: str) -> genai.Client:
    """
    Creates a GenAI client with SDK internal multi-minute retries disabled (`attempts=1`)
    and a strict 25s socket timeout so 503/429 errors fail over to backup models in <0.5s
    instead of hanging worker threads.
    """
    try:
        return genai.Client(
            api_key=api_key,
            http_options={
                "timeout": 25_000,
                "retry_options": {"attempts": 1},
            },
        )
    except Exception:
        return genai.Client(api_key=api_key, http_options={"timeout": 25_000})


class GeminiRepostVerifier:
    """Verifies repost screenshots using the official Google GenAI Interactions API."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        fallback_models: List[str] | None = None,
        required_channels: List[str] | None = None,
        extra_criteria: str = "",
    ):
        self.client = _build_fast_genai_client(api_key) if api_key else None
        self.model = model
        default_fallbacks = [
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-4-hydrogen",
            "gemini-4-neon",
        ]
        raw_chain = [model] + (
            fallback_models if fallback_models is not None else default_fallbacks
        )
        self.model_chain: List[str] = list(dict.fromkeys(m for m in raw_chain if m))
        self.required_channels = required_channels or ["@yourSATbuddy", "@upswithaltair"]
        self.extra_criteria = extra_criteria
        self._model_cooldown_until: Dict[str, float] = {}

    def _ordered_available_models(self) -> List[str]:
        now = time.monotonic()
        ready = [
            m for m in self.model_chain if self._model_cooldown_until.get(m, 0.0) <= now
        ]
        cooling = [
            m for m in self.model_chain if self._model_cooldown_until.get(m, 0.0) > now
        ]
        return ready + cooling

    def verify_screenshot(self, image_b64: str, mime_type: str = "image/jpeg") -> RepostVerificationResult:
        if self.client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        if not image_b64:
            raise RuntimeError("Screenshot image_b64 is empty in database.")

        channels_str = ", ".join(self.required_channels)
        system_instruction = (
            "You are a fair, accurate verification assistant for the free SAT Marathon "
            "(December 26-28, 2026) hosted by tutors Altair (800 Math) and Aisana (800 Verbal). "
            "Students must repost/share our announcement post from our Telegram channels "
            f"({channels_str}) and send a screenshot as proof.\n\n"
            "APPROVE (is_valid_repost = true) when ANY of the following is shown:\n"
            "1. A Telegram Story or Instagram Story (or TikTok/WhatsApp story) displaying our SAT Marathon "
            "post, flyer ('FREE SAT MARATHON'), link (@satf4bot), or mention of @upswithaltair / @yourSATbuddy / Altair / Aisana.\n"
            "2. Our SAT Marathon post/flyer sent or forwarded inside a private chat with a friend, a study group, "
            "or the user's own channel (even if 'Forwarded from' header is hidden or cropped, as long as the chat "
            "clearly belongs to a DM with another person or another group/channel rather than viewing @upswithaltair or @yourSATbuddy itself).\n"
            "3. A repost/share interface confirming the post was published to their story or chat.\n\n"
            "REJECT (is_valid_repost = false) when:\n"
            "1. The user simply opened @upswithaltair or @yourSATbuddy and took a screenshot of the channel "
            "itself without forwarding it or posting it to a story.\n"
            "2. The image is unrelated, blurry beyond recognition, cropped so nothing identifiable is visible, "
            "or doesn't show any SAT marathon / channel post.\n\n"
            f"Additional organizer criteria: {self.extra_criteria}"
        )

        prompt = (
            "Analyze this student's screenshot and determine whether they completed the repost/share "
            "requirement for the SAT Marathon (Dec 26-28, 2026)."
        )

        candidates = self._ordered_available_models()
        last_exc: Exception | None = None

        for idx, candidate_model in enumerate(candidates):
            # Gemini 4 defaults to high thinking; set low. Gemini 3.5/3.1 Flash-Lite already default to minimal.
            gen_cfg = (
                {"thinking_level": "low"}
                if candidate_model.startswith("gemini-4")
                else {"thinking_level": "minimal"}
            )
            try:
                interaction = self.client.interactions.create(
                    model=candidate_model,
                    system_instruction=system_instruction,
                    input=[
                        {"type": "text", "text": prompt},
                        {
                            "type": "image",
                            "data": image_b64,
                            "mime_type": mime_type,
                        },
                    ],
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": RepostVerificationResult.model_json_schema(),
                    },
                    generation_config=gen_cfg,
                    store=False,
                    timeout=REQUEST_HTTPX_TIMEOUT,
                )

                if not interaction.output_text:
                    raise RuntimeError(
                        f"{candidate_model} returned an empty response."
                    )

                result = RepostVerificationResult.model_validate_json(interaction.output_text)
                self._model_cooldown_until.pop(candidate_model, None)
                logger.info(
                    "Gemini repost check (%s): valid=%s confidence=%.2f type=%s",
                    candidate_model,
                    result.is_valid_repost,
                    result.confidence,
                    result.detected_share_type,
                )
                return result
            except Exception as exc:
                last_exc = exc
                has_next = idx + 1 < len(candidates)
                if _is_transient_model_error(exc):
                    self._model_cooldown_until[candidate_model] = (
                        time.monotonic() + MODEL_COOLDOWN_SEC
                    )
                    if has_next:
                        next_model = candidates[idx + 1]
                        logger.warning(
                            "Model %s failed (%s: %s); cooling down 5m and switching immediately to %s",
                            candidate_model,
                            type(exc).__name__,
                            exc,
                            next_model,
                        )
                        time.sleep(0.2)
                        continue
                raise

        assert last_exc is not None
        raise last_exc
