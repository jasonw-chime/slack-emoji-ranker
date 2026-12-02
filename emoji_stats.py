"""Collect and rank the emojis a Slack user used over a time window.

Two signals are combined:

* Reactions the user added (``reactions.list``, user scope ``reactions:read``).
  Slack does not expose *when* a reaction was added, so the timestamp of the
  reacted-to message is used as a proxy for the window.
* Emoji shortcodes the user typed in their own messages (``search.messages``,
  user scope ``search:read``).

Skin-tone modifiers are folded into the base emoji so ``:+1::skin-tone-3:``
and ``:+1:`` count as the same emoji.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable

# A shortcode is :name: where name has at least one letter (so "10:30:45"
# never matches) and only the characters Slack allows in emoji names.
# :+1: and :-1: are the only standard emojis without a letter.
_SHORTCODE_RE = re.compile(r":([a-z0-9_+'\-]*[a-z][a-z0-9_+'\-]*|[+\-]1):")

# Aliases Slack treats as the same emoji; normalise to one display name.
_ALIASES = {
    "thumbsup": "+1",
    "thumbsdown": "-1",
    "simple_smile": "slightly_smiling_face",
}

MAX_REACTION_PAGES = 10  # 10 x 100 items
MAX_SEARCH_PAGES = 10  # 10 x 100 messages


def normalize(name: str) -> str:
    """Drop skin tones and fold aliases: 'thumbsup::skin-tone-2' -> '+1'."""
    base = name.split("::", 1)[0]
    return _ALIASES.get(base, base)


def extract_emojis(text: str) -> list[str]:
    """Return normalised emoji names found in message text, in order."""
    if not text:
        return []
    names = []
    for match in _SHORTCODE_RE.finditer(text):
        name = match.group(1)
        if name.startswith("skin-tone-"):
            continue  # modifier attached to the previous emoji
        names.append(normalize(name))
    return names


@dataclass
class EmojiStats:
    reactions: Counter = field(default_factory=Counter)
    messages: Counter = field(default_factory=Counter)

    @property
    def total(self) -> Counter:
        return self.reactions + self.messages

    def top(self, n: int = 10) -> list[tuple[str, int, int, int]]:
        """[(emoji, total, from_reactions, from_messages)] ranked, ties by name."""
        ranked = sorted(self.total.items(), key=lambda kv: (-kv[1], kv[0]))
        return [(e, c, self.reactions[e], self.messages[e]) for e, c in ranked[:n]]


def _item_ts(item: dict) -> float | None:
    msg = item.get("message") or {}
    ts = msg.get("ts") or (item.get("file") or {}).get("created")
    try:
        return float(ts) if ts is not None else None
    except (TypeError, ValueError):
        return None


def _item_reactions(item: dict) -> Iterable[dict]:
    for key in ("message", "file", "comment"):
        obj = item.get(key) or {}
        if obj.get("reactions"):
            return obj["reactions"]
    return []


def count_reactions(items: Iterable[dict], user_id: str, since: float) -> Counter:
    counts: Counter = Counter()
    for item in items:
        ts = _item_ts(item)
        if ts is None or ts < since:
            continue
        for reaction in _item_reactions(item):
            # reactions.list only returns items the user reacted to, but each
            # item lists every reaction on it; keep only the user's own.
            if user_id in reaction.get("users", []):
                counts[normalize(reaction["name"])] += 1
    return counts


def count_message_emojis(matches: Iterable[dict], user_id: str, since: float) -> Counter:
    counts: Counter = Counter()
    for m in matches:
        if m.get("user") and m["user"] != user_id:
            continue
        try:
            if float(m.get("ts", 0)) < since:
                continue
        except (TypeError, ValueError):
            continue
        counts.update(extract_emojis(m.get("text", "")))
    return counts


def fetch_reaction_items(client, user_id: str, since: float) -> list[dict]:
    items: list[dict] = []
    cursor = None
    for _ in range(MAX_REACTION_PAGES):
        resp = client.reactions_list(user=user_id, full=True, limit=100, cursor=cursor)
        page = resp.get("items", [])
        items.extend(page)
        cursor = (resp.get("response_metadata") or {}).get("next_cursor")
        # Results come newest-reaction first; once a whole page is older than
        # the window there is nothing recent left worth fetching.
        if not cursor or (page and all((_item_ts(i) or 0) < since for i in page)):
            break
    return items


def fetch_message_matches(client, user_id: str, since: float) -> list[dict]:
    # search's after: is exclusive and day-granular; go one day early and let
    # count_message_emojis filter by exact timestamp.
    after = (datetime.fromtimestamp(since, tz=timezone.utc) - timedelta(days=1)).date()
    query = f"from:<@{user_id}> after:{after.isoformat()}"
    matches: list[dict] = []
    for page in range(1, MAX_SEARCH_PAGES + 1):
        resp = client.search_messages(query=query, count=100, page=page, sort="timestamp")
        block = resp.get("messages", {})
        matches.extend(block.get("matches", []))
        if page >= (block.get("paging") or {}).get("pages", 1):
            break
    return matches


def collect(client, user_id: str, days: int = 7, now: float | None = None) -> EmojiStats:
    since = (now if now is not None else time.time()) - days * 86400
    return EmojiStats(
        reactions=count_reactions(fetch_reaction_items(client, user_id, since), user_id, since),
        messages=count_message_emojis(fetch_message_matches(client, user_id, since), user_id, since),
    )


_MEDALS = {1: ":first_place_medal:", 2: ":second_place_medal:", 3: ":third_place_medal:"}


def render_blocks(stats: EmojiStats, days: int, n: int = 10) -> list[dict]:
    top = stats.top(n)
    header = {"type": "header", "text": {"type": "plain_text", "text": f"Your top {n} emojis · last {days} days"}}
    if not top:
        return [header, {"type": "section", "text": {"type": "mrkdwn", "text": "No emoji activity found in that window."}}]
    lines = []
    for rank, (emoji, total, reacts, msgs) in enumerate(top, start=1):
        prefix = _MEDALS.get(rank, f"*{rank}.*")
        lines.append(f"{prefix} :{emoji}: `:{emoji}:` — *{total}*  _({reacts} reactions, {msgs} in messages)_")
    grand = sum(stats.total.values())
    return [
        header,
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"{grand} emoji uses · {len(stats.total)} distinct. "
                    "Reactions are dated by the message reacted to.",
                }
            ],
        },
    ]
