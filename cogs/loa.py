import discord
from discord import app_commands
from discord.ext import commands, tasks
import database
import time
from datetime import datetime, timezone
import re

def parse_loa_duration_to_days(dur_str: str) -> int:
    dur_str = dur_str.strip().lower()
    if dur_str.isdigit():
        return int(dur_str)
        
    match = re.match(r"^([\d.]+)\s*([a-zA-Z]+)$", dur_str)
    if not match:
        raise ValueError("Use format like '7d', '2w', or '1 week'")
        
    val_str, unit = match.group(1), match.group(2)
    try:
        val = float(val_str)
    except ValueError:
        raise ValueError("Invalid number value")
        
    if unit in ('d', 't', 'tag', 'tage', 'day', 'days'):
        return int(val)
    elif unit in ('w', 'woche', 'wochen', 'week', 'weeks'):
        return int(val * 7)
    else:
        raise ValueError(f"Unknown unit '{unit}' (use 'd' for days or 'w' for weeks)")

def format_remaining_time(seconds: int) -> str:
    if seconds <= 0:
        return "Expired"
    
    total_days = seconds // 86400
    rem_seconds = seconds % 86400
    hours = rem_seconds // 3600
    minutes = (rem_seconds % 3600) // 60
    
    months = total_days // 30
    rem_days = total_days % 30
    weeks = rem_days // 7
    days = rem_days % 7
    
    parts = []
    if months:
        parts.append(f"{months} month{'s' if months > 1 else ''}")
    if weeks:
        parts.append(f"{weeks} week{'s' if weeks > 1 else ''}")
    if days:
        parts.append(f"{days} day{'s' if days > 1 else ''}")
    if hours:
        parts.append(f"{hours} hour{'s' if hours > 1 else ''}")
    if minutes and not months and not weeks:
        parts.append(f"{minutes} minute{'s' if minutes > 1 else ''}")
        
    return ", ".join(parts)

async def send_inactivity_log(bot, member: discord.Member, action: str, start_time: int, end_time: int, reason: str, moderator: discord.Member, req_id: int, denial_reason: str = None):
    channel_id = bot.config.get("inactivity_log_channel_id")
    if not channel_id:
        return
    channel = member.guild.get_channel(channel_id)
    if not channel:
        return

    if action == "Approved":
        title_text = "Leave of Absence Approved"
        color = 0x2ecc71
        mod_label = "Approved By"
    elif action == "Denied":
        title_text = "Leave of Absence Denied"
        color = 0xe74c3c
        mod_label = "Denied By"
    else:
        title_text = "Leave of Absence Ended"
        color = 0x2f3136
        mod_label = "Ended By"

    embed = discord.Embed(
        description=f"**{title_text}**",
        color=color
    )
    embed.set_author(name=f"@{member.name}", icon_url=member.display_avatar.url)
    
    start_label = "Started" if action == "Ended" else "Start"
    end_label = "Ended" if action == "Ended" else "End"
    
    embed.add_field(name=start_label, value=f"<t:{start_time}:f>", inline=False)
    embed.add_field(name=end_label, value=f"<t:{end_time}:f>", inline=False)
    embed.add_field(name="Reason", value=reason or "No reason given", inline=False)
    if action == "Denied" and denial_reason:
        embed.add_field(name="Denial Reason", value=denial_reason, inline=False)
        
    embed.add_field(name=mod_label, value=moderator.mention if moderator else "System", inline=False)
    embed.set_footer(text=f"ID: {req_id}")

    try:
        await channel.send(embed=embed)
    except Exception as e:
        print(f"Error sending inactivity log: {e}")

