import discord
from discord import app_commands
from discord.ext import commands
import database
import time
import re

def parse_time_to_seconds(time_str: str) -> int:
    time_str = time_str.strip().lower()
    if time_str.isdigit():
        return int(time_str) * 3600
    
    match = re.match(r"^([\d.]+)\s*([a-zA-Z]+)$", time_str)
    if not match:
        raise ValueError("Use format like '30m', '5h', '2d'")
        
    val_str, unit = match.group(1), match.group(2)
    try:
        val = float(val_str)
    except ValueError:
        raise ValueError("Invalid number value")
        
    if unit in ('d', 't', 'tag', 'tage', 'day', 'days'):
        return int(val * 86400)
    elif unit in ('h', 'std', 'stunde', 'stunden', 'hour', 'hours'):
        return int(val * 3600)
    elif unit in ('m', 'min', 'minute', 'minuten', 'minutes'):
        return int(val * 60)
    elif unit in ('s', 'sek', 'sekunde', 'sekunden', 'second', 'seconds'):
        return int(val)
    else:
        raise ValueError(f"Unknown unit '{unit}'")

def get_member_rank(member, config):
    ranks = config.get("ranks", [])
    role_to_rank = {rank["role_id"]: rank for rank in ranks}
    
    highest_rank = None
    highest_index = -1
    for role in member.roles:
        if role.id in role_to_rank:
            idx = ranks.index(role_to_rank[role.id])
            if idx > highest_index:
                highest_index = idx
                highest_rank = role_to_rank[role.id]
    return highest_rank

KNOWN_TRAINING_NAMES = {
    1509900183528280125: "First Aid theory passed",
    1495377258628775998: "First Aid Training",
    1377027098983530506: "Foundational Theory passed",
    1326250168940761159: "Cordoning Off Training",
    1326249536657559592: "Storming & Negotiation Training",
    1326249568756695041: "Arrest Training",
    1377027249496260810: "Driving Theory passed",
    1170842061344362589: "Traffic Control Training",
    1170842061344362591: "Large-Scale Check Training",
    1170842061344362588: "Pursuit Training",
    1457347030509817898: "Traffic Cordoning Off Training",
    1457347399369490533: "Service Suitability",
    1457347375050915850: "Driving School",
}

REQUIRED_TRAINING_DEFAULTS = list(KNOWN_TRAINING_NAMES.values())

def get_member_missing_trainings(member: discord.Member, config: dict) -> list[str]:
    required = config.get("required_trainings", [])
    if not required:
        required = list(KNOWN_TRAINING_NAMES.keys())

    if all(isinstance(r, int) for r in required):
        guild_role_ids = {role.id for role in member.guild.roles}
        if not any(r in guild_role_ids for r in required):
            required = REQUIRED_TRAINING_DEFAULTS

    member_role_ids = {role.id for role in member.roles}
    member_role_names = [role.name.lower() for role in member.roles]
    missing = []

    for req in required:
        if isinstance(req, int):
            has_role = req in member_role_ids
            expected_name = KNOWN_TRAINING_NAMES.get(req)

            if not has_role and (req == 1326249536657559592 or (expected_name and "storming" in expected_name.lower())):
                has_role = any("storming" in rn or "negotiation" in rn for rn in member_role_names)
            elif not has_role and expected_name:
                has_role = any(expected_name.lower() == rn or expected_name.lower() in rn for rn in member_role_names)

            if not has_role:
                guild_role = member.guild.get_role(req)
                if req == 1326249536657559592:
                    display_name = "Storming & Negotiation Training"
                elif guild_role:
                    display_name = guild_role.name
                else:
                    display_name = expected_name or f"Role ID {req}"
                missing.append(display_name)
        else:
            req_name = str(req).strip()
            req_lower = req_name.lower()

            if "storming" in req_lower or "negotiation" in req_lower:
                has_training = any("storming" in rn or "negotiation" in rn for rn in member_role_names)
                display_name = "Storming & Negotiation Training"
            else:
                has_training = any(req_lower == rn or req_lower in rn for rn in member_role_names)
                display_name = req_name

            if not has_training:
                guild_role = discord.utils.find(
                    lambda r: req_lower == r.name.lower() or req_lower in r.name.lower(),
                    member.guild.roles
                )
                missing.append(guild_role.name if guild_role else display_name)

    return missing

def has_all_trainings(member, config):
    return len(get_member_missing_trainings(member, config)) == 0

async def find_last_bot_message_for_user(channel, user_id):
    try:
        async for message in channel.history(limit=200):
            if message.author.id == channel.guild.me.id:
                if str(user_id) in message.content:
                    return message.jump_url
    except Exception as e:
        print(f"Error scanning channel history: {e}")
    return "N/A"

def chunk_lines(lines: list[str], max_chars: int = 1000) -> list[str]:
    chunks = []
    current_chunk = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1
        if current_len + line_len > max_chars:
            if current_chunk:
                chunks.append("\n".join(current_chunk))
            current_chunk = [line]
            current_len = line_len
        else:
            current_chunk.append(line)
            current_len += line_len
    if current_chunk:
        chunks.append("\n".join(current_chunk))
    return chunks

def build_paginated_embeds(title: str, fields_data: list, color: int = 0x2b2d31, footer_text: str = None) -> list[discord.Embed]:
    embeds = []
    expanded_fields = []
    for name, lines, inline in fields_data:
        chunks = chunk_lines(lines)
        if not chunks:
            expanded_fields.append((name, "No members in this category.", inline))
        elif len(chunks) == 1:
            expanded_fields.append((name, chunks[0], inline))
        else:
            for idx, chunk in enumerate(chunks, 1):
                expanded_fields.append((f"{name} ({idx}/{len(chunks)})", chunk, inline))
            
    current_embed = discord.Embed(title=title, color=color)
    if footer_text:
        current_embed.set_footer(text=footer_text)
    current_embed_len = len(title) + (len(footer_text) if footer_text else 0)
    
    for name, value, inline in expanded_fields:
        field_len = len(name) + len(value)
        if current_embed_len + field_len > 5500 or len(current_embed.fields) >= 20:
            embeds.append(current_embed)
            current_embed = discord.Embed(title=f"{title} (cont.)", color=color)
            if footer_text:
                current_embed.set_footer(text=footer_text)
            current_embed_len = len(title) + 7 + (len(footer_text) if footer_text else 0)
            
        current_embed.add_field(name=name, value=value, inline=inline)
        current_embed_len += field_len
        
    if current_embed.fields:
        embeds.append(current_embed)
    elif not embeds:
        embeds.append(current_embed)
        
    return embeds

class ReportView(discord.ui.View):
    def __init__(self, bot, promotions, streak_increments, streak_resets, warning_updates, kick_warnings, admin_id: int = None):
        super().__init__(timeout=None)
        self.bot = bot
        self.promotions = promotions
        self.streak_increments = streak_increments
        self.streak_resets = streak_resets
        self.warning_updates = warning_updates
        self.kick_warnings = kick_warnings
        self.admin_id = admin_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.admin_id and interaction.user.id != self.admin_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Continue", style=discord.ButtonStyle.primary, custom_id="report_continue_btn")
    async def continue_report(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You do not have permission to use this button.", ephemeral=True)
            return

        button.disabled = True
        await interaction.response.edit_message(view=self)

        fields_data = []

        promotions_lines = [p['entry_str'] for p in self.promotions]
        fields_data.append(("Promotions to Confirm", promotions_lines, False))

        streak_increments_lines = [s['entry_str'] for s in self.streak_increments]
        fields_data.append(("Streaks to Increment", streak_increments_lines, False))

        streak_resets_lines = []
        for r in self.streak_resets:
            member = interaction.guild.get_member(r['user_id'])
            mention = member.mention if member else f"<@{r['user_id']}>"
            streak_resets_lines.append(f"{mention} — Streak: {r['old_streak']} ➔ **0**")
        fields_data.append(("Streaks to Reset", streak_resets_lines, False))

        warning_lines = []
        for w in self.warning_updates:
            if w['new_warnings'] != w['old_warnings']:
                member = interaction.guild.get_member(w['user_id'])
                mention = member.mention if member else f"<@{w['user_id']}>"
                if w['new_warnings'] > w['old_warnings']:
                    warning_lines.append(f"<:HPD_ERROR:1518240593052958862> {mention} — Inactivity Warning: **{w['old_warnings']} ➔ {w['new_warnings']}**")
                else:
                    warning_lines.append(f"<:HPD_SUCCESS:1518241307145797732> {mention} — Inactivity Warning: **{w['old_warnings']} ➔ {w['new_warnings']}** (Active 2 weeks in a row)")
        fields_data.append(("Warning Role Updates", warning_lines, False))

        if self.kick_warnings:
            kick_lines = [k['entry_str'] for k in self.kick_warnings]
            fields_data.append(("Reached Warning 3", kick_lines, False))

        confirm_embeds = build_paginated_embeds("Uprank Confirmation Preview", fields_data, color=discord.Color.blue())
        for e in confirm_embeds:
            e.description = "Please confirm the above changes."

        confirm_view = ConfirmLogView(self.bot, self.promotions, self.streak_increments, self.streak_resets, self.warning_updates, self.kick_warnings, admin_id=self.admin_id)
        
        for idx, embed in enumerate(confirm_embeds):
            if idx == len(confirm_embeds) - 1:
                await interaction.channel.send(embed=embed, view=confirm_view)
            else:
                await interaction.channel.send(embed=embed)

class ConfirmLogView(discord.ui.View):
    def __init__(self, bot, promotions, streak_increments, streak_resets, warning_updates, kick_warnings, admin_id: int = None):
        super().__init__(timeout=None)
        self.bot = bot
        self.promotions = promotions
        self.streak_increments = streak_increments
        self.streak_resets = streak_resets
        self.warning_updates = warning_updates
        self.kick_warnings = kick_warnings
        self.admin_id = admin_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.admin_id and interaction.user.id != self.admin_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm Log", style=discord.ButtonStyle.green, custom_id="confirm_log_btn")
    async def confirm_log(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You do not have permission to confirm the log.", ephemeral=True)
            return

        await interaction.response.defer()

        log_channel_id = self.bot.config.get("promotion_log_channel_id")
        log_channel = interaction.guild.get_channel(log_channel_id) if log_channel_id else None
        
        rank_req_channel_id = self.bot.config.get("rank_request_channel_id")
        rank_req_channel = interaction.guild.get_channel(rank_req_channel_id) if rank_req_channel_id else None

        for promo in self.promotions:
            user_id = promo['user_id']
            old_role_id = promo['old_role_id']
            old_rank_name = promo['old_rank_name']
            new_role_id = promo['new_role_id']
            new_rank_name = promo['new_rank_name']
            
            member = interaction.guild.get_member(user_id)
            if not member:
                try:
                    member = await interaction.guild.fetch_member(user_id)
                except discord.HTTPException:
                    member = None
            
            database.set_streak(user_id, 0)
            
            if member:
                try:
                    if old_role_id:
                        old_role = interaction.guild.get_role(old_role_id)
                        if old_role and old_role in member.roles:
                            await member.remove_roles(old_role, reason="Uprank promotion")
                    
                    new_role = interaction.guild.get_role(new_role_id)
                    if new_role:
                        await member.add_roles(new_role, reason="Uprank promotion")
                except discord.HTTPException as e:
                    print(f"Error updating roles for user {user_id}: {e}")
                    
            if log_channel:
                embed = discord.Embed(
                    title="HPD Promotion",
                    description=f"**Name:** {member.mention if member else f'<@{user_id}>'}\n**New Rank:** {new_rank_name}\n**Reason:** Has met the requirements.",
                    color=discord.Color.gold()
                )
                await log_channel.send(embed=embed)
                
            if rank_req_channel:
                last_uprank_url = await find_last_bot_message_for_user(rank_req_channel, user_id)
                msg_content = (
                    f"Name: <@{user_id}>\n"
                    f"Rank (Old --> New): {old_rank_name} -> {new_rank_name}\n"
                    f"Reason: User meets the requirements.\n"
                    f"Last Uprank: {last_uprank_url}"
                )
                await rank_req_channel.send(content=msg_content)
                
        for inc in self.streak_increments:
            user_id = inc['user_id']
            streak_after = inc['streak_after']
            
            member = interaction.guild.get_member(user_id)
            if not member:
                try:
                    member = await interaction.guild.fetch_member(user_id)
                except discord.HTTPException:
                    member = None
                    
            database.set_streak(user_id, streak_after)
            
            if log_channel:
                embed = discord.Embed(
                    title="HPD Shift Streak Update",
                    description=f"**Name:** {member.mention if member else f'<@{user_id}>'}\n**New Streak:** {streak_after}\n**Reason:** Completed weekly shift requirements.",
                    color=discord.Color.blue()
                )
                await log_channel.send(embed=embed)

        for reset in self.streak_resets:
            database.set_streak(reset['user_id'], 0)

        for w in self.warning_updates:
            user_id = w['user_id']
            new_warnings = w['new_warnings']
            old_warnings = w['old_warnings']
            new_consecutive = w['new_consecutive']
            add_role_id = w['add_role_id']
            remove_role_ids = w['remove_role_ids']
            
            database.set_inactivity_warnings(user_id, new_warnings)
            database.set_consecutive_active_weeks(user_id, new_consecutive)
            
            member = interaction.guild.get_member(user_id)
            if not member:
                try:
                    member = await interaction.guild.fetch_member(user_id)
                except discord.HTTPException:
                    member = None
                    
            if member:
                roles_to_remove = []
                for r_id in remove_role_ids:
                    role = interaction.guild.get_role(r_id)
                    if role and role in member.roles:
                        roles_to_remove.append(role)
                if roles_to_remove:
                    try:
                        await member.remove_roles(*roles_to_remove, reason="Inactivity warnings update")
                    except discord.HTTPException as e:
                        print(f"Error removing warning roles for {user_id}: {e}")
                
                if add_role_id:
                    role_to_add = interaction.guild.get_role(add_role_id)
                    if role_to_add and role_to_add not in member.roles:
                        try:
                            await member.add_roles(role_to_add, reason="Inactivity warnings update")
                        except discord.HTTPException as e:
                            print(f"Error adding warning role for {user_id}: {e}")

                if new_warnings > old_warnings:
                    user_settings = database.get_user_settings(user_id)
                    notify_inactive_dm = user_settings[0] if user_settings else 0
                    if notify_inactive_dm:
                        try:
                            if new_warnings >= 3:
                                dm_text = (
                                    f"<:HPD_WARNING_STAGE2:1518259060431126578> **HPD Inactivity Warning — Warning {new_warnings}**\n\n"
                                    f"You didn't meet our weekly activity quato "
                                    f"which is why you therefore now have **{new_warnings} Inactivity Warnings**.\n\n"
                                    f"<:HPD_WARNING_STAGE1:1518259020077469796> You have reached the maximum amount of inactivity warnings. "
                                )
                            else:
                                dm_text = (
                                    f"<:HPD_WARNING_STAGE1:1518259020077469796> **HPD Inactivity Warning — Warning {new_warnings}/2**\n\n"
                                    f"You didn't meet our weekly activity quato "
                                    f"which is why you therefore now have **{new_warnings} Inactivity Warnings**.\n\n"
                                    f"Please make sure that you are active next week to avoid another warning.\n\n"
                                    f"_You can disable DM notifications via </my profile:1509584295671631942>._"
                                )
                            await member.send(dm_text)
                        except discord.Forbidden:
                            pass

            database.set_consecutive_active_weeks(user_id, 0)
                
        database.clear_all_shifts()
        
        button.disabled = True
        await interaction.edit_original_response(content="<:HPD_SUCCESS:1518241307145797732> Log confirmed! Streaks and ranks updated, inactivity warnings applied, and shifts cleared.", view=self)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.red, custom_id="cancel_log_btn")
    async def cancel_log(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You do not have permission to cancel the log.", ephemeral=True)
            return

        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

        await interaction.response.edit_message(content="<:HPD_ERROR:1518240593052958862> Uprank confirmation was cancelled.", embeds=[], view=self)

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

SHIFT_TYPE_CHOICES = [
    app_commands.Choice(name="Hamburg Police Department", value="Hamburg Police Department"),
    app_commands.Choice(name="SEK", value="SEK"),
    app_commands.Choice(name="KRIPO", value="KRIPO"),
    app_commands.Choice(name="Instructor", value="Instructor"),
    app_commands.Choice(name="Personenschutz", value="Personenschutz")
]

class ProfileSettingsSelect(discord.ui.Select):
    def __init__(self, notify_inactive_dm: int, hide_age_group: int):
        options = [
            discord.SelectOption(
                label=f"DM Notification: {'Enabled' if notify_inactive_dm else 'Disabled'}",
                description="Receive a DM when you've been inactive for a week.",
                value="toggle_dm",
                emoji="<:HPD_SUCCESS:1518241307145797732>" if notify_inactive_dm else "<:HPD_ERROR:1518240593052958862>"
            ),
            discord.SelectOption(
                label=f"Hide Age Group: {'Enabled' if hide_age_group else 'Disabled'}",
                description="Hide your age group. You can apply for an age group using /verify-age",
                value="toggle_age",
                emoji="<:HPD_ERROR:1518240593052958862>" if not hide_age_group else "<:HPD_SUCCESS:1518241307145797732>"
            )
        ]
        super().__init__(
            placeholder="Settings...",
            options=options,
            custom_id="profile_settings_select",
            min_values=1,
            max_values=1
        )

    async def callback(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        settings = database.get_user_settings(user_id)
        notify_inactive_dm, hide_age_group, saved_age_group_role_id = settings
        
        selected_value = self.values[0]
        
        if selected_value == "toggle_dm":
            notify_inactive_dm = 1 - notify_inactive_dm
            database.update_user_settings(user_id, notify_inactive_dm, hide_age_group, saved_age_group_role_id)
            await interaction.response.send_message(
                f"<:HPD_SUCCESS:1518241307145797732> DM notifications for inactivity were **{'enabled' if notify_inactive_dm else 'disabled'}**.",
                ephemeral=True
            )
        elif selected_value == "toggle_age":
            config = self.view.bot.config
            role_13_17_id = config["roles"]["age_13_17"]
            role_18_plus_id = config["roles"]["age_18_plus"]
            
            member = interaction.user
            has_13_17 = any(role.id == role_13_17_id for role in member.roles)
            has_18_plus = any(role.id == role_18_plus_id for role in member.roles)
            
            if hide_age_group == 0:
                role_to_hide = None
                role_id_to_hide = None
                if has_18_plus:
                    role_to_hide = interaction.guild.get_role(role_18_plus_id)
                    role_id_to_hide = role_18_plus_id
                elif has_13_17:
                    role_to_hide = interaction.guild.get_role(role_13_17_id)
                    role_id_to_hide = role_13_17_id
                
                if not role_to_hide:
                    if saved_age_group_role_id:
                        hide_age_group = 1
                        database.update_user_settings(user_id, notify_inactive_dm, hide_age_group, saved_age_group_role_id)
                        await interaction.response.send_message(
                            "<:HPD_SUCCESS:1518241307145797732> Hide-Age Group has been **disabled**.",
                            ephemeral=True
                        )
                    else:
                        await interaction.response.send_message(
                            "<:HPD_ERROR:1518240593052958862> You do not have any age group roles to disable.",
                            ephemeral=True
                        )
                        return
                else:
                    try:
                        await member.remove_roles(role_to_hide, reason="Age Group hidden via profile menu")
                        hide_age_group = 1
                        database.update_user_settings(user_id, notify_inactive_dm, hide_age_group, role_id_to_hide)
                        await interaction.response.send_message(
                            f"<:HPD_SUCCESS:1518241307145797732> Your age group role **{role_to_hide.name}** has been **hidden**. You keep your benefits.",
                            ephemeral=True
                        )
                    except discord.HTTPException as e:
                        await interaction.response.send_message(
                            f"<:HPD_ERROR:1518240593052958862> Error removing role: {e}",
                            ephemeral=True
                        )
                        return
            else:
                hide_age_group = 0
                if saved_age_group_role_id:
                    role_to_restore = interaction.guild.get_role(saved_age_group_role_id)
                    if role_to_restore:
                        try:
                            await member.add_roles(role_to_restore, reason="Age Group unhidden via profile menu")
                            await interaction.response.send_message(
                                f"<:HPD_SUCCESS:1518241307145797732> Your age group role **{role_to_restore.name}** has been **restored**.",
                                ephemeral=True
                            )
                        except discord.HTTPException as e:
                            await interaction.response.send_message(
                                f"<:HPD_ERROR:1518240593052958862> Error adding role: {e}",
                                ephemeral=True
                            )
                    else:
                        await interaction.response.send_message(
                            "<:HPD_WARNING_STAGE1:1518259020077469796> AGE GROUP ERROR 9812",
                            ephemeral=True
                        )
                else:
                    await interaction.response.send_message(
                        "<:HPD_SUCCESS:1518241307145797732> Hide-Age Group has been **disabled**.",
                        ephemeral=True
                    )
                database.update_user_settings(user_id, notify_inactive_dm, hide_age_group, saved_age_group_role_id)
                
        self.view.update_select_menu(notify_inactive_dm, hide_age_group)
        new_embed = self.view.build_embed(interaction.user)
        try:
            await interaction.message.edit(embed=new_embed, view=self.view)
        except Exception as e:
            print(f"Error editing profile message: {e}")

class ProfileView(discord.ui.View):
    def __init__(self, bot, user_id: int):
        super().__init__(timeout=300)
        self.bot = bot
        self.user_id = user_id
        
        notify_inactive_dm, hide_age_group, _ = database.get_user_settings(user_id)
        self.update_select_menu(notify_inactive_dm, hide_age_group)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True
        
    def update_select_menu(self, notify_inactive_dm: int, hide_age_group: int):
        for item in self.children.copy():
            if isinstance(item, ProfileSettingsSelect):
                self.remove_item(item)
        self.add_item(ProfileSettingsSelect(notify_inactive_dm, hide_age_group))

    def build_embed(self, member: discord.Member) -> discord.Embed:
        user_data = database.get_user(member.id)
        current_streak = user_data[0] if user_data else 0
        current_rank = get_member_rank(member, self.bot.config)
        
        embed = discord.Embed(
            title=f"{member.display_name}'s profile",
            color=0x2b2d31
        )
        embed.set_author(name=f"@{member.name}", icon_url=member.display_avatar.url)
        
        if not current_rank:
            embed.description = (
                "<:HPD_ERROR:1518240593052958862> **You do not currently hold any intermediate or upper intermediate rank role.**\n\n"
                "Please make sure you have passed the police application and have been assigned the **Polizeimeister Anwärter:in** role."
            )
            return embed
            
        next_role_id = current_rank.get("next_role_id")
        streak_required = current_rank.get("streak_required")
        
        if not next_role_id or streak_required is None:
            status_text = "**Congratulations! You are at the maximum rank, great work! :D**"
            lines = [
                status_text,
                "",
                f"**User:** {member.mention}",
                f"**User-ID:** `{member.id}`",
                f"**Current Rank:** <@&{current_rank['role_id']}>",
                f"**Next possible Rank:** None",
                f"**Your streak:** {current_streak}",
                "",
                "**Requirements Checklist**",
                "✅ Active Week Streak: Max Rank",
                "ℹ️ Required Trainings: Passed all"
            ]
            embed.description = "\n".join(lines)
            return embed

        requirements_met = True
        checklist_lines = []
        
        if current_streak >= streak_required:
            checklist_lines.append(f"✅ Active Week Streak: {current_streak}/{streak_required} (Met)")
        else:
            requirements_met = False
            weeks_left = streak_required - current_streak
            checklist_lines.append(f"❌ Active Week Streak: {current_streak}/{streak_required} (Needs {weeks_left} more weeks)")
            
        if current_rank.get("requires_trainings"):
            missing_roles = get_member_missing_trainings(member, self.bot.config)

            if not missing_roles:
                checklist_lines.append("✅ Required Trainings: Passed all")
            else:
                requirements_met = False
                checklist_lines.append("❌ Required Trainings: Missing the following:")
                for missing in missing_roles:
                    checklist_lines.append(f"  • {missing}")
        else:
            checklist_lines.append("ℹ️ Required Trainings: None required for this promotion")
            
        status_text = "You meet all requirements for promotion!" if requirements_met else "You do not yet meet all requirements for the next uprank."
        
        lines = [
            status_text,
            "",
            f"**User:** {member.mention}",
            f"**User-ID:** `{member.id}`",
            f"**Current Rank:** <@&{current_rank['role_id']}>",
            f"**Next possible Rank:** <@&{next_role_id}>",
            f"**Your streak:** {current_streak}",
            "",
            "**Requirements Checklist**",
        ] + checklist_lines
        
        embed.description = "\n".join(lines)
        return embed

class SetStreakModal(discord.ui.Modal, title="Streak setzen"):
    streak_input = discord.ui.TextInput(
        label="Neuer Streak-Wert",
        placeholder="z. B. 3",
        min_length=1,
        max_length=4,
        required=True
    )

    def __init__(self, bot, target_user: discord.Member, view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.parent_view = view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            new_streak = int(self.streak_input.value)
            if new_streak < 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Please enter a valid positive number.", ephemeral=True)
            return

        database.set_streak(self.target_user.id, new_streak)
        await interaction.response.edit_message(embed=self.parent_view.build_embed(self.target_user), view=self.parent_view)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> {self.target_user.mention}'s streak has been set to **{new_streak}**.",
            ephemeral=True
        )


class SetWarningsModal(discord.ui.Modal, title="Set Inactivity Warnings"):
    warnings_input = discord.ui.TextInput(
        label="New number of warnings (0 / 1 / 2 / 3)",
        placeholder="e.g. 1",
        min_length=1,
        max_length=1,
        required=True
    )

    def __init__(self, bot, target_user: discord.Member, view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.parent_view = view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            new_warnings = int(self.warnings_input.value)
            if new_warnings not in (0, 1, 2, 3):
                raise ValueError
        except ValueError:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Please enter 0, 1, 2, or 3.", ephemeral=True)
            return

        roles_cfg = self.bot.config.get("roles", {})
        role_warn_1_id = roles_cfg.get("inactivity_warning_1")
        role_warn_2_id = roles_cfg.get("inactivity_warning_2")

        database.set_inactivity_warnings(self.target_user.id, new_warnings)

        try:
            roles_to_remove = []
            for r_id in [role_warn_1_id, role_warn_2_id]:
                if r_id:
                    role = interaction.guild.get_role(r_id)
                    if role and role in self.target_user.roles:
                        roles_to_remove.append(role)
            if roles_to_remove:
                await self.target_user.remove_roles(*roles_to_remove, reason=f"Admin panel: warnings set to {new_warnings}")

            if new_warnings == 1 and role_warn_1_id:
                role = interaction.guild.get_role(role_warn_1_id)
                if role:
                    await self.target_user.add_roles(role, reason="Admin panel: warning 1 assigned")
            elif new_warnings >= 2 and role_warn_2_id:
                role = interaction.guild.get_role(role_warn_2_id)
                if role:
                    await self.target_user.add_roles(role, reason="Admin panel: warning 2+ assigned")
        except discord.HTTPException as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> DB saved, but role error: {e}", ephemeral=True)
            return

        await interaction.response.edit_message(embed=self.parent_view.build_embed(self.target_user), view=self.parent_view)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> Inactivity warnings of {self.target_user.mention} have been set to **{new_warnings}**.",
            ephemeral=True
        )


class SetConsecutiveWeeksModal(discord.ui.Modal, title="Set Consecutive Active Weeks"):
    weeks_input = discord.ui.TextInput(
        label="Consecutive Active Weeks",
        placeholder="e.g. 1",
        min_length=1,
        max_length=2,
        required=True
    )

    def __init__(self, bot, target_user: discord.Member, view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.parent_view = view

    async def on_submit(self, interaction: discord.Interaction):
        try:
            new_weeks = int(self.weeks_input.value)
            if new_weeks < 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Please enter a valid non-negative number.", ephemeral=True)
            return

        database.set_consecutive_active_weeks(self.target_user.id, new_weeks)
        await interaction.response.edit_message(embed=self.parent_view.build_embed(self.target_user), view=self.parent_view)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> {self.target_user.mention}'s consecutive active weeks have been set to **{new_weeks}**.",
            ephemeral=True
        )


class SetLoaModal(discord.ui.Modal, title="Set LOA"):
    duration_input = discord.ui.TextInput(
        label="Duration (e.g. 7d, 2h, 30m) or 0 to remove",
        placeholder="e.g. 7d",
        min_length=1,
        max_length=10,
        required=True
    )
    reason_input = discord.ui.TextInput(
        label="Reason (optional)",
        placeholder="e.g. vacation",
        required=False,
        max_length=200
    )

    def __init__(self, bot, target_user: discord.Member, view):
        super().__init__()
        self.bot = bot
        self.target_user = target_user
        self.parent_view = view

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.duration_input.value.strip()

        if raw in ("0", "off", "remove", "entfernen"):
            active_loa = database.get_active_loa(self.target_user.id)
            if active_loa:
                database.update_loa_request_status(active_loa['id'], 'ended')
                database.update_loa_until(active_loa['id'], int(time.time()))
            database.set_loa(self.target_user.id, 0)
            on_loa_role_id = self.bot.config.get("roles", {}).get("on_loa")
            if on_loa_role_id:
                role = interaction.guild.get_role(on_loa_role_id)
                if role and role in self.target_user.roles:
                    try:
                        await self.target_user.remove_roles(role, reason="Admin panel: LOA removed")
                    except discord.HTTPException:
                        pass
            await interaction.response.edit_message(embed=self.parent_view.build_embed(self.target_user), view=self.parent_view)
            await interaction.followup.send(f"<:HPD_SUCCESS:1518241307145797732> LOA for {self.target_user.mention} has been removed.", ephemeral=True)
            return

        try:
            duration_seconds = parse_time_to_seconds(raw)
        except ValueError as e:
            await interaction.response.send_message(f"<:HPD_ERROR:1518240593052958862> Invalid time format: {e}", ephemeral=True)
            return

        loa_until = int(time.time()) + duration_seconds
        database.set_loa(self.target_user.id, loa_until)

        reason = self.reason_input.value or "Set manually via Admin-Panel"
        database.create_approved_loa_request(
            self.target_user.id, reason, duration_seconds // 86400, loa_until
        )

        on_loa_role_id = self.bot.config.get("roles", {}).get("on_loa")
        if on_loa_role_id:
            role = interaction.guild.get_role(on_loa_role_id)
            if role and role not in self.target_user.roles:
                try:
                    await self.target_user.add_roles(role, reason="Admin panel: LOA set")
                except discord.HTTPException:
                    pass

        await interaction.response.edit_message(embed=self.parent_view.build_embed(self.target_user), view=self.parent_view)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> LOA for {self.target_user.mention} set until <t:{loa_until}:F>.",
            ephemeral=True
        )


class UpranksAdminView(discord.ui.View):
    def __init__(self, bot, target_user: discord.Member, admin_id: int = None):
        super().__init__(timeout=300)
        self.bot = bot
        self.target_user = target_user
        self.admin_id = admin_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.admin_id and interaction.user.id != self.admin_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    def has_admin_permissions(self, user: discord.Member) -> bool:
        if user.guild_permissions.administrator:
            return True
        roles_cfg = self.bot.config.get("roles", {})
        presidency_id = roles_cfg.get("presidency")
        direktorat_id = roles_cfg.get("direktorat", 1401580675378708550)
        user_role_ids = {role.id for role in user.roles}
        if (presidency_id and presidency_id in user_role_ids) or (direktorat_id in user_role_ids or 1401580675378708550 in user_role_ids):
            return True
        return False

    def build_embed(self, member: discord.Member) -> discord.Embed:
        user_data = database.get_user(member.id)
        if user_data:
            streak, loa_until, last_uprank, consecutive_active_weeks, inactivity_warnings = user_data
        else:
            streak, loa_until, last_uprank, consecutive_active_weeks, inactivity_warnings = 0, 0, 0, 0, 0

        current_rank = get_member_rank(member, self.bot.config)
        config = self.bot.config

        next_role_id = current_rank.get("next_role_id") if current_rank else None
        streak_required = current_rank.get("streak_required") if current_rank else None

        if streak_required:
            filled = min(streak, streak_required)
            bar_filled = "█" * filled + "░" * (streak_required - filled)
            streak_display = f"`{bar_filled}` {streak}/{streak_required}"
        else:
            streak_display = f"{streak}"

        now = int(time.time())
        if loa_until and loa_until > now:
            loa_display = f"Active until <t:{loa_until}:R>"
        else:
            loa_display = "None"

        warn_display = f"{inactivity_warnings} warnings"

        if current_rank and current_rank.get("requires_trainings"):
            missing_roles = get_member_missing_trainings(member, config)
            if not missing_roles:
                training_display = "Passed all"
            else:
                training_display = "Missing the following:\n" + "\n".join(f"  • {m}" for m in missing_roles)
        else:
            training_display = "None required for this promotion"

        lines = [
            "Manage this user's uprank data and settings.",
            "",
            f"**User:** {member.mention}",
            f"**User-ID:** `{member.id}`",
            f"**Current Rank:** <@&{current_rank['role_id']}>" if current_rank else "**Current Rank:** None",
            f"**Next possible Rank:** <@&{next_role_id}>" if next_role_id else "**Next possible Rank:** None",
            f"**Streak:** {streak_display}",
            f"**Inactivity Warnings:** {warn_display}",
            f"**Consecutive Active Weeks:** {consecutive_active_weeks}",
            f"**LOA Status:** {loa_display}",
            f"**Trainings:** {training_display}"
        ]

        embed = discord.Embed(
            title=f"Admin Panel — {member.display_name}",
            color=0x2b2d31,
            description="\n".join(lines)
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        return embed

    @discord.ui.button(label="Set streak", style=discord.ButtonStyle.primary, row=0)
    async def set_streak_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return
        await interaction.response.send_modal(SetStreakModal(self.bot, self.target_user, self))

    @discord.ui.button(label="Set Inactivity Warnings", style=discord.ButtonStyle.danger, row=0)
    async def set_warnings_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return
        await interaction.response.send_modal(SetWarningsModal(self.bot, self.target_user, self))

    @discord.ui.button(label="Set Consecutive Weeks", style=discord.ButtonStyle.primary, row=0)
    async def set_consecutive_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return
        await interaction.response.send_modal(SetConsecutiveWeeksModal(self.bot, self.target_user, self))

    @discord.ui.button(label="Force Promote", style=discord.ButtonStyle.green, row=1)
    async def force_promote_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        member = self.target_user
        current_rank = get_member_rank(member, self.bot.config)

        if not current_rank:
            await interaction.followup.send("<:HPD_ERROR:1518240593052958862> No known rank found.", ephemeral=True)
            return

        next_role_id = current_rank.get("next_role_id")
        if not next_role_id:
            await interaction.followup.send("<:HPD_ERROR:1518240593052958862> Member is already in the highest rank.", ephemeral=True)
            return

        ranks = self.bot.config.get("ranks", [])
        next_rank_obj = next((r for r in ranks if r["role_id"] == next_role_id), None)
        if not next_rank_obj:
            await interaction.followup.send("<:HPD_ERROR:1518240593052958862> Next rank configuration not found.", ephemeral=True)
            return

        try:
            old_role = interaction.guild.get_role(current_rank["role_id"])
            new_role = interaction.guild.get_role(next_role_id)
            if old_role and old_role in member.roles:
                await member.remove_roles(old_role, reason=f"Admin force-promote by {interaction.user}")
            if new_role:
                await member.add_roles(new_role, reason=f"Admin force-promote by {interaction.user}")
        except discord.HTTPException as e:
            await interaction.followup.send(f"❌ Role Error: {e}", ephemeral=True)
            return

        database.set_streak(member.id, 0)

        log_channel_id = self.bot.config.get("promotion_log_channel_id")
        log_channel = interaction.guild.get_channel(log_channel_id) if log_channel_id else None
        if log_channel:
            log_embed = discord.Embed(
                title="HPD Promotion (Manual)",
                description=(
                    f"**Name:** {member.mention}\n"
                    f"**New Rank:** {next_rank_obj['name']}\n"
                    f"**Reason:** Manually promoted by {interaction.user.mention}."
                ),
                color=discord.Color.gold()
            )
            await log_channel.send(embed=log_embed)

        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> {member.mention} has been promoted to **{next_rank_obj['name']}**.",
            ephemeral=True
        )
        await interaction.edit_original_response(embed=self.build_embed(member), view=self)

    @discord.ui.button(label="Reset streak", style=discord.ButtonStyle.secondary, row=1)
    async def reset_streak_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return

        database.set_streak(self.target_user.id, 0)
        await interaction.response.edit_message(embed=self.build_embed(self.target_user), view=self)
        await interaction.followup.send(
            f"<:HPD_SUCCESS:1518241307145797732> Streak of {self.target_user.mention} has been reset to **0**.",
            ephemeral=True
        )

    @discord.ui.button(label="Refresh", style=discord.ButtonStyle.secondary, row=1)
    async def refresh_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(embed=self.build_embed(self.target_user), view=self)

    @discord.ui.select(
        placeholder="Set Age Group...",
        custom_id="admin_set_age_group_select",
        options=[
            discord.SelectOption(label="13-17", value="13_17", description="Manually assign 13-17 age group"),
            discord.SelectOption(label="18+", value="18_plus", description="Manually assign 18+ age group"),
            discord.SelectOption(label="Remove Age Group", value="remove", description="Remove age group roles")
        ],
        row=2
    )
    async def set_age_group_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        if not self.has_admin_permissions(interaction.user):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> No access.", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        val = select.values[0]

        guild = interaction.guild
        roles_cfg = self.bot.config.get("roles", {})
        role_13_17_id = roles_cfg.get("age_13_17")
        role_18_plus_id = roles_cfg.get("age_18_plus")

        role_13_17 = guild.get_role(role_13_17_id) if role_13_17_id else None
        role_18_plus = guild.get_role(role_18_plus_id) if role_18_plus_id else None

        settings = database.get_user_settings(self.target_user.id)
        notify_inactive_dm, hide_age_group, saved_age_group_role_id = settings

        try:
            if val == "13_17":
                roles_to_remove = []
                if role_18_plus and role_18_plus in self.target_user.roles:
                    roles_to_remove.append(role_18_plus)
                if roles_to_remove:
                    await self.target_user.remove_roles(*roles_to_remove, reason=f"Admin {interaction.user} manually set age group to 13-17")
                if role_13_17:
                    await self.target_user.add_roles(role_13_17, reason=f"Admin {interaction.user} manually set age group to 13-17")

                database.update_user_settings(self.target_user.id, notify_inactive_dm, 0, role_13_17_id)
                database.set_age_verification_done(self.target_user.id, 1)
                msg = f"<:HPD_SUCCESS:1518241307145797732> Manually set {self.target_user.mention}'s age group to **13-17**."
            elif val == "18_plus":
                roles_to_remove = []
                if role_13_17 and role_13_17 in self.target_user.roles:
                    roles_to_remove.append(role_13_17)
                if roles_to_remove:
                    await self.target_user.remove_roles(*roles_to_remove, reason=f"Admin {interaction.user} manually set age group to 18+")
                if role_18_plus:
                    await self.target_user.add_roles(role_18_plus, reason=f"Admin {interaction.user} manually set age group to 18+")

                database.update_user_settings(self.target_user.id, notify_inactive_dm, 0, role_18_plus_id)
                database.set_age_verification_done(self.target_user.id, 1)
                msg = f"<:HPD_SUCCESS:1518241307145797732> Manually set {self.target_user.mention}'s age group to **18+**."
            else:
                roles_to_remove = []
                if role_13_17 and role_13_17 in self.target_user.roles:
                    roles_to_remove.append(role_13_17)
                if role_18_plus and role_18_plus in self.target_user.roles:
                    roles_to_remove.append(role_18_plus)
                if roles_to_remove:
                    await self.target_user.remove_roles(*roles_to_remove, reason=f"Admin {interaction.user} manually removed age group")

                database.update_user_settings(self.target_user.id, notify_inactive_dm, 0, None)
                database.set_age_verification_done(self.target_user.id, 0)
                msg = f"<:HPD_SUCCESS:1518241307145797732> Removed age group roles and reset verification for {self.target_user.mention}."

        except discord.HTTPException as e:
            await interaction.followup.send(f"<:HPD_ERROR:1518240593052958862> Error updating roles: {e}", ephemeral=True)
            return

        await interaction.message.edit(embed=self.build_embed(self.target_user), view=self)
        await interaction.followup.send(msg, ephemeral=True)


class AgeVerifyConfirmView(discord.ui.View):
    def __init__(self, bot, robloxname: str, age_group: str, proof_url: str, user_id: int = None):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.robloxname = robloxname
        self.age_group = age_group
        self.proof_url = proof_url

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.user_id and interaction.user.id != self.user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> This panel is not yours.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.green)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if database.is_age_verified(interaction.user.id):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You have already verified your age. Open a ticket to manually change your age group.", ephemeral=True)
            return

        await interaction.response.defer()

        database.set_age_verification_done(interaction.user.id, 1)

        embed = discord.Embed(
            title="Confirmed!",
            description="You successfully confirmed your answers. Please wait for a President to review your age verification request!",
            color=discord.Color.green()
        )
        embed.set_footer(text="Copyright © HPD | Hamburg Police Department")
        await interaction.edit_original_response(embed=embed, view=None)

        channel_id = self.bot.config.get("age_verification_channel_id")
        channel = interaction.guild.get_channel(channel_id) if channel_id else None
        if not channel:
            channel = discord.utils.get(interaction.guild.text_channels, name="age-verifications")
        if not channel:
            loa_channel_id = self.bot.config.get("loa_request_channel_id")
            channel = interaction.guild.get_channel(loa_channel_id) if loa_channel_id else None

        if not channel:
            print("Error: Age verification review channel not found.")
            return

        presidency_role_id = self.bot.config.get("roles", {}).get("presidency")
        presidency_ping = f"<@&{presidency_role_id}>" if presidency_role_id else "@Polizeipräsidentschaft"

        review_embed = discord.Embed(
            title="New Age Verification",
            color=0x2b2d31
        )
        review_embed.description = (
            f"**Discord Account:** {interaction.user.mention}\n"
            f"**Roblox Name:** {self.robloxname}\n"
            f"**Selected Age Group:** {self.age_group}\n"
            f"**Proof:**"
        )
        review_embed.set_image(url=self.proof_url)
        review_embed.set_footer(text="Copyright © HPD | Hamburg Police Department")

        review_view = AgeVerifyReviewView(self.bot)
        await channel.send(content=presidency_ping, embed=review_embed, view=review_view)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="Cancelled",
            description="Age verification request has been cancelled.",
            color=discord.Color.red()
        )
        await interaction.response.edit_message(embed=embed, view=None)


class AgeVerifyReviewView(discord.ui.View):
    def __init__(self, bot):
        super().__init__(timeout=None)
        self.bot = bot

    async def check_permissions(self, interaction: discord.Interaction) -> bool:
        presidency_role_id = self.bot.config.get("roles", {}).get("presidency")
        has_presidency = any(role.id == presidency_role_id for role in interaction.user.roles) if presidency_role_id else False
        if not has_presidency and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Only the presidency can process this request.", ephemeral=True)
            return False
        return True

    def parse_embed_data(self, message: discord.Message):
        if not message.embeds:
            return None, None, None, None
        embed = message.embeds[0]
        desc = embed.description or ""
        
        user_match = re.search(r"Discord Account:.*?<@!?(\d+)>", desc)
        user_id = int(user_match.group(1)) if user_match else None
        
        roblox_match = re.search(r"Roblox Name:.*?\s+(.+)", desc)
        robloxname = roblox_match.group(1).strip() if roblox_match else ""
        
        age_match = re.search(r"Selected Age Group:.*?\s+(.+)", desc)
        age_group = age_match.group(1).strip() if age_match else ""
        
        proof_url = embed.image.url if embed.image else ""
        return user_id, robloxname, age_group, proof_url

    @discord.ui.button(label="Accept (13-17)", style=discord.ButtonStyle.green, custom_id="verify_accept_13_17")
    async def accept_13_17(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_permissions(interaction):
            return

        user_id, robloxname, age_group, proof_url = self.parse_embed_data(interaction.message)
        if not user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Could not read user data from embed.", ephemeral=True)
            return

        await interaction.response.defer()

        guild = interaction.guild
        member = guild.get_member(user_id)
        if not member:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                pass

        role_id = self.bot.config.get("roles", {}).get("age_13_17")
        if role_id:
            role = guild.get_role(role_id)
            if role and member:
                try:
                    other_role_id = self.bot.config.get("roles", {}).get("age_18_plus")
                    if other_role_id:
                        other_role = guild.get_role(other_role_id)
                        if other_role and other_role in member.roles:
                            await member.remove_roles(other_role)
                    await member.add_roles(role, reason="Age verification approved (13-17)")
                except discord.HTTPException as e:
                    print(f"Error updating roles: {e}")

        if role_id:
            settings = database.get_user_settings(user_id)
            notify_inactive_dm, hide_age_group, _ = settings
            database.update_user_settings(user_id, notify_inactive_dm, 0, role_id)

        database.set_age_verification_done(user_id, 1)

        embed = interaction.message.embeds[0]
        embed.description = (
            f"**Discord Account:** <@{user_id}>\n"
            f"**Roblox Name:** {robloxname}\n"
            f"**Selected Age Group:** {age_group}\n"
            f"**Accepted Age Group:** 13-17\n"
            f"**Proof:**"
        )
        embed.color = discord.Color.green()
        
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

        await interaction.edit_original_response(embed=embed, view=self)

        if member:
            try:
                await member.send("<:HPD_SUCCESS:1518241307145797732> Your age verification for the **13-17** age group has been accepted!")
            except discord.Forbidden:
                pass

    @discord.ui.button(label="Accept (18+)", style=discord.ButtonStyle.green, custom_id="verify_accept_18_plus")
    async def accept_18_plus(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_permissions(interaction):
            return

        user_id, robloxname, age_group, proof_url = self.parse_embed_data(interaction.message)
        if not user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Could not read user data from embed.", ephemeral=True)
            return

        await interaction.response.defer()

        guild = interaction.guild
        member = guild.get_member(user_id)
        if not member:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                pass

        role_id = self.bot.config.get("roles", {}).get("age_18_plus")
        if role_id:
            role = guild.get_role(role_id)
            if role and member:
                try:
                    other_role_id = self.bot.config.get("roles", {}).get("age_13_17")
                    if other_role_id:
                        other_role = guild.get_role(other_role_id)
                        if other_role and other_role in member.roles:
                            await member.remove_roles(other_role)
                    await member.add_roles(role, reason="Age verification approved (18+)")
                except discord.HTTPException as e:
                    print(f"Error updating roles: {e}")

        if role_id:
            settings = database.get_user_settings(user_id)
            notify_inactive_dm, hide_age_group, _ = settings
            database.update_user_settings(user_id, notify_inactive_dm, 0, role_id)

        database.set_age_verification_done(user_id, 1)

        embed = interaction.message.embeds[0]
        embed.description = (
            f"**Discord Account:** <@{user_id}>\n"
            f"**Roblox Name:** {robloxname}\n"
            f"**Selected Age Group:** {age_group}\n"
            f"**Accepted Age Group:** 18+\n"
            f"**Proof:**"
        )
        embed.color = discord.Color.green()

        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

        await interaction.edit_original_response(embed=embed, view=self)

        if member:
            try:
                await member.send("<:HPD_SUCCESS:1518241307145797732> Your age verification for the **18+** age group has been accepted!")
            except discord.Forbidden:
                pass

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.red, custom_id="verify_deny")
    async def deny(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.check_permissions(interaction):
            return

        user_id, robloxname, age_group, proof_url = self.parse_embed_data(interaction.message)
        if not user_id:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Could not read user data from embed.", ephemeral=True)
            return

        await interaction.response.defer()

        database.set_age_verification_done(user_id, 0)

        embed = interaction.message.embeds[0]
        embed.description = (
            f"**Discord Account:** <@{user_id}>\n"
            f"**Roblox Name:** {robloxname}\n"
            f"**Selected Age Group:** {age_group}\n"
            f"**Status:** Denied / Abgelehnt\n"
            f"**Proof:**"
        )
        embed.color = discord.Color.red()

        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True

        await interaction.edit_original_response(embed=embed, view=self)

        guild = interaction.guild
        member = guild.get_member(user_id)
        if not member:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                pass
        if member:
            try:
                await member.send("<:HPD_ERROR:1518240593052958862> Your age verification has been denied. Please try again with valid proof.")
            except discord.Forbidden:
                pass


class UpranksCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.add_view(AgeVerifyReviewView(self.bot))

    group = app_commands.Group(name="upranks", description="Uprank system management")
    my_group = app_commands.Group(name="my", description="Check your profile & settings.")

    @my_group.command(name="profile", description="Check your profile & settings.")
    async def my_profile(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        view = ProfileView(self.bot, interaction.user.id)
        embed = view.build_embed(interaction.user)
        await interaction.followup.send(embed=embed, view=view)

    @app_commands.command(name="verify-age", description="Verify your age.")
    @app_commands.choices(age_group=[
        app_commands.Choice(name="Under 9", value="Under 9"),
        app_commands.Choice(name="9-12", value="9-12"),
        app_commands.Choice(name="13-15", value="13-15"),
        app_commands.Choice(name="16-17", value="16-17"),
        app_commands.Choice(name="18-20", value="18-20"),
        app_commands.Choice(name="21+", value="21+")
    ])
    @app_commands.rename(age_group="age-group")
    async def verify_age(
        self,
        interaction: discord.Interaction,
        robloxname: str,
        age_group: app_commands.Choice[str],
        proof: discord.Attachment
    ):
        if database.is_age_verified(interaction.user.id):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> You have already verified your age or an application is pending. Open a ticket to manually change your age group.", ephemeral=True)
            return

        if not proof.content_type or not proof.content_type.startswith("image/"):
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> The proof must be an image.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Check your answers.",
            color=0x2b2d31
        )
        embed.description = (
            f"**Discord Account:** {interaction.user.mention}\n"
            f"**Roblox Name:** {robloxname}\n"
            f"**Selected Age Group:** {age_group.value}\n"
            f"**Proof:**"
        )
        embed.set_image(url=proof.url)
        embed.set_footer(text="Copyright © HPD | Hamburg Police Department")

        view = AgeVerifyConfirmView(self.bot, robloxname, age_group.value, proof.url, user_id=interaction.user.id)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @group.command(name="admin", description="Manage a users data")
    async def upranks_admin(self, interaction: discord.Interaction, user: discord.Member):
        roles_cfg = self.bot.config.get("roles", {})
        presidency_role_id = roles_cfg.get("presidency")
        direktorat_role_id = roles_cfg.get("direktorat", 1401580675378708550)
        user_role_ids = {role.id for role in interaction.user.roles}
        
        has_permission = (
            interaction.user.guild_permissions.administrator or
            (presidency_role_id and presidency_role_id in user_role_ids) or
            (direktorat_role_id in user_role_ids or 1401580675378708550 in user_role_ids)
        )
        
        if not has_permission:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Missing Permission.", ephemeral=True)
            return
        
        await interaction.response.defer(ephemeral=True)
        
        database.ensure_user(user.id)
        view = UpranksAdminView(self.bot, user, admin_id=interaction.user.id)
        embed = view.build_embed(user)
        await interaction.followup.send(embed=embed, view=view)

    @group.command(name="report", description="Generate the weekly upranks report")
    async def upranks_report(self, interaction: discord.Interaction):
        roles_cfg = self.bot.config.get("roles", {})
        presidency_id = roles_cfg.get("presidency")
        
        has_permission = interaction.user.guild_permissions.administrator
        if not has_permission:
            user_role_ids = {role.id for role in interaction.user.roles}
            if presidency_id and presidency_id in user_role_ids:
                has_permission = True
                
        if not has_permission:
            await interaction.response.send_message("<:HPD_ERROR:1518240593052958862> Missing Permission. Only the presidency can use this command.", ephemeral=True)
            return

        await interaction.response.defer()

        roles_cfg = self.bot.config.get("roles", {})
        role_warn_1_id = roles_cfg["inactivity_warning_1"]
        role_warn_2_id = roles_cfg["inactivity_warning_2"]
        landespolizei_id = roles_cfg.get("landespolizei", 0)
        leitungsebene_id = roles_cfg.get("leitungsebene", 0)
        presidency_id = roles_cfg.get("presidency", 0)

        def _progress_bar(current: int, total: int, width: int = 20) -> str:
            pct = current / total if total > 0 else 1.0
            filled = round(pct * width)
            bar = "█" * filled + "░" * (width - filled)
            return f"`{bar}` **{int(pct * 100)}%** ({current}/{total})"

        if landespolizei_id:
            landespolizei_role = interaction.guild.get_role(landespolizei_id)
            if not landespolizei_role:
                await interaction.followup.send(
                    "<:HPD_ERROR:1518240593052958862> Role not found",
                    ephemeral=True
                )
                return
            eligible_member_ids = {m.id for m in landespolizei_role.members if not m.bot}
        else:
            eligible_member_ids = None

        management_ids: set[int] = set()
        if leitungsebene_id:
            role = interaction.guild.get_role(leitungsebene_id)
            if role:
                management_ids.update(m.id for m in role.members)
        if presidency_id:
            role = interaction.guild.get_role(presidency_id)
            if role:
                management_ids.update(m.id for m in role.members)

        all_stats = database.get_all_users_stats()
        db_stats_dict = {row[0]: row for row in all_stats}

        if eligible_member_ids is not None:
            stats = [
                db_stats_dict[member_id]
                if member_id in db_stats_dict
                else (member_id, 0, 0, 0, 0, 0)
                for member_id in eligible_member_ids
            ]
        else:
            stats = all_stats

        total_members = len(stats)
        current_time = int(time.time())

        oldest_shift = database.get_oldest_shift_start_time()
        seven_days_ago = current_time - 7 * 86400
        start_of_week = oldest_shift if oldest_shift is not None and oldest_shift < seven_days_ago else seven_days_ago

        ended_loas = database.get_ended_loas_in_period(start_of_week, current_time)

        progress_update_interval = 2.0
        progress_msg = await interaction.followup.send(
            f"<:HPD_PENDING:1518241083140735046> **Creating weekly report. This may take some time**\n\n"
            f"{_progress_bar(0, total_members)}\n"
            f"*Please wait — 0/{total_members} members processed.*",
            wait=True
        )
        last_progress_update = time.time()

        eligible_promotions = []
        streak_increments = []
        streak_resets = []
        warning_updates = []
        kick_warnings = []
        min_met = []
        loa = []
        not_met = []
        warnings_added_entries = []
        warnings_removed_entries = []

        def _reduce_warning_state(current_warnings: int, consecutive_weeks: int) -> tuple[int, int]:
            if current_warnings <= 0:
                return 0, 0
            new_consecutive = consecutive_weeks + 1
            if new_consecutive >= 2:
                return max(0, current_warnings - 1), 0
            return current_warnings, new_consecutive

        def _record_active_warning_update(member: discord.Member, current_warnings: int, new_warnings: int, old_consecutive: int, new_consecutive: int):
            if new_warnings == current_warnings and new_consecutive == old_consecutive:
                return
            target_add = role_warn_1_id if new_warnings == 1 else (role_warn_2_id if new_warnings >= 2 else None)
            target_removes = [r for r in [role_warn_1_id, role_warn_2_id] if r != target_add]
            warning_updates.append({
                'user_id': member.id,
                'old_warnings': current_warnings,
                'new_warnings': new_warnings,
                'old_consecutive': old_consecutive,
                'new_consecutive': new_consecutive,
                'add_role_id': target_add,
                'remove_role_ids': target_removes
            })
            if new_warnings < current_warnings:
                warnings_removed_entries.append(
                    f"<:HPD_SUCCESS:1518241307145797732> {member.mention} — Warning: **{current_warnings} ➔ {new_warnings}** (2 active weeks)"
                )

        min_time = 3600
        uprank_time = 7200
        exempt_role_ids = {1170842061365317649, 1170842061449211999, 1171536510630240419, 1175917326491725916}
        ranks = self.bot.config.get("ranks", [])

        for idx, row in enumerate(stats):
            user_id, total_duration, streak, loa_until, consecutive_active_weeks, inactivity_warnings = row

            member = interaction.guild.get_member(user_id)
            if not member:
                continue

            now = time.time()
            if now - last_progress_update >= progress_update_interval:
                try:
                    await progress_msg.edit(content=(
                        f"<:HPD_PENDING:1518241083140735046> **Creating weekly report. This may take some time**\n\n"
                        f"{_progress_bar(idx, total_members)}\n"
                        f"*{idx}/{total_members} members processed.*"
                    ))
                    last_progress_update = now
                except Exception:
                    pass

            is_on_loa = (loa_until > current_time) or (user_id in ended_loas)

            duration_hours = total_duration // 3600
            duration_minutes = (total_duration % 3600) // 60
            time_str = f"{duration_hours}h {duration_minutes}m"
            entry_str = f"{member.mention} — {time_str}"

            has_exempt_role = any(role.id in exempt_role_ids for role in member.roles)
            is_management = (user_id in management_ids) or has_exempt_role

            has_warn_1 = any(role.id == role_warn_1_id for role in member.roles)
            has_warn_2 = any(role.id == role_warn_2_id for role in member.roles)
            discord_warnings = 2 if has_warn_2 else (1 if has_warn_1 else 0)
            current_warnings = max(inactivity_warnings, discord_warnings)

            new_warnings = current_warnings
            new_consecutive = consecutive_active_weeks

            if total_duration >= uprank_time:
                new_streak = streak + 1

                if not is_management:
                    new_warnings, new_consecutive = _reduce_warning_state(current_warnings, consecutive_active_weeks)

                current_rank = get_member_rank(member, self.bot.config)
                if current_rank:
                    next_role_id = current_rank.get("next_role_id")
                    streak_required = current_rank.get("streak_required")

                    if next_role_id and streak_required is not None and new_streak >= streak_required:
                        has_trainings = (
                            has_all_trainings(member, self.bot.config)
                            if current_rank.get("requires_trainings") else True
                        )
                        if has_trainings:
                            next_rank_obj = next(r for r in ranks if r["role_id"] == next_role_id)
                            eligible_promotions.append({
                                'user_id': user_id,
                                'old_role_id': current_rank['role_id'],
                                'old_rank_name': current_rank['name'],
                                'new_role_id': next_role_id,
                                'new_rank_name': next_rank_obj['name'],
                                'entry_str': f"{member.mention} — {current_rank['name']} ➔ **{next_rank_obj['name']}** (Streak: {new_streak} ➔ 0)"
                            })
                            if not is_management:
                                _record_active_warning_update(member, current_warnings, new_warnings, consecutive_active_weeks, new_consecutive)
                            continue

                if current_rank:
                    next_role_id = current_rank.get("next_role_id")
                    streak_required = current_rank.get("streak_required")
                    if next_role_id and streak_required is not None:
                        if new_streak < streak_required:
                            reason_str = f" (Streak: {new_streak}/{streak_required})"
                        elif current_rank.get("requires_trainings") and not has_all_trainings(member, self.bot.config):
                            missing_roles = get_member_missing_trainings(member, self.bot.config)
                            reason_str = f" (Missing {len(missing_roles)} trainings)"
                        else:
                            reason_str = ""
                    else:
                        reason_str = " (Max rank)"
                else:
                    reason_str = " (No rank role)"

                streak_increments.append({
                    'user_id': user_id,
                    'streak_after': new_streak,
                    'entry_str': f"{member.mention} — Streak: {streak} ➔ **{new_streak}**{reason_str}"
                })
                if not is_management:
                    _record_active_warning_update(member, current_warnings, new_warnings, consecutive_active_weeks, new_consecutive)

            else:
                if is_on_loa:
                    loa.append(entry_str)
                else:
                    if streak > 0:
                        streak_resets.append({'user_id': user_id, 'old_streak': streak})

                    streak_reset_text = f" (Streak: {streak} ➔ 0)" if streak > 0 else ""

                    if total_duration >= min_time:
                        if not is_management:
                            new_warnings, new_consecutive = _reduce_warning_state(current_warnings, consecutive_active_weeks)

                        min_met.append(f"{member.mention} — {time_str}{streak_reset_text}")

                        if not is_management:
                            _record_active_warning_update(member, current_warnings, new_warnings, consecutive_active_weeks, new_consecutive)
                    else:
                        not_met.append(f"{member.mention} — {time_str}{streak_reset_text}")

                        if not is_management:
                            new_consecutive = 0
                            new_warnings = current_warnings + 1

                            if new_warnings >= 3:
                                kick_warnings.append({
                                    'user_id': user_id,
                                    'new_warnings': new_warnings,
                                    'entry_str': f"<:HPD_WARNING_STAGE2:1518259060431126578> {member.mention} — **{new_warnings} Inaktivitätswarnungen**"
                                })
                                warning_updates.append({
                                    'user_id': user_id,
                                    'old_warnings': current_warnings,
                                    'new_warnings': new_warnings,
                                    'old_consecutive': consecutive_active_weeks,
                                    'new_consecutive': 0,
                                    'add_role_id': None,
                                    'remove_role_ids': []
                                })
                            else:
                                target_add = role_warn_1_id if new_warnings == 1 else (role_warn_2_id if new_warnings >= 2 else None)
                                target_removes = [r for r in [role_warn_1_id, role_warn_2_id] if r != target_add]
                                warning_updates.append({
                                    'user_id': user_id,
                                    'old_warnings': current_warnings,
                                    'new_warnings': new_warnings,
                                    'old_consecutive': consecutive_active_weeks,
                                    'new_consecutive': new_consecutive,
                                    'add_role_id': target_add,
                                    'remove_role_ids': target_removes
                                })
                                warnings_added_entries.append(
                                    f"<:HPD_WARNING_STAGE1:1518259020077469796> {member.mention} — Warning: **{current_warnings} ➔ {new_warnings}** ({time_str})"
                                )

        try:
            await progress_msg.edit(content=(
                f"<:HPD_SUCCESS:1518241307145797732> **HPD Weekly Report Completed!**\n\n"
                f"{_progress_bar(total_members, total_members)}\n"
                f"*{total_members}/{total_members} members processed. Report below.*"
            ))
        except Exception:
            pass

        management_note = ""
        if management_ids:
            management_note = f"\n*Management & Presidency ({len(management_ids)} members) do not receive inactivity warnings.*"

        fields_data = [
            ("Eligible for Promotion", [p['entry_str'] for p in eligible_promotions], False),
            ("Weekly Requirement Met (Streak +1)", [s['entry_str'] for s in streak_increments], False),
            ("Minimum Requirement Met", min_met, False),
            ("Leave of Absence", loa, False),
            ("Requirement Not Met", not_met, False)
        ]
        if warnings_added_entries:
            fields_data.append(("<:HPD_WARNING_STAGE1:1518259020077469796> Inactivity Warnings Added", warnings_added_entries, False))
        if warnings_removed_entries:
            fields_data.append(("<:HPD_SUCCESS:1518241307145797732> Inactivity Warnings Removed", warnings_removed_entries, False))
        if kick_warnings:
            fields_data.append(("<:HPD_WARNING_STAGE2:1518259060431126578> Third Inactivity Warning", [k['entry_str'] for k in kick_warnings], False))
            
        fields_data.append((
            "Upranks Report Confirmation",
            [f"Review the report above, then click **Continue** to generate the final confirmation message.{management_note}"],
            False
        ))

        embeds = build_paginated_embeds("HPD Shift Time Report", fields_data, color=0x2b2d31)

        view = ReportView(self.bot, eligible_promotions, streak_increments, streak_resets, warning_updates, kick_warnings, admin_id=interaction.user.id)

        for idx, embed in enumerate(embeds):
            if idx == len(embeds) - 1:
                await interaction.followup.send(embed=embed, view=view)
            else:
                await interaction.followup.send(embed=embed)

    @app_commands.command(name="activity", description="Create a new activity report.")
    @app_commands.choices(shift_type=SHIFT_TYPE_CHOICES)
    @app_commands.rename(shift_type="shift-type")
    async def activity_report(
        self,
        interaction: discord.Interaction,
        duration: str,
        requirement: str,
        shift_type: app_commands.Choice[str]
    ):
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
        
        try:
            duration_seconds = parse_time_to_seconds(duration)
            requirement_seconds = parse_time_to_seconds(requirement)
        except ValueError as e:
            await interaction.followup.send(f"<:HPD_ERROR:1518240593052958862> Invalid time format: {e}. Use e.g. 30m, 1h, 7d.")
            return
            
        target_type = shift_type.value
        
        roles_config = self.bot.config.get("roles", {})
        shift_type_roles = {
            "Hamburg Police Department": roles_config.get("shift_hpd", 1505963428962111525),
            "SEK": roles_config.get("shift_sek", 1505963428962111524),
            "KRIPO": roles_config.get("shift_kripo", 1505963428962111523),
            "Instructor": roles_config.get("shift_instructor", 1505963428962111522),
            "Personenschutz": roles_config.get("shift_personenschutz", None)
        }
        
        required_role_id = shift_type_roles.get(target_type)
        if not required_role_id:
            await interaction.followup.send(f"<:HPD_ERROR:1518240593052958862> Role for shift type **{target_type}** is not configured.")
            return
            
        role = interaction.guild.get_role(required_role_id)
        if not role:
            await interaction.followup.send(f"<:HPD_ERROR:1518240593052958862> Role with ID `{required_role_id}` not found in this guild.")
            return
        current_time = int(time.time())
        
        members_to_check = [m for m in role.members if not m.bot]
        total_members = len(members_to_check)
        progress_msg = None
        if total_members > 30:
            progress_msg = await interaction.followup.send(
                f"<:HPD_PENDING:1518241083140735046> Generating activity report for **{total_members}** members... please wait.",
                wait=True
            )
        
        users_loa, shift_durations = database.get_batch_activity_data(target_type)
        
        met_data = []
        not_met_data = []
        loa_entries = []
        
        for member in members_to_check:
            loa_until = users_loa.get(member.id, 0)
            is_on_loa = loa_until > current_time
            
            total_duration = shift_durations.get(member.id, 0)
            duration_str = format_duration_words(total_duration)
            
            if is_on_loa:
                loa_entries.append(f"{member.mention} • {duration_str} on shift • Ends <t:{loa_until}:R>")
                continue
            
            if total_duration >= requirement_seconds:
                if total_duration >= duration_seconds:
                    entry = f"{member.mention} • {duration_str} on shift (Uprank Met)"
                else:
                    entry = f"{member.mention} • {duration_str} on shift"
                met_data.append((total_duration, entry))
            else:
                entry = f"{member.mention} • {duration_str} on shift"
                not_met_data.append((total_duration, entry))
                
        met_data.sort(key=lambda x: x[0], reverse=True)
        met_entries = [item[1] for item in met_data]
        
        not_met_data.sort(key=lambda x: x[0], reverse=True)
        not_met_entries = [item[1] for item in not_met_data]
        
        def chunk_entries(entries: list, header: str, color: discord.Color) -> list:
            max_desc = 3800
            embeds = []
            current_lines = [f"**{header}**\n"]
            current_len = len(current_lines[0])
            is_first = True

            if not entries:
                e = discord.Embed(color=color)
                e.set_author(name=f"Activity Report - {target_type}")
                e.description = f"**{header}**\n\nNo members in this category."
                return [e]

            for entry in entries:
                line = entry + "\n"
                if current_len + len(line) > max_desc and len(current_lines) > 1:
                    e = discord.Embed(color=color)
                    if is_first:
                        e.set_author(name=f"Activity Report - {target_type}")
                        is_first = False
                    e.description = "".join(current_lines)
                    embeds.append(e)
                    current_lines = [f"**{header} (cont.)**\n", line]
                    current_len = len(current_lines[0]) + len(line)
                else:
                    current_lines.append(line)
                    current_len += len(line)

            if current_lines:
                e = discord.Embed(color=color)
                if is_first:
                    e.set_author(name=f"Activity Report - {target_type}")
                e.description = "".join(current_lines)
                embeds.append(e)

            return embeds

        all_embeds = []
        all_embeds.extend(chunk_entries(met_entries, "Requirement Met", discord.Color.green()))
        all_embeds.extend(chunk_entries(not_met_entries, "Requirement Not Met", discord.Color.red()))
        all_embeds.extend(chunk_entries(loa_entries, "On Leave", discord.Color.gold()))

        batch_size = 10
        embed_batches = [all_embeds[i:i + batch_size] for i in range(0, len(all_embeds), batch_size)]

        if progress_msg:
            try:
                await progress_msg.edit(content=None, embeds=embed_batches[0])
            except Exception:
                await interaction.followup.send(embeds=embed_batches[0])
            for batch in embed_batches[1:]:
                await interaction.followup.send(embeds=batch)
        else:
            for batch in embed_batches:
                await interaction.followup.send(embeds=batch)

async def setup(bot):
    await bot.add_cog(UpranksCog(bot))
