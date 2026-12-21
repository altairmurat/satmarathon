import logging
import time
from typing import List

from google import genai
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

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
)


def _is_transient_model_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(marker in msg for marker in TRANSIENT_ERROR_MARKERS)


class RepostVerificationResult(BaseModel):
    is_valid_repost: bool = Field(
        description=(
            "True ONLY if the screenshot clearly proves the user reposted, shared to a Story "
            "(Telegram Story, Instagram Story, WhatsApp Status, etc.), or forwarded the SAT Marathon "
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


class GeminiRepostVerifier:
    """Verifies repost screenshots using the official Google GenAI Interactions API."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-4-hydrogen",
        fallback_models: List[str] | None = None,
        required_channels: List[str] | None = None,
        extra_criteria: str = "",
    ):
        self.client = genai.Client(api_key=api_key) if api_key else None
        self.model = model
        default_fallbacks = [
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-4-neon",
        ]
        raw_chain = [model] + (
            fallback_models if fallback_models is not None else default_fallbacks
        )
        # Deduplicate while preserving order
        self.model_chain: List[str] = list(dict.fromkeys(m for m in raw_chain if m))
        self.required_channels = required_channels or ["@yourSATbuddy", "@upswithaltair"]
        self.extra_criteria = extra_criteria

    def verify_screenshot(self, image_b64: str, mime_type: str = "image/jpeg") -> RepostVerificationResult:
        if self.client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")

        channels_str = ", ".join(self.required_channels)
        system_instruction = (
            "You are a fair, accurate verification assistant for the free SAT Marathon "
            "(December 26-28, 2026) hosted by tutors Altair (800 Math) and Aisana (800 Verbal). "
            "Students must repost/share our announcement post from our Telegram channels "
            f"({channels_str}) and send a screenshot as proof.\n\n"
            "APPROVE (is_valid_repost = true) when ANY of the following is shown:\n"
            "1. A Telegram Story or Instagram Story (or TikTok/WhatsApp story) displaying our SAT Marathon "
            "post, flyer, link, or mention of the SAT marathon / @upswithaltair / @yourSATbuddy / Altair / Aisana.\n"
            "2. A forwarded message ('Forwarded from ...' / 'Переслано от ...') of our post inside a chat with "
            "friends, a study group, or the user's own channel.\n"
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

        last_exc: Exception | None = None
        for idx, candidate_model in enumerate(self.model_chain):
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
                    store=False,
                    timeout=25.0,
                )

                if not interaction.output_text:
                    raise RuntimeError(
                        f"{candidate_model} returned an empty response for screenshot verification."
                    )

                result = RepostVerificationResult.model_validate_json(interaction.output_text)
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
                has_next = idx + 1 < len(self.model_chain)
                if has_next and _is_transient_model_error(exc):
                    next_model = self.model_chain[idx + 1]
                    logger.warning(
                        "Model %s unavailable/busy (%s); falling back immediately to %s",
                        candidate_model,
                        exc,
                        next_model,
                    )
                    time.sleep(0.8)
                    continue
                raise

        assert last_exc is not None
        raise last_exc
