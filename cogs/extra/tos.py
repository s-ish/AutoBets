import discord
from discord.ext import commands
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
USERS_FILE = BASE_DIR / "data" / "registered_users.json"

# Ensure data directory exists
USERS_FILE.parent.mkdir(exist_ok=True)

def load_users():
    """Load registered users from JSON"""
    if USERS_FILE.exists():
        with open(USERS_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_users(users):
    """Save registered users to JSON"""
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f, indent=4)

def is_registered(user_id):
    """Check if user is registered"""
    users = load_users()
    return str(user_id) in users

def register_user(user_id):
    """Register a new user"""
    users = load_users()
    users[str(user_id)] = {"registered": True}
    save_users(users)

class TOSRegistration(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def check_first_time(self, user_id: int):
        """
        Check if user is first time - returns (is_blocked, embed_msg, embed_reg)
        Similar to panic mode check system
        """
        if is_registered(user_id):
            return False, None, None
        
        # First time user - create embeds
        tos_msg = "-# By using Auto Bet, you agree to our Terms of Service, which can be found by typing `.tos`."
        
        reg_embed = discord.Embed(
            title="<:yes:1462481851057967299> First Time Registration!",
            description="You have been Registered In system successfully.",
            color=0x00FF00
        )
        
        reg_embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        
        # Register the user
        register_user(user_id)
        
        return True, tos_msg, reg_embed

    @commands.command(name="tos")
    async def tos(self, ctx):
        """Display Terms of Service"""
        
        embed = discord.Embed(
            title="<:warn:1457486989778747433> Auto Bet — Terms Of Service",
            description=(
                "-# By using the Auto Bet Casino Bot, you acknowledge and agree to these Terms of Service. "
                "These terms may change at any time without prior notice, and it is your responsibility to check them frequently. "
                "Non-compliance may result in immediate account suspension or permanent banning. Please gamble responsibly.\n\n"
                
                "### Must be 18+\n"
                "-# MUST be 18+ or legal gambling age in your region (whichever is higher)\n"
                "-# You certify you meet age requirements by using Auto Bet\n"
                "-# Minors = permanent ban, no refunds\n"
                "-# WE ARE NOT LIABLE if minors use this - that's on the user/guardians\n\n"
                
                "**Gamble at Your Own Risk**\n"
                "-# YOU CAN LOSE EVERYTHING - All gambling at your own risk\n"
                "-# We're NOT responsible for losses or financial consequences\n"
                "-# Gambling is addictive - only bet what you can afford to lose\n"
                "-# No winning guarantees - pure chance games\n"
                "-# Technical issues may cause losses - not our problem\n\n"
                
                "**Your Legal Responsibility**\n"
                "-# YOU'RE 100% RESPONSIBLE for ensuring gambling/crypto is legal where you live\n"
                "-# We DON'T verify legality in your location\n"
                "-# You MUST follow ALL local/federal gambling and crypto laws\n"
                "-# You handle your own tax reporting\n"
                "-# IF ILLEGAL WHERE YOU LIVE = DON'T USE Auto Bet\n\n"
                
                "**Zero Liability**\n"
                "Auto Bet IS NOT LIABLE FOR:\n"
                "-# Your actions, losses, or law violations\n"
                "-# Minors using this (your responsibility, NOT ours)\n"
                "-# Reports to Discord/authorities about users\n"
                "-# Server bans from YOUR violations\n"
                "-# Crypto losses, theft, or transaction errors\n"
                "-# YOU GET REPORTED = YOU'RE ON YOUR OWN\n\n"
                
                "**Crypto Terms**\n"
                "-# All LTC/crypto transactions are IRREVERSIBLE - no refunds ever\n"
                "-# You're responsible for wallet security\n"
                "-# Network fees/delays are out of our control\n"
                "-# YOU MUST PAY TAXES ON WINNINGS\n\n"
                
                "**Prohibited = Ban**\n"
                "-# Underage use | Use from illegal regions | Multi-accounting\n"
                "-# Botting/scripting | Exploiting bugs | Cheating\n"
                "-# Money laundering | Harassment\n\n"
                
                "**You Protect Us**\n"
                "-# YOU defend us against any claims/lawsuits from YOUR actions\n"
                "-# YOU pay all legal fees if we get sued because of you\n"
                "-# You hold us harmless from everything\n\n"
                
                "**Our Rights**\n"
                "-# Can terminate service anytime | Can ban anyone anytime\n"
                "-# Can change terms anytime | Can confiscate violator funds\n"
                "-# NO REFUNDS FOR ANY REASON\n\n"
                
                "**CRITICAL: Minor Gambling Reports**\n"
                "-# If a minor gambles and gets reported to Discord/authorities:\n"
                "-# The MINOR is responsible - NOT us\n"
                "-# The USER is responsible - NOT us\n"
                "-# Parents/guardians are responsible - NOT us\n"
                "-# We assume ZERO liability. You're exposed, not us.\n\n"
                
                "### By Using Our Bot You Confirm:\n"
                "-# ✓ 18+ and legal | ✓ Gambling legal where you live\n"
                "-# ✓ Accept all risks | ✓ Won't hold us liable for ANYTHING\n"
                "-# ✓ Responsible for your actions | ✓ Transactions are permanent\n\n"
                
                "**DON'T AGREE? DON'T USE OUR SERVICE.**"
            ),
            color=0xFF0000
        )
        
        embed.set_footer(text="© 2026 Auto Bet - Terms of Service")
        
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(TOSRegistration(bot))