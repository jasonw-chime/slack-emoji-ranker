import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module  # noqa: E402


def test_parse_days_defaults_and_clamps():
    assert app_module.parse_days("") == 7
    assert app_module.parse_days("abc") == 7
    assert app_module.parse_days("3") == 3
    assert app_module.parse_days("0") == 1
    assert app_module.parse_days("365") == 30


def _handler(monkeypatch, owner="U_ME"):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    built = app_module.build_app(user_client=object(), owner_id=owner, verify_token=False)
    # Grab the registered listener function directly to unit-test it.
    listener = built._listeners[0]
    return listener.ack_function


def test_command_rejects_non_owner(monkeypatch):
    fn = _handler(monkeypatch)
    acks, replies = [], []
    fn(ack=lambda: acks.append(1), command={"user_id": "U_OTHER", "text": ""}, respond=lambda **kw: replies.append(kw))
    assert acks == [1]
    assert len(replies) == 1 and "only reports" in replies[0]["text"]


def test_command_returns_ranking_for_owner(monkeypatch):
    fn = _handler(monkeypatch)
    stats = app_module.emoji_stats.EmojiStats()
    stats.reactions.update({"tada": 4})
    monkeypatch.setattr(app_module.emoji_stats, "collect", lambda client, uid, days: stats)
    replies = []
    fn(ack=lambda: None, command={"user_id": "U_ME", "text": "14"}, respond=lambda **kw: replies.append(kw))
    final = replies[-1]
    assert final["replace_original"] is True
    assert final["blocks"][0]["text"]["text"].endswith("last 14 days")
