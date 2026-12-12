import json
import discord
from discord import app_commands
from discord.ext import commands
from pathlib import Path
from datetime import timedelta

DATA_FILE = Path("/data/mod.json")

IMAGE_TYPES = {
    "image/png", "image/jpeg", "image/jpg", "image/gif",
    "image/webp", "image/bmp", "image/svg+xml"
}
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg")

def load() -> dict:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DATA_FILE.exists():
        return json.loads(DATA_FILE.read_text())
    return {}

def save(data: dict):
    DATA_FILE.write_text(json.dumps(data, indent=2))

def get_guild(guild_id: int) -> dict:
    data = load()
    guild = data.setdefault(str(guild_id), {})
    guild.setdefault("cases", [])
    guild.setdefault("stats", {})
    guild.setdefault("mod_roles", [])
    guild.setdefault("log_channel", None)
    guild.setdefault("emotes", {
        "check": "✅",
        "mod": "👑",
        "target_before": "▶",
        "target_after": "🎯"
    })
    save(data)
    return guild

def get_mod_roles(guild_id: int) -> list[int]:
    return get_guild(guild_id).get("mod_roles", [])

def set_mod_roles(guild_id: int, role_ids: list[int]):
    data = load()
    guild = data.setdefault(str(guild_id), {})
    guild["mod_roles"] = role_ids
    save(data)

def get_log_channel(guild_id: int) -> int | None:
    return get_guild(guild_id).get("log_channel")

def set_log_channel(guild_id: int, channel_id: int | None):
    data = load()
    guild = data.setdefault(str(guild_id), {})
    if channel_id:
        guild["log_channel"] = channel_id
    else:
        guild.pop("log_channel", None)
    save(data)

def get_emotes(guild_id: int) -> dict:
    return get_guild(guild_id).get("emotes", {
        "check": "✅",
        "mod": "👑",
        "target_before": "▶",
        "target_after": "🎯"
    })

def set_emotes(guild_id: int, emotes: dict):
    data = load()
    guild = data.setdefault(str(guild_id), {})
    guild["emotes"] = emotes
    save(data)

def is_mod(interaction: discord.Interaction) -> bool:
    if interaction.user.guild_permissions.administrator:
        return True
    allowed = get_mod_roles(interaction.guild_id)
    return any(role.id in allowed for role in interaction.user.roles)

def is_image_message(message: discord.Message) -> bool:
    for att in message.attachments:
        if att.content_type and att.content_type.lower() in IMAGE_TYPES:
            return True
        if att.filename and att.filename.lower().endswith(IMAGE_EXTENSIONS):
            return True
    for embed in message.embeds:
        if embed.image or embed.thumbnail:
            return True
        if embed.type in ("image", "gifv", "video"):
            return True
    return False

