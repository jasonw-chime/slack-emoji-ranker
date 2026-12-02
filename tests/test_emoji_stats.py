import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import emoji_stats as es  # noqa: E402

ME = "U_ME"
NOW = 1_800_000_000.0
WEEK_AGO = NOW - 7 * 86400


def msg(ts, reactions):
    return {"type": "message", "message": {"ts": f"{ts:.6f}", "reactions": reactions}}


class FakeClient:
    """Minimal stand-in for slack_sdk.WebClient with canned paginated data."""

    def __init__(self, reaction_pages, search_pages):
        self.reaction_pages = reaction_pages
        self.search_pages = search_pages
        self.calls = []

    def reactions_list(self, user, full, limit, cursor=None):
        idx = int(cursor) if cursor else 0
        self.calls.append(("reactions", idx))
        nxt = str(idx + 1) if idx + 1 < len(self.reaction_pages) else ""
        return {"items": self.reaction_pages[idx], "response_metadata": {"next_cursor": nxt}}

    def search_messages(self, query, count, page, sort):
        self.calls.append(("search", page, query))
        return {
            "messages": {
                "matches": self.search_pages[page - 1],
                "paging": {"pages": len(self.search_pages)},
            }
        }


def test_extract_emojis_handles_skin_tones_aliases_and_times():
    text = "lgtm :thumbsup::skin-tone-3: :tada::tada: meet at 10:30:45 :+1: :party-parrot:"
    assert es.extract_emojis(text) == ["+1", "tada", "tada", "+1", "party-parrot"]


def test_extract_emojis_ignores_urls_and_empty():
    assert es.extract_emojis("") == []
    assert es.extract_emojis("see https://example.com:8080/x and ::") == []


def test_count_reactions_only_counts_my_reactions_in_window():
    items = [
        msg(NOW - 100, [
            {"name": "eyes", "users": [ME, "U2"]},
            {"name": "rocket", "users": ["U2"]},  # someone else's
        ]),
        msg(NOW - 200, [{"name": "+1::skin-tone-2", "users": [ME]}]),
        msg(WEEK_AGO - 1, [{"name": "eyes", "users": [ME]}]),  # too old
    ]
    counts = es.count_reactions(items, ME, WEEK_AGO)
    assert counts == {"eyes": 1, "+1": 1}


def test_count_message_emojis_filters_user_and_window():
    matches = [
        {"user": ME, "ts": str(NOW - 5), "text": ":fire: :fire: ok"},
        {"user": "U2", "ts": str(NOW - 5), "text": ":fire:"},
        {"user": ME, "ts": str(WEEK_AGO - 10), "text": ":fire:"},
    ]
    assert es.count_message_emojis(matches, ME, WEEK_AGO) == {"fire": 2}


def test_top_ranks_combined_and_breaks_ties_by_name():
    stats = es.EmojiStats()
    stats.reactions.update({"eyes": 3, "tada": 2, "zzz": 1})
    stats.messages.update({"tada": 1, "apple": 1})
    assert stats.top(3) == [("eyes", 3, 3, 0), ("tada", 3, 2, 1), ("apple", 1, 0, 1)]


def test_top_limits_to_ten():
    stats = es.EmojiStats()
    stats.reactions.update({f"e{i:02d}x": 20 - i for i in range(15)})
    top = stats.top()
    assert len(top) == 10
    assert top[0][0] == "e00x"


def test_collect_paginates_and_stops_on_old_page():
    reaction_pages = [
        [msg(NOW - 10, [{"name": "eyes", "users": [ME]}])],
        [msg(WEEK_AGO - 50, [{"name": "eyes", "users": [ME]}])],  # all old -> stop
        [msg(NOW - 10, [{"name": "never_fetched", "users": [ME]}])],
    ]
    search_pages = [
        [{"user": ME, "ts": str(NOW - 1), "text": ":tada:"}],
        [{"user": ME, "ts": str(NOW - 2), "text": ":tada: :eyes:"}],
    ]
    client = FakeClient(reaction_pages, search_pages)
    stats = es.collect(client, ME, days=7, now=NOW)

    assert ("reactions", 2) not in client.calls
    assert [c for c in client.calls if c[0] == "search"][0][2].startswith(f"from:<@{ME}> after:")
    assert stats.top() == [("eyes", 2, 1, 1), ("tada", 2, 0, 2)]


def test_render_blocks_with_and_without_data():
    empty = es.render_blocks(es.EmojiStats(), 7)
    assert "No emoji activity" in empty[1]["text"]["text"]

    stats = es.EmojiStats()
    stats.reactions.update({"eyes": 2})
    blocks = es.render_blocks(stats, 7)
    assert blocks[0]["text"]["text"] == "Your top 10 emojis · last 7 days"
    assert ":first_place_medal: :eyes: `:eyes:` — *2*" in blocks[1]["text"]["text"]
