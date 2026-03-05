import discord
from discord.ext import commands, tasks
import sqlite3
import random
import datetime
import json
from pathlib import Path
from services.db import get_conn, ensure_user, get_balance, change_balance

# Load Config
BASE_DIR = Path(__file__).parents[1]
CONFIG_PATH = BASE_DIR / "config" / "config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

# FIX: LOTTERY_CHANNEL_ID Validation at load
try:
    LOTTERY_CHANNEL_ID = int(config.get("LOTTERY_CHANNEL_ID", 0))
except (ValueError, TypeError):
    LOTTERY_CHANNEL_ID = 0

DAILY_LIMIT = config.get("DAILY_LOTTERY_LIMIT", 5000)
LOTTERY_TAX = config.get("LOTTERY_TAX", 1)

class Lottery(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.init_lottery_db()
        self.last_state_hash = None # FIX: Reduce unnecessary API spam
        
        if LOTTERY_CHANNEL_ID == 0:
            print("[Warning] LOTTERY_CHANNEL_ID is not configured. Results won't be announced.")
        
        self.lottery_loop.start()

    def init_lottery_db(self):
        conn = get_conn()
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS lottery_pool (
                user_id INTEGER PRIMARY KEY,
                tickets INTEGER DEFAULT 0,
                last_buy_date TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS lottery_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        conn.commit()
        conn.close()

    def get_meta(self, key, default=None):
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT value FROM lottery_meta WHERE key=?", (key,))
        row = c.fetchone()
        conn.close()
        # FIX: safe sqlite row unpack
        return row['value'] if row else default

    def set_meta(self, key, value):
        conn = get_conn()
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO lottery_meta (key, value) VALUES (?, ?)", (key, str(value)))
        conn.commit()
        conn.close()

    def get_pool_stats(self):
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT SUM(tickets), COUNT(user_id) FROM lottery_pool")
        row = c.fetchone()
        conn.close()
        # FIX: safe sqlite row unpack
        jackpot = row[0] if row and row[0] else 0
        players = row[1] if row and row[1] else 0
        return jackpot, players

    def get_user_tickets(self, uid):
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT tickets FROM lottery_pool WHERE user_id=?", (uid,))
        row = c.fetchone()
        conn.close()
        # FIX: safe sqlite row unpack
        return row['tickets'] if row else 0

    @tasks.loop(minutes=1)
    async def lottery_loop(self):
        """Background task to check for draw time and update info message."""
        if LOTTERY_CHANNEL_ID == 0:
            return

        # FIX: Consistent UTC timing
        now = datetime.datetime.now(datetime.timezone.utc)
        last_draw_str = self.get_meta("last_draw_date", "2000-01-01")
        last_draw = datetime.datetime.strptime(last_draw_str, "%Y-%m-%d").date()

        if now.date() > last_draw and now.hour >= config.get("LOTTERY_DRAW_HOUR_UTC", 0):
            await self.draw_winner()
            self.set_meta("last_draw_date", now.date().strftime("%Y-%m-%d"))

        # FIX: Update info message only on changes or every 15 mins
        if now.minute % 15 == 0 or self.last_state_hash == "FORCE":
            await self.update_lottery_info_message()

    async def draw_winner(self):
        channel = self.bot.get_channel(LOTTERY_CHANNEL_ID)
        if not channel: return

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT user_id, tickets FROM lottery_pool")
        rows = c.fetchall()

        if not rows:
            return

        # FIX: weighted selection without giant list
        total_tickets = sum(row["tickets"] for row in rows)
        pick = random.randint(1, total_tickets)
        
        winner_id = None
        current_sum = 0
        for row in rows:
            current_sum += row["tickets"]
            if pick <= current_sum:
                winner_id = row["user_id"]
                break
        
        total_jackpot = total_tickets
        payout = max(0, total_jackpot - LOTTERY_TAX)
        
        change_balance(winner_id, payout)
        
        c.execute("DELETE FROM lottery_pool")
        conn.commit()
        conn.close()

        embed = discord.Embed(title="✅🎉 Daily Lottery Winner!", color=0x2ecc71)
        embed.description = f"🎊 Congratulations <@{winner_id}>! You won **{payout} points**!"
        embed.add_field(name="💰 Total jackpot", value=f"{total_jackpot} points", inline=True)
        embed.add_field(name="📉 Tax deducted", value=f"{LOTTERY_TAX} points", inline=True)
        embed.set_footer(text="To buy lottery tickets, use .lottery <amount>. Each ticket costs 1 point.")
        
        # FIX: Safe user mentions
        await channel.send(
            content=f"<@{winner_id}>", 
            embed=embed,
            allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False)
        )
        self.last_state_hash = "FORCE"

    async def update_lottery_info_message(self):
        channel = self.bot.get_channel(LOTTERY_CHANNEL_ID)
        if not channel: return

        jackpot, players = self.get_pool_stats()
        
        # FIX: Consistent UTC
        now = datetime.datetime.now(datetime.timezone.utc)
        tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)
        diff = tomorrow - now
        hours_rem = int(diff.total_seconds() // 3600)

        # State check to prevent redundant API spam
        current_state_hash = f"{jackpot}-{players}-{hours_rem}"
        if self.last_state_hash == current_state_hash:
            return
        self.last_state_hash = current_state_hash

        embed = discord.Embed(title="ℹ️🎟️ Daily Lottery Info", color=0x3498db)
        embed.description = (
            f"⏰ Lottery ends **in {hours_rem} hours**\n\n"
            f"👥 Participants: **{players}**\n"
            f"💰 Jackpot: **{jackpot} points**\n\n"
            f"To buy lottery tickets, use `.lottery <amount>`. Each ticket costs 1 point."
        )
        embed.set_footer(text="BetRush", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)

        msg_id = self.get_meta("info_msg_id")
        if msg_id:
            try:
                msg = await channel.fetch_message(int(msg_id))
                await msg.edit(embed=embed)
            except:
                new_msg = await channel.send(embed=embed)
                self.set_meta("info_msg_id", new_msg.id)
        else:
            new_msg = await channel.send(embed=embed)
            self.set_meta("info_msg_id", new_msg.id)

    @commands.command(name="lottery")
    async def lottery(self, ctx, amount: str = None):
        # NOTE: Buying tickets is now allowed from ANY channel.
        
        user_id = ctx.author.id
        ensure_user(user_id)

        if amount is None:
            user_tickets = self.get_user_tickets(user_id)
            total_jackpot, total_players = self.get_pool_stats()
            chance = (user_tickets / total_jackpot * 100) if total_jackpot > 0 else 0

            embed = discord.Embed(title="ℹ️🎟️ Your Lottery Info", color=0x3498db)
            embed.description = (
                f"**Your tickets:** {user_tickets} tickets\n"
                f"**Total jackpot:** {total_jackpot} tickets\n"
                f"**Your chance:** {chance:.3f}%\n"
                f"**Total players:** {total_players}\n\n"
                f"**Example:** `.lottery <amount>` to buy more tickets.\n"
                f"Each ticket costs 1 point, and you can buy up to {DAILY_LIMIT} tickets in total each day."
            )
            embed.set_footer(text="BetRush", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)
            return await ctx.reply(embed=embed, mention_author=True)

        try:
            qty = int(amount)
        except ValueError:
            return await ctx.reply("❌ Please enter a valid number of tickets.")

        if qty < 1:
            return await ctx.reply("❌ You must buy at least 1 ticket.")

        bal = get_balance(user_id)
        if bal < qty:
            return await ctx.reply(f"❌ You don't have enough points. You need **{qty} points**.")

        # FIX: Consistent UTC daily reset for buying limit
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT tickets, last_buy_date FROM lottery_pool WHERE user_id=?", (user_id,))
        row = c.fetchone()
        
        current_tickets = 0
        if row:
            # FIX: Safe row unpack
            if row['last_buy_date'] == today:
                current_tickets = row['tickets']

        if (current_tickets + qty) > DAILY_LIMIT:
            remaining = max(0, DAILY_LIMIT - current_tickets)
            conn.close()
            return await ctx.reply(f"❌ Daily limit reached. You can only buy **{remaining}** more tickets today.")

        change_balance(user_id, -qty)
        
        c.execute("""
            INSERT INTO lottery_pool (user_id, tickets, last_buy_date) 
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET 
            tickets = CASE WHEN last_buy_date = excluded.last_buy_date THEN tickets + excluded.tickets ELSE excluded.tickets END,
            last_buy_date = excluded.last_buy_date
        """, (user_id, qty, today))
        
        conn.commit()
        conn.close()

        embed = discord.Embed(title="✅ Lottery Tickets Purchased", color=0x2ecc71)
        embed.description = f"You have successfully bought **{qty} tickets** for the lottery! 🎉"
        embed.set_footer(text="BetRush", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)
        
        await ctx.reply(embed=embed, mention_author=True)
        
        # Trigger an immediate info update in the main channel
        self.last_state_hash = "FORCE"
        await self.update_lottery_info_message()

async def setup(bot):
    await bot.add_cog(Lottery(bot))