class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def add_case(self, guild_id: int, action: str, target_id: int, mod_id: int, reason: str = None):
        data = load()
        guild = data.setdefault(str(guild_id), {})
        guild.setdefault("cases", [])
        guild.setdefault("stats", {})
        guild.setdefault("mod_roles", [])

        case_id = len(guild["cases"]) + 1
        guild["cases"].append({
            "id": case_id,
            "action": action,
            "target": target_id,
            "mod": mod_id,
            "reason": reason,
            "timestamp": discord.utils.utcnow().isoformat()
        })
        stats = guild["stats"].setdefault(str(mod_id), {})
        stats[action] = stats.get(action, 0) + 1
        save(data)
        return case_id

    async def announce(self, interaction: discord.Interaction, action: str, target: discord.Member | discord.User, reason: str = None, extra: str = ""):
        log_id = get_log_channel(interaction.guild_id)
        if not log_id:
            return
        channel = interaction.guild.get_channel(log_id)
        if not isinstance(channel, discord.TextChannel):
            return

        guild_data = get_guild(interaction.guild_id)
        case_id = len(guild_data.get("cases", []))
        emotes = get_emotes(interaction.guild_id)

        colors = {
            "banned": 0xFFB6C1,
            "kicked": 0xFFFACD,
            "warned": 0xA7C7E7,
        }
        color = colors.get(action.lower(), 0xFF6B6B)

        embed = discord.Embed(color=color, timestamp=discord.utils.utcnow())
        embed.set_thumbnail(url=target.display_avatar.url)

        embed.add_field(name="Case:", value=f"`{case_id}` {emotes.get('check', '✅')}", inline=False)
        embed.add_field(name="Type:", value=f"`{action.title()}`", inline=False)
        embed.add_field(name="Moderator:", value=f"{interaction.user.mention} {emotes.get('mod', '👑')}", inline=False)
        embed.add_field(
            name="Target:",
            value=f"{emotes.get('target_before', '▶')} {target} (`{target.id}`) {emotes.get('target_after', '🎯')}",
            inline=False
        )
        if reason:
            embed.add_field(name="Reason:", value=reason, inline=False)
        if extra:
            embed.add_field(name="Details:", value=extra, inline=False)

        content = target.mention

        try:
            await channel.send(content=content, embed=embed)
        except discord.Forbidden:
            pass

    @app_commands.command(name="modroleadd", description="Allow a role to use mod commands")
    @app_commands.checks.has_permissions(administrator=True)
    async def modroleadd(self, interaction: discord.Interaction, role: discord.Role):
        roles = get_mod_roles(interaction.guild_id)
        if role.id not in roles:
            roles.append(role.id)
            set_mod_roles(interaction.guild_id, roles)
        await interaction.response.send_message(f"Added {role.mention} as a mod role.", ephemeral=True)

    @app_commands.command(name="modroleremove", description="Remove a role from mod commands")
    @app_commands.checks.has_permissions(administrator=True)
    async def modroleremove(self, interaction: discord.Interaction, role: discord.Role):
        roles = get_mod_roles(interaction.guild_id)
        if role.id in roles:
            roles.remove(role.id)
            set_mod_roles(interaction.guild_id, roles)
        await interaction.response.send_message(f"Removed {role.mention} from mod roles.", ephemeral=True)

    @app_commands.command(name="modrolelist", description="Show roles that can use mod commands")
    @app_commands.checks.has_permissions(administrator=True)
    async def modrolelist(self, interaction: discord.Interaction):
        roles = get_mod_roles(interaction.guild_id)
        if not roles:
            return await interaction.response.send_message("No mod roles set (admins only).", ephemeral=True)
        mentions = [f"<@&{rid}>" for rid in roles]
        await interaction.response.send_message("Mod roles:\n" + "\n".join(mentions), ephemeral=True)

    @app_commands.command(name="modlog", description="Set the public channel for mod action logs")
    @app_commands.checks.has_permissions(administrator=True)
    async def modlog(self, interaction: discord.Interaction, channel: discord.TextChannel):
        set_log_channel(interaction.guild_id, channel.id)
        await interaction.response.send_message(f"Mod logs will post in {channel.mention}", ephemeral=True)

    @app_commands.command(name="modlogoff", description="Turn off public mod logs")
    @app_commands.checks.has_permissions(administrator=True)
    async def modlogoff(self, interaction: discord.Interaction):
        set_log_channel(interaction.guild_id, None)
        await interaction.response.send_message("Public mod logs disabled.", ephemeral=True)

    @app_commands.command(name="modlogemotes", description="Set custom emotes for the mod log")
    @app_commands.checks.has_permissions(administrator=True)
    async def modlogemotes(self, interaction: discord.Interaction, check_emote: str, mod_emote: str, target_before: str, target_after: str):
        set_emotes(interaction.guild_id, {
            "check": check_emote,
            "mod": mod_emote,
            "target_before": target_before,
            "target_after": target_after
        })
        await interaction.response.send_message("Mod log emotes updated.", ephemeral=True)

    @app_commands.command(name="resetcases", description="Reset all case numbers")
    @app_commands.checks.has_permissions(administrator=True)
    async def resetcases(self, interaction: discord.Interaction):
        data = load()
        guild = data.setdefault(str(interaction.guild_id), {})
        guild["cases"] = []
        save(data)
        await interaction.response.send_message("Case numbers have been reset.", ephemeral=True)

    @app_commands.command(name="ban", description="Ban a member")
    @app_commands.check(is_mod)
    async def ban(self, interaction: discord.Interaction, member: discord.Member, reason: str = "No reason"):
        await interaction.response.defer(ephemeral=True)
        try:
            await member.ban(reason=reason)
            case = self.add_case(interaction.guild_id, "ban", member.id, interaction.user.id, reason)
            await self.announce(interaction, "banned", member, reason)
            await interaction.followup.send(f"Banned {member} (Case #{case})", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="unban", description="Unban by user ID")
    @app_commands.check(is_mod)
    async def unban(self, interaction: discord.Interaction, user_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            user = await self.bot.fetch_user(int(user_id))
            await interaction.guild.unban(user)
            self.add_case(interaction.guild_id, "unban", user.id, interaction.user.id)
            await self.announce(interaction, "unbanned", user)
            await interaction.followup.send(f"Unbanned {user}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="kick", description="Kick a member")
    @app_commands.check(is_mod)
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str = "No reason"):
        await interaction.response.defer(ephemeral=True)
        try:
            await member.kick(reason=reason)
            case = self.add_case(interaction.guild_id, "kick", member.id, interaction.user.id, reason)
            await self.announce(interaction, "kicked", member, reason)
            await interaction.followup.send(f"Kicked {member} (Case #{case})", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="timeout", description="Timeout a member")
    @app_commands.check(is_mod)
    async def timeout(self, interaction: discord.Interaction, member: discord.Member, minutes: int, reason: str = "No reason"):
        await interaction.response.defer(ephemeral=True)
        try:
            await member.timeout(timedelta(minutes=minutes), reason=reason)
            case = self.add_case(interaction.guild_id, "timeout", member.id, interaction.user.id, reason)
            await self.announce(interaction, "timed out", member, reason, f"{minutes} minutes")
            await interaction.followup.send(f"Timed out {member} for {minutes}m (Case #{case})", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="untimeout", description="Remove timeout")
    @app_commands.check(is_mod)
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer(ephemeral=True)
        try:
            await member.timeout(None)
            self.add_case(interaction.guild_id, "untimeout", member.id, interaction.user.id)
            await self.announce(interaction, "un-timed out", member)
            await interaction.followup.send(f"Removed timeout from {member}", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="warn", description="Warn a member")
    @app_commands.check(is_mod)
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await interaction.response.defer(ephemeral=True)
        try:
            case = self.add_case(interaction.guild_id, "warn", member.id, interaction.user.id, reason)
            await self.announce(interaction, "warned", member, reason)
            await interaction.followup.send(f"Warned {member} (Case #{case})", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {type(e).__name__}: {e}", ephemeral=True)

    @app_commands.command(name="history", description="View a user's moderation history")
    @app_commands.check(is_mod)
    async def history(self, interaction: discord.Interaction, user: discord.User):
        guild = get_guild(interaction.guild_id)
        cases = [c for c in guild["cases"] if c["target"] == user.id]
        if not cases:
            return await interaction.response.send_message("No cases found.", ephemeral=True)
        embed = discord.Embed(title=f"History for {user}", color=0xFF6B6B)
        for c in cases[-15:]:
            embed.add_field(name=f"Case #{c['id']} • {c['action']}", value=f"Reason: {c.get('reason', 'None')}\nMod: <@{c['mod']}>", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="purge", description="Purge recent messages")
    @app_commands.describe(
        amount="How many messages to check (1–1000)",
        images_only="Only delete messages that contain images"
    )
    @app_commands.check(is_mod)
    async def purge(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000] = 50,
        images_only: bool = False
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            check = is_image_message if images_only else None
            deleted = await interaction.channel.purge(limit=amount, check=check)
            label = "image messages" if images_only else "messages"
            await interaction.followup.send(f"Deleted {len(deleted)} {label}.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {e}", ephemeral=True)

    @app_commands.command(name="purgeimages", description="Delete recent messages that contain images")
    @app_commands.describe(amount="How many messages to check (1–1000)")
    @app_commands.check(is_mod)
    async def purgeimages(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000] = 100
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await interaction.channel.purge(limit=amount, check=is_image_message)
            await interaction.followup.send(f"Deleted {len(deleted)} image messages.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {e}", ephemeral=True)

    @app_commands.command(name="purgebots", description="Delete recent messages from bots")
    @app_commands.describe(amount="How many messages to check (1–1000)")
    @app_commands.check(is_mod)
    async def purgebots(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000] = 100
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await interaction.channel.purge(limit=amount, check=lambda m: m.author.bot)
            await interaction.followup.send(f"Deleted {len(deleted)} bot messages.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {e}", ephemeral=True)

    @app_commands.command(name="purgeusers", description="Delete recent messages from humans")
    @app_commands.describe(amount="How many messages to check (1–1000)")
    @app_commands.check(is_mod)
    async def purgeusers(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000] = 100
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await interaction.channel.purge(limit=amount, check=lambda m: not m.author.bot)
            await interaction.followup.send(f"Deleted {len(deleted)} user messages.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {e}", ephemeral=True)

    @app_commands.command(name="purgetext", description="Delete recent text-only messages")
    @app_commands.describe(amount="How many messages to check (1–1000)")
    @app_commands.check(is_mod)
    async def purgetext(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000] = 100
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            deleted = await interaction.channel.purge(
                limit=amount,
                check=lambda m: bool(m.content) and not m.embeds and not m.attachments and not m.stickers
            )
            await interaction.followup.send(f"Deleted {len(deleted)} text-only messages.", ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Failed: {e}", ephemeral=True)

    @app_commands.command(name="ping", description="Check bot latency")
    async def ping(self, interaction: discord.Interaction):
        latency = round(self.bot.latency * 1000)
        await interaction.response.send_message(f"Pong! `{latency}ms`", ephemeral=True)

    @app_commands.command(name="infoserver", description="View info about this server")
    async def infoserver(self, interaction: discord.Interaction):
        guild = interaction.guild
        embed = discord.Embed(title=guild.name, color=0xA7C7E7)
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.add_field(name="Owner", value=guild.owner.mention if guild.owner else "Unknown", inline=True)
        embed.add_field(name="Members", value=guild.member_count, inline=True)
        embed.add_field(name="Channels", value=len(guild.channels), inline=True)
        embed.add_field(name="Roles", value=len(guild.roles), inline=True)
        embed.add_field(name="Created", value=discord.utils.format_dt(guild.created_at, "R"), inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="infouser", description="View info about a user")
    @app_commands.check(is_mod)
    async def infouser(self, interaction: discord.Interaction, user: discord.Member):
        embed = discord.Embed(title=str(user), color=0xA7C7E7)
        embed.set_thumbnail(url=user.display_avatar.url)
        embed.add_field(name="ID", value=user.id, inline=False)
        embed.add_field(name="Joined", value=discord.utils.format_dt(user.joined_at, "R") if user.joined_at else "Unknown", inline=True)
        embed.add_field(name="Account Created", value=discord.utils.format_dt(user.created_at, "R"), inline=True)
        roles = [r.mention for r in user.roles if r != interaction.guild.default_role]
        embed.add_field(name=f"Roles ({len(roles)})", value=" ".join(roles) if roles else "None", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    await bot.add_cog(Moderation(bot))