class LoARequestModal(discord.ui.Modal, title="LoA Request"):
    reason = discord.ui.TextInput(
        label="Reason",
        placeholder="Why are you going on Leave of Absence?",
        style=discord.TextStyle.long,
        max_length=500
    )
    duration = discord.ui.TextInput(
        label="Duration",
        placeholder="e.g. 7d (days) or 2w (weeks)",
        max_length=20
    )

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        try:
            days = parse_loa_duration_to_days(self.duration.value)
            if days <= 0:
                raise ValueError("Duration must be positive.")
        except ValueError as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Invalid duration: {e}. Use e.g. 7d or 2w.", ephemeral=True)
            return

        now = int(time.time())
        loa_until = now + (days * 86400)

        config = self.bot.config
        channel_id = config.get("loa_request_channel_id")
        channel = interaction.guild.get_channel(channel_id) if channel_id else None

        if not channel:
            await interaction.response.send_message(
                "<:HPD_ERROR:1518240593052958862> ERROR CONFIGURATION 67152", ephemeral=True
            )
            return

        embed = discord.Embed(
            color=discord.Color.from_rgb(88, 101, 242),
            description=f"**{interaction.user.display_name}** ({interaction.user.id})"
        )
        embed.set_author(name="LoA Request", icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="Duration", value=f"{days}d", inline=True)
        embed.add_field(name="Ends", value=f"<t:{loa_until}:F>", inline=True)
        embed.add_field(name="Requested", value=f"<t:{now}:R>", inline=True)
        embed.add_field(name="Reason", value=self.reason.value, inline=False)
        embed.timestamp = discord.utils.utcnow()

        view = LoAApprovalView(self.bot)
        msg = await channel.send(embed=embed, view=view)

        database.create_loa_request(
            discord_id=interaction.user.id,
            reason=self.reason.value,
            duration_days=days,
            loa_until=loa_until,
            message_id=msg.id
        )

        await interaction.response.send_message(
            "<:HPD_SUCCESS:1518241307145797732> Your LoA request has been submitted and is currently awaiting approval. Manage your leave of abscene using </loa view:1505968641944977529>.", ephemeral=True
        )
        try:
            await interaction.user.send(
                f"<:HPD_PENDING:1518241083140735046> Your Leave of Absence request has been submitted and is currently awaiting approval.\n"
                f"**Duration:** {days} day(s)\n"
                f"**Would end:** <t:{loa_until}:F>"
            )
        except discord.Forbidden:
            pass


class LoADenyModal(discord.ui.Modal, title="Deny LoA Request"):
    reason = discord.ui.TextInput(
        label="Reason for Denial",
        style=discord.TextStyle.long,
        required=True
    )

    def __init__(self, request_id: int, discord_id: int, original_message: discord.Message, view: discord.ui.View):
        super().__init__()
        self.request_id = request_id
        self.discord_id = discord_id
        self.original_message = original_message
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        database.update_loa_request_status(self.request_id, 'denied')

        embed = self.original_message.embeds[0]
        embed.color = discord.Color.red()
        embed.description = (embed.description or "") + (
            f"\n\n<:HPD_ERROR:1518240593052958862> **Denied by {interaction.user.mention}** (<t:{int(time.time())}:R>)"
            f"\n**Reason:** {self.reason.value}"
        )

        for item in self.view.children:
            item.disabled = True

        await self.original_message.edit(embed=embed, view=self.view)
        await interaction.response.send_message("<:HPD_SUCCESS:1518241307145797732> Request denied.", ephemeral=True)

        member = interaction.guild.get_member(self.discord_id)
        if not member:
            try:
                member = await interaction.guild.fetch_member(self.discord_id)
            except discord.HTTPException:
                member = None

        requested_at = database.get_loa_request_requested_at(self.request_id)
        with database.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT reason, loa_until FROM loa_requests WHERE id = ?', (self.request_id,))
            row = cursor.fetchone()
        reason_val, loa_until = row if row else ("No reason", int(time.time()))

        if member:
            await send_inactivity_log(
                self.view.bot,
                member,
                "Denied",
                requested_at,
                loa_until,
                reason_val,
                interaction.user,
                self.request_id,
                self.reason.value
            )
            try:
                await member.send(
                    f"<:HPD_ERROR:1518240593052958862> Your LoA request was **denied** by {interaction.user.display_name} (<t:{int(time.time())}:R>).\n"
                    f"**Reason:** {self.reason.value}"
                )
            except discord.Forbidden:
                pass


