import discord
from discord.ext import commands
from discord.ui import View, Button
import datetime
import asyncio
from services.db import get_conn
from services.rates import get_ltc_price

# 🔒 GLOBAL RACE TOGGLE
RACE_ENABLED = False

# 💰 STATIC REWARDS
REWARDS = {
    1: "$35",
    2: "$20",
    3: "$10",
    4: "$5", 5: "$5", 6: "$5", 7: "$5", 8: "$5", 9: "$5", 10: "$5"
}


class RacePagination(View):
    def __init__(self, bot):
        super().__init__(timeout=60)
        self.bot = bot

    @discord.ui.button(emoji="◀", style=discord.ButtonStyle.secondary)
    async def prev(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("You're viewing older messages", ephemeral=True)

    @discord.ui.button(label="Now", style=discord.ButtonStyle.primary)
    async def current(self, interaction: discord.Interaction, button: Button):
        await interaction.response.defer()

    @discord.ui.button(emoji="▶", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("You're viewing older messages", ephemeral=True)


class Race(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def get_week_range(self):
        today = datetime.date.today()
        start = today - datetime.timedelta(days=today.weekday())
        end = start + datetime.timedelta(days=6)
        return f"{start.strftime('%m/%d/%Y')} - {end.strftime('%m/%d/%Y')}"

    async def get_user_display_name(self, user_id: int, user_cache: dict) -> str:
        """
        Resolve user ID to a proper Display Name with caching.
        Mentions (<@id>) do NOT work in Embed Titles, so we must use names.
        """
        # Check cache first
        if user_id in user_cache:
            user_obj = user_cache[user_id]
            return user_obj.display_name if user_obj else f"User {user_id}"
        
        try:
            # Try to get from cache first (fastest)
            user_obj = self.bot.get_user(user_id)
            
            # If not cached, fetch from API
            if not user_obj:
                user_obj = await self.bot.fetch_user(user_id)
            
            # Store in cache for this command execution
            user_cache[user_id] = user_obj
            return user_obj.display_name
            
        except (discord.NotFound, discord.HTTPException):
            # User not found or API error
            user_cache[user_id] = None
            return f"User {user_id}"

    @commands.command(name="race")
    async def race(self, ctx):
        # ❌ CHECK IF DISABLED
        if not RACE_ENABLED:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Command Disabled",
                description="This command is currently disabled by the bot administrators and cannot be used by anyone.",
                color=0xe74c3c
            )
            embed.set_footer(text="AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user else None)
            return await ctx.reply(embed=embed, mention_author=True)

        # ✅ PROCEED IF ENABLED
        ltc_price = await get_ltc_price()
        conn = get_conn()

        # Sort by monthly_games as seen in the images
        users = conn.execute("""
            SELECT id, monthly_wagered, monthly_games
            FROM users
            WHERE monthly_games > 0
            ORDER BY monthly_games DESC
            LIMIT 10
        """).fetchall()

        conn.close()

        week_range = self.get_week_range()
        embed = discord.Embed(
            title=f"ℹ️ | Weekly Race | {week_range} 🏁",
            color=0x3498db
        )

        # Initialize user cache for this command execution
        user_cache = {}

        for i, user in enumerate(users, 1):
            uid = int(user['id'])  # Ensure it's an integer
            games = user['monthly_games']
            pts = user['monthly_wagered']

            # Formatting logic matching images
            ltc_val = pts / 10000
            usd_val = ltc_val * ltc_price
            reward = REWARDS.get(i, "$0")
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"#{i}"

            field_value = (
                f"┕ 🎮 {games:,} games played\n"
                f"┕ 💰 {pts:,.0f} pts | {ltc_val:.4f} LTC (~${usd_val:.2f})"
            )

            # ✅ FIXED: Get Display Name instead of Mention
            # Mentions do not render in Embed Titles/Names
            user_name = await self.get_user_display_name(uid, user_cache)

            embed.add_field(
                name=f"{medal} {user_name} ({reward} reward)",
                value=field_value,
                inline=False
            )

        embed.set_footer(text="🟢 Currently running • AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user else None)
        view = RacePagination(self.bot)
        
        await ctx.reply(
            embed=embed,
            view=view,
            mention_author=True
        )


async def setup(bot):
    await bot.add_cog(Race(bot))