# Emoji Rank

A Slack app with one slash command, `/emoji-rank`. It shows you your 10 most-used emojis from the last 7 days, ranked. Only you can see the reply.

```
/emoji-rank        # last 7 days
/emoji-rank 30     # last 30 days (allowed range is 1 to 30)
```

## How it counts

Each emoji's total adds up two things:

| Source | API | Scope |
|---|---|---|
| Reactions you added | `reactions.list` | user `reactions:read` |
| Emoji shortcodes in messages you sent | `search.messages` (`from:<@you> after:…`) | user `search:read` |

- Skin tones are merged into the base emoji (`:+1::skin-tone-3:` counts as `:+1:`). Common aliases are merged too (`:thumbsup:` counts as `:+1:`).
- Slack doesn't record when a reaction was added. A reaction falls in the window if the **message you reacted to** was posted in the window.
- Each run reads at most 1,000 reaction items and 1,000 messages. That covers a week of activity for nearly everyone.
- Unicode emoji that were pasted in and never turned into `:shortcodes:` aren't counted.

## Privacy model

To read your reactions and messages, the app needs **your user token** (`xoxp-`). Anyone in the workspace could run the slash command, so the app checks who ran it. Only the owner of that user token gets results. Everyone else gets a refusal and sees none of your data.

## Setup (Socket Mode, no public URL)

1. Go to https://api.slack.com/apps and choose **Create New App → From a manifest**. Pick the workspace and paste in [`manifest.json`](manifest.json).
2. Open **Basic Information → App-Level Tokens** and generate a token with scope `connections:write`. This is `SLACK_APP_TOKEN`.
3. Open **Install App** and install the app to the workspace.
   - On Enterprise Grid, or any workspace that requires admin app approval, this step becomes **Request to Install**, and a Slack admin has to approve it. The app asks only for the read scopes `commands`, `reactions:read` and `search:read`.
4. Copy the **Bot User OAuth Token** (`SLACK_BOT_TOKEN`) and the **User OAuth Token** (`SLACK_USER_TOKEN`) from **OAuth & Permissions**.
5. Run it locally:

   ```bash
   cp .env.example .env   # fill in the three tokens; .env is git-ignored
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   .venv/bin/python app.py
   ```

6. In Slack, type `/emoji-rank`.

The command only works while `app.py` is running. To have it always available, run the same process anywhere that can make outbound connections, such as a small container. Socket Mode needs no inbound traffic.

## Tests

```bash
.venv/bin/python -m pytest -q
```
