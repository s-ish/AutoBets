import discord
from discord.ext import commands
import sqlite3
from pathlib import Path
import json

# ======================
# CONFIG
# ======================
BASE_DIR = Path(__file__).parents[2]  # Go up 2 levels from cogs/extra/
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

OWNER_ID = config["owner_id"]
ADMIN_IDS = config.get("admin_ids", [])

DB_PATH = "database/wallet.db"

# Emojis
YES = "<:yes:1462481851057967299>"
ERROR = "<:error_0:1462409087915524282>"
WARN = "<:warn:1457486989778747433>"


# ======================
# DB HELPERS
# ======================
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def is_admin(user_id: int) -> bool:
    """Check if user is owner or admin"""
    return user_id == OWNER_ID or user_id in ADMIN_IDS


# ======================
# RESET FUNCTIONS
# ======================
def reset_user_wager(user_id: int):
    """Reset specific user's wager"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET total_wagered = 0 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_wager():
    """Reset everyone's wager"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET total_wagered = 0")
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def reset_user_stats(user_id: int):
    """Reset specific user's stats (wager, tips sent/received)"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        UPDATE users 
        SET total_wagered = 0, tips_sent = 0, tips_received = 0
        WHERE id = ?
    """, (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_stats():
    """Reset everyone's stats"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET total_wagered = 0, tips_sent = 0, tips_received = 0")
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def reset_user_balance(user_id: int):
    """Reset specific user's balance"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = 0 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_balance():
    """Reset everyone's balance"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = 0")
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def reset_user_rakeback(user_id: int):
    """Reset specific user's rakeback"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET rakeback = 0 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_rakeback():
    """Reset everyone's rakeback"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET rakeback = 0")
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def reset_user_rank(user_id: int):
    """Reset specific user's rank"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET last_rank_claimed = -1 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_rank():
    """Reset everyone's rank"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET last_rank_claimed = -1")
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def reset_user_all(user_id: int):
    """Reset everything for specific user (balance, wager, stats, rakeback, rank)"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        UPDATE users 
        SET balance = 0, total_wagered = 0, tips_sent = 0, tips_received = 0, 
            rakeback = 0, last_rank_claimed = -1
        WHERE id = ?
    """, (user_id,))
    conn.commit()
    conn.close()


def reset_everyone_all():
    """Reset everything for everyone"""
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        UPDATE users 
        SET balance = 0, total_wagered = 0, tips_sent = 0, tips_received = 0,
            rakeback = 0, last_rank_claimed = -1
    """)
    affected = c.rowcount
    conn.commit()
    conn.close()
    return affected


def delete_promo_code(code: str) -> bool:
    """Delete a promo code from database"""
    code = code.upper()
    conn = get_conn()
    c = conn.cursor()
    
    # Check if code exists
    c.execute("SELECT 1 FROM promo_codes WHERE code = ?", (code,))
    if not c.fetchone():
        conn.close()
        return False
    
    # Delete the code and its claims
    c.execute("DELETE FROM promo_claims WHERE code = ?", (code,))
    c.execute("DELETE FROM promo_codes WHERE code = ?", (code,))
    
    conn.commit()
    conn.close()
    return True


