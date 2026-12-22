# Architecture and security review

## Modules

| Module | Responsibility |
| --- | --- |
| `nanibot/config.py` | Validate configuration, secret fields excluded from dataclass representation |
| `nanibot/bot.py` | Discord intents, guild/DM scope, one-time tasks, safe error responses |
| `nanibot/community.py` | Community events, opt-in birthdays, reaction roles, daily announcements |
| `nanibot/storage.py` | Parameterized local SQLite queries, deletion, daily attempt ledger |
| `nanibot/music.py` | Optional Wavelink integration and bounded same-channel music controls |
| `nanibot/policy.py` | Testable validation for reaction roles, search and voice checks |
| `nanibot/verse.py` | Fixed HTTPS endpoint, asynchronous bounded response |
| `NaniBot/main.py` | Backward-compatible root launcher |

## Findings and remediation

| Previous risk | Current mitigation |
| --- | --- |
| Obsolete/incomplete dependencies and mismatched music API | discord.py + Wavelink v3 for Lavalink v4; pin all 15 runtime dependencies |
| Broad Discord intents and server IDs in source | Explicit minimum intents and owner-configured single guild; no hardcoded operational IDs |
| Arbitrary reaction role selection | Exact message/channel/emoji mapping; role hierarchy, bot permissions, allowlisted base and channel-overwrite permissions; deny managed/default and privileged roles |
| Daily tasks started on every reconnect | Start once in setup; compute local date each iteration; persistent at-most-once daily attempt ledger |
| Synchronous unbounded external requests | Optional asynchronous HTTPS verse request with timeout, size limit and no redirects |
| Birthday CSV bugs and unnecessary personal-data exposure | Consented month/day registration by DM, parameterized SQLite, record deletion, leap-year validation, no old CSV import |
| Voice controls not restricted to bot's voice channel, double queue advancement | Same-channel validation; explicit Wavelink queue advancement; queue and volume bounds, search-only input |
| Hardcoded external music node and old Flask keep-alive | Explicit trusted node configuration; optional music; no HTTP listener |
| Configuration leakage through errors | Blank environment template, ignored local files, sanitized command/service errors and no third-party debug logging |

## Operating safeguards

- Configure only roles you intend to grant all eligible members; even non-administrative role permissions can reveal private channels. Review category/channel overrides, role hierarchy and the configured reaction message before enabling. The bot rejects roles with permissions outside the ordinary communication allowlist.
- Set private file/directory access at the OS or hosting level. SQLite creation restricts the file to owner access on POSIX; Windows ACLs and existing directory permissions are the operator's responsibility. SQLite is not encryption at rest. Keep backups private and honor deletion requests there as well.
- Users may opt out at any time with the forget command; previously posted Discord messages and backups are not automatically erased. Members leaving while the bot is offline cannot always be identified; departures observed by the bot and absent members discovered during announcements trigger cleanup. Do not collect actual birth dates or personal data for tests.
- Daily attempts are recorded before posting, so failures/restarts may skip a day rather than duplicate announcements. The current version posts February 29 birthdays on February 29 only. Run one bot process per guild/storage instance.
- Use your own trusted node, a long random password, TLS for remote Lavalink and a restricted network; music is disabled until explicitly enabled. Search queries and Discord voice connection information are sent to the configured node when music is used. The bot does not accept arbitrary streaming URLs. The fixed Bible.org request does not transmit Discord user IDs or message content.
- Rotate previously exposed credentials at their issuers. Secret scanning/push protection are useful but cannot prove every secret is absent. Do not reintroduce the old token/password, upload local settings or commit payment/health/private member data.
- Original source is preserved byte-for-byte for attribution in the legacy directory. It still contains historical guild-specific IDs, but is not imported or executed. Do not use those historical values for deployment.

## Owner integration checklist

Use a separate test guild and freshly configured credentials. Confirm the bot connects with intended privileged intents only; check allowed and disallowed roles and channels; test cross-guild rejection; verify a synthetic month/day via DM and deletion; check voice commands with a second voice channel and a trusted Lavalink v4 node; confirm external-service failure is graceful. Review Discord permission overrides and hosting storage/ACLs. Local automated tests cannot replace these checks.