class LoAApprovalView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    def has_admin_permissions(self, user: discord.Member) -> bool:
        roles_cfg = self.bot.config.get("roles", {})
        leitungsebene_id = roles_cfg.get("leitungsebene")
        presidency_id = roles_cfg.get("presidency")
        
        if user.guild_permissions.administrator or user.guild_permissions.manage_roles:
            return True
            
        user_role_ids = {role.id for role in user.roles}
        if (leitungsebene_id and leitungsebene_id in user_role_ids) or (presidency_id and presidency_id in user_role_ids):
            return True
            
        return False

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success, custom_id="loa_approve")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message(
                "<:HPD_ERROR:1518240593052958862> You don't have permission to approve LoA requests.", ephemeral=True
            )
            return

        request = database.get_loa_request_by_message(interaction.message.id)
        if not request:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Could not find this LoA request in the database.", ephemeral=True)
            return

        req_id, discord_id, reason, duration_days, loa_until, status = request

        if status != 'pending':
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This request has already been processed.", ephemeral=True)
            return

        database.update_loa_request_status(req_id, 'approved')
        database.set_loa(discord_id, loa_until)

        role_id = self.bot.config.get("roles", {}).get("on_loa")
        member = interaction.guild.get_member(discord_id)
        if not member:
            try:
                member = await interaction.guild.fetch_member(discord_id)
            except discord.HTTPException:
                member = None

        if member:
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    await member.add_roles(role, reason=f"LoA approved by {interaction.user}")

            requested_at = database.get_loa_request_requested_at(req_id)
            await send_inactivity_log(
                self.bot,
                member,
                "Approved",
                requested_at,
                loa_until,
                reason,
                interaction.user,
                req_id
            )

            try:
                await member.send(
                    f"<:HPD_SUCCESS:1518241307145797732> Your LoA request was **approved** by {interaction.user.display_name} (<t:{int(time.time())}:R>).\n"
                    f"**Your LoA is active until:** <t:{loa_until}:F>"
                )
            except discord.Forbidden:
                pass

        embed = interaction.message.embeds[0]
        embed.color = discord.Color.green()
        embed.description = (embed.description or "") + (
            f"\n\n<:HPD_SUCCESS:1518241307145797732> **Approved by {interaction.user.mention}** (<t:{int(time.time())}:R>)"
        )

        for item in self.children:
            item.disabled = True

        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.danger, custom_id="loa_deny")
    async def deny(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message(
                "<:HPD_ERROR:1518240593052958862> You don't have permission to deny LoA requests.", ephemeral=True
            )
            return

        request = database.get_loa_request_by_message(interaction.message.id)
        if not request:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Could not find this LoA request in the database.", ephemeral=True)
            return

        req_id, discord_id, reason, duration_days, loa_until, status = request

        if status != 'pending':
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This request has already been processed.", ephemeral=True)
            return

        await interaction.response.send_modal(LoADenyModal(req_id, discord_id, interaction.message, self))


class LoAHistorySelect(discord.ui.Select):
    def __init__(self, history: list):
        options = []
        status_emoji = {'approved': '<:HPD_SUCCESS:1518241307145797732>', 'denied': '<:HPD_ERROR:1518240593052958862>', 'pending': '<:HPD_PENDING:1518241083140735046>', 'ended': '<:HPD_END:1518242246007324722>'}
        for req_id, reason, duration_days, loa_until, status, requested_at in history[:25]:
            dt = datetime.fromtimestamp(requested_at, tz=timezone.utc).strftime("%d.%m.%Y")
            emoji_str = status_emoji.get(status, '<:HPD_QUESTION:1518242465390399599>')
            label = f"{dt} — {duration_days}d"
            desc = (reason[:47] + "...") if reason and len(reason) > 50 else (reason or "No reason given")
            
            try:
                emoji = discord.PartialEmoji.from_str(emoji_str)
            except Exception:
                emoji = None

            options.append(discord.SelectOption(label=label, description=desc, value=str(req_id), emoji=emoji))

        super().__init__(
            placeholder="View previous LoAs...",
            options=options,
            custom_id="loa_history_select",
            row=1
        )

    async def callback(self, interaction: discord.Interaction):
        req_id = int(self.values[0])
        with database.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT reason, duration_days, loa_until, status, requested_at FROM loa_requests WHERE id = ?',
                (req_id,)
            )
            row = cursor.fetchone()

        if row:
            reason, duration_days, loa_until, status, requested_at = row
            status_emoji = {'approved': '<:HPD_SUCCESS:1518241307145797732>', 'denied': '<:HPD_ERROR:1518240593052958862>', 'pending': '<:HPD_PENDING:1518241083140735046>', 'ended': '<:HPD_END:1518242246007324722>'}
            emoji = status_emoji.get(status, '<:HPD_QUESTION:1518242465390399599>')

            embed = discord.Embed(
                title="LoA Request Details",
                color=discord.Color.green() if status == 'approved' else
                      discord.Color.red() if status == 'denied' else
                      discord.Color.yellow()
            )
            embed.add_field(name="Status", value=f"{emoji} {status.capitalize()}", inline=True)
            embed.add_field(name="Duration", value=f"{duration_days} days", inline=True)
            embed.add_field(name="Requested", value=f"<t:{requested_at}:F>", inline=True)
            if status in ('approved', 'ended'):
                embed.add_field(name="Active Until", value=f"<t:{loa_until}:F>", inline=True)
            embed.add_field(name="Reason", value=reason, inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Request not found.", ephemeral=True)


class EndLoAButton(discord.ui.Button):
    def __init__(self, bot, user_id: int):
        super().__init__(style=discord.ButtonStyle.danger, label="End Active LoA", custom_id="loa_end_btn", row=2)
        self.bot = bot
        self.user_id = user_id

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This is not your panel.", ephemeral=True)
            return

        active_loa = database.get_active_loa(self.user_id)
        if not active_loa:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You do not have an active LoA.", ephemeral=True)
            return

        req_id = active_loa['id']
        requested_at = database.get_loa_request_requested_at(req_id)

        database.update_loa_request_status(req_id, 'ended')
        database.update_loa_until(req_id, int(time.time()))
        database.set_loa(self.user_id, 0)

        role_id = self.bot.config.get("roles", {}).get("on_loa")
        if role_id:
            role = interaction.guild.get_role(role_id)
            if role:
                await interaction.user.remove_roles(role, reason="LoA ended by user")

        await send_inactivity_log(
            self.bot,
            interaction.user,
            "Ended",
            requested_at,
            int(time.time()),
            active_loa['reason'],
            interaction.user,
            req_id
        )

        await interaction.response.send_message("<:HPD_SUCCESS:1518241307145797732> You have successfully force-ended your Leave of Absence.", ephemeral=True)


class ExtendLoAModal(discord.ui.Modal, title="Extend LoA"):
    extra_days = discord.ui.TextInput(
        label="Additional Duration",
        placeholder="e.g. 3d (days) or 1w (weeks)",
        max_length=20
    )
    reason = discord.ui.TextInput(
        label="Reason",
        placeholder="Why are you extending your Leave of Absence?",
        style=discord.TextStyle.long,
        max_length=500
    )

    def __init__(self, bot, active_loa: dict):
        super().__init__()
        self.bot = bot
        self.active_loa = active_loa

    async def on_submit(self, interaction: discord.Interaction):
        try:
            days = parse_loa_duration_to_days(self.extra_days.value)
            if days <= 0:
                raise ValueError("Duration must be positive.")
        except ValueError as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Invalid duration: {e}. Use e.g. 3d or 1w.", ephemeral=True)
            return

        old_until = self.active_loa['loa_until']
        new_until = old_until + (days * 86400)

        config = self.bot.config
        channel_id = config.get("loa_request_channel_id")
        channel = interaction.guild.get_channel(channel_id) if channel_id else None

        if not channel:
            await interaction.response.send_message(
                "<:HPD_ERROR:1518240593052958862> ERROR CONFIGURATION 67152", ephemeral=True
            )
            return

        embed = discord.Embed(
            color=discord.Color.from_rgb(88, 101, 242),
            description=f"**{interaction.user.display_name}** ({interaction.user.id})"
        )
        embed.set_author(name="LoA Extension Request", icon_url=interaction.user.display_avatar.url)
        embed.add_field(name="Current Ends", value=f"<t:{old_until}:F>", inline=True)
        embed.add_field(name="Extension", value=f"{days}d", inline=True)
        embed.add_field(name="New Ends", value=f"<t:{new_until}:F>", inline=True)
        embed.add_field(name="Reason", value=self.reason.value, inline=False)
        embed.timestamp = discord.utils.utcnow()

        view = LoAApprovalView(self.bot)
        msg = await channel.send(embed=embed, view=view)

        database.create_loa_request(
            discord_id=interaction.user.id,
            reason=f"[Extension] {self.reason.value}",
            duration_days=days,
            loa_until=new_until,
            message_id=msg.id
        )

        await interaction.response.send_message(
            "<:HPD_SUCCESS:1518241307145797732> Your LoA extension request has been submitted and is currently awaiting approval. Manage your leave of abscene using </loa view:1505968641944977529>.", ephemeral=True
        )
        try:
            await interaction.user.send(
                f"<:HPD_PENDING:1518241083140735046> Your Leave of Absence extension request has been submitted and is currently awaiting approval.\n"
                f"**Additional Duration:** {days} day(s)\n"
                f"**New End:** <t:{new_until}:F>"
            )
        except discord.Forbidden:
            pass


class LoAView(discord.ui.View):
    def __init__(self, bot, user_id: int, history: list, has_active: bool, active_loa: dict | None = None):
        super().__init__(timeout=300)
        self.bot = bot
        self.user_id = user_id
        self.has_active = has_active
        self.active_loa = active_loa

        if history:
            self.add_item(LoAHistorySelect(history))
        if has_active:
            self.add_item(EndLoAButton(self.bot, self.user_id))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Request LoA", style=discord.ButtonStyle.primary, custom_id="loa_request_btn", row=2)
    async def request_loa(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This is not your panel.", ephemeral=True)
            return
        if self.has_active and self.active_loa:
            modal = ExtendLoAModal(self.bot, self.active_loa)
            modal.title = "Extend LoA"
        else:
            modal = LoARequestModal(self.bot)
        await interaction.response.send_modal(modal)


class AdminStartLoAModal(discord.ui.Modal, title="Start LoA for User"):
    reason = discord.ui.TextInput(
        label="Reason",
        placeholder="Reason for the Leave of Absence",
        style=discord.TextStyle.long,
        max_length=500
    )
    duration = discord.ui.TextInput(
        label="Duration",
        placeholder="e.g. 7d (days) or 2w (weeks)",
        max_length=20
    )

    def __init__(self, bot, target_user: discord.Member, admin_view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.admin_view = admin_view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            days = parse_loa_duration_to_days(self.duration.value)
            if days <= 0:
                raise ValueError("Duration must be positive.")
        except ValueError as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Invalid duration: {e}. Use e.g. 7d or 2w.", ephemeral=True)
            return

        now = int(time.time())
        loa_until = now + (days * 86400)

        database.create_approved_loa_request(
            discord_id=self.target_user.id,
            reason=self.reason.value,
            duration_days=days,
            loa_until=loa_until
        )
        database.set_loa(self.target_user.id, loa_until)

        role_id = self.bot.config.get("roles", {}).get("on_loa")
        if role_id:
            role = interaction.guild.get_role(role_id)
            if role:
                try:
                    await self.target_user.add_roles(role, reason=f"LoA started by leadership {interaction.user}")
                except discord.HTTPException:
                    pass

        try:
            await self.target_user.send(
                f"<:HPD_SUCCESS:1518241307145797732> An administrator ({interaction.user.display_name}) has started a **Leave of Absence** for you.\n"
                f"**Reason:** {self.reason.value}\n"
                f"**Duration:** {days} day(s)\n"
                f"**Ends:** <t:{loa_until}:F>"
            )
        except discord.Forbidden:
            pass

        embed = self.admin_view.build_embed(self.target_user)
        self.admin_view._update_buttons()
        await interaction.response.edit_message(embed=embed, view=self.admin_view)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> LoA started for **{self.target_user.display_name}** — {days} day(s), ends <t:{loa_until}:F>.",
            ephemeral=True
        )


class LoAAdminView(discord.ui.View):
    def __init__(self, bot, target_user: discord.Member, admin_id: int = None):
        super().__init__(timeout=300)
        self.bot = bot
        self.target_user = target_user
        self.admin_id = admin_id
        self._update_buttons()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.admin_id and interaction.user.id != self.admin_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    def has_admin_permissions(self, user: discord.Member) -> bool:
        roles_cfg = self.bot.config.get("roles", {})
        leitungsebene_id = roles_cfg.get("leitungsebene")
        presidency_id = roles_cfg.get("presidency")
        
        if user.guild_permissions.administrator:
            return True
            
        user_role_ids = {role.id for role in user.roles}
        if (leitungsebene_id and leitungsebene_id in user_role_ids) or (presidency_id and presidency_id in user_role_ids):
            return True
            
        return False

    def _update_buttons(self):
        active_loa = database.get_active_loa(self.target_user.id)
        has_active = active_loa is not None

        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            if item.custom_id == "admin_loa_stop":
                item.disabled = not has_active
            elif item.custom_id == "admin_loa_start":
                item.disabled = has_active

    def build_embed(self, user: discord.Member) -> discord.Embed:
        now = int(time.time())
        active_loa = database.get_active_loa(user.id)
        history = database.get_loa_history(user.id)

        embed = discord.Embed(color=discord.Color.from_rgb(88, 101, 242))
        embed.set_author(name=f"LoA Management: @{user.display_name}", icon_url=user.display_avatar.url)

        if active_loa and active_loa['loa_until'] > now:
            embed.add_field(
                name="<:HPD_ACTIVE:1518243689476915221> Active LoA",
                value=(
                    f"**Reason:** {active_loa['reason']}\n"
                    f"**Duration:** {active_loa['duration_days']} day(s)\n"
                    f"**Ends:** <t:{active_loa['loa_until']}:F> (<t:{active_loa['loa_until']}:R>)"
                ),
                inline=False
            )
        else:
            embed.add_field(
                name="<:HPD_QUESTION:1518242465390399599> Active LoA",
                value="No active Leave of Absence.",
                inline=False
            )

        status_emoji = {'approved': '<:HPD_SUCCESS:1518241307145797732>', 'denied': '<:HPD_ERROR:1518240593052958862>', 'pending': '<:HPD_PENDING:1518241083140735046>', 'ended': '<:HPD_END:1518242246007324722>'}
        if history:
            lines = []
            for req_id, reason, duration_days, loa_until, status, requested_at in history[:5]:
                dt = datetime.fromtimestamp(requested_at, tz=timezone.utc).strftime("%d.%m.%Y")
                emoji = status_emoji.get(status, '<:HPD_QUESTION:1518242465390399599>')
                lines.append(f"{emoji} `{dt}` — {duration_days}d — {status.capitalize()}")
            embed.add_field(
                name=f"<:HPD_HISTORY:1518244039902757024> LoA History ({len(history)} total)",
                value="\n".join(lines),
                inline=False
            )
        else:
            embed.add_field(name="<:HPD_HISTORY:1518244039902757024> LoA History", value="No LoA history found.", inline=False)

        embed.set_footer(text="LoA Management")
        embed.timestamp = discord.utils.utcnow()
        return embed

    @discord.ui.button(label="Stop Active LoA", style=discord.ButtonStyle.danger, custom_id="admin_loa_stop")
    async def stop_loa(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        active_loa = database.get_active_loa(self.target_user.id)
        if not active_loa:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This user does not have an active LoA.", ephemeral=True)
            return

        req_id = active_loa['id']
        requested_at = database.get_loa_request_requested_at(req_id)

        database.update_loa_request_status(req_id, 'ended')
        database.update_loa_until(req_id, int(time.time()))
        database.set_loa(self.target_user.id, 0)

        role_id = self.bot.config.get("roles", {}).get("on_loa")
        if role_id:
            role = interaction.guild.get_role(role_id)
            if role and role in self.target_user.roles:
                try:
                    await self.target_user.remove_roles(role, reason=f"LoA ended by {interaction.user}")
                except discord.HTTPException:
                    pass

        await send_inactivity_log(
            self.bot,
            self.target_user,
            "Ended",
            requested_at,
            int(time.time()),
            active_loa['reason'],
            interaction.user,
            req_id
        )

        try:
            await self.target_user.send(
                f"<:HPD_END:1518242246007324722> Your Leave of Absence has been **ended** by an administrator ({interaction.user.display_name})."
            )
        except discord.Forbidden:
            pass

        self._update_buttons()
        embed = self.build_embed(self.target_user)
        await interaction.response.edit_message(embed=embed, view=self)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> LoA for **{self.target_user.display_name}** has been ended.",
            ephemeral=True
        )

    @discord.ui.button(label="Start LoA", style=discord.ButtonStyle.success, custom_id="admin_loa_start")
    async def start_loa(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        await interaction.response.send_modal(AdminStartLoAModal(self.bot, self.target_user, self))

    @discord.ui.button(label="View Full History", style=discord.ButtonStyle.secondary, custom_id="admin_loa_history")
    async def view_history(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        history = database.get_loa_history(self.target_user.id)
        if not history:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No LoA history found for this user.", ephemeral=True)
            return

        status_emoji = {'approved': '<:HPD_SUCCESS:1518241307145797732>', 'denied': '<:HPD_ERROR:1518240593052958862>', 'pending': '<:HPD_PENDING:1518241083140735046>', 'ended': '<:HPD_END:1518242246007324722>'}
        embed = discord.Embed(
            title=f"<:HPD_HISTORY:1518244039902757024> Full LoA History — @{self.target_user.display_name}",
            color=discord.Color.from_rgb(88, 101, 242)
        )

        lines = []
        for req_id, reason, duration_days, loa_until, status, requested_at in history[:25]:
            dt = datetime.fromtimestamp(requested_at, tz=timezone.utc).strftime("%d.%m.%Y")
            emoji = status_emoji.get(status, '<:HPD_QUESTION:1518242465390399599>')
            reason_short = (reason[:40] + "...") if reason and len(reason) > 43 else (reason or "No reason")
            lines.append(
                f"{emoji} `ID:{req_id}` | `{dt}` | {duration_days}d | {status.capitalize()}\n"
                f"   ↳ {reason_short}"
            )

        embed.description = "\n".join(lines)
        embed.set_footer(text=f"Showing {min(len(history), 25)} of {len(history)} entries")
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ActiveLoAView(discord.ui.View):
    def __init__(self, bot, active_loas, user_id: int = None):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.data = active_loas
        self.current_page = 0
        self.per_page = 15
        self.total_pages = max(1, (len(self.data) + self.per_page - 1) // self.per_page)
        self.update_button_states()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.user_id and interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    def update_button_states(self):
        for child in self.children:
            if not isinstance(child, discord.ui.Button):
                continue
            if child.label == "<<":
                child.disabled = (self.current_page == 0)
            elif child.label == "<":
                child.disabled = (self.current_page == 0)
            elif child.style == discord.ButtonStyle.secondary:
                child.label = f"{self.current_page + 1}/{self.total_pages}"
            elif child.label == ">":
                child.disabled = (self.current_page >= self.total_pages - 1)
            elif child.label == ">>":
                child.disabled = (self.current_page >= self.total_pages - 1)

    def build_embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="Active Leave of Absences",
            color=0x2b2d31
        )
        embed.set_author(name="HDRP | HPD")
        
        start_idx = self.current_page * self.per_page
        end_idx = start_idx + self.per_page
        page_data = self.data[start_idx:end_idx]
        
        now = int(time.time())
        lines = []
        for i, row in enumerate(page_data):
            discord_id, reason, duration_days, loa_until, approved_at, requested_at = row
            rank = start_idx + i + 1
            remaining_sec = loa_until - now
            remaining_str = format_remaining_time(remaining_sec)
            
            accepted_time = approved_at if approved_at else requested_at
            lines.append(f"`{rank}.` <@{discord_id}> • Accepted: <t:{accepted_time}:f> • Ends <t:{loa_until}:f> [{remaining_str}]")
            
        if not lines:
            embed.description = "No active Leaves of Absence available."
        else:
            embed.description = "\n".join(lines)
            
        embed.set_footer(text=f"Page {self.current_page + 1} of {self.total_pages}")
        return embed

    @discord.ui.button(label="<<", style=discord.ButtonStyle.primary, row=0)
    async def btn_first(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current_page = 0
        self.update_button_states()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="<", style=discord.ButtonStyle.primary, row=0)
    async def btn_prev(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current_page = max(0, self.current_page - 1)
        self.update_button_states()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label="1/1", style=discord.ButtonStyle.secondary, disabled=True, row=0)
    async def btn_indicator(self, interaction: discord.Interaction, button: discord.ui.Button):
        pass

    @discord.ui.button(label=">", style=discord.ButtonStyle.primary, row=0)
    async def btn_next(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current_page = min(self.total_pages - 1, self.current_page + 1)
        self.update_button_states()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)

    @discord.ui.button(label=">>", style=discord.ButtonStyle.primary, row=0)
    async def btn_last(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current_page = self.total_pages - 1
        self.update_button_states()
        await interaction.response.edit_message(embed=self.build_embed(), view=self)


class LoACog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.add_view(LoAApprovalView(self.bot))
        self.check_expired_loas.start()

    def cog_unload(self):
        self.check_expired_loas.cancel()

    @tasks.loop(minutes=1)
    async def check_expired_loas(self):
        await self.bot.wait_until_ready()
        
        expired_loas = database.get_expired_loas()
        if not expired_loas:
            return

        guild_id = self.bot.config.get("guild_id")
        if not guild_id:
            return

        guild = self.bot.get_guild(guild_id)
        if not guild:
            return

        role_id = self.bot.config.get("roles", {}).get("on_loa")
        role = guild.get_role(role_id) if role_id else None

        for loa in expired_loas:
            req_id = loa['id']
            discord_id = loa['discord_id']
            loa_until = loa['loa_until']

            database.update_loa_request_status(req_id, 'ended')
            database.set_loa(discord_id, 0)

            member = guild.get_member(discord_id)
            if not member:
                try:
                    member = await guild.fetch_member(discord_id)
                except discord.HTTPException:
                    member = None

            requested_at = database.get_loa_request_requested_at(req_id)
            with database.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT reason FROM loa_requests WHERE id = ?', (req_id,))
                row = cursor.fetchone()
            reason = row[0] if row else "Expired"

            if member:
                if role and role in member.roles:
                    try:
                        await member.remove_roles(role, reason="LoA expired")
                    except discord.HTTPException:
                        pass
                
                await send_inactivity_log(
                    self.bot,
                    member,
                    "Ended",
                    requested_at,
                    loa_until,
                    reason,
                    None,
                    req_id
                )

                try:
                    await member.send("<:HPD_END:1518242246007324722> Your Leave of Absence (LoA) has ended.")
                except discord.Forbidden:
                    pass

    loa_group = app_commands.Group(name="loa", description="Leave of Absence management")

    @loa_group.command(name="view", description="View and manage your Leave of Absence")
    async def loa_view(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        now = int(time.time())
        active_loa = database.get_active_loa(interaction.user.id)
        history = database.get_loa_history(interaction.user.id)

        embed = discord.Embed(
            title="Leave of Absence Manager",
            color=discord.Color.from_rgb(88, 101, 242)
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)

        if active_loa and active_loa['loa_until'] > now:
            embed.add_field(
                name="<:HPD_ACTIVE:1518243689476915221> Active Status",
                value=f"Currently on leave.\n**Ends:** <t:{active_loa['loa_until']}:F> (<t:{active_loa['loa_until']}:R>)",
                inline=False
            )
        else:
            embed.add_field(
                name="<:HPD_INACTIVE:1518243725523030246> Active Status",
                value="Not currently on leave.",
                inline=False
            )

        embed.add_field(
            name="History",
            value=f"{len(history)} {'entry' if len(history) == 1 else 'entries'}",
            inline=False
        )

        embed.set_footer(text="Leave of Absence Management")
        embed.timestamp = discord.utils.utcnow()

        has_active = active_loa is not None and active_loa['loa_until'] > now
        view = LoAView(self.bot, interaction.user.id, history, has_active, active_loa if has_active else None)

        for item in view.children:
            if isinstance(item, discord.ui.Button) and item.custom_id == "loa_request_btn":
                item.label = "Extend LoA" if has_active else "Request LoA"
                break

        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @loa_group.command(name="admin", description="Admin management for a user's LoA")
    async def loa_admin(self, interaction: discord.Interaction, user: discord.Member):
        roles_cfg = self.bot.config.get("roles", {})
        leitungsebene_id = roles_cfg.get("leitungsebene")
        presidency_id = roles_cfg.get("presidency")
        
        has_permission = interaction.user.guild_permissions.administrator
        if not has_permission:
            user_role_ids = {role.id for role in interaction.user.roles}
            if (leitungsebene_id and leitungsebene_id in user_role_ids) or (presidency_id and presidency_id in user_role_ids):
                has_permission = True
                
        if not has_permission:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Missing Permission. Only HPD Leitungsebene+ can use this command.", ephemeral=True)
            return

        await interaction.response.defer()
        view = LoAAdminView(self.bot, user, admin_id=interaction.user.id)
        embed = view.build_embed(user)
        await interaction.followup.send(embed=embed, view=view)

    @loa_group.command(name="active", description="Show all currently active Leaves of Absence")
    async def loa_active(self, interaction: discord.Interaction):
        roles_cfg = self.bot.config.get("roles", {})
        leitungsebene_id = roles_cfg.get("leitungsebene")
        presidency_id = roles_cfg.get("presidency")
        
        has_permission = interaction.user.guild_permissions.administrator
        if not has_permission:
            user_role_ids = {role.id for role in interaction.user.roles}
            if (leitungsebene_id and leitungsebene_id in user_role_ids) or (presidency_id and presidency_id in user_role_ids):
                has_permission = True
                
        if not has_permission:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Missing Permission. Only HPD Leitungsebene+ can use this command.", ephemeral=True)
            return

        await interaction.response.defer()
        
        now = int(time.time())
        with database.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT discord_id, reason, duration_days, loa_until, approved_at, requested_at 
                FROM loa_requests 
                WHERE status = 'approved' AND loa_until > ?
                ORDER BY loa_until ASC
            ''', (now,))
            active_loas = cursor.fetchall()

        view = ActiveLoAView(self.bot, active_loas, user_id=interaction.user.id)
        embed = view.build_embed()
        
        if view.total_pages > 1:
            await interaction.followup.send(embed=embed, view=view)
        else:
            await interaction.followup.send(embed=embed)


async def setup(bot):
    await bot.add_cog(LoACog(bot))