# ======================
# ADMIN COG
# ======================
class Admin(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="reset")
    async def reset(self, ctx, reset_type: str = None, target: str = None):
        """
        Admin command to reset user data
        Usage: 
        .reset wager <@user/userid/everyone>
        .reset stats <@user/userid/everyone>
        .reset bal <@user/userid/everyone>
        .reset rb <@user/userid/everyone>
        .reset rank <@user/userid/everyone>
        .reset all <@user/userid/everyone>
        """
        
        # Check if user is admin
        if not is_admin(ctx.author.id):
            embed = discord.Embed(
                description=f"{ERROR} You don't have permission to use this command.",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Check arguments
        if not reset_type or not target:
            embed = discord.Embed(
                title=f"{ERROR} Invalid Usage",
                description=(
                    "**Usage:**\n"
                    "`.reset wager <@user/userid/everyone>`\n"
                    "`.reset stats <@user/userid/everyone>`\n"
                    "`.reset bal <@user/userid/everyone>`\n"
                    "`.reset rb <@user/userid/everyone>`\n"
                    "`.reset rank <@user/userid/everyone>`\n"
                    "`.reset all <@user/userid/everyone>`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        reset_type = reset_type.lower()
        valid_types = ["wager", "stats", "bal", "balance", "rb", "rakeback", "rank", "all"]
        
        if reset_type not in valid_types:
            embed = discord.Embed(
                description=f"{ERROR} Invalid reset type. Use: `wager`, `stats`, `bal`, `rb`, `rank`, or `all`",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Normalize reset type
        if reset_type == "balance":
            reset_type = "bal"
        if reset_type == "rakeback":
            reset_type = "rb"
        
        # Handle "everyone" target
        if target.lower() == "everyone":
            # Confirmation warning for everyone
            embed = discord.Embed(
                title=f"{WARN} Confirmation Required",
                description=(
                    f"Are you sure you want to reset **{reset_type}** for **EVERYONE**?\n\n"
                    f"This action **CANNOT** be undone!\n\n"
                    f"Reply with `yes` to confirm or `no` to cancel."
                ),
                color=0xf39c12
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            await ctx.reply(embed=embed, mention_author=True)
            
            # Wait for confirmation
            def check(m):
                return m.author.id == ctx.author.id and m.channel.id == ctx.channel.id
            
            try:
                msg = await self.bot.wait_for('message', check=check, timeout=30.0)
                
                if msg.content.lower() != 'yes':
                    embed = discord.Embed(
                        description=f"{ERROR} Reset cancelled.",
                        color=0xe74c3c
                    )
                    return await ctx.reply(embed=embed, mention_author=True)
                
            except:
                embed = discord.Embed(
                    description=f"{ERROR} Confirmation timed out. Reset cancelled.",
                    color=0xe74c3c
                )
                return await ctx.reply(embed=embed, mention_author=True)
            
            # Execute reset for everyone
            affected = 0
            if reset_type == "wager":
                affected = reset_everyone_wager()
            elif reset_type == "stats":
                affected = reset_everyone_stats()
            elif reset_type == "bal":
                affected = reset_everyone_balance()
            elif reset_type == "rb":
                affected = reset_everyone_rakeback()
            elif reset_type == "rank":
                affected = reset_everyone_rank()
            elif reset_type == "all":
                affected = reset_everyone_all()
            
            embed = discord.Embed(
                title=f"{YES} Reset Successful",
                description=(
                    f"Successfully reset **{reset_type}** for **everyone**.\n"
                    f"Total users affected: **{affected}**"
                ),
                color=0x2ecc71
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Handle specific user (mention or ID)
        user_id = None
        user_mention = None
        
        # Check if it's a mention
        if ctx.message.mentions:
            user_id = ctx.message.mentions[0].id
            user_mention = ctx.message.mentions[0].mention
        else:
            # Try to parse as user ID
            try:
                user_id = int(target)
                try:
                    user = await self.bot.fetch_user(user_id)
                    user_mention = user.mention
                except:
                    user_mention = f"User ID: {user_id}"
            except ValueError:
                embed = discord.Embed(
                    description=f"{ERROR} Invalid target. Use `@user`, `userid`, or `everyone`.",
                    color=0xe74c3c
                )
                return await ctx.reply(embed=embed, mention_author=True)
        
        # Execute reset for specific user
        if reset_type == "wager":
            reset_user_wager(user_id)
        elif reset_type == "stats":
            reset_user_stats(user_id)
        elif reset_type == "bal":
            reset_user_balance(user_id)
        elif reset_type == "rb":
            reset_user_rakeback(user_id)
        elif reset_type == "rank":
            reset_user_rank(user_id)
        elif reset_type == "all":
            reset_user_all(user_id)
        
        embed = discord.Embed(
            title=f"{YES} Reset Successful",
            description=f"Successfully reset **{reset_type}** for {user_mention}.",
            color=0x2ecc71
        )
        embed.set_footer(
            text=self.bot.user.name if self.bot.user else "Auto Bet",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)

    @commands.command(name="deletecode")
    async def delete_code(self, ctx, code: str = None):
        """
        Delete a promo code
        Usage: .deletecode <code>
        """
        
        # Check if user is admin
        if not is_admin(ctx.author.id):
            embed = discord.Embed(
                description=f"{ERROR} You don't have permission to use this command.",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Check if code provided
        if not code:
            embed = discord.Embed(
                title=f"{ERROR} Invalid Usage",
                description="**Usage:** `.deletecode <code>`",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Try to delete the code
        success = delete_promo_code(code)
        
        if not success:
            embed = discord.Embed(
                description=f"{ERROR} Code `{code.upper()}` not found.",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        embed = discord.Embed(
            title=f"{YES} Code Deleted",
            description=f"Successfully deleted promo code: `{code.upper()}`",
            color=0x2ecc71
        )
        embed.set_footer(
            text=self.bot.user.name if self.bot.user else "Auto Bet",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)

    # ======================
    # ADD BALANCE
    # ======================
    @commands.command(name="add")
    async def add_balance(self, ctx, user: discord.User = None, amount: int = None):
        """Add points to a user's balance. Admin only."""
        if not is_admin(ctx.author.id):
            embed = discord.Embed(description=f"{ERROR} Access Denied.", color=0xe74c3c)
            return await ctx.reply(embed=embed, mention_author=True)

        if user is None or amount is None or amount <= 0:
            embed = discord.Embed(
                title=f"{ERROR} Invalid Usage",
                description="**Usage:** `.add <@user/id> <amount>`\n**Example:** `.add @Pharaoh 1000`",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)

        from services.db import change_balance, get_balance
        
        # Logic
        change_balance(user.id, amount)
        new_bal = get_balance(user.id)

        embed = discord.Embed(
            title=f"{YES} Balance Added",
            description=f"Successfully added **{amount:,} points** to {user.mention}.\n**New Balance:** {new_bal:,} points",
            color=0x2ecc71
        )
        embed.set_footer(text=self.bot.user.name, icon_url=self.bot.user.avatar.url)
        await ctx.reply(embed=embed, mention_author=True)

    # ======================
    # REMOVE BALANCE
    # ======================
    @commands.command(name="remove")
    async def remove_balance(self, ctx, user: discord.User = None, amount: int = None):
        """Remove points from a user's balance. Admin only."""
        if not is_admin(ctx.author.id):
            embed = discord.Embed(description=f"{ERROR} Access Denied.", color=0xe74c3c)
            return await ctx.reply(embed=embed, mention_author=True)

        if user is None or amount is None or amount <= 0:
            embed = discord.Embed(
                title=f"{ERROR} Invalid Usage",
                description="**Usage:** `.remove <@user/id> <amount>`\n**Example:** `.remove @Pharaoh 500`",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)

        from services.db import change_balance, get_balance, ensure_user
        
        ensure_user(user.id)
        current_bal = get_balance(user.id)

        if amount > current_bal:
            amount = current_bal

        change_balance(user.id, -amount)
        new_bal = get_balance(user.id)

        embed = discord.Embed(
            title=f"{YES} Balance Removed",
            description=f"Successfully removed **{amount:,} points** from {user.mention}.\n**New Balance:** {new_bal:,} points",
            color=0xe74c3c
        )
        embed.set_footer(text=self.bot.user.name, icon_url=self.bot.user.avatar.url)
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(Admin(bot))