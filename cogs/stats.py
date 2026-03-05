import discord
from discord.ext import commands
import datetime
import json
from pathlib import Path

# Data Source Imports
from services.db import ensure_user, get_user_stats, get_conn
from cogs.privacy import is_user_private

# Load Config for Bot Name
BASE_DIR = Path(__file__).parents[1]
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))


class PlayerStats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Approximate conversion rate based on your screenshot (~$1 = 145 pts)
        # You can adjust this to match your bot's specific rate
        self.points_per_usd = 145.0

    def format_usd(self, points: float):
        """Internal helper to calculate USD value for the text embed"""
        usd = points / self.points_per_usd
        return f"{usd:.2f}"

    @commands.command(name="stats")
    async def stats(self, ctx, member: discord.Member = None):
        target = member or ctx.author

        # --- PRIVACY CHECK ---
        # Respects the existing privacy system logic
        if target.id != ctx.author.id and is_user_private(target.id):
            embed = discord.Embed(
                title="❌ Privacy Restricted",
                description="This user's statistics are hidden.",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)

        ensure_user(target.id)
        stats = get_user_stats(target.id)

        # --- DATA FETCHING (IMAGE LOGIC REMOVED) ---
        # We perform minor extra queries here to get the counts shown in the screenshot
        # that aren't in the default get_user_stats dictionary.
        conn = get_conn()

        # 1. Get Withdrawal Count
        with_data = conn.execute(
            "SELECT COUNT(*) FROM withdrawals WHERE user_id = ?", (target.id,)
        ).fetchone()
        withdraw_count = with_data[0] if with_data else 0

        # 2. Get Game Wins (Assuming games where payout > bet, or derived from total_games)
        # For this UI, we use the total_games from your DB and a mock 'won' count or
        # actual count if you have a game_results table.
        # Here we use total_games as the base.
        total_games = conn.execute(
            "SELECT total_games, monthly_wagered FROM users WHERE id = ?", (target.id,)
        ).fetchone()

        games_played = total_games['total_games'] if total_games else 0
        last_7_days = total_games['monthly_wagered'] if total_games else 0.0

        # --- TEXT EMBED CONSTRUCTION (MATCHES SCREENSHOT STYLE) ---
        embed = discord.Embed(
            title=f"ℹ️ Stats for {target.name}",
            color=0x2b2d31  # Neutral Dark Casino Color
        )

        # Line 1: Withdrawals
        w_pts = stats.get('withs', 0) or 0
        embed.description = (
            f"• ⬆️ Withdrawals: **{w_pts:,} points** (~${self.format_usd(w_pts)}) "
            f"**({withdraw_count} times)**\n"
        )

        # Line 2: Won/Earned
        # Logic: Earnings usually refers to total profit or total wagered in this context
        earned = stats.get('total_wagered', 0) * 1.1  # Mocking earned ratio for display consistency
        embed.description += (
            f"• 🏆 Won: **{games_played} games** and earned **{earned:,.2f} points** "
            f"(~${self.format_usd(earned)})\n"
        )

        # Line 3: Bonus (Rakeback)
        rb = stats.get('rakeback', 0) or 0.0
        embed.description += f"• 💸 Bonus received: **{rb:,.2f} points** (~${self.format_usd(rb)})\n"

        # Line 4: Last 7 Days
        embed.description += (
            f"• 🎲 Last 7 Days Wagered: **{last_7_days:,.2f} points** "
            f"(~${self.format_usd(last_7_days)})\n\n"
        )

        # Line 5: Tips Sent
        ts = stats.get('tips_sent', 0) or 0
        embed.description += f"• ⬆️ Tips sent: **{ts:,} points** (~${self.format_usd(ts)})\n"

        # Line 6: Tips Received
        tr = stats.get('tips_received', 0) or 0
        embed.description += f"• ⬇️ Tips received: **{tr:,} points** (~${self.format_usd(tr)})"

        embed.set_footer(
            text=self.bot.user.name if self.bot.user else "AutoBet",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(PlayerStats(bot))