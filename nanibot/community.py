"""Guild-scoped, opt-in community features."""
import asyncio
from datetime import datetime
import logging
import sqlite3

import discord
from discord.ext import commands, tasks

from .policy import allowed_reaction, safe_role, safe_overwrites
from .storage import parse_birthday
from .verse import fetch_verse

log = logging.getLogger(__name__)


class Community(commands.Cog):
    def __init__(self, bot, settings, store):
        self.bot, self.settings, self.store = bot, settings, store
        self.pending = {}
        self.lock = asyncio.Lock()

    def guild(self):
        return self.bot.get_guild(self.settings.guild_id)

    def cog_unload(self):
        self.daily.cancel()

    async def text_channel(self, guild, channel_id):
        channel = guild.get_channel(channel_id) if channel_id else None
        return channel if isinstance(channel, discord.TextChannel) else None

    async def member_count(self, guild):
        if not self.settings.member_count_channel_id:
            return
        channel = guild.get_channel(self.settings.member_count_channel_id)
        if isinstance(channel, (discord.TextChannel, discord.VoiceChannel)) and guild.member_count is not None:
            name = f"Members: {guild.member_count}"
            if channel.name != name:
                await channel.edit(name=name, reason="Configured member count")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.guild.id != self.settings.guild_id:
            return
        try:
            channel = await self.text_channel(member.guild, self.settings.welcome_channel_id)
            if channel:
                await channel.send(f"Welcome, {member.mention}!")
        except discord.HTTPException:
            log.warning("Welcome message unavailable.")
        try:
            await self.member_count(member.guild)
        except discord.HTTPException:
            log.warning("Member count update unavailable.")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        if member.guild.id != self.settings.guild_id:
            return
        try:
            async with self.lock:
                self.pending.pop(member.id, None)
                await asyncio.to_thread(self.store.delete, member.guild.id, member.id)
        except (sqlite3.Error, OSError):
            log.warning("Could not remove birthday record.")
        try:
            await self.member_count(member.guild)
        except discord.HTTPException:
            log.warning("Member count update unavailable.")

    async def reaction(self, payload, adding):
        role_id = allowed_reaction(self.settings, payload)
        if role_id is None:
            return
        guild = self.guild()
        if guild is None or not safe_role(role := guild.get_role(role_id), guild.me) or not safe_overwrites(role, guild.channels):
            return
        try:
            member = getattr(payload, "member", None) or guild.get_member(payload.user_id)
            if member is None:
                member = await guild.fetch_member(payload.user_id)
            if member.bot or member.guild.id != guild.id or member.id == guild.owner_id or member.top_role >= guild.me.top_role:
                return
            if adding:
                await member.add_roles(role, reason="Configured reaction role")
            else:
                await member.remove_roles(role, reason="Configured reaction role")
        except discord.HTTPException:
            log.warning("Configured reaction role update unavailable.")

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload):
        await self.reaction(payload, True)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload):
        await self.reaction(payload, False)

    @commands.command()
    async def website(self, ctx):
        """Show the owner-configured website."""
        await ctx.send(self.settings.website_url or "No website is configured.", suppress_embeds=True)

    @commands.command()
    async def rules(self, ctx):
        """Request configured community rules by DM."""
        path = self.settings.rules_file
        if not path:
            await ctx.send("No rules file is configured.")
            return
        def read():
            with path.open("rb") as file:
                return file.read(20001).decode("utf-8")
        try:
            data = await asyncio.to_thread(read)
            if not data.strip() or len(data) > 1900:
                await ctx.send("The rules file is unavailable.")
                return
            await ctx.author.send(data)
            if ctx.guild:
                await ctx.send("Rules sent by DM.")
        except (OSError, UnicodeError, discord.HTTPException):
            await ctx.send("Could not send rules by DM.")

    @commands.command()
    @commands.cooldown(1, 20, commands.BucketType.guild)
    async def votd(self, ctx):
        """Request the verse of the day when enabled."""
        if not self.settings.votd_enabled:
            await ctx.send("Verse of the day is disabled.")
            return
        result = await fetch_verse()
        await ctx.send(result or "Verse service unavailable.")

    async def is_member(self, user_id):
        guild = self.guild()
        if not guild:
            return False
        try:
            member = guild.get_member(user_id) or await guild.fetch_member(user_id)
            return not member.bot
        except discord.HTTPException:
            return False

    @commands.command()
    @commands.cooldown(1, 40, commands.BucketType.user)
    async def birthday(self, ctx):
        """Opt in to an annual birthday announcement by DM."""
        if not self.settings.birthday_channel_id or not await self.is_member(ctx.author.id):
            await ctx.send("Birthday announcements are unavailable.")
            return
        uid = ctx.author.id
        ticket = object()
        async with self.lock:
            if uid in self.pending:
                return
            self.pending[uid] = ticket
        try:
            dm = await ctx.author.create_dm()
            await dm.send("Optional birthday announcement: reply with MM/DD within 30 seconds to consent to an annual public announcement in this server. No birth year is collected. Use forgetbirthday to withdraw; do not reply if you decline.")
            if ctx.guild:
                await ctx.send("Check your DMs to opt in; do not post your birthday here.")
            def check(message):
                return message.author.id == uid and isinstance(message.channel, discord.DMChannel) and message.channel.id == dm.id
            reply = await self.bot.wait_for("message", check=check, timeout=30)
            try:
                month_day = parse_birthday(reply.content)
            except ValueError:
                await dm.send("Invalid month/day. Nothing was saved.")
                return
            async with self.lock:
                if self.pending.get(uid) is not ticket or not await self.is_member(uid):
                    return
                await asyncio.to_thread(self.store.save, self.settings.guild_id, uid, month_day)
                await dm.send(f"Birthday saved. Use {self.settings.prefix}forgetbirthday to delete it.")
        except asyncio.TimeoutError:
            pass
        except (discord.HTTPException, sqlite3.Error, OSError):
            log.warning("Birthday opt-in could not be completed.")
        finally:
            async with self.lock:
                if self.pending.get(uid) is ticket:
                    self.pending.pop(uid, None)

    @commands.command()
    async def forgetbirthday(self, ctx):
        """Remove your birthday and cancel any pending opt-in."""
        async with self.lock:
            self.pending.pop(ctx.author.id, None)
            await asyncio.to_thread(self.store.delete, self.settings.guild_id, ctx.author.id)
        await ctx.send("Your birthday record has been removed if one existed.")

    @commands.command()
    async def mybirthday(self, ctx):
        """View your own stored month/day by DM only."""
        value = await asyncio.to_thread(self.store.get, self.settings.guild_id, ctx.author.id)
        try:
            await ctx.author.send(f"Your stored birthday: {value}" if value else "No birthday is stored.")
            if ctx.guild:
                await ctx.send("Check your DMs.")
        except discord.HTTPException:
            await ctx.send("Could not send a DM.")

    @tasks.loop(minutes=1, reconnect=True)
    async def daily(self):
        now = datetime.now(self.settings.timezone)
        if now.time() < self.settings.daily_time:
            return
        guild = self.guild()
        if guild is None:
            return
        for kind, channel_id in (("birthdays", self.settings.birthday_channel_id),
                                 ("verse", self.settings.votd_channel_id if self.settings.votd_enabled else None)):
            try:
                channel = await self.text_channel(guild, channel_id)
                if channel is None or not await asyncio.to_thread(self.store.claim_daily, guild.id, kind, now.date()):
                    continue
                if kind == "verse":
                    verse = await fetch_verse()
                    if verse:
                        await channel.send(verse)
                else:
                    # Serialize posting against a voluntary deletion.
                    async with self.lock:
                        users = await asyncio.to_thread(self.store.due, guild.id, now.date())
                        for uid in users:
                            try:
                                member = guild.get_member(uid) or await guild.fetch_member(uid)
                            except discord.NotFound:
                                await asyncio.to_thread(self.store.delete, guild.id, uid)
                                continue
                            except discord.HTTPException:
                                log.warning("Birthday membership could not be verified.")
                                continue
                            try:
                                await channel.send(f"Happy birthday, {member.mention}!")
                            except discord.HTTPException:
                                log.warning("Birthday announcement unavailable.")
            except (discord.HTTPException, sqlite3.Error, OSError):
                log.warning("Daily announcement unavailable.")

    @daily.before_loop
    async def before_daily(self):
        await self.bot.wait_until_ready()
