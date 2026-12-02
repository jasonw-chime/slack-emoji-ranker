"""Slack app: /emoji-rank -> your top 10 emojis over the last week.

Runs over Socket Mode, so no public URL is needed. Reading a person's
reactions and messages requires *their* user token, so this app reports stats
only for the user whose token is configured (the installer) and refuses
anyone else, so nobody can read the installer's activity.
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

import emoji_stats

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
log = logging.getLogger("emoji-rank")

DEFAULT_DAYS = 7
MAX_DAYS = 30


def parse_days(text: str) -> int:
    text = (text or "").strip()
    if not text:
        return DEFAULT_DAYS
    try:
        days = int(text.split()[0])
    except ValueError:
        return DEFAULT_DAYS
    return max(1, min(days, MAX_DAYS))


def build_app(
    user_client: WebClient | None = None,
    owner_id: str | None = None,
    verify_token: bool = True,
) -> App:
    app = App(token=os.environ["SLACK_BOT_TOKEN"], token_verification_enabled=verify_token)

    if user_client is None:
        user_client = WebClient(token=os.environ["SLACK_USER_TOKEN"])
        user_client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=3))
    if owner_id is None:
        owner_id = user_client.auth_test()["user_id"]

    @app.command("/emoji-rank")
    def emoji_rank(ack, command, respond):
        ack()  # must happen within 3s; the work below can take longer
        if command["user_id"] != owner_id:
            respond(
                response_type="ephemeral",
                text="Sorry, this app only reports emoji stats for the person who installed it.",
            )
            return
        days = parse_days(command.get("text", ""))
        respond(response_type="ephemeral", text=f":hourglass_flowing_sand: Counting your emojis from the last {days} days…")
        try:
            stats = emoji_stats.collect(user_client, owner_id, days=days)
        except SlackApiError as e:
            log.exception("Slack API error while collecting stats")
            respond(
                response_type="ephemeral",
                replace_original=True,
                text=f"Couldn't read your activity: `{e.response.get('error', 'unknown_error')}`",
            )
            return
        blocks = emoji_stats.render_blocks(stats, days)
        respond(response_type="ephemeral", replace_original=True, blocks=blocks, text="Your top emojis")

    return app


if __name__ == "__main__":
    load_dotenv()
    SocketModeHandler(build_app(), os.environ["SLACK_APP_TOKEN"]).start()
