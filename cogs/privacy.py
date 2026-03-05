import discord
from discord.ext import commands
from discord.ui import View, Button
import sqlite3
from pathlib import Path

# Database path (matching your existing structure)
DB_PATH = "database/wallet.db"

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# Helper function for other cogs to use
def is_user_private(user_id: int) -> bool:
    conn = get_db_connection()
    user = conn.execute("SELECT is_private FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if user:
        return bool(user['is_private'])
    return False

class PrivacyView(View):
    def __init__(self, user_id, current_status):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.current_status = current_status # True for Private, False for Public
        self.update_buttons()

    def update_buttons(self):
        # Clear existing buttons to refresh state
        self.clear_items()
        
        # Public Button (Green)
        public_btn = Button(
            label="Set account public", 
            style=discord.ButtonStyle.green, 
            disabled=not self.current_status
        )
        public_btn.callback = self.set_public
        
        # Private Button (Red)
        private_btn = Button(
            label="Set account private", 
            style=discord.ButtonStyle.secondary, 
            disabled=self.current_status
        )
        private_btn.callback = self.set_private
        
        self.add_item(public_btn)
        self.add_item(private_btn)

    async def update_message(self, interaction: discord.Interaction):
        conn = get_db_connection()
        conn.execute("UPDATE users SET is_private = ? WHERE id = ?", (int(self.current_status), self.user_id))
        conn.commit()
        conn.close()
        
        self.update_buttons()
        embed = PrivacyCog.create_privacy_embed(self.current_status)
        await interaction.response.edit_message(embed=embed, view=self)

    async def set_public(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("This is not your menu!", ephemeral=True)
        self.current_status = False
        await self.update_message(interaction)

    async def set_private(self, interaction: discord.Interaction):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("This is not your menu!", ephemeral=True)
        self.current_status = True
        await self.update_message(interaction)

class PrivacyCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.init_db()

    def init_db(self):
        """Ensure the privacy column exists in the users table."""
        conn = get_db_connection()
        try:
            conn.execute("ALTER TABLE users ADD COLUMN is_private INTEGER DEFAULT 0")
            conn.commit()
        except sqlite3.OperationalError:
            # Column already exists
            pass
        conn.close()

    @staticmethod
    def create_privacy_embed(is_private):
        if is_private:
            embed = discord.Embed(title="Privacy Settings", color=0x2b2d31)
            embed.description = (
                "**Current Status:** 🔒 Private\n\n"
                "> No one can view your balance or interact with your activity. "
                "Your games will not be posted publicly. You won't be added to anyone's thread."
            )
        else:
            embed = discord.Embed(title="Privacy Settings", color=0x2b2d31)
            embed.description = (
                "**Current Status:** 🌍 Public\n\n"
                "> Everyone can view your balance and interact with your activity. "
                "Your games will be posted publicly. You will also could get added to user's threads."
            )
        embed.set_footer(text="AutoBet", icon_url="https://i.imgur.com/your_logo_here.png") # Replace with actual bot logo URL
        return embed

    @commands.command(name="privacy")
    async def privacy(self, ctx):
        # Ensure user exists and get status
        user_id = ctx.author.id
        conn = get_db_connection()
        user = conn.execute("SELECT is_private FROM users WHERE id = ?", (user_id,)).fetchone()
        
        # If user doesn't exist in DB, create them (handled by your ensure_user usually)
        status = bool(user['is_private']) if user else False
        conn.close()

        embed = self.create_privacy_embed(status)
        view = PrivacyView(user_id, status)
        await ctx.reply(embed=embed, view=view)

async def setup(bot):
    await bot.add_cog(PrivacyCog(bot))