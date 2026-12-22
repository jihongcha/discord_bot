"""Discord lifecycle, configuration, and safe command handling."""
import asyncio
import logging

import discord
from discord.ext import commands
import wavelink

from .community import Community
from .music import Music
from .storage import BirthdayStore

log = logging.getLogger(__name__)


def build_intents(settings):
    intents = discord.Intents.none()
    intents.guilds = True
    intents.guild_messages = True
    intents.dm_messages = True
    intents.message_content = True
    intents.members = settings.needs_members
    intents.guild_reactions = bool(settings.reaction_roles)
    intents.voice_states = settings.music_enabled
    return intents


class NaniBot(commands.Bot):
    def __init__(self, settings):
        super().__init__(command_prefix=settings.prefix, intents=build_intents(settings),
                         allowed_mentions=discord.AllowedMentions.none())
        self.settings = settings
        self.store = BirthdayStore(settings.data_dir)
        self.node_task = None
        self.add_check(self.scope_check)

    async def scope_check(self, ctx):
        if ctx.guild:
            return ctx.guild.id == self.settings.guild_id
        return (isinstance(ctx.channel, discord.DMChannel) and ctx.command is not None
                and ctx.command.name in {"birthday", "forgetbirthday", "mybirthday", "help"})

    async def setup_hook(self):
        await asyncio.to_thread(self.store.initialize)
        community = Community(self, self.settings, self.store)
        await self.add_cog(community)
        await self.add_cog(Music(self, self.settings))
        if self.settings.daily_enabled:
            community.daily.start()
        if self.settings.music_enabled:
            self.node_task = asyncio.create_task(self.connect_node())

    async def connect_node(self):
        await self.wait_until_ready()
        try:
            node = wavelink.Node(uri=self.settings.lavalink_uri, password=self.settings.lavalink_password,
                                 retries=1, inactive_player_timeout=300, inactive_channel_tokens=3)
            await asyncio.wait_for(wavelink.Pool.connect(nodes=[node], client=self), timeout=30)
        except Exception:
            log.warning("Music node connection unavailable; community commands remain available.")

    async def on_ready(self):
        log.info("Discord bot ready.")

    async def on_error(self, event_method, *args, **kwargs):
        log.warning("A Discord event could not be processed.")

    async def on_command_error(self, ctx, error):
        if isinstance(error, (commands.CommandNotFound, commands.CheckFailure)):
            return
        if isinstance(error, commands.CommandOnCooldown):
            message = "That command is temporarily rate limited."
        elif isinstance(error, (commands.MissingRequiredArgument, commands.BadArgument)):
            message = f"Invalid command arguments. Use {self.settings.prefix}help."
        else:
            message = "Command unavailable. Check the bot configuration and permissions."
            log.warning("Command could not be completed.")
        try:
            await ctx.send(message)
        except discord.HTTPException:
            pass

    async def close(self):
        community = self.get_cog("Community")
        if community:
            community.daily.cancel()
        if self.node_task:
            self.node_task.cancel()
            await asyncio.gather(self.node_task, return_exceptions=True)
        try:
            if self.settings.music_enabled:
                await wavelink.Pool.close()
        finally:
            await super().close()
