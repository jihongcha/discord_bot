# NaniBot — Discord community bot

A Python Discord bot originally developed for community management and music playback. The maintained implementation separates community features, configuration, privacy-aware birthday storage, and optional music playback. It is a software engineering portfolio project, not a health analytics application.

## Features

- **Community:** configurable welcomes, member-count channel, explicitly mapped reaction roles, website and privately delivered rules.
- **Birthday reminders:** consent collected by private DM; month/day only, with a self-service deletion command and local SQLite storage.
- **Music:** optional Lavalink v4 integration, song-name search, bounded queue, same-channel playback controls, and inactivity disconnect.
- **Verse of the day:** optional Bible.org integration with bounded asynchronous requests.
- **Validation:** offline tests, pinned dependencies and a manually triggered GitHub Actions workflow.

The initial implementation and original attribution are preserved in [legacy/original](legacy/original). The active code is in [nanibot](nanibot).

## Local setup

Use Python **3.12** (the tested runtime). From the root of a clone:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
Copy-Item .env.example .env
```

On macOS/Linux use `python3.12 -m venv .venv`, `source .venv/bin/activate`, and `cp .env.example .env`.

1. In the [Discord Developer Portal](https://discord.com/developers/applications), create or select a bot you own, and place its token in your local `.env` (legacy `TOKEN` is accepted). Never paste the token into an issue, commit or screenshot.
2. Set `BOT_GUILD_ID` to the ID of a server you administer. The bot ignores commands and events outside that guild, except limited private self-service commands.
3. Enable **Message Content Intent** in the Developer Portal for prefix commands. Enable **Server Members Intent** only when using welcome, member count, birthdays or reaction roles. Presence intent is not requested.
4. Invite the bot using the bot scope. Grant Send Messages, View Channel and other permissions only where needed. Music requires Connect and Speak; member count needs Manage Channels on the chosen channel; reaction roles require Manage Roles and a bot role above the specifically mapped roles. Do not give Administrator. See [security notes](docs/security-and-architecture.md).
5. Check the environment without connecting to Discord, then start the bot:

```powershell
python -m nanibot --check-config
python -m nanibot
```

`python NaniBot/main.py` remains a compatibility entry point when run from the repository root.

### Configuration

Use the blank [environment template](.env.example). Optional features remain disabled until configured.

| Setting | Purpose |
| --- | --- |
| `DISCORD_TOKEN` or `TOKEN` | Bot token; required, secret |
| `BOT_GUILD_ID`, `BOT_PREFIX` | Allowed server; command prefix defaults to `$` |
| `WELCOME_CHANNEL_ID` | Welcome text channel |
| `MEMBER_COUNT_CHANNEL_ID` | Text/voice channel to rename with member count |
| `REACTION_ROLE_CHANNEL_ID`, `REACTION_ROLE_MESSAGE_ID`, `REACTION_ROLE_MAP` | Exact channel/message and JSON emoji-to-role-ID allowlist; set all three together. Use unicode emoji strings or Discord's full custom emoji string representation. |
| `WEBSITE_URL`, `RULES_FILE` | Optional HTTPS public site and local plain-text rules file (up to 1,900 characters; keep private file named `rules.txt`) |
| `BIRTHDAY_CHANNEL_ID`, `BOT_DATA_DIR` | Optional public announcement text channel and local storage directory (default `data/`) |
| `BOT_TIMEZONE`, `DAILY_POST_TIME` | IANA timezone and 24-hour local time; defaults America/Los_Angeles, 00:00 |
| `ENABLE_VOTD`, `VOTD_CHANNEL_ID` | Enable manual verse requests; optional daily announcement channel |
| `ENABLE_MUSIC`, `LAVALINK_URI`, `LAVALINK_PASSWORD` | Enable owner-managed Lavalink v4 with password at least 16 characters. HTTPS required except loopback HTTP. |

### Commands

Use `$help` to list the registered commands. The prefix may be changed locally.

| Commands | Function |
| --- | --- |
| `$website`, `$rules`, `$votd` | Optional community resources; rules delivered privately |
| `$birthday`, `$mybirthday`, `$forgetbirthday` | Opt in via DM, review stored month/day by DM, or delete and withdraw |
| `$play <song name>`, `$queue`, `$nowplaying` | Search, queue and display music |
| `$pause`, `$resume`, `$skip`, `$loop`, `$volume <0–100>`, `$disconnect` | Same-voice-channel controls |

For music, use a trusted, owner-managed **Lavalink v4** server with a compatible search-source plugin (the current search uses YouTube Music). No Lavalink host or credentials are embedded. Check licensing, platform terms and service configuration yourself. Community features work independently of music. The bot no longer starts a public Flask development server: deploy as a worker/background process, not a web app. A failed music-node connection may require a restart after fixing service settings.

## Verification

```powershell
python -m unittest discover -s tests -v
python -m compileall -q nanibot NaniBot
python -m pip check
```

The GitHub workflow is **manual-only**: Actions → Validate Discord bot (manual) → Run workflow. It does not automatically execute on pushes, pull requests or schedules and does not require any service secrets.

See [verification results and limitations](docs/verification.md) and [security, architecture and migration](docs/security-and-architecture.md). The tests do not contact Discord, Lavalink or Bible.org. Real server integration must be checked by the bot owner in a test guild.

## Privacy and migration

A registered birthday consists of the guild ID, Discord user ID and month/day; no birth year is requested. Announcements are opted into, no pings are sent, and users may delete their stored record. The bot removes records when a member departure is observed; it does not automatically import the original birthday CSV. Store the SQLite file on private persistent storage, exclude it from repository uploads, and apply an appropriate backup/deletion policy.

Do not deploy legacy code or original server IDs. Rotate any credential ever disclosed; removing it from code or history alone is not sufficient.
