"""Validate owner configuration without exposing sensitive values."""
from dataclasses import dataclass, field
from datetime import time
import json
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(ValueError):
    """Messages contain names of configuration fields only."""


def _id(value: str, name: str, *, required: bool = False) -> int | None:
    if not value.strip():
        if required:
            raise ConfigError(f"{name} is required.")
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 20:
        raise ConfigError(f"{name} must be a numeric Discord ID.")
    number = int(value)
    if not 0 < number < 2**64:
        raise ConfigError(f"{name} must be a valid Discord ID.")
    return number


def _bool(env: Mapping[str, str], name: str) -> bool:
    value = env.get(name, "false").strip().lower()
    if value not in ("false", "true", ""):
        raise ConfigError(f"{name} must be true or false.")
    return value == "true"


def _uri(value: str, name: str, *, node: bool = False) -> str:
    try:
        parsed = urlsplit(value)
        _ = parsed.port
        secure = parsed.scheme == "https" or (
            node and parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")
        )
        if not secure or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError
        if parsed.fragment or any(c.isspace() or ord(c) < 32 for c in value):
            raise ValueError
        if node and (parsed.path not in ("", "/") or parsed.query):
            raise ValueError
    except (ValueError, AttributeError):
        raise ConfigError(f"{name} must be an HTTPS URL (loopback HTTP is allowed for a local music node).") from None
    return value.rstrip("/") if node else value


def _roles(raw: str) -> dict[str, int]:
    try:
        pairs = json.loads(raw or "{}", object_pairs_hook=list)
        if not isinstance(pairs, list) or raw.lstrip().startswith("[") or len(pairs) > 25:
            raise ValueError
        roles: dict[str, int] = {}
        for key, value in pairs:
            if not isinstance(key, str) or not 1 <= len(key) <= 64 or key in roles:
                raise ValueError
            if type(value) not in (int, str):
                raise ValueError
            role = _id(str(value), "REACTION_ROLE_MAP", required=True)
            if role is None or role in roles.values():
                raise ValueError
            roles[key] = role
        return roles
    except (TypeError, ValueError):
        raise ConfigError("REACTION_ROLE_MAP must be a JSON object with unique emoji keys and distinct role IDs.") from None


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    guild_id: int
    prefix: str = "$"
    welcome_channel_id: int | None = None
    member_count_channel_id: int | None = None
    birthday_channel_id: int | None = None
    votd_channel_id: int | None = None
    reaction_channel_id: int | None = None
    reaction_message_id: int | None = None
    reaction_roles: dict[str, int] = field(default_factory=dict, repr=False)
    website_url: str = ""
    rules_file: Path | None = None
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo("America/Los_Angeles"))
    daily_time: time = time(0, 0)
    data_dir: Path = Path("data")
    votd_enabled: bool = False
    music_enabled: bool = False
    lavalink_uri: str = field(default="", repr=False)
    lavalink_password: str = field(default="", repr=False)

    @property
    def needs_members(self) -> bool:
        return bool(self.welcome_channel_id or self.member_count_channel_id or self.birthday_channel_id or self.reaction_roles)

    @property
    def daily_enabled(self) -> bool:
        return bool(self.birthday_channel_id or (self.votd_enabled and self.votd_channel_id))


def read_settings(env: Mapping[str, str]) -> Settings:
    token = (env.get("DISCORD_TOKEN") or env.get("TOKEN") or "").strip()
    if not token:
        raise ConfigError("DISCORD_TOKEN (or legacy TOKEN) is required.")
    guild = _id(env.get("BOT_GUILD_ID", ""), "BOT_GUILD_ID", required=True)
    assert guild is not None
    prefix = env.get("BOT_PREFIX", "$")
    if not 1 <= len(prefix) <= 5 or any(c.isspace() or ord(c) < 32 for c in prefix):
        raise ConfigError("BOT_PREFIX must contain one to five non-whitespace characters.")
    ids = {key: _id(env.get(name, ""), name) for key, name in {
        "welcome_channel_id": "WELCOME_CHANNEL_ID",
        "member_count_channel_id": "MEMBER_COUNT_CHANNEL_ID",
        "birthday_channel_id": "BIRTHDAY_CHANNEL_ID",
        "votd_channel_id": "VOTD_CHANNEL_ID",
        "reaction_channel_id": "REACTION_ROLE_CHANNEL_ID",
        "reaction_message_id": "REACTION_ROLE_MESSAGE_ID",
    }.items()}
    roles = _roles(env.get("REACTION_ROLE_MAP", "{}").strip())
    if any((ids["reaction_channel_id"], ids["reaction_message_id"], roles)) and not all(
        (ids["reaction_channel_id"], ids["reaction_message_id"], roles)
    ):
        raise ConfigError("Reaction roles require REACTION_ROLE_CHANNEL_ID, REACTION_ROLE_MESSAGE_ID and REACTION_ROLE_MAP.")
    votd = _bool(env, "ENABLE_VOTD")
    if ids["votd_channel_id"] and not votd:
        raise ConfigError("VOTD_CHANNEL_ID requires ENABLE_VOTD=true.")
    music = _bool(env, "ENABLE_MUSIC")
    uri, password = "", ""
    if music:
        uri = _uri(env.get("LAVALINK_URI", ""), "LAVALINK_URI", node=True)
        password = env.get("LAVALINK_PASSWORD", "")
        if len(password) < 16 or len(password) > 256:
            raise ConfigError("LAVALINK_PASSWORD must be 16–256 characters for enabled music.")
    website = env.get("WEBSITE_URL", "").strip()
    if website:
        website = _uri(website, "WEBSITE_URL")
    try:
        timezone = ZoneInfo(env.get("BOT_TIMEZONE", "America/Los_Angeles"))
        parts = env.get("DAILY_POST_TIME", "00:00").split(":")
        if len(parts) != 2 or any(len(p) != 2 or not p.isascii() or not p.isdecimal() for p in parts):
            raise ValueError
        daily_time = time(int(parts[0]), int(parts[1]))
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError("BOT_TIMEZONE must be an IANA time zone and DAILY_POST_TIME must be HH:MM.") from None
    rules = env.get("RULES_FILE", "").strip()
    return Settings(token=token, guild_id=guild, prefix=prefix, **ids, reaction_roles=roles,
                    website_url=website, rules_file=Path(rules) if rules else None,
                    timezone=timezone, daily_time=daily_time, data_dir=Path(env.get("BOT_DATA_DIR", "data")),
                    votd_enabled=votd, music_enabled=music, lavalink_uri=uri, lavalink_password=password)
