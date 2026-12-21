# SAT Marathon (Dec 26–28, 2026) Registration Bot

Telegram registration bot for the **SAT Marathon (December 26–28, 2026)** led by **Altair (800 Math)** and **Aisana (800 Verbal)**.

## Features
1. **Bilingual Registration Flow (RU / EN):** Live status checklist on `/start` with 1-tap language switching.
2. **Database-Queued Screenshot Verification (Every 10s via Gemini):**
   - Accepts screenshots sent either as compressed Telegram photos or uncompressed image files (`JPG`, `PNG`, `WEBP`).
   - Blocks duplicate/reused screenshots across users via SHA-256 hash & Telegram `file_unique_id`.
   - Stores queued screenshots in the database (`status = 'pending'`) and processes them every `10` seconds using `google-genai` (`gemini-4-hydrogen`) with strict Pydantic structured output.
3. **Live Channel Subscription Check:**
   - Verifies membership in `@yourSATbuddy` and `@upswithaltair` via `getChatMember` (including a live re-check right before link creation so users cannot unsubscribe early).
4. **Strict 1-User Group Invite Link (`member_limit=1`):**
   - Generates a unique invite link via `createChatInviteLink(member_limit=1)` once both conditions are met.
   - Enforces **1 user = max 1 invite link** in the database so a registered user cannot generate additional links for others.
5. **Admin Controls & Fallback Review:**
   - `/stats` — Live registration funnel metrics.
   - `/approve <user_id>` — Manual repost approval.
   - `/broadcast <message>` — Announcement broadcast to all users.
   - Automatic `"🙋 Request Manual Review"` button after 2 failed AI checks so admins can approve/reject in 1 tap.
6. **Render-Ready Architecture:**
   - Auto-configures secret-verified Telegram Webhooks on Render (`RENDER_EXTERNAL_URL`) so even Render Free Web Services wake up automatically on incoming Telegram messages, while seamlessly using long-polling for local development.
   - Supports **PostgreSQL (`DATABASE_URL`)** for persistent cloud storage and falls back to **SQLite (`marathon.db`)** locally.

## Telegram Permissions Setup
Before launching:
1. Add your bot as an **Administrator** in `@yourSATbuddy` and `@upswithaltair` (any minimal admin role allows checking subscriber status).
2. Add your bot as an **Administrator** in your private **SAT Marathon Group** with the **"Invite Users via Link"** (`can_invite_users`) permission enabled.
3. Obtain the Marathon Group's numeric ID (`MARATHON_GROUP_ID`, e.g. `-1001234567890`).

## Environment Variables (Render)

| Variable | Required | Example / Default | Description |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | **Yes** | `123456:ABC...` | Bot token from `@BotFather` (revoke old tokens first!) |
| `GEMINI_API_KEY` | **Yes** | `AIza...` | Google AI Studio / Gemini API key |
| `MARATHON_GROUP_ID` | **Yes** | `-1001234567890` | Numeric chat ID of the private marathon group |
| `DATABASE_URL` | Recommended | `postgresql://...` | Render Postgres / Neon / Supabase URL (uses ephemeral SQLite if omitted) |
| `REPOST_POST_URL` | Recommended | `https://t.me/upswithaltair/123` | Direct URL to the exact channel post students should repost |
| `ADMIN_IDS` | Recommended | `123456789,987654321` | Comma-separated numeric Telegram user IDs of organizers |
| `REQUIRED_CHANNELS` | Optional | `@yourSATbuddy,@upswithaltair` | Channels users must subscribe to |
| `CHECK_INTERVAL_SECONDS` | Optional | `10` | Interval in seconds for the Gemini screenshot queue worker |
| `GEMINI_MODEL` | Optional | `gemini-4-hydrogen` | Gemini model used for screenshot verification |

## Local Development

```bash
pip install -r requirements.txt
cp .env.example .env
# Fill in TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, MARATHON_GROUP_ID in .env
python main.py
```

## Deploy on Render
1. Push this repository to GitHub (`https://github.com/altairmurat/satmarathon`).
2. In Render, click **New + → Blueprint** (uses `render.yaml`) or **New + → Web Service**:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python main.py`
3. Add the required Environment Variables listed above.
4. Render automatically sets `RENDER_EXTERNAL_URL`, so the bot will register its secure `/webhook` endpoint automatically on startup.
