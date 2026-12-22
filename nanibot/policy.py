"""Small pure/duck-typed permission helpers, testable without Discord."""
import unicodedata
from typing import Any

# Only ordinary communication/profile permissions are eligible for reaction roles.
# Any newer or administrative permission not explicitly listed is denied.
SAFE_ROLE_PERMISSIONS = frozenset({
    "view_channel", "read_messages", "send_messages", "send_tts_messages", "embed_links",
    "attach_files", "read_message_history", "add_reactions", "use_external_emojis",
    "external_emojis", "use_external_stickers", "external_stickers", "connect", "speak",
    "stream", "use_voice_activation", "change_nickname", "send_messages_in_threads",
    "create_public_threads", "create_private_threads", "use_application_commands",
    "use_soundboard", "use_external_sounds", "send_voice_messages", "send_polls",
})


def allowed_reaction(config, payload: Any) -> int | None:
    if (payload.guild_id != config.guild_id or payload.channel_id != config.reaction_channel_id
            or payload.message_id != config.reaction_message_id):
        return None
    return config.reaction_roles.get(str(payload.emoji))


def safe_role(role: Any, bot_member: Any) -> bool:
    if role is None or bot_member is None:
        return False
    return (not role.is_default() and not role.managed
            and bot_member.guild_permissions.manage_roles and role < bot_member.top_role
            and all(not enabled or name in SAFE_ROLE_PERMISSIONS for name, enabled in role.permissions))


def safe_overwrites(role: Any, channels: Any) -> bool:
    # An otherwise harmless role can grant administration in a particular channel.
    return all(all(not allowed or name in SAFE_ROLE_PERMISSIONS
                   for name, allowed in channel.overwrites_for(role).pair()[0])
               for channel in channels)


def same_voice_channel(author: Any, player: Any) -> bool:
    voice = getattr(author, "voice", None)
    channel = getattr(voice, "channel", None)
    active = getattr(player, "channel", None)
    return channel is not None and active is not None and channel.id == active.id


def music_query(value: str) -> str:
    query = value.strip()
    # Search-only; do not let chat users direct a Lavalink node to arbitrary URLs.
    if not 1 <= len(query) <= 120 or any(c in query for c in (":", "/", "\\")) or "www." in query.casefold():
        raise ValueError("Use a short song or artist name, not a link.")
    if any(unicodedata.category(c).startswith("C") for c in query):
        raise ValueError("Use a short song or artist name, not a link.")
    return query


def valid_volume(value: int) -> bool:
    return 0 <= value <= 100
