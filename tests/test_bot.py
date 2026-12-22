import asyncio
from datetime import date
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import wavelink

from nanibot.bot import NaniBot, build_intents
from nanibot.config import read_settings, ConfigError
from nanibot.policy import allowed_reaction, safe_role, safe_overwrites, music_query, same_voice_channel, valid_volume
from nanibot.storage import BirthdayStore, parse_birthday
from nanibot.verse import format_verse, fetch_verse


def environment(**overrides):
    return {"DISCORD_TOKEN": secrets.token_hex(24), "BOT_GUILD_ID": "1", **overrides}


class ConfigurationTests(unittest.TestCase):
    def test_defaults_disable_optional_services(self):
        cfg = read_settings(environment())
        self.assertFalse(cfg.music_enabled or cfg.votd_enabled or cfg.daily_enabled)
        intents = build_intents(cfg)
        self.assertTrue(intents.guilds and intents.message_content)
        self.assertFalse(intents.members or intents.voice_states or intents.presences or intents.guild_reactions)

    def test_invalid_settings(self):
        for updates in ({"BOT_GUILD_ID": ""}, {"BOT_GUILD_ID": "abc"}, {"BOT_PREFIX": " "},
                        {"ENABLE_MUSIC": "maybe"}, {"DAILY_POST_TIME": "25:00"}, {"BOT_TIMEZONE": "invalid/timezone"},
                        {"REACTION_ROLE_MAP": "[]"}, {"REACTION_ROLE_MAP": '{"x":2,"x":3}'},
                        {"REACTION_ROLE_MAP": '{"x":2,"y":2}'}, {"REACTION_ROLE_MAP": '{"x":true}'},
                        {"REACTION_ROLE_MAP": '{"x":2}'}, {"WEBSITE_URL": "http://example.org"},
                        {"VOTD_CHANNEL_ID": "2"}):
            with self.subTest(fields=list(updates)), self.assertRaises(ConfigError):
                read_settings(environment(**updates))

    def test_music_no_plaintext_remote_or_url_credentials(self):
        for uri in ("http://example.org", "https://user@example.org", "https://example.org/path", "https://example.org?x=1"):
            with self.assertRaises(ConfigError):
                read_settings(environment(ENABLE_MUSIC="true", LAVALINK_URI=uri, LAVALINK_PASSWORD=secrets.token_hex(16)))

    def test_music_loopback_and_secret_repr(self):
        env = environment(ENABLE_MUSIC="true", LAVALINK_URI="http://127.0.0.1:2333", LAVALINK_PASSWORD=secrets.token_hex(16))
        cfg = read_settings(env)
        self.assertTrue(build_intents(cfg).voice_states)
        for name in ("DISCORD_TOKEN", "LAVALINK_PASSWORD"):
            self.assertNotIn(env[name], repr(cfg))

    def test_valid_reaction_config_enables_intents(self):
        cfg = read_settings(environment(REACTION_ROLE_CHANNEL_ID="2", REACTION_ROLE_MESSAGE_ID="3", REACTION_ROLE_MAP='{"x":4}'))
        self.assertTrue(build_intents(cfg).members and build_intents(cfg).guild_reactions)

    def test_cli_redacts_values(self):
        private = secrets.token_hex(24)
        env = environment(BOT_GUILD_ID=private)
        result = subprocess.run([sys.executable, "-m", "nanibot", "--check-config"], env={**os.environ, **env}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(private, result.stdout + result.stderr)

    def test_cli_validates_without_login(self):
        result = subprocess.run([sys.executable, "-m", "nanibot", "--check-config"], env={**os.environ, **environment()}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)


class PolicyTests(unittest.TestCase):
    def test_only_exact_reaction_allowed(self):
        cfg = read_settings(environment(REACTION_ROLE_CHANNEL_ID="2", REACTION_ROLE_MESSAGE_ID="3", REACTION_ROLE_MAP='{"x":4}'))
        data = dict(guild_id=1, channel_id=2, message_id=3, emoji="x")
        self.assertEqual(allowed_reaction(cfg, NS(**data)), 4)
        for name, value in (("guild_id", 8), ("channel_id", 8), ("message_id", 8), ("emoji", "y")):
            self.assertIsNone(allowed_reaction(cfg, NS(**{**data, name: value})))

    def test_role_permissions_and_hierarchy(self):
        role = MagicMock(managed=False)
        role.is_default.return_value = False
        role.__lt__.return_value = True
        bot = NS(guild_permissions=discord.Permissions(manage_roles=True), top_role=object())
        role.permissions = discord.Permissions(send_messages=True)
        self.assertTrue(safe_role(role, bot))
        for permission in ("administrator", "manage_roles", "manage_channels", "kick_members", "mention_everyone"):
            role.permissions = discord.Permissions(**{permission: True})
            self.assertFalse(safe_role(role, bot))
        role.permissions = discord.Permissions.none()
        role.__lt__.return_value = False
        self.assertFalse(safe_role(role, bot))
        role.__lt__.return_value = True
        role.managed = True
        self.assertFalse(safe_role(role, bot))

    def test_channel_permission_overwrites(self):
        role = object()
        channel = MagicMock()
        channel.overwrites_for.return_value = discord.PermissionOverwrite(send_messages=True)
        self.assertTrue(safe_overwrites(role, [channel]))
        channel.overwrites_for.return_value = discord.PermissionOverwrite(manage_messages=True)
        self.assertFalse(safe_overwrites(role, [channel]))

    def test_same_voice(self):
        player = NS(channel=NS(id=2))
        self.assertTrue(same_voice_channel(NS(voice=NS(channel=NS(id=2))), player))
        self.assertFalse(same_voice_channel(NS(voice=NS(channel=NS(id=3))), player))
        self.assertFalse(same_voice_channel(NS(voice=None), player))

    def test_search_only_and_volume(self):
        self.assertEqual(music_query("  song name  "), "song name")
        for value in ("", "https://example.org", "www.example.org", "a/b", "a\x00b", "x"*121):
            with self.assertRaises(ValueError):
                music_query(value)
        self.assertTrue(valid_volume(0) and valid_volume(100))
        self.assertFalse(valid_volume(-1) or valid_volume(101))


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = BirthdayStore(Path(self.directory.name))
        self.store.initialize()

    def test_leap_day_and_invalid_input(self):
        self.assertEqual(parse_birthday("02/29"), "02/29")
        for value in ("02/30", "13/01", "1/1", "01/01/2000"):
            with self.assertRaises(ValueError):
                parse_birthday(value)

    def test_consent_data_crud_and_guild_scope(self):
        self.store.save(1, 2, "02/29")
        self.store.save(2, 2, "01/01")
        self.assertEqual(self.store.get(1, 2), "02/29")
        self.assertEqual(self.store.due(1, date(2024,2,29)), [2])
        self.assertEqual(self.store.due(1, date(2025,2,28)), [])
        self.store.save(1, 2, "03/01")
        self.assertEqual(self.store.get(1, 2), "03/01")
        self.assertTrue(self.store.delete(1, 2))
        self.assertIsNone(self.store.get(1, 2))
        self.assertEqual(self.store.get(2, 2), "01/01")

    def test_daily_claim_persists_across_restart(self):
        self.assertTrue(self.store.claim_daily(1, "birthday", date(2025,1,1)))
        another = BirthdayStore(Path(self.directory.name))
        self.assertFalse(another.claim_daily(1, "birthday", date(2025,1,1)))
        self.assertTrue(another.claim_daily(1, "birthday", date(2025,1,2)))

    @unittest.skipUnless(os.name == "posix", "POSIX file modes only")
    def test_private_file_mode(self):
        self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)


