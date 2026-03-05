import discord
from discord.ext import commands
import sqlite3
from pathlib import Path
import json
import datetime

# ======================
# CONFIG
# ======================
CONFIG = json.load(open(Path(__file__).parents[1] / "config" / "config.json"))
OWNER_ID = CONFIG["owner_id"]
ADMIN_IDS = CONFIG.get("admin_ids", [])

DB_PATH = "database/wallet.db"


# ======================
# DB HELPERS
# ======================
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_codes_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS promo_codes (
            code TEXT PRIMARY KEY,
            reward INTEGER,
            max_claims INTEGER,
            wager_req INTEGER,
            claims INTEGER DEFAULT 0
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS promo_claims (
            code TEXT,
            user_id INTEGER,
            PRIMARY KEY (code, user_id)
        )
    """)

    conn.commit()
    conn.close()


def is_admin(user_id: int) -> bool:
    """Check if user is owner or admin"""
    return user_id == OWNER_ID or user_id in ADMIN_IDS


# ======================
# COG
# ======================
class Codes(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        init_codes_db()

    # ------------------
    # ADMIN: MAKE CODE
    # ------------------
    @commands.command(name="make")
    async def make_code(
        self,
        ctx,
        code: str,
        reward: int,
        max_claims: int,
        wager_req: int = 0
    ):
        if not is_admin(ctx.author.id):
            return await ctx.reply(
                "❌ Only admins can use this command.",
                mention_author=True
            )

        code = code.upper()

        if reward <= 0 or max_claims <= 0 or wager_req < 0:
            return await ctx.reply(
                "❌ Invalid values.",
                mention_author=True
            )

        conn = get_conn()
        c = conn.cursor()

        # check if code already exists
        c.execute("SELECT 1 FROM promo_codes WHERE code=?", (code,))
        if c.fetchone():
            conn.close()
            return await ctx.reply(
                "❌ This code already exists.",
                mention_author=True
            )

        c.execute(
            """
            INSERT INTO promo_codes (code, reward, max_claims, wager_req)
            VALUES (?, ?, ?, ?)
            """,
            (code, reward, max_claims, wager_req)
        )

        conn.commit()
        conn.close()

        embed = discord.Embed(
            title="✅ Code Created",
            description=(
                f"**Code:** `{code}`\n"
                f"**Reward:** {reward} points\n"
                f"**Max Claims:** {max_claims}\n"
                f"**Wager Required:** {wager_req}"
            ),
            color=0x2b2d31
        )
        embed.set_footer(
            text=self.bot.user.name if self.bot.user else "AutoBet",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await ctx.reply(embed=embed, mention_author=True)

    # ------------------
    # USER: CLAIM CODE
    # ------------------
    @commands.command(name="claim")
    async def claim_code(self, ctx, code: str):
        code = code.upper()
        user_id = ctx.author.id

        conn = get_conn()
        c = conn.cursor()

        c.execute("SELECT * FROM promo_codes WHERE code=?", (code,))
        promo = c.fetchone()

        if not promo:
            conn.close()
            return await ctx.reply(
                embed=discord.Embed(
                    description="❌ Invalid code.",
                    color=0x2b2d31
                ),
                ephemeral=True
            )

        # max claims reached
        if promo["claims"] >= promo["max_claims"]:
            conn.close()
            return await ctx.reply(
                embed=discord.Embed(
                    description="❌ Max limit reached.",
                    color=0x2b2d31
                ),
                ephemeral=True
            )

        # already claimed
        c.execute(
            "SELECT 1 FROM promo_claims WHERE code=? AND user_id=?",
            (code, user_id)
        )
        if c.fetchone():
            conn.close()
            return await ctx.reply(
                embed=discord.Embed(
                    description="❌ You already claimed this code.",
                    color=0x2b2d31
                ),
                ephemeral=True
            )

        # wager requirement
        c.execute("SELECT total_wagered FROM users WHERE id=?", (user_id,))
        row = c.fetchone()
        total_wagered = row["total_wagered"] if row else 0

        if total_wagered < promo["wager_req"]:
            conn.close()
            return await ctx.reply(
                embed=discord.Embed(
                    description="❌ Wager requirement not met.",
                    color=0x2b2d31
                ),
                ephemeral=True
            )

        # SUCCESS
        c.execute(
            "INSERT INTO promo_claims (code, user_id) VALUES (?, ?)",
            (code, user_id)
        )
        c.execute(
            "UPDATE promo_codes SET claims = claims + 1 WHERE code=?",
            (code,)
        )
        c.execute(
            "UPDATE users SET balance = balance + ? WHERE id=?",
            (promo["reward"], user_id)
        )

        conn.commit()
        conn.close()

        embed = discord.Embed(
            title="✅ Code Claimed",
            description=f"You received **{promo['reward']} points**!",
            color=0x2b2d31
        )
        embed.set_footer(
            text=self.bot.user.name if self.bot.user else "AutoBet",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(Codes(bot))