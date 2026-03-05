import discord
from discord.ext import commands
import json
import datetime
from pathlib import Path

# ═══════════════════════════════════════════════════════
#               AUTO PANIC MODE SYSTEM
# ═══════════════════════════════════════════════════════

class AutoPanicMode(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.config_path = Path("config/config.json")
        self.panic_data_path = Path("data/auto_panic_data.json")
        
        # Ensure data directory exists
        self.panic_data_path.parent.mkdir(exist_ok=True)
        
        # Load panic data
        self.panic_data = self.load_panic_data()
        
        # Check if we need to reset daily
        self.check_daily_reset()
        
    def load_config(self):
        """Load config.json to get owner/admin IDs"""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    
    def load_panic_data(self):
        """Load auto panic mode data"""
        if self.panic_data_path.exists():
            try:
                with open(self.panic_data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        
        # Default data
        return {
            "auto_panic_enabled": False,
            "auto_panic_active": False,
            "withdraw_limit_usd": 1000.0,
            "today_withdrawals_usd": 0.0,
            "last_reset_date": datetime.date.today().isoformat()
        }
    
    def save_panic_data(self):
        """Save auto panic mode data"""
        with open(self.panic_data_path, "w", encoding="utf-8") as f:
            json.dump(self.panic_data, f, indent=4)
    
    def is_owner_or_admin(self, user_id: int) -> bool:
        """Check if user is owner or admin"""
        config = self.load_config()
        owner_id = config.get("owner_id")
        admin_ids = config.get("admin_ids", [])
        return user_id == owner_id or user_id in admin_ids
    
    def check_daily_reset(self):
        """Reset withdrawals if it's a new day"""
        today = datetime.date.today().isoformat()
        last_reset = self.panic_data.get("last_reset_date", today)
        
        if today != last_reset:
            # New day - reset
            self.panic_data["today_withdrawals_usd"] = 0.0
            self.panic_data["last_reset_date"] = today
            self.panic_data["auto_panic_active"] = False
            self.save_panic_data()
            print(f"[AutoPanic] Daily reset completed for {today}")
    
    def track_withdrawal(self, amount_usd: float):
        """
        Track a withdrawal and check if auto panic should trigger
        Call this from withdraw.py after successful withdrawal
        """
        # Reset if needed
        self.check_daily_reset()
        
        # Add withdrawal
        self.panic_data["today_withdrawals_usd"] += amount_usd
        
        # Check if limit exceeded
        if self.panic_data.get("auto_panic_enabled", False):
            if self.panic_data["today_withdrawals_usd"] >= self.panic_data["withdraw_limit_usd"]:
                self.panic_data["auto_panic_active"] = True
                print(f"[AutoPanic] TRIGGERED! Withdrawals: ${self.panic_data['today_withdrawals_usd']:.2f} / ${self.panic_data['withdraw_limit_usd']:.2f}")
        
        self.save_panic_data()
    
    def check_auto_panic(self, user_id: int):
        """
        Check if auto panic mode is active
        Returns: (is_blocked: bool, embed: discord.Embed or None)
        """
        # Owner/admin can always use commands
        if self.is_owner_or_admin(user_id):
            return False, None
        
        # Check daily reset
        self.check_daily_reset()
        
        # Check if auto panic is active
        if self.panic_data.get("auto_panic_active", False):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> AUTO PANIC MODE ACTIVE",
                description=(
                    "All commands are temporarily disabled.\n"
                    "Only the bot owner can use commands during panic mode.\n"
                    "Please contact owner if you're seeing this!"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return True, embed
        
        return False, None
    
    @commands.command(name="autopanic")
    async def autopanic(self, ctx, status: str = None, limit: float = None):
        """Toggle auto panic mode on/off with withdraw limit"""
        
        # Check if user is owner/admin
        if not self.is_owner_or_admin(ctx.author.id):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Access Denied",
                description="Only bot owners and admins can use this command.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Invalid usage
        if status is None or status.lower() not in ["on", "off"]:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage",
                description=(
                    "**Usage:** `.autopanic <on/off> [limit]`\n\n"
                    "**Examples:**\n"
                    "`.autopanic on 1000` - Enable auto panic with $1000 limit\n"
                    "`.autopanic off` - Disable auto panic mode"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        new_status = status.lower() == "on"
        
        # If enabling, require limit
        if new_status:
            if limit is None or limit <= 0:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Invalid Limit",
                    description=(
                        "**You must specify a withdrawal limit (in USD) when enabling auto panic.**\n\n"
                        "**Example:** `.autopanic on 1000` (triggers after $1000 in withdrawals)"
                    ),
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name,
                    icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
            
            # Enable with limit
            self.panic_data["auto_panic_enabled"] = True
            self.panic_data["withdraw_limit_usd"] = limit
            self.panic_data["auto_panic_active"] = False  # Reset active status
            self.save_panic_data()
            
            embed = discord.Embed(
                title="🚨 AUTO PANIC MODE ENABLED",
                description=(
                    "**Auto panic mode is now ACTIVE.**\n\n"
                    f"✅ Withdraw Limit: **${limit:.2f} USD**\n"
                    f"✅ Current Withdrawals Today: **${self.panic_data['today_withdrawals_usd']:.2f} USD**\n\n"
                    "When daily withdrawals exceed the limit, panic mode will activate automatically.\n\n"
                    "Use `.autopanic off` to disable."
                ),
                color=0xff0000
            )
        else:
            # Disable
            self.panic_data["auto_panic_enabled"] = False
            self.panic_data["auto_panic_active"] = False
            self.save_panic_data()
            
            embed = discord.Embed(
                title="✅ AUTO PANIC MODE DISABLED",
                description=(
                    "**Auto panic mode is now INACTIVE.**\n\n"
                    "Withdrawal tracking will continue but won't trigger panic mode."
                ),
                color=0x2ecc71
            )
        
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="autopanicsettings")
    async def autopanicsettings(self, ctx):
        """View auto panic mode settings"""
        
        # Check daily reset
        self.check_daily_reset()
        
        enabled = self.panic_data.get("auto_panic_enabled", False)
        active = self.panic_data.get("auto_panic_active", False)
        limit = self.panic_data.get("withdraw_limit_usd", 0.0)
        today = self.panic_data.get("today_withdrawals_usd", 0.0)
        
        status_text = "🔴 ACTIVE (TRIGGERED)" if active else ("🟡 ENABLED (MONITORING)" if enabled else "🟢 DISABLED")
        
        # Calculate percentage
        percentage = (today / limit * 100) if limit > 0 else 0
        
        # Calculate time until reset
        now = datetime.datetime.now()
        tomorrow = datetime.datetime.combine(datetime.date.today() + datetime.timedelta(days=1), datetime.time.min)
        time_left = tomorrow - now
        hours_left = int(time_left.total_seconds() / 3600)
        
        embed = discord.Embed(
            title="🚨 Auto Panic Mode Settings",
            description=(
                f"**Status:** {status_text}\n\n"
                f"**Withdraw Limit:** ${limit:.2f} USD\n"
                f"**Today's Withdrawals:** ${today:.2f} USD ({percentage:.1f}%)\n"
                f"**Remaining:** ${max(0, limit - today):.2f} USD\n\n"
                f"**Resets in:** {hours_left} hours\n\n"
                "Use `.autopanic on <limit>` to enable or change limit.\n"
                "Use `.autopanic off` to disable."
            ),
            color=0xff0000 if active else (0xffa500 if enabled else 0x2ecc71)
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="resetautopanic")
    async def resetautopanic(self, ctx):
        """Manually reset auto panic (owner only)"""
        
        # Check if user is owner/admin
        if not self.is_owner_or_admin(ctx.author.id):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Access Denied",
                description="Only bot owners and admins can use this command.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Reset
        self.panic_data["today_withdrawals_usd"] = 0.0
        self.panic_data["auto_panic_active"] = False
        self.panic_data["last_reset_date"] = datetime.date.today().isoformat()
        self.save_panic_data()
        
        embed = discord.Embed(
            title="✅ Auto Panic Reset",
            description=(
                "**Auto panic has been manually reset.**\n\n"
                "✅ Today's withdrawals: $0.00\n"
                "✅ Panic status: INACTIVE\n\n"
                "Monitoring will continue if auto panic is enabled."
            ),
            color=0x2ecc71
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(AutoPanicMode(bot))