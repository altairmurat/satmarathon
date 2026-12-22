import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.bot_handlers import MarathonBotService
from app.config import Settings
from app.database import Database
from app.i18n import MESSAGES, detect_initial_lang, render_welcome, t
from app.server import create_app
from app.verifier import GeminiRepostVerifier, RepostVerificationResult
from app.worker import ScreenshotVerificationWorker


class TestMarathonBotFlow(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_marathon.db")
        self.db = Database(sqlite_path=self.db_path)
        self.db.init_db()

        self.settings = Settings(
            telegram_bot_token="123456:TEST_TOKEN",
            gemini_api_key="TEST_GEMINI_KEY",
            marathon_group_id=-100999888777,
            required_channels=["@yourSATbuddy", "@upswithaltair"],
            repost_post_url="https://t.me/upswithaltair/10",
            check_interval_seconds=10,
            admin_ids=[999],
            db_path=self.db_path,
        )

        self.bot = MagicMock()
        self.verifier = MagicMock()
        self.service = MarathonBotService(bot=self.bot, db=self.db, settings=self.settings)
        self.worker = ScreenshotVerificationWorker(
            db=self.db,
            verifier=self.verifier,
            service=self.service,
            settings=self.settings,
        )

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_subscribe_first_then_gemini_worker_issues_single_use_link(self):
        user_id = 1001
        self.db.upsert_user(user_id, "student1", "Aigerim", None, default_lang="ru")

        # Mock user subscribed to both channels
        self.bot.get_chat_member.side_effect = lambda ch, uid: SimpleNamespace(status="member")
        self.bot.create_chat_invite_link.return_value = SimpleNamespace(
            invite_link="https://t.me/+uniqueOneUserLink1"
        )

        sub_res = self.service.check_subscriptions(user_id)
        self.assertTrue(sub_res.all_subscribed)
        self.assertEqual(sub_res.missing_channels, [])

        # Enqueue screenshot
        self.db.enqueue_screenshot(
            user_id=user_id,
            telegram_file_id="file_1",
            file_unique_id="uniq_1",
            sha256_hash="hash_abc",
            mime_type="image/jpeg",
            image_b64="ZmFrZV9pbWFnZQ==",
        )

        # Gemini approves
        self.verifier.verify_screenshot.return_value = RepostVerificationResult(
            is_valid_repost=True,
            confidence=0.97,
            detected_share_type="telegram_story",
            reason_ru="Репост в сторис подтверждён.",
            reason_en="Story repost verified.",
        )

        processed = self.worker.process_batch()
        self.assertEqual(processed, 1)

        # Invite link created with member_limit=1
        self.bot.create_chat_invite_link.assert_called_once_with(
            chat_id=-100999888777,
            name="sat26_1001_student1",
            member_limit=1,
        )

        user = self.db.get_user(user_id)
        self.assertEqual(user["repost_verified"], 1)
        self.assertEqual(user["subscribed_verified"], 1)
        self.assertEqual(user["invite_link"], "https://t.me/+uniqueOneUserLink1")

        # Calling try_issue_invite_link again MUST NOT create a second invite link
        issued2, link2, _ = self.service.try_issue_invite_link(user_id)
        self.assertTrue(issued2)
        self.assertEqual(link2, "https://t.me/+uniqueOneUserLink1")
        self.assertEqual(self.bot.create_chat_invite_link.call_count, 1)

    def test_repost_first_then_missing_channel_blocks_until_subscribed(self):
        user_id = 2002
        self.db.upsert_user(user_id, "student2", "Nurlan", None, default_lang="en")

        # Subscribed to @yourSATbuddy, NOT subscribed to @upswithaltair
        def mock_member(ch, uid):
            if ch == "@yourSATbuddy":
                return SimpleNamespace(status="member")
            return SimpleNamespace(status="left")

        self.bot.get_chat_member.side_effect = mock_member

        self.db.enqueue_screenshot(
            user_id=user_id,
            telegram_file_id="file_2",
            file_unique_id="uniq_2",
            sha256_hash="hash_def",
            mime_type="image/png",
            image_b64="ZmFrZV9pbWFnZTI=",
        )
        self.verifier.verify_screenshot.return_value = RepostVerificationResult(
            is_valid_repost=True,
            confidence=0.95,
            detected_share_type="instagram_story",
            reason_ru="Ок",
            reason_en="Valid Instagram story repost.",
        )

        self.worker.process_batch()

        # Repost is verified, but invite link NOT created yet because @upswithaltair is missing
        self.bot.create_chat_invite_link.assert_not_called()
        user = self.db.get_user(user_id)
        self.assertEqual(user["repost_verified"], 1)
        self.assertIsNone(user["invite_link"])

        # Now user subscribes to @upswithaltair too
        self.bot.get_chat_member.side_effect = lambda ch, uid: SimpleNamespace(status="member")
        self.bot.create_chat_invite_link.return_value = SimpleNamespace(
            invite_link="https://t.me/+uniqueOneUserLink2"
        )
        issued, link, sub_res = self.service.try_issue_invite_link(user_id)
        self.assertTrue(issued)
        self.assertTrue(sub_res.all_subscribed)
        self.assertEqual(link, "https://t.me/+uniqueOneUserLink2")
        self.bot.create_chat_invite_link.assert_called_once()

    def test_duplicate_screenshot_detection_across_users(self):
        self.db.upsert_user(3001, "u1", "One", None)
        self.db.upsert_user(3002, "u2", "Two", None)

        self.db.enqueue_screenshot(
            user_id=3001,
            telegram_file_id="f1",
            file_unique_id="u_same",
            sha256_hash="same_sha256",
            mime_type="image/jpeg",
            image_b64="abc",
        )

        # Different user submitting same hash or unique_id is flagged
        self.assertTrue(
            self.db.is_duplicate_screenshot_from_other_user(3002, "same_sha256", "other_uid")
        )
        self.assertTrue(
            self.db.is_duplicate_screenshot_from_other_user(3002, "other_hash", "u_same")
        )
        # Same user is not flagged as "other user"
        self.assertFalse(
            self.db.is_duplicate_screenshot_from_other_user(3001, "same_sha256", "u_same")
        )

    def test_rejected_screenshot_immediately_sent_to_admin(self):
        user_id = 4001
        self.db.upsert_user(user_id, "u4", "Dana", None, default_lang="ru")
        self.db.enqueue_screenshot(
            user_id=user_id,
            telegram_file_id="f4",
            file_unique_id="uniq_4",
            sha256_hash="hash_4",
            mime_type="image/jpeg",
            image_b64="abc",
        )
        self.verifier.verify_screenshot.return_value = RepostVerificationResult(
            is_valid_repost=False,
            confidence=0.99,
            detected_share_type="not_shared_original_channel",
            reason_ru="Это просто скриншот канала, а не репост в сторис.",
            reason_en="This is just a screenshot of the channel, not a story repost.",
        )

        self.worker.process_batch()
        user = self.db.get_user(user_id)
        self.assertEqual(user["repost_verified"], 0)
        self.assertEqual(user["failed_attempts"], 1)
        self.assertEqual(user["manual_review_requested"], 1)
        self.assertIsNone(user["invite_link"])
        # Sent immediately to admin 999 on first failure
        self.bot.send_photo.assert_called_once()
        self.assertEqual(self.bot.send_photo.call_args.args[0], 999)
        self.assertEqual(self.bot.send_photo.call_args.args[1], "f4")

    def test_ai_error_immediately_sent_to_admin_without_requeue(self):
        user_id = 4002
        self.db.upsert_user(user_id, "u5", "Arman", None, default_lang="ru")
        self.db.enqueue_screenshot(
            user_id=user_id,
            telegram_file_id="f5",
            file_unique_id="uniq_5",
            sha256_hash="hash_5",
            mime_type="image/jpeg",
            image_b64="abc",
        )
        self.verifier.verify_screenshot.side_effect = RuntimeError("503 service_unavailable")

        self.worker.process_batch()
        user = self.db.get_user(user_id)
        self.assertEqual(user["manual_review_requested"], 1)
        self.assertFalse(self.db.has_active_screenshot(user_id))
        self.bot.send_photo.assert_called_once()
        self.assertEqual(self.bot.send_photo.call_args.args[0], 999)
        self.assertEqual(self.bot.send_photo.call_args.args[1], "f5")

    def test_welcome_contains_support_contact(self):
        ru_msg = render_welcome("ru", "Altair", ["@yourSATbuddy", "@upswithaltair"], False, False, False)
        kk_msg = render_welcome("kk", "Altair", ["@yourSATbuddy", "@upswithaltair"], False, False, False)
        en_msg = render_welcome("en", "Altair", ["@yourSATbuddy", "@upswithaltair"], False, False, False)
        self.assertIn("@taltrm", ru_msg)
        self.assertIn("@taltrm", kk_msg)
        self.assertIn("@taltrm", en_msg)
        self.assertIn("ТЕГІН SAT Марафонына", kk_msg)
        self.assertEqual(detect_initial_lang("kk"), "kk")
        for key, variants in MESSAGES.items():
            self.assertIn("ru", variants, f"Missing 'ru' in {key}")
            self.assertIn("kk", variants, f"Missing 'kk' in {key}")
            self.assertIn("en", variants, f"Missing 'en' in {key}")

    def test_get_users_with_screenshot_error_filters_strictly_errored_users(self):
        # 5001: sent photo and hit legacy 503 status='error'
        self.db.upsert_user(5001, "errored_legacy", "Alikhan", None, default_lang="kk")
        sid1 = self.db.enqueue_screenshot(5001, "f1", "u1", "h1", "image/jpeg", "abc")
        self.db.requeue_or_fail_screenshot(sid1, "Error code: 503 - service_unavailable", max_retries=0)

        # 5002: sent photo and hit new AI technical error
        self.db.upsert_user(5002, "errored_new", "Dana", None, default_lang="ru")
        sid2 = self.db.enqueue_screenshot(5002, "f2", "u2", "h2", "image/jpeg", "def")
        self.db.complete_screenshot_check(
            sid2, approved=False, ai_verdict_json='{"error": true}', rejection_reason="AI technical error: 503"
        )

        # 5003: merely started bot, never sent screenshot -> MUST NOT be included
        self.db.upsert_user(5003, "no_screenshot", "Nurlan", None, default_lang="ru")

        # 5004: sent photo, normal AI rejection (not an error) -> MUST NOT be included
        self.db.upsert_user(5004, "normal_reject", "Aruzhan", None, default_lang="ru")
        sid4 = self.db.enqueue_screenshot(5004, "f4", "u4", "h4", "image/jpeg", "ghi")
        self.db.complete_screenshot_check(
            sid4, approved=False, ai_verdict_json='{"is_valid_repost": false}', rejection_reason="Не виден сторис"
        )

        # 5005: had error earlier, then got invite link -> MUST NOT be included
        self.db.upsert_user(5005, "already_linked", "Madina", None, default_lang="ru")
        sid5 = self.db.enqueue_screenshot(5005, "f5", "u5", "h5", "image/jpeg", "jkl")
        self.db.requeue_or_fail_screenshot(sid5, "Error code: 503", max_retries=0)
        self.db.save_invite_link_if_absent(5005, "https://t.me/+gotLink")

        errored = self.db.get_users_with_screenshot_error("2026-12-20")
        self.assertEqual({u["user_id"] for u in errored}, {5001, 5002})

    def test_redeploy_immediately_rechecks_all_processing_and_pending_rows(self):
        self.bot.get_chat_member.return_value = SimpleNamespace(status="member")
        self.bot.create_chat_invite_link.side_effect = [
            SimpleNamespace(invite_link=f"https://t.me/+link{i}") for i in range(10)
        ]
        self.verifier.verify_screenshot.return_value = RepostVerificationResult(
            is_valid_repost=True,
            confidence=0.98,
            detected_share_type="telegram_story",
            reason_ru="Ок",
            reason_kk="Жарайды",
            reason_en="Ok",
        )

        # Create 3 stuck 'processing' rows + 3 'pending' rows (matching the Supabase state)
        for i in range(1, 7):
            uid = 7000 + i
            self.db.upsert_user(uid, f"user_{i}", f"Student{i}", None)
            sid = self.db.enqueue_screenshot(uid, f"file_{i}", f"uniq_{i}", f"hash_{i}", "image/jpeg", "ZmFrZQ==")
            if i <= 3:
                with self.db.connection() as conn:
                    conn.cursor().execute("UPDATE screenshots SET status = 'processing' WHERE id = ?", (sid,))

        self.assertEqual(self.db.get_stats()["pending_queue"], 6)

        recovered = self.db.reset_all_processing_to_pending()
        self.assertEqual(recovered, 3)

        drained = self.worker.drain_queue()
        self.assertEqual(drained, 6)
        self.assertEqual(self.db.get_stats()["pending_queue"], 0)
        self.assertEqual(self.db.get_stats()["links_issued"], 6)

    def test_get_user_by_username_or_id(self):
        self.db.upsert_user(7161859546, "AduBonich", "aduka", None)
        self.assertEqual(self.db.get_user_by_username_or_id("@adubonich")["user_id"], 7161859546)
        self.assertEqual(self.db.get_user_by_username_or_id("ADUBONICH")["user_id"], 7161859546)
        self.assertEqual(self.db.get_user_by_username_or_id("https://t.me/adubonich")["user_id"], 7161859546)
        self.assertEqual(self.db.get_user_by_username_or_id("7161859546")["user_id"], 7161859546)
        self.assertIsNone(self.db.get_user_by_username_or_id("@nonexistent_user"))

    @patch("app.server.telebot.TeleBot")
    def test_fastapi_health_and_webhook_secret_auth(self, mock_telebot_cls):
        mock_bot_instance = MagicMock()
        mock_telebot_cls.return_value = mock_bot_instance

        webhook_settings = Settings(
            telegram_bot_token="123456:TEST_TOKEN",
            gemini_api_key="TEST_GEMINI_KEY",
            marathon_group_id=-100999888777,
            webhook_url="https://satmarathon.onrender.com",
            webhook_secret="supersecret123",
            db_path=self.db_path,
        )
        fastapi_app = create_app(webhook_settings)
        with TestClient(fastapi_app) as client:
            resp = client.get("/health")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["mode"], "webhook")
            self.assertTrue(resp.json()["worker_alive"])

            # Unauthorized webhook request rejected with 403
            bad_resp = client.post("/webhook", json={"update_id": 1})
            self.assertEqual(bad_resp.status_code, 403)

            # Authorized webhook request accepted
            ok_resp = client.post(
                "/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": "supersecret123"},
                json={"update_id": 1},
            )
            self.assertEqual(ok_resp.status_code, 200)
            self.assertEqual(ok_resp.json(), {"ok": True})

    @patch("app.verifier.time.sleep")
    @patch("app.verifier.genai.Client")
    def test_verifier_falls_back_on_503_high_demand(self, mock_client_cls, _mock_sleep):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        valid_json = RepostVerificationResult(
            is_valid_repost=True,
            confidence=0.96,
            detected_share_type="telegram_story",
            reason_ru="Ок",
            reason_en="Ok",
        ).model_dump_json()

        def side_effect(**kwargs):
            if kwargs["model"] == "gemini-4-hydrogen":
                raise RuntimeError(
                    "Error code: 503 - {'error': {'message': 'gemini-4-hydrogen is currently experiencing high demand', 'code': 'service_unavailable'}}"
                )
            return SimpleNamespace(output_text=valid_json)

        mock_client.interactions.create.side_effect = side_effect

        real_verifier = GeminiRepostVerifier(
            api_key="TEST_KEY",
            model="gemini-4-hydrogen",
            fallback_models=["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
        )
        res = real_verifier.verify_screenshot("ZmFrZQ==", "image/jpeg")
        self.assertTrue(res.is_valid_repost)
        self.assertEqual(mock_client.interactions.create.call_count, 2)
        self.assertEqual(
            mock_client.interactions.create.call_args_list[0].kwargs["model"],
            "gemini-4-hydrogen",
        )
        self.assertEqual(
            mock_client.interactions.create.call_args_list[1].kwargs["model"],
            "gemini-3.5-flash-lite",
        )


if __name__ == "__main__":
    unittest.main()
