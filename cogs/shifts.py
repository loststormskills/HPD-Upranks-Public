import discord
from discord import app_commands
from discord.ext import commands
import database
import time
import re

def format_duration(seconds: int) -> str:
    if seconds == 0:
        return "0 seconds"
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s:
        parts.append(f"{s}s")
    return " ".join(parts)

def format_duration_words(seconds: int) -> str:
    if seconds == 0:
        return "0 seconds"
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    parts = []
    if h:
        parts.append(f"{h} hour{'s' if h > 1 else ''}")
    if m:
        parts.append(f"{m} minute{'s' if m > 1 else ''}")
    if s or not parts:
        parts.append(f"{s} second{'s' if s != 1 else ''}")
    return ", ".join(parts)

async def send_shift_log(bot, event_type: str, user: discord.Member, shift_type: str, author: discord.Member, shift_id: int, start_time: int = None, duration: int = None):
    channel_id = bot.config.get("shift_log_channel_id")
    if not channel_id:
        return
    guild = user.guild
    channel = guild.get_channel(channel_id)
    if not channel:
        return

    st_lower = shift_type.lower()
    if "shift" in st_lower or "department" in st_lower:
        shift_title = shift_type
    else:
        shift_title = f"{shift_type} Shift"

    if event_type == "started":
        embed = discord.Embed(
            title=f"Shift Started • {shift_title}",
            color=discord.Color.green()
        )
        embed.set_author(name=f"@{user.name}", icon_url=user.display_avatar.url)
        t_start = start_time or int(time.time())
        embed.description = (
            f"**Staff Member:** {user.mention}\n"
            f"**Started:** <t:{t_start}:R> (<t:{t_start}:f>)"
        )
        embed.set_footer(text=f"Started by @{author.name} • Shift ID: {shift_id}", icon_url=author.display_avatar.url)
    else:
        embed = discord.Embed(
            title=f"Shift Ended • {shift_title}",
            color=discord.Color.red()
        )
        embed.set_author(name=f"@{user.name}", icon_url=user.display_avatar.url)
        dur_str = format_duration_words(duration or 0)
        embed.description = (
            f"**Staff Member:** {user.mention}\n"
            f"**Total Time:** {dur_str}"
        )
        embed.set_footer(text=f"Ended by @{author.name} • Shift ID: {shift_id}", icon_url=author.display_avatar.url)

    try:
        await channel.send(embed=embed)
    except Exception as e:
        print(f"Error sending shift log: {e}")

def parse_admin_time_to_seconds(time_str: str) -> int:
    time_str = time_str.strip().lower()
    if time_str.isdigit():
        return int(time_str) * 60
    
    match = re.match(r"^([\d.]+)\s*([a-zA-Z]+)$", time_str)
    if not match:
        raise ValueError("Use format like '30m', '1.5h', '2d', '1w'")
        
    val_str, unit = match.group(1), match.group(2)
    try:
        val = float(val_str)
    except ValueError:
        raise ValueError("Invalid number value")
        
    if unit in ('d', 't', 'tag', 'tage', 'day', 'days'):
        return int(val * 86400)
    elif unit in ('w', 'woche', 'wochen', 'week', 'weeks'):
        return int(val * 86400 * 7)
    elif unit in ('h', 'std', 'stunde', 'stunden', 'hour', 'hours'):
        return int(val * 3600)
    elif unit in ('m', 'min', 'minute', 'minuten', 'minutes'):
        return int(val * 60)
    elif unit in ('s', 'sek', 'sekunde', 'sekunden', 'second', 'seconds'):
        return int(val)
    else:
        raise ValueError(f"Unknown unit '{unit}'")

def get_effective_duration(shift: dict) -> int:
    now = int(time.time())
    elapsed = now - shift['start_time'] - shift['paused_total']
    if shift['paused_at'] > 0:
        elapsed -= (now - shift['paused_at'])
    return max(0, elapsed)

