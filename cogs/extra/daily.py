import discord
from discord.ext import commands
import json
import time
from pathlib import Path
from datetime import datetime

from services.db import ensure_user, get_balance, change_balance

# Config
BASE_DIR = Path(__file__).parents[2]  # Go up 2 levels: extra -> cogs -> Arrow
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

VANITY = config.get("DAILY_VANITY", "redrock")  # Add this to your config.json
DAILY_REWARD = 1  # 1 point per day
COOLDOWN_HOURS = 24


class CopyStatusButton(discord.ui.Button):
    def __init__(self, vanity):
        super().__init__(label="Copy custom status", style=discord.ButtonStyle.secondary)
        self.vanity = vanity
    
    async def callback(self, interaction: discord.Interaction):
        status_text = f"Best LTC Casino .gg/{self.vanity}"
        await interaction.response.send_message(status_text, ephemeral=True)


class CopyStatusView(discord.ui.View):
    def __init__(self, vanity):
        super().__init__(timeout=180)
        self.add_item(CopyStatusButton(vanity))


class Daily(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns = {}  # user_id -> last_claim_timestamp

    def check_custom_status(self, member: discord.Member) -> bool:
        """Check if user has the required custom status"""
        required_text = f"Best LTC Casino .gg/{VANITY}"
        
        print(f"[DEBUG] Checking status for {member.name}")
        print(f"[DEBUG] Member status: {member.status}")
        print(f"[DEBUG] Member activities: {member.activities}")
        
        # Check if user is online
        if member.status != discord.Status.online:
            print(f"[DEBUG] User is not online: {member.status}")
            return False
        
        # Check if member.activities exists (needs Presence Intent)
        if not member.activities:
            print(f"[DEBUG] No activities found")
            return False
        
        # Check custom status
        for activity in member.activities:
            print(f"[DEBUG] Activity type: {type(activity)}, Activity: {activity}")
            if isinstance(activity, discord.CustomActivity):
                # activity.name contains the custom status text
                status_text = activity.name if activity.name else ""
                print(f"[DEBUG] Custom status text: '{status_text}'")
                print(f"[DEBUG] Required text: '{required_text}'")
                if status_text.startswith(required_text):
                    print(f"[DEBUG] ✅ Status matches!")
                    return True
                else:
                    print(f"[DEBUG] ❌ Status doesn't match")
        
        print(f"[DEBUG] No matching custom status found")
        return False

    @commands.command(name="daily")
    async def daily(self, ctx):
        user = ctx.author
        ensure_user(user.id)
        
        # Check cooldown first
        now = time.time()
        last_claim = self.cooldowns.get(user.id, 0)
        time_left = (last_claim + (COOLDOWN_HOURS * 3600)) - now
        
        if time_left > 0:
            hours = int(time_left // 3600)
            minutes = int((time_left % 3600) // 60)
            
            embed = discord.Embed(
                title="<:LTC:1462088342504996865> Daily Reward — Cooldown",
                description=(
                    f"You already claimed your daily reward!\n\n"
                    f"<:Loss:1463923705196449948> Come back in **{hours}h {minutes}m** To claim next Daily Reward."
                ),
                color=0xffa500
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Check requirements
        balance = get_balance(user.id)
        has_balance = balance >= 1
        has_status = self.check_custom_status(user)
        
        # If requirements not met, show error
        if not has_balance or not has_status:
            balance_emoji = "✅" if has_balance else "❌"
            status_emoji = "✅" if has_status else "❌"
            
            embed = discord.Embed(
                title="<:Lose:1445695836112556072> Unable to claim Daily Reward!",
                description=(
                    f"{balance_emoji} Minimum 1 point in balance\n"
                    f"{status_emoji} Your custom status must start with `Best LTC Casino .gg/{VANITY}`\n\n"
                    f"-# note : your status must be online to claim rewards"
                ),
                color=0xff6b6b
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            view = CopyStatusView(VANITY)
            return await ctx.reply(embed=embed, view=view, mention_author=True)
        
        # All requirements met - give reward
        change_balance(user.id, DAILY_REWARD)
        self.cooldowns[user.id] = now
        new_balance = get_balance(user.id)
        
        embed = discord.Embed(
            title="<:yes:1462481851057967299> Daily Reward — Claimed!",
            description=(
                f"You claimed your daily reward!\n\n"
                f"**+{DAILY_REWARD} point** has been added to your balance!\n\n"
                f"<a:hearts1:1462729018104352822> Come after **{COOLDOWN_HOURS}h 0m** to claim next Daily Rewards.\n"
                f"New Balance: **{new_balance} points**"
            ),
            color=0x2ecc71
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
        
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(Daily(bot))