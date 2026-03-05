import discord
from discord.ext import commands
from discord import ui
import sqlite3
import datetime
import uuid
import math
from services import db

# Use the same DB path as db.py
DB_PATH = "database/wallet.db"

class ClanDB:
    @staticmethod
    def get_conn():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

# ===========================
# VIEWS - INVITATIONS
# ===========================

class ClanInviteView(ui.View):
    """Handles Accept/Decline logic for clan invitations"""
    def __init__(self, bot, invited_id, inviter_id, clan_id, clan_name):
        super().__init__(timeout=300)  # 5 Minutes
        self.bot = bot
        self.invited_id = invited_id
        self.inviter_id = inviter_id
        self.clan_id = clan_id
        self.clan_name = clan_name

    async def on_timeout(self):
        """Handle auto-expiry in DB and UI"""
        conn = ClanDB.get_conn()
        conn.execute("DELETE FROM clan_invites WHERE invited_id = ?", (self.invited_id,))
        conn.commit()
        conn.close()

    @ui.button(label="Accept", style=discord.ButtonStyle.green, emoji="✅")
    async def accept(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.invited_id:
            return await interaction.response.send_message("❌ This invitation is not for you.", ephemeral=True)

        conn = ClanDB.get_conn()
        
        # 1. Check if user joined another clan while this was pending
        already_in = conn.execute("SELECT clan_id FROM clan_members WHERE user_id = ?", (self.invited_id,)).fetchone()
        if already_in:
            conn.execute("DELETE FROM clan_invites WHERE invited_id = ?", (self.invited_id,))
            conn.commit()
            return await interaction.response.edit_message(content="❌ You are already in a clan.", embed=None, view=None)

        # 2. Check if clan is now full
        count = conn.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (self.clan_id,)).fetchone()[0]
        if count >= 5:
            conn.execute("DELETE FROM clan_invites WHERE invited_id = ?", (self.invited_id,))
            conn.commit()
            return await interaction.response.edit_message(content=f"❌ **{self.clan_name}** is now full.", embed=None, view=None)

        # 3. Successful Join
        now = int(datetime.datetime.now().timestamp())
        conn.execute("INSERT INTO clan_members (user_id, clan_id, joined_at, contribution) VALUES (?, ?, ?, 0)", 
                     (self.invited_id, self.clan_id, now))
        conn.execute("DELETE FROM clan_invites WHERE invited_id = ?", (self.invited_id,))
        conn.commit()
        conn.close()

        embed = discord.Embed(
            title="🎊 Welcome to the Clan!",
            description=f"You have successfully joined **{self.clan_name}**.",
            color=0x00ff00
        )
        await interaction.response.edit_message(embed=embed, view=None)

    @ui.button(label="Decline", style=discord.ButtonStyle.red, emoji="❌")
    async def decline(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.invited_id:
            return await interaction.response.send_message("❌ This invitation is not for you.", ephemeral=True)

        conn = ClanDB.get_conn()
        conn.execute("DELETE FROM clan_invites WHERE invited_id = ?", (self.invited_id,))
        conn.commit()
        conn.close()

        await interaction.response.edit_message(content=f"❌ Invitation to join **{self.clan_name}** declined.", embed=None, view=None)

# ===========================
# VIEWS - KICK CONFIRMATION
# ===========================

class KickConfirmView(ui.View):
    """Handles the 'Are you sure?' step for kicking members"""
    def __init__(self, bot, clan_id, clan_name, target_id, owner_id):
        super().__init__(timeout=60)
        self.bot = bot
        self.clan_id = clan_id
        self.clan_name = clan_name
        self.target_id = target_id
        self.owner_id = owner_id

    @ui.button(label="Confirm Kick", style=discord.ButtonStyle.danger, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.owner_id:
            return await interaction.response.send_message("❌ Access Denied.", ephemeral=True)

        conn = ClanDB.get_conn()
        conn.execute("DELETE FROM clan_members WHERE user_id = ? AND clan_id = ?", (self.target_id, self.clan_id))
        conn.commit()
        conn.close()

        # Final Result Embed (Matches Invite Style)
        res_embed = discord.Embed(title="✅ Operation Result", color=0x2ecc71)
        res_embed.description = f"<@{self.target_id}> has been kicked from **{self.clan_name}** successfully."
        res_embed.set_footer(text="AutoBet")
        
        await interaction.response.edit_message(embed=res_embed, view=None)

    @ui.button(label="Cancel", style=discord.ButtonStyle.red, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="❌ Operation Cancelled.", embed=None, view=None)

# ===========================
# VIEWS - DELETE CONFIRMATION
# ===========================

class DeleteClanConfirmView(ui.View):
    """Handles the irreversible clan deletion confirmation"""
    def __init__(self, bot, clan_id, clan_name, owner_id):
        super().__init__(timeout=60)
        self.bot = bot
        self.clan_id = clan_id
        self.clan_name = clan_name
        self.owner_id = owner_id

    @ui.button(label="Delete Clan", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        # Safety Check: Just in case
        if interaction.user.id != self.owner_id:
            err = discord.Embed(title="❌ Operation Denied", description="Only the clan owner can delete this clan.", color=0xe74c3c)
            return await interaction.response.edit_message(embed=err, view=None)

        conn = ClanDB.get_conn()
        try:
            # Check if clan still exists
            exists = conn.execute("SELECT id FROM clans WHERE id = ?", (self.clan_id,)).fetchone()
            if not exists:
                err = discord.Embed(title="❌ Operation Failed", description="This clan no longer exists.", color=0xe74c3c)
                return await interaction.response.edit_message(embed=err, view=None)

            # Deletion Logic
            conn.execute("DELETE FROM clan_members WHERE clan_id = ?", (self.clan_id,))
            conn.execute("DELETE FROM clan_invites WHERE clan_id = ?", (self.clan_id,))
            conn.execute("DELETE FROM clans WHERE id = ?", (self.clan_id,))
            conn.commit()

            # Final Success UI
            res_embed = discord.Embed(title="✅ Operation Result", color=0x2ecc71)
            res_embed.description = f"Clan **{self.clan_name}** has been deleted successfully."
            res_embed.set_footer(text="AutoBet")
            
            await interaction.response.edit_message(embed=res_embed, view=None)
        finally:
            conn.close()

    @ui.button(label="Cancel", style=discord.ButtonStyle.red, emoji="❌")
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="❌ Deletion Cancelled.", embed=None, view=None)

# ===========================
# VIEWS - DASHBOARD
# ===========================

class ConfirmCreationView(ui.View):
    def __init__(self, clan_name, description):
        super().__init__(timeout=60)
        self.clan_name = clan_name
        self.description = description

    @ui.button(label="Confirm", style=discord.ButtonStyle.green)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        conn = ClanDB.get_conn()
        
        # Check if clan name is taken
        try:
            now = int(datetime.datetime.now().timestamp())
            clan_uuid = str(uuid.uuid4())
            conn.execute("""
            INSERT INTO clans (name, owner_id, clan_id_hex, description, created_at)
            VALUES (?, ?, ?, ?, ?)
            """, (self.clan_name, interaction.user.id, clan_uuid, self.description or "No description set.", now))
            
            clan_id = conn.lastrowid
            conn.execute("INSERT INTO clan_members (user_id, clan_id, joined_at, contribution) VALUES (?, ?, ?, 0)",
                        (interaction.user.id, clan_id, now))
            conn.commit()
            
            embed = discord.Embed(title="✅ Clan Created", description=f"Successfully created **{self.clan_name}**", color=0x00ff00)
            embed.set_footer(text="AutoBet")
            await interaction.response.edit_message(embed=embed, view=None)
        except sqlite3.IntegrityError:
            embed = discord.Embed(title="❌ Operation Failed", description=f"Clan name **{self.clan_name}** is already taken.", color=0xe74c3c)
            await interaction.response.edit_message(embed=embed, view=None)
        finally:
            conn.close()

    @ui.button(label="Cancel", style=discord.ButtonStyle.red)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="❌ Clan creation cancelled.", embed=None, view=None)

class ClanDashboardView(ui.View):
    def __init__(self, bot, clan_id, owner_id, user_id):
        super().__init__(timeout=600)
        self.bot = bot
        self.clan_id = clan_id
        self.owner_id = owner_id
        self.user_id = user_id

    # Check if user is owner before showing owner-only buttons
    def _is_owner(self) -> bool:
        return self.user_id == self.owner_id

    @ui.button(label="Invite Member", style=discord.ButtonStyle.green)
    async def invite(self, interaction: discord.Interaction, button: ui.Button):
        if not self._is_owner():
            return await interaction.response.send_message("❌ Only the clan owner can invite members.", ephemeral=True)

        conn = ClanDB.get_conn()
        
        # Fetch current data for the modal
        clan_data = conn.execute("SELECT name, description FROM clans WHERE id = ?", (self.clan_id,)).fetchone()
        count = conn.execute("SELECT COUNT(*) FROM clan_members WHERE clan_id = ?", (self.clan_id,)).fetchone()[0]
        conn.close()

        if count >= 5:
            return await interaction.response.send_message("❌ Clan is full (5/5).", ephemeral=True)

        # Pass name and desc to the modal so the invitation embed looks correct
        await interaction.response.send_modal(InviteMemberModal(self.clan_id, clan_data['name'], clan_data['description']))

    @ui.button(label="Kick Member", style=discord.ButtonStyle.red)
    async def kick(self, interaction: discord.Interaction, button: ui.Button):
        if not self._is_owner():
            return await interaction.response.send_message("❌ Only the clan owner can kick members.", ephemeral=True)

        conn = ClanDB.get_conn()
        clan_data = conn.execute("SELECT name FROM clans WHERE id = ?", (self.clan_id,)).fetchone()
        conn.close()
        
        # Pass name to modal for the UI
        await interaction.response.send_modal(KickMemberModal(self.clan_id, self.owner_id, clan_data['name']))

    @ui.button(label="Rename Clan", style=discord.ButtonStyle.blurple)
    async def rename(self, interaction: discord.Interaction, button: ui.Button):
        if not self._is_owner():
            return await interaction.response.send_message("❌ Only the clan owner can rename the clan.", ephemeral=True)

        await interaction.response.send_modal(RenameClanModal(self.clan_id))

    @ui.button(label="Set Description", style=discord.ButtonStyle.blurple)
    async def set_desc(self, interaction: discord.Interaction, button: ui.Button):
        if not self._is_owner():
            return await interaction.response.send_message("❌ Only the clan owner can set the description.", ephemeral=True)

        await interaction.response.send_modal(SetDescModal(self.clan_id))

    @ui.button(label="Delete Clan", style=discord.ButtonStyle.red)
    async def delete(self, interaction: discord.Interaction, button: ui.Button):
        # 1. Permission Validation
        if interaction.user.id != self.owner_id:
            err = discord.Embed(title="❌ Operation Denied", description="Only the clan owner can delete this clan.", color=0xe74c3c)
            return await interaction.response.send_message(embed=err, ephemeral=True)

        # 2. Fetch data for UI
        conn = ClanDB.get_conn()
        clan_data = conn.execute("SELECT name FROM clans WHERE id = ?", (self.clan_id,)).fetchone()
        conn.close()

        if not clan_data:
            err = discord.Embed(title="❌ Operation Failed", description="This clan no longer exists.", color=0xe74c3c)
            return await interaction.response.send_message(embed=err, ephemeral=True)

        # 3. Send Premium Confirmation
        confirm_embed = discord.Embed(title="🗑️ Confirm Clan Deletion", color=0x2b2d31)
        confirm_embed.description = (
            f"You are about to permanently delete **{clan_data['name']}**.\n"
            "This will:\n"
            "• Remove all members\n"
            "• Delete all clan data\n"
            "• Cannot be undone\n\n"
            "⚠️ **This action is irreversible.**"
        )
        
        view = DeleteClanConfirmView(self.bot, self.clan_id, clan_data['name'], self.owner_id)
        await interaction.response.send_message(embed=confirm_embed, view=view, ephemeral=True)

class ClanLeaderboardView(ui.View):
    def __init__(self, pages, bot):
        super().__init__()
        self.pages = pages
        self.current_page = 0
        self.bot = bot
        self.message = None

    async def get_page_embed(self):
        if not self.pages or self.current_page >= len(self.pages):
            return discord.Embed(title="No clans found", color=0xe74c3c)

        clans = self.pages[self.current_page]
        embed = discord.Embed(title="🏆 Clan Leaderboard", color=0x2b2d31)

        for i, clan in enumerate(clans, start=1 + self.current_page * 5):
            mw = clan['mw'] or 0
            embed.add_field(
                name=f"#{i} - {clan['name']}",
                value=f"Total Wagered: **{mw:,}** pts\nMembers: **{clan['member_count']}/5**",
                inline=False
            )

        embed.set_footer(text=f"Page {self.current_page + 1}/{len(self.pages)} | AutoBet")
        return embed

    @ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def prev_page(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page > 0:
            self.current_page -= 1
            await interaction.response.edit_message(embed=await self.get_page_embed())

    @ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next_page(self, interaction: discord.Interaction, button: ui.Button):
        if self.current_page < len(self.pages) - 1:
            self.current_page += 1
            await interaction.response.edit_message(embed=await self.get_page_embed())

# ===========================
# MODALS
# ===========================

class CreateClanModal(ui.Modal, title='Create New Clan'):
    name = ui.TextInput(label='Clan Name (3-25 chars, alphanumeric)', min_length=3, max_length=25, required=True)
    description = ui.TextInput(label='Description (Optional, max 100)', style=discord.TextStyle.paragraph, max_length=100, required=False)

    async def on_submit(self, interaction: discord.Interaction):
        embed = discord.Embed(title="ⓘ Confirm Clan Creation", color=0x2b2d31)
        embed.description = f"Are you sure you want to create the clan `{self.name.value}` for **0 points**?\n\n"
        embed.description += f"{'No description will be set.' if not self.description.value else f'Description: {self.description.value}'}"
        embed.set_footer(text="AutoBet", icon_url=interaction.client.user.avatar.url)

        view = ConfirmCreationView(self.name.value, self.description.value)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class SetDescModal(ui.Modal, title='Set Clan Description'):
    desc = ui.TextInput(label='Description (Max 100 chars)', max_length=100, style=discord.TextStyle.paragraph, required=True)

    def __init__(self, clan_id):
        super().__init__()
        self.clan_id = clan_id

    async def on_submit(self, interaction: discord.Interaction):
        conn = ClanDB.get_conn()
        conn.execute("UPDATE clans SET description = ? WHERE id = ?", (self.desc.value, self.clan_id))
        conn.commit()
        conn.close()

        await interaction.response.send_message("✅ Clan description updated.", ephemeral=True)

class RenameClanModal(ui.Modal, title='Rename Clan'):
    name = ui.TextInput(label='New Clan Name (3-25 chars)', min_length=3, max_length=25, required=True)

    def __init__(self, clan_id):
        super().__init__()
        self.clan_id = clan_id

    async def on_submit(self, interaction: discord.Interaction):
        conn = ClanDB.get_conn()
        try:
            conn.execute("UPDATE clans SET name = ? WHERE id = ?", (self.name.value, self.clan_id))
            conn.commit()
            conn.close()

            await interaction.response.send_message(f"✅ Clan renamed to `{self.name.value}`.", ephemeral=True)
        except sqlite3.IntegrityError:
            conn.close()
            await interaction.response.send_message("❌ This clan name is already taken.", ephemeral=True)

class InviteMemberModal(ui.Modal, title='Invite Member to Clan'):
    user_input = ui.TextInput(label='User ID or @mention', required=True, placeholder="1234567890")

    def __init__(self, clan_id, clan_name, clan_desc):
        super().__init__()
        self.clan_id = clan_id
        self.clan_name = clan_name
        self.clan_desc = clan_desc

    async def on_submit(self, interaction: discord.Interaction):
        conn = ClanDB.get_conn()
        
        # Parse Mention or ID
        raw_val = self.user_input.value.strip().replace("<@", "").replace("!", "").replace(">", "")
        try:
            target_id = int(raw_val)
        except ValueError:
            return await interaction.response.send_message("❌ Invalid User ID or Mention.", ephemeral=True)

        if target_id == interaction.user.id:
            return await interaction.response.send_message("❌ You cannot invite yourself.", ephemeral=True)

        # Validations
        in_clan = conn.execute("SELECT clan_id FROM clan_members WHERE user_id = ?", (target_id,)).fetchone()
        if in_clan:
            return await interaction.response.send_message("❌ This user is already in a clan.", ephemeral=True)

        pending = conn.execute("SELECT invited_id FROM clan_invites WHERE invited_id = ?", (target_id,)).fetchone()
        if pending:
            return await interaction.response.send_message("❌ This user already has a pending invitation.", ephemeral=True)

        # A. Ephemeral Result for Owner
        res_embed = discord.Embed(title="✅ Operation Result", description=f"Invitation sent to <@{target_id}> in this channel.", color=0x00ff00)
        res_embed.set_footer(text="AutoBet")
        await interaction.response.send_message(embed=res_embed, ephemeral=True)

        # B. Send Public Invite Message
        invite_embed = discord.Embed(title="ℹ️ Clan Invitation ✉️", color=0x3498db)
        invite_embed.description = (
            f"<@{target_id}>, you have been invited to join **{self.clan_name}** "
            f"by {interaction.user.mention} (Clan Owner).\n\n"
            f"**Clan Description:**\n{self.clan_desc or 'No description provided.'}\n\n"
            "Do you accept this invitation? This invite expires in 5 minutes."
        )
        invite_embed.set_footer(text="AutoBet")

        view = ClanInviteView(interaction.client, target_id, interaction.user.id, self.clan_id, self.clan_name)
        
        # Send mention + embed in channel
        msg = await interaction.channel.send(content=f"<@{target_id}>", embed=invite_embed, view=view)

        # C. Save to DB
        now = int(datetime.datetime.now().timestamp())
        expiry = now + 300
        conn.execute("INSERT INTO clan_invites (clan_id, inviter_id, invited_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                     (self.clan_id, interaction.user.id, target_id, now, expiry))
        conn.commit()
        conn.close()

class KickMemberModal(ui.Modal, title='Kick Member from Clan'):
    user_input = ui.TextInput(label='User ID, or @mention of member', required=True, placeholder="1234567890")

    def __init__(self, clan_id, owner_id, clan_name):
        super().__init__()
        self.clan_id = clan_id
        self.owner_id = owner_id
        self.clan_name = clan_name

    async def on_submit(self, interaction: discord.Interaction):
        # 1. Parse Input (Mention or ID)
        raw_val = self.user_input.value.strip().replace("<@", "").replace("!", "").replace(">", "")
        try:
            target_id = int(raw_val)
        except ValueError:
            err = discord.Embed(title="❌ Operation Failed", description="Invalid user ID or mention format.", color=0xe74c3c)
            return await interaction.response.send_message(embed=err, ephemeral=True)

        if target_id == self.owner_id:
            err = discord.Embed(title="❌ Operation Failed", description="You cannot kick the clan owner.", color=0xe74c3c)
            return await interaction.response.send_message(embed=err, ephemeral=True)

        # 2. Check Database
        conn = ClanDB.get_conn()
        member = conn.execute("SELECT user_id FROM clan_members WHERE clan_id=? AND user_id=?", 
                             (self.clan_id, target_id)).fetchone()
        conn.close()

        if not member:
            err = discord.Embed(title="❌ Operation Failed", description="That user is not in your clan.", color=0xe74c3c)
            return await interaction.response.send_message(embed=err, ephemeral=True)

        # 3. Show Confirmation Prompt (Ephemeral)
        confirm_embed = discord.Embed(title="⚠️ Confirm Kick", color=0x2b2d31)
        confirm_embed.description = (
            f"You are about to kick <@{target_id}> from **{self.clan_name}**.\n"
            "This action cannot be undone."
        )
        
        view = KickConfirmView(interaction.client, self.clan_id, self.clan_name, target_id, self.owner_id)
        await interaction.response.send_message(embed=confirm_embed, view=view, ephemeral=True)

# ===========================
# COGS
# ===========================

class Clans(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="clancreate")
    async def clancreate(self, ctx):
        """Create a new clan"""
        await ctx.response.send_modal(CreateClanModal())

    @commands.command(name="clan")
    async def clan(self, ctx, member: discord.Member = None):
        """View clan info or another member's clan"""
        target = member or ctx.author
        conn = ClanDB.get_conn()

        # Get clan for user
        member_row = conn.execute("SELECT clan_id FROM clan_members WHERE user_id = ?", (target.id,)).fetchone()
        if not member_row:
            conn.close()
            return await ctx.reply("❌ This user is not in a clan.")

        clan_id = member_row['clan_id']

        # Get clan data
        clan = conn.execute("SELECT * FROM clans WHERE id = ?", (clan_id,)).fetchone()
        members = conn.execute("""
        SELECT u.id, u.total_wagered, u.is_private, c.clan_id
        FROM clan_members c
        JOIN users u ON u.id = c.user_id
        WHERE c.clan_id = ?
        """, (clan_id,)).fetchall()

        # Build embed
        embed = discord.Embed(title=f"🏰 {clan['name']}", description=clan['description'], color=0x2b2d31)
        embed.add_field(name="Owner", value=f"<@{clan['owner_id']}>", inline=True)
        embed.add_field(name="Created", value=f"<t:{clan['created_at']}:d>", inline=True)

        # Build member list with privacy check
        m_list = ""
        for m in members:
            if m['is_private']:
                m_list += f"{'👑' if m['id'] == clan['owner_id'] else '👤'} Anonymous\n"
            else:
                m_list += f"{'👑' if m['id'] == clan['owner_id'] else '👤'} <@{m['id']}>: **{m['total_wagered']:.2f}** pts\n"

        embed.add_field(name=f"Members ({len(members)}/5)", value=m_list or "No members", inline=False)
        embed.set_footer(text="AutoBet", icon_url=self.bot.user.avatar.url)

        view = ClanDashboardView(self.bot, clan['id'], clan['owner_id'], ctx.author.id)
        conn.close()

        await ctx.reply(embed=embed, view=view)

    @commands.command(name="clanlb")
    async def clanlb(self, ctx):
        """View clan leaderboard"""
        conn = ClanDB.get_conn()

        clans = conn.execute("""
        SELECT c.*,
        (SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id = c.id) as member_count,
        (SELECT SUM(cm.contribution) FROM clan_members cm WHERE cm.clan_id = c.id) as mw
        FROM clans c
        ORDER BY mw DESC
        """).fetchall()

        conn.close()

        if not clans:
            return await ctx.reply("No clans found.")

        pages = [clans[i:i + 5] for i in range(0, len(clans), 5)]

        view = ClanLeaderboardView(pages, self.bot)
        view.message = await ctx.reply(embed=await view.get_page_embed(), view=view)

async def setup(bot):
    await bot.add_cog(Clans(bot))