class VerseTests(unittest.IsolatedAsyncioTestCase):
    def test_format_and_reject_invalid(self):
        verse = {"bookname": "Book", "chapter": "1", "verse": "1", "text": "Sample text"}
        self.assertEqual(format_verse([verse]), "Book 1:1 — Sample text")
        for bad in (None, [], [{}], [{**verse, "text": "x"*2000}]):
            with self.assertRaises(ValueError):
                format_verse(bad)

    async def test_network_failure_is_nonfatal(self):
        def factory(**kwargs):
            raise TimeoutError
        self.assertIsNone(await fetch_verse(factory))


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.bot = NaniBot(read_settings(environment(BOT_DATA_DIR=self.directory.name)))
        await self.bot.__aenter__()
        self.addAsyncCleanup(self.bot.__aexit__, None, None, None)
        await self.bot.setup_hook()

    async def test_commands_and_no_live_node_or_tasks(self):
        self.assertEqual(set(c.name for c in self.bot.commands), {"help","website","rules","votd","birthday","mybirthday","forgetbirthday","play","pause","resume","skip","disconnect","loop","queue","volume","nowplaying"})
        self.assertIsNone(self.bot.node_task)
        self.assertFalse(self.bot.get_cog("Community").daily.is_running())
        self.assertFalse(self.bot.allowed_mentions.everyone)

    async def test_scope_rejects_other_guilds(self):
        self.assertTrue(await self.bot.scope_check(NS(guild=NS(id=1))))
        self.assertFalse(await self.bot.scope_check(NS(guild=NS(id=2))))

    async def test_play_stops_when_music_disabled(self):
        cog = self.bot.get_cog("Music")
        ctx = NS(send=AsyncMock())
        with patch("wavelink.Playable.search", new_callable=AsyncMock) as search:
            await cog.play.callback(cog, ctx, query="song")
            search.assert_not_awaited()
        ctx.send.assert_awaited_once_with("Music is disabled.")

    async def test_skip_uses_single_library_queue_advance(self):
        cog = self.bot.get_cog("Music")
        player = NS(skip=AsyncMock(), play=AsyncMock())
        ctx = NS(send=AsyncMock())
        with patch.object(cog, "player", new=AsyncMock(return_value=player)):
            await cog.skip.callback(cog, ctx)
        player.skip.assert_awaited_once_with(force=True)
        player.play.assert_not_awaited()

    async def test_volume_rejects_out_of_range(self):
        cog = self.bot.get_cog("Music")
        ctx = NS(send=AsyncMock())
        with patch.object(cog, "player", new=AsyncMock()) as lookup:
            await cog.volume.callback(cog, ctx, 101)
            lookup.assert_not_awaited()

    async def test_forgetbirthday_deletes_pending_and_owned_data(self):
        cog = self.bot.get_cog("Community")
        cog.store.save(1, 2, "01/01")
        cog.store.save(1, 3, "01/02")
        cog.pending[2] = object()
        ctx = NS(author=NS(id=2), send=AsyncMock())
        await cog.forgetbirthday.callback(cog, ctx)
        self.assertNotIn(2, cog.pending)
        self.assertIsNone(cog.store.get(1, 2))
        self.assertEqual(cog.store.get(1, 3), "01/02")


if __name__ == "__main__":
    unittest.main()
