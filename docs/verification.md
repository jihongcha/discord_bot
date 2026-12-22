# Verification (2026-12-22)

Local Python 3.12 validation:
- All 24 offline unit tests passed.
- Active modules compile successfully; offline setup registers 16 commands without logging into Discord.
- Runtime dependency installation and `pip check` succeeded. `pip-audit 2.10.1` reported no known vulnerabilities across the 15 pinned runtime packages; none were skipped. This is a point-in-time advisory scan, not a security certification.
- Git ignore rules were checked against local environment files, birthday CSV, SQLite files and sidecars, private rules and virtual environments; the blank environment example remains trackable.
- Configuration checks run without authenticating; tests use generated synthetic values, not real service secrets.
- Tests cover optional-feature defaults, intent selection, configuration rejection and secret redaction, guild scope, reaction-role permission restrictions, same-voice-channel policy, queue skip behavior, volume bounds, birthday validation and deletion, persistent daily claims, private POSIX file permissions, and verse formatting/failure handling.

## Limitations

No live Discord guild, actual token, Lavalink server, real birthdays, or external verse service was used during testing. Music-search availability, role updates against Discord's actual server permissions, daily posting in production, and hosted connectivity remain owner integration checks. This is not a penetration test or a guarantee of zero vulnerabilities.

GitHub Actions is configured for manual execution only and is intentionally not dispatched as part of this update.
