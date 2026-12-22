"""Optional Lavalink v4 music commands, scoped to the caller's voice channel."""
import asyncio
import discord
from discord.ext import commands
import wavelink

from .policy import music_query, same_voice_channel, valid_volume


def title(track):
    return discord.utils.escape_markdown(discord.utils.escape_mentions(str(track.title)[:180]))


class Music(commands.Cog):
    def __init__(self, bot, settings):
        self.bot, self.settings = bot, settings
        self.lock = asyncio.Lock()

    async def player(self, ctx):
        if not self.settings.music_enabled:
            await ctx.send("Music is disabled.")
            return None
        player = ctx.voice_client
        if not isinstance(player, wavelink.Player) or not player.connected or not same_voice_channel(ctx.author, player):
            await ctx.send("Join the bot's active voice channel first.")
            return None
        return player

    @commands.command()
    @commands.guild_only()
    @commands.cooldown(1, 5, commands.BucketType.user)
    async def play(self, ctx, *, query: str):
        """Search for a song by name and play or queue it."""
        if not self.settings.music_enabled:
            await ctx.send("Music is disabled.")
            return
        voice = getattr(ctx.author, "voice", None)
        channel = getattr(voice, "channel", None)
        if channel is None or not isinstance(channel, discord.VoiceChannel):
            await ctx.send("Join a voice channel first.")
            return
        try:
            query = music_query(query)
        except ValueError:
            await ctx.send("Use a short song or artist name, not a link.")
            return
        async with self.lock:
            player = ctx.voice_client
            if player is not None and (not isinstance(player, wavelink.Player) or not same_voice_channel(ctx.author, player)):
                await ctx.send("Join the bot's active voice channel first.")
                return
            node = next((node for node in wavelink.Pool.nodes.values() if node.status == wavelink.NodeStatus.CONNECTED), None)
            if node is None:
                await ctx.send("Music server is unavailable.")
                return
            if player is not None and len(player.queue) >= 25:
                await ctx.send("Queue is full (25 tracks).")
                return
            try:
                tracks = await asyncio.wait_for(wavelink.Playable.search(query, source=wavelink.TrackSource.YouTubeMusic, node=node), timeout=15)
                if not tracks:
                    await ctx.send("No results.")
                    return
                track = tracks[0]
                current_channel = getattr(getattr(ctx.author, "voice", None), "channel", None)
                if current_channel is None or current_channel.id != channel.id:
                    await ctx.send("Your voice channel changed.")
                    return
                if player is None:
                    player = await channel.connect(cls=wavelink.Player, timeout=15)
                    player.autoplay = wavelink.AutoPlayMode.partial
                if player.current or not player.queue.is_empty:
                    player.queue.put(track)
                    await ctx.send(f"Queued: {title(track)}")
                else:
                    await player.play(track, volume=50)
                    await ctx.send(f"Playing: {title(track)}")
            except Exception:
                # External Discord/Lavalink exceptions can include endpoint details.
                await ctx.send("Could not play that track; check the music service.")

    @commands.command()
    @commands.guild_only()
    async def pause(self, ctx):
        """Pause in your active voice channel."""
        if (player := await self.player(ctx)) is not None:
            await player.pause(True)
            await ctx.send("Paused.")

    @commands.command()
    @commands.guild_only()
    async def resume(self, ctx):
        """Resume in your active voice channel."""
        if (player := await self.player(ctx)) is not None:
            await player.pause(False)
            await ctx.send("Resumed.")

    @commands.command()
    @commands.guild_only()
    async def skip(self, ctx):
        """Skip once; Wavelink handles queue advancement."""
        async with self.lock:
            if (player := await self.player(ctx)) is not None:
                await player.skip(force=True)
                await ctx.send("Skipped.")

    @commands.command()
    @commands.guild_only()
    async def disconnect(self, ctx):
        """Disconnect and clear the queue."""
        async with self.lock:
            if (player := await self.player(ctx)) is not None:
                player.queue.clear()
                await player.disconnect()
                await ctx.send("Disconnected.")

    @commands.command()
    @commands.guild_only()
    async def loop(self, ctx):
        """Toggle repeat of the current track."""
        if (player := await self.player(ctx)) is not None:
            player.queue.mode = wavelink.QueueMode.normal if player.queue.mode == wavelink.QueueMode.loop else wavelink.QueueMode.loop
            await ctx.send(f"Repeat {'on' if player.queue.mode == wavelink.QueueMode.loop else 'off'}.")

    @commands.command()
    @commands.guild_only()
    async def queue(self, ctx):
        """List up to eight queued tracks."""
        if (player := await self.player(ctx)) is not None:
            tracks = list(player.queue)
            lines = [f"{i}. {title(track)}" for i, track in enumerate(tracks[:8], 1)]
            if len(tracks) > 8:
                lines.append(f"... and {len(tracks) - 8} more.")
            await ctx.send(("\n".join(lines)[:1900]) or "Queue is empty.")

    @commands.command()
    @commands.guild_only()
    async def volume(self, ctx, volume: int):
        """Set volume from 0 to 100."""
        if not valid_volume(volume):
            await ctx.send("Volume must be between 0 and 100.")
            return
        if (player := await self.player(ctx)) is not None:
            await player.set_volume(volume)
            await ctx.send(f"Volume: {volume}%.")

    @commands.command()
    @commands.guild_only()
    async def nowplaying(self, ctx):
        """Display the current song."""
        if (player := await self.player(ctx)) is not None:
            await ctx.send(f"Playing: {title(player.current)}" if player.current else "Nothing is playing.")

    @commands.Cog.listener()
    async def on_wavelink_inactive_player(self, player):
        if player.guild and player.guild.id == self.settings.guild_id:
            async with self.lock:
                player.queue.clear()
                await player.disconnect()