class ModifyShiftModal(discord.ui.Modal, title="Modify Shift Duration"):
    shift_id = discord.ui.TextInput(
        label="Shift ID",
        placeholder="Enter the ID of the shift to modify...",
        required=True
    )
    change_value = discord.ui.TextInput(
        label="Duration Change",
        placeholder="e.g. +30m (add 30m), -1h (remove 1h), or 2d (set to 2 days)",
        required=True
    )

    def __init__(self, bot, target_user, admin_view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.admin_view = admin_view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            s_id = int(self.shift_id.value)
            val = self.change_value.value.strip()
        except ValueError:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Shift ID must be an integer.", ephemeral=True)
            return

        user_shifts = database.get_user_shifts(self.target_user.id)
        target_shift = next((s for s in user_shifts if s[0] == s_id), None)
        if not target_shift:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Could not find shift ID {s_id} belonging to this user.", ephemeral=True)
            return

        current_dur = target_shift[3]
        
        is_relative = False
        sign = 1
        val_to_parse = val
        if val.startswith('+'):
            is_relative = True
            sign = 1
            val_to_parse = val[1:]
        elif val.startswith('-'):
            is_relative = True
            sign = -1
            val_to_parse = val[1:]
            
        try:
            parsed_seconds = parse_admin_time_to_seconds(val_to_parse)
            if is_relative:
                new_dur = max(0, current_dur + (sign * parsed_seconds))
            else:
                new_dur = max(0, parsed_seconds)
        except ValueError as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Invalid duration format: {e}. Use e.g. +30m, -1h, or 2d.", ephemeral=True)
            return

        database.update_shift_duration(s_id, new_dur)
        
        embed = self.admin_view.build_embed(self.target_user, interaction.guild)
        self.admin_view._update_buttons()
        await interaction.response.edit_message(embed=embed, view=self.admin_view)
        await interaction.followup.send(f"<:HPD_SUCCESS:1518241307145797732> Shift {s_id} duration updated to {format_duration(new_dur)}.", ephemeral=True)

class DeleteShiftModal(discord.ui.Modal, title="Delete Shift"):
    shift_id = discord.ui.TextInput(
        label="Shift ID",
        placeholder="Enter the ID of the shift to delete...",
        required=True
    )

    def __init__(self, bot, target_user, admin_view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.admin_view = admin_view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            s_id = int(self.shift_id.value)
        except ValueError:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Shift ID must be an integer.", ephemeral=True)
            return

        user_shifts = database.get_user_shifts(self.target_user.id)
        target_shift = next((s for s in user_shifts if s[0] == s_id), None)
        if not target_shift:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Could not find shift ID {s_id} belonging to this user.", ephemeral=True)
            return

        database.delete_shift(s_id)
        
        embed = self.admin_view.build_embed(self.target_user, interaction.guild)
        self.admin_view._update_buttons()
        await interaction.response.edit_message(embed=embed, view=self.admin_view)
        await interaction.followup.send(f"<:HPD_SUCCESS:1518241307145797732> Shift {s_id} deleted successfully.", ephemeral=True)

class ShiftAdminView(discord.ui.View):
    def __init__(self, bot, target_user: discord.Member, shift_type: str = None, admin_id: int = None):
        super().__init__(timeout=300)
        self.bot = bot
        self.target_user = target_user
        self.admin_id = admin_id
        self.display_shift_type = shift_type
        self.active_shift_type = shift_type or "Hamburg Police Department"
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
        shift = database.get_current_shift(self.target_user.id)
        on_shift = shift is not None
        is_paused = shift['paused_at'] > 0 if shift else False

        for item in self.children:
            if not isinstance(item, (discord.ui.Button, discord.ui.Select)):
                continue
            if isinstance(item, discord.ui.Button):
                if item.custom_id == "admin_shift_start":
                    item.disabled = on_shift
                elif item.custom_id == "admin_shift_pause":
                    item.disabled = not on_shift
                    item.label = "Resume" if is_paused else "Pause"
                elif item.custom_id == "admin_shift_end":
                    item.disabled = not on_shift

    def build_embed(self, user: discord.Member, guild: discord.Guild) -> discord.Embed:
        shift = database.get_current_shift(user.id)
        total_finished = database.get_total_shift_duration(user.id, self.display_shift_type)
        shift_count = database.get_shift_count(user.id, self.display_shift_type)
        avg = total_finished // max(shift_count, 1)

        embed = discord.Embed(color=discord.Color.from_rgb(88, 101, 242))
        embed.set_author(name=f"Shift Management: @{user.display_name}", icon_url=user.display_avatar.url)
        
        type_title = self.display_shift_type if self.display_shift_type else "Overall"
        lines = [
            f"<:HPD_HISTORY:1518244039902757024> **{type_title} Information**",
            f"**Shift Count:** {shift_count}",
            f"**Total Duration:** {format_duration(total_finished)}",
            f"**Average Duration:** {format_duration(avg)}",
            "",
            f"**Shift Type:** {self.display_shift_type or 'Hamburg Police Department'}"
        ]

        if shift:
            is_paused = shift['paused_at'] > 0
            status = "<:HPD_PAUSED:1518247773529575525> Paused" if is_paused else "<:HPD_ACTIVE:1518243689476915221> On Shift"
            lines.insert(0, f"**Current Status:** {status} (started <t:{int(shift['start_time'])}:R> in **{shift['shift_type']}**)\n")
            
        embed.description = "\n".join(lines)
        return embed

    @discord.ui.button(label="Start", style=discord.ButtonStyle.success, custom_id="admin_shift_start")
    async def start_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        active_shifts = database.get_all_active_shifts()
        if len(active_shifts) >= 14:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> There can only be a maximum of 14 people **on duty** at the same time.", ephemeral=True)
            return

        success = database.start_shift(self.target_user.id, self.active_shift_type)
        if success:
            current_shift = database.get_current_shift(self.target_user.id)
            shift_id = current_shift['id'] if current_shift else 0
            start_time = current_shift['start_time'] if current_shift else int(time.time())
            await send_shift_log(
                bot=self.bot,
                event_type="started",
                user=self.target_user,
                shift_type=self.active_shift_type,
                author=interaction.user,
                shift_id=shift_id,
                start_time=start_time
            )
            role_id = self.bot.config.get("roles", {}).get("on_shift")
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    try:
                        await self.target_user.add_roles(role, reason=f"Shift ({self.active_shift_type}) started by admin")
                    except discord.HTTPException:
                        pass

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.target_user, interaction.guild), view=self)

    @discord.ui.button(label="Pause", style=discord.ButtonStyle.primary, custom_id="admin_shift_pause")
    async def pause_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        shift = database.get_current_shift(self.target_user.id)
        if shift and shift['paused_at'] > 0:
            database.resume_shift(self.target_user.id)
        else:
            database.pause_shift(self.target_user.id)

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.target_user, interaction.guild), view=self)

    @discord.ui.button(label="End", style=discord.ButtonStyle.danger, custom_id="admin_shift_end")
    async def end_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        success, duration = database.end_shift(self.target_user.id)
        if success:
            last_shift = database.get_last_shift(self.target_user.id, self.active_shift_type)
            shift_id = last_shift['id'] if last_shift else 0
            await send_shift_log(
                bot=self.bot,
                event_type="ended",
                user=self.target_user,
                shift_type=self.active_shift_type,
                author=interaction.user,
                shift_id=shift_id,
                duration=duration
            )
            role_id = self.bot.config.get("roles", {}).get("on_shift")
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    try:
                        await self.target_user.remove_roles(role, reason="Shift ended by admin")
                    except discord.HTTPException:
                        pass

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(self.target_user, interaction.guild), view=self)

    @discord.ui.select(
        placeholder="Shift Actions",
        custom_id="shift_admin_actions",
        options=[
            discord.SelectOption(label="View Shift List", value="view_list", description="View all shifts for this user", emoji="<:HPD_HISTORY:1518244039902757024>"),
            discord.SelectOption(label="Modify Shift", value="modify", description="Modify a shift: add, remove, or set time", emoji="<:HPD_EDIT:1518248803419951105>"),
            discord.SelectOption(label="Delete Shift", value="delete", description="Delete a shift", emoji="<:HPD_ERROR:1518240593052958862>"),
            discord.SelectOption(label="Clear User Shifts", value="clear", description="Clear all shifts in this shift type for this user", emoji="<:HPD_DELETE:1518248447571136694>")
        ]
    )
    async def select_action(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You don't have permission to manage this.", ephemeral=True)
            return

        val = select.values[0]

        if val == "view_list":
            shifts = database.get_user_shifts(self.target_user.id)
            if not shifts:
                await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No shifts recorded for this user.", ephemeral=True)
                return
            
            embed = discord.Embed(title=f"<:HPD_HISTORY:1518244039902757024> Shifts for @{self.target_user.display_name}", color=discord.Color.blue())
            lines = []
            for s in shifts[:15]:
                s_id, start, end, dur, paused, s_type = s
                end_str = f"<t:{end}:F>" if end > 0 else "Active/Not ended"
                lines.append(
                    f"**ID:** `{s_id}` | Started: <t:{start}:f> | Ended: {end_str}\n"
                    f"  Duration: {format_duration(dur)} | Paused: {format_duration(paused)} | Type: **{s_type}**\n"
                )
            embed.description = "\n".join(lines)
            await interaction.response.send_message(embed=embed, ephemeral=True)

        elif val == "modify":
            await interaction.response.send_modal(ModifyShiftModal(self.bot, self.target_user, self))

        elif val == "delete":
            await interaction.response.send_modal(DeleteShiftModal(self.bot, self.target_user, self))

        elif val == "clear":
            database.clear_user_shifts(self.target_user.id)
            embed = self.build_embed(self.target_user, interaction.guild)
            self._update_buttons()
            await interaction.response.edit_message(embed=embed, view=self)
            await interaction.followup.send("<:HPD_SUCCESS:1518240886360162488> All shifts cleared for this user.", ephemeral=True)

class ShiftView(discord.ui.View):
    def __init__(self, bot, user_id: int, shift_type: str = None):
        super().__init__(timeout=300)
        self.bot = bot
        self.user_id = user_id
        self.display_shift_type = shift_type
        self.active_shift_type = shift_type or "Hamburg Police Department"
        self.show_last_shift = False
        self._update_buttons()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    def _update_buttons(self):
        shift = database.get_current_shift(self.user_id)
        on_shift = shift is not None
        is_paused = shift['paused_at'] > 0 if shift else False

        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            if item.custom_id == "shift_start":
                item.disabled = on_shift
            elif item.custom_id == "shift_pause":
                item.disabled = not on_shift
                item.label = "Resume Shift" if is_paused else "Pause Shift"
            elif item.custom_id == "shift_end":
                item.disabled = not on_shift

    def build_embed(self, user: discord.Member, guild: discord.Guild) -> discord.Embed:
        shift = database.get_current_shift(self.user_id)

        embed = discord.Embed(color=discord.Color.from_rgb(88, 101, 242))
        embed.set_author(name="Shift Management", icon_url=user.display_avatar.url)

        if shift:
            is_paused = shift['paused_at'] > 0
            status = "<:HPD_PAUSED:1518247773529575525> Paused" if is_paused else "<:HPD_ACTIVE:1518243689476915221> On Shift"
            embed.title = f"Shift Paused ({shift['shift_type']})" if is_paused else f"Shift Started ({shift['shift_type']})"

            lines = [
                "<:HPD_ACTIVE:1518243689476915221> **Current Shift**",
                f"**Status:** {status}",
                f"**Started:** <t:{int(shift['start_time'])}:R>",
                f"**Shift Type:** {shift['shift_type']}"
            ]
        else:
            total_finished = database.get_total_shift_duration(self.user_id, self.display_shift_type)
            shift_count = database.get_shift_count(self.user_id, self.display_shift_type)
            avg = total_finished // max(shift_count, 1)

            type_title = self.display_shift_type if self.display_shift_type else "Overall"
            lines = [
                f"<:HPD_HISTORY:1518244039902757024> **{type_title} Information**",
                f"**Shift Count:** {shift_count}",
                f"**Total Duration:** {format_duration(total_finished)}",
                f"**Average Duration:** {format_duration(avg)}",
            ]

            if self.show_last_shift:
                last_shift = database.get_last_shift(self.user_id, self.display_shift_type)
                if last_shift:
                    lines.extend([
                        "",
                        "<:HPD_HISTORY:1518244039902757024> **Last Shift**",
                        "**Status:** <:HPD_INACTIVE:1518243725523030246> Ended",
                        f"**Total Time:** {format_duration(last_shift['duration'])}",
                        f"**Ended:** <t:{int(last_shift['end_time'])}:R>",
                    ])

            lines.extend([
                "",
                f"**Shift Type:** {self.display_shift_type or 'Hamburg Police Department'}"
            ])

        embed.description = "\n".join(lines)
        return embed

    @discord.ui.button(label="Start Shift", style=discord.ButtonStyle.green, custom_id="shift_start")
    async def start_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This is not your shift panel.", ephemeral=True)
            return

        active_shifts = database.get_all_active_shifts()
        if len(active_shifts) >= 14:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> There can only be a maximum of 14 people **on duty** at the same time.", ephemeral=True)
            return

        success = database.start_shift(interaction.user.id, self.active_shift_type)
        if success:
            current_shift = database.get_current_shift(interaction.user.id)
            shift_id = current_shift['id'] if current_shift else 0
            start_time = current_shift['start_time'] if current_shift else int(time.time())
            await send_shift_log(
                bot=self.bot,
                event_type="started",
                user=interaction.user,
                shift_type=self.active_shift_type,
                author=interaction.user,
                shift_id=shift_id,
                start_time=start_time
            )
            role_id = self.bot.config.get("roles", {}).get("on_shift")
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    await interaction.user.add_roles(role, reason=f"Shift ({self.active_shift_type}) started")

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(interaction.user, interaction.guild), view=self)

    @discord.ui.button(label="Pause Shift", style=discord.ButtonStyle.secondary, custom_id="shift_pause")
    async def pause_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This is not your shift panel.", ephemeral=True)
            return

        shift = database.get_current_shift(interaction.user.id)
        if shift and shift['paused_at'] > 0:
            database.resume_shift(interaction.user.id)
        else:
            database.pause_shift(interaction.user.id)

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(interaction.user, interaction.guild), view=self)

    @discord.ui.button(label="End Shift", style=discord.ButtonStyle.danger, custom_id="shift_end")
    async def end_shift(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This is not your shift panel.", ephemeral=True)
            return

        success, duration = database.end_shift(interaction.user.id)
        if success:
            last_shift = database.get_last_shift(interaction.user.id, self.active_shift_type)
            shift_id = last_shift['id'] if last_shift else 0
            await send_shift_log(
                bot=self.bot,
                event_type="ended",
                user=interaction.user,
                shift_type=self.active_shift_type,
                author=interaction.user,
                shift_id=shift_id,
                duration=duration
            )
            role_id = self.bot.config.get("roles", {}).get("on_shift")
            if role_id:
                role = interaction.guild.get_role(role_id)
                if role:
                    await interaction.user.remove_roles(role, reason="Shift ended")
            self.show_last_shift = True

        self._update_buttons()
        await interaction.response.edit_message(embed=self.build_embed(interaction.user, interaction.guild), view=self)

SHIFT_TYPE_CHOICES = [
    app_commands.Choice(name="Hamburg Police Department", value="Hamburg Police Department"),
    app_commands.Choice(name="SEK", value="SEK"),
    app_commands.Choice(name="KRIPO", value="KRIPO"),
    app_commands.Choice(name="Instructor", value="Instructor"),
    app_commands.Choice(name="Personenschutz", value="Personenschutz")
]

class LeaderboardView(discord.ui.View):
    def __init__(self, bot, leaderboard_data, shift_type_name: str = None, user_id: int = None):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.data = leaderboard_data
        self.shift_type_name = shift_type_name or "All Shift Types"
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
            title="Shift Leaderboard",
            color=0x2b2d31
        )
        embed.set_author(name="HDRP | HPD")
        
        start_idx = self.current_page * self.per_page
        end_idx = start_idx + self.per_page
        page_data = self.data[start_idx:end_idx]
        
        lines = []
        for i, (discord_id, total_time, count) in enumerate(page_data):
            rank = start_idx + i + 1
            duration_str = format_duration_words(total_time)
            lines.append(f"`{rank}.` <@{discord_id}> • {duration_str}")
            
        if not lines:
            embed.description = "No leaderboard data available."
        else:
            embed.description = "\n".join(lines)
            
        embed.set_footer(text=f"Showing {self.shift_type_name}")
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

class ShiftsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    group = app_commands.Group(name="shift", description="Shift management")

    @group.command(name="manage", description="Open your personal shift manager")
    @app_commands.choices(shift_type=SHIFT_TYPE_CHOICES)
    @app_commands.rename(shift_type="shift-type")
    async def shift_manage(self, interaction: discord.Interaction, shift_type: app_commands.Choice[str] = None):
        target_type = shift_type.value if shift_type else "Hamburg Police Department"
        
        roles_config = self.bot.config.get("roles", {})
        shift_type_roles = {
            "Hamburg Police Department": roles_config.get("shift_hpd", 1505963428962111525),
            "SEK": roles_config.get("shift_sek", 1505963428962111524),
            "KRIPO": roles_config.get("shift_kripo", 1505963428962111523),
            "Instructor": roles_config.get("shift_instructor", 1505963428962111522),
            "Personenschutz": roles_config.get("shift_personenschutz", None)
        }
        
        required_role_id = shift_type_roles.get(target_type)
        if required_role_id:
            has_role = any(role.id == required_role_id for role in interaction.user.roles)
            if not has_role:
                await interaction.response.send_message(
                    f"<:HPD_ERROR:1518240593052958862> You do not have the required permission to access the **{target_type}** shift type.", 
                    ephemeral=True
                )
                return

        await interaction.response.defer()
        view = ShiftView(self.bot, interaction.user.id, shift_type.value if shift_type else None)
        embed = view.build_embed(interaction.user, interaction.guild)
        await interaction.followup.send(embed=embed, view=view)

    @group.command(name="admin", description="Manage shifts for user.")
    @app_commands.choices(shift_type=SHIFT_TYPE_CHOICES)
    @app_commands.rename(shift_type="shift-type")
    async def shift_admin(self, interaction: discord.Interaction, user: discord.Member, shift_type: app_commands.Choice[str] = None):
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
        view = ShiftAdminView(self.bot, user, shift_type.value if shift_type else None, admin_id=interaction.user.id)
        embed = view.build_embed(user, interaction.guild)
        await interaction.followup.send(embed=embed, view=view)

    @group.command(name="leaderboard", description="View the shift leaderboard.")
    @app_commands.choices(shift_type=SHIFT_TYPE_CHOICES)
    @app_commands.rename(shift_type="shift-type")
    async def shift_leaderboard(self, interaction: discord.Interaction, shift_type: app_commands.Choice[str] = None):
        await interaction.response.defer()
        target_type = shift_type.value if shift_type else None
        leaderboard_data = database.get_shift_leaderboard(target_type)
        
        type_name = f"{target_type} Shift Type" if target_type else "All Shift Types"
        view = LeaderboardView(self.bot, leaderboard_data, type_name, user_id=interaction.user.id)
        embed = view.build_embed()
        await interaction.followup.send(embed=embed, view=view)

    @group.command(name="active", description="Show all currently active shifts")
    async def shift_active(self, interaction: discord.Interaction):
        await interaction.response.defer()
        active_shifts = database.get_all_active_shifts()

        total_on_duty = len(active_shifts)
        embed = discord.Embed(
            title=f"Active Shifts — {total_on_duty}",
            color=0x2b2d31
        )
        embed.set_author(name="HDRP | HPD")

        if not active_shifts:
            embed.description = "No active shifts right now."
        else:
            grouped_shifts = {}
            for row in active_shifts:
                discord_id, start_time, paused_at, paused_total, s_type = row
                duration = get_effective_duration({
                    'start_time': start_time,
                    'paused_at': paused_at,
                    'paused_total': paused_total,
                })
                if s_type not in grouped_shifts:
                    grouped_shifts[s_type] = []
                grouped_shifts[s_type].append((discord_id, duration))

            lines = []
            for s_type, members in grouped_shifts.items():
                members.sort(key=lambda x: x[1], reverse=True)
                type_suffix = " Type" if "department" in s_type.lower() else " Shift Type"
                lines.append(f"**{s_type}{type_suffix}**")
                for i, (discord_id, duration) in enumerate(members):
                    duration_str = format_duration_words(duration)
                    lines.append(f"`{i + 1}.` <@{discord_id}> • {duration_str}")
                lines.append("")

            embed.description = "\n".join(lines).strip()

        await interaction.followup.send(embed=embed)

async def setup(bot):
    await bot.add_cog(ShiftsCog(bot))
