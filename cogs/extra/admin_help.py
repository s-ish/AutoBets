import discord
from discord.ext import commands
import json
from pathlib import Path

BASE_DIR = Path(__file__).parents[2]
CONFIG_FILE = BASE_DIR / "config" / "config.json"

def load_config():
    """Load config from config/config.json"""
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {'owner_id': None, 'admin_ids': []}

def is_admin_or_owner(user_id: int) -> bool:
    """Check if user is owner or admin"""
    config = load_config()
    owner_id = config.get('owner_id')
    admin_ids = config.get('admin_ids', [])
    return user_id == owner_id or user_id in admin_ids

def get_admin_list():
    """Get formatted list of admins and owner"""
    config = load_config()
    owner_id = config.get('owner_id')
    admin_ids = config.get('admin_ids', [])
    
    admins = []
    if owner_id:
        admins.append(f"<@{owner_id}> (Owner)")
    for admin_id in admin_ids:
        admins.append(f"<@{admin_id}>")
    
    return "\n".join(admins) if admins else "None set"

def count_admin_commands():
    """Count total admin commands"""
    # Economy: add, remove, reset (7 types), deletecode, fakehouse, make, claim
    economy_cmds = 11
    # Profit Control: setrig, riguser, rigusers, profitmode, ultraprofit, triggered, resetsessions
    profit_cmds = 7
    # Panic: panicmode, panicstatus, paniccog, autopanic, autopanicsettings, resetautopanic
    panic_cmds = 6
    # Extra: revealseed, setchannel
    extra_cmds = 2
    
    return economy_cmds + profit_cmds + panic_cmds + extra_cmds

# ----------------------------
# Admin Help Select Menu
# ----------------------------
class AdminHelpSelect(discord.ui.Select):
    def __init__(self, author_id: int, bot):
        options = [
            discord.SelectOption(
                label="Economy",
                description="Economy & balance commands",
                emoji="💰"
            ),
            discord.SelectOption(
                label="Profit Control",
                description="Profit & rigging system",
                emoji="📊"
            ),
            discord.SelectOption(
                label="Panic",
                description="Panic mode controls",
                emoji="🚨"
            ),
            discord.SelectOption(
                label="Extra",
                description="Provably Fair & misc",
                emoji="⚙️"
            ),
        ]
        super().__init__(placeholder="Select a category…", options=options, row=0)
        self.author_id = author_id
        self.bot = bot

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message(
                "❌ Not your menu.", ephemeral=True
            )

        section = self.values[0]

        # ----------------------------
        # CATEGORY: ECONOMY
        # ----------------------------
        if section == "Economy":
            desc = (
                "**Economy & Balance Commands**\n\n"
                "**💵 Balance Management**\n"
                "`.add <@user> <amount>` — Add points to user\n"
                "`.remove <@user> <amount>` — Remove points from user\n\n"
                
                "**🔄 Reset Commands**\n"
                "`.reset wager <@user/userid/everyone>` — Reset wager\n"
                "`.reset stats <@user/userid/everyone>` — Reset stats\n"
                "`.reset bal <@user/userid/everyone>` — Reset balance\n"
                "`.reset rb <@user/userid/everyone>` — Reset rakeback\n"
                "`.reset rank <@user/userid/everyone>` — Reset rank\n"
                "`.reset all <@user/userid/everyone>` — Reset everything\n\n"
                
                "**🎫 Promo Codes**\n"
                "`.make <code> <reward> <max_claims> <wager_req>` — Create promo code\n"
                "`.deletecode <code>` — Delete a promo code\n\n"
                
                "**🏦 House Balance**\n"
                "`.fakehouse <amount>` — Set fake house balance offset\n"
                "`.fakehouse` — View current fake balance\n"
                "`.housebal` — View house balance (includes fake offset)"
            )

            embed = discord.Embed(
                title="💰 Economy Commands",
                description=desc,
                color=0x57F287
            )
            embed.set_footer(
                text=f"{self.bot.user.name} • Admin Only",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            view = discord.ui.View(timeout=120)
            view.add_item(AdminHelpSelect(self.author_id, self.bot))
            
            await interaction.response.edit_message(embed=embed, view=view)

        # ----------------------------
        # CATEGORY: PROFIT CONTROL
        # ----------------------------
        elif section == "Profit Control":
            desc = (
                "**Profit Control & Rigging System**\n\n"
                "**🎯 Global Rigging**\n"
                "`.setrig` — View current global rig status\n"
                "`.setrig <+/-percentage>` — Set global rig (-50 to +50)\n"
                "• Example: `.setrig +10` = 60% lose chance\n"
                "• Example: `.setrig -10` = 40% lose chance\n"
                "• Example: `.setrig 0` = Reset to 50%\n\n"
                
                "**👤 User-Specific Rigging**\n"
                "`.riguser` — View usage help\n"
                "`.riguser <@user> <+/-percentage>` — Set user rig\n"
                "• Example: `.riguser @player +5` = 55% lose\n"
                "• Example: `.riguser @player 0` = Remove rig\n"
                "`.rigusers` — View all rigged users\n\n"
                
                "**⚙️ Profit Modes**\n"
                "`.profitmode` — View status\n"
                "`.profitmode <on/off>` — Toggle profit mode (+1%)\n"
                "`.ultraprofit` — View status\n"
                "`.ultraprofit <on/off>` — Toggle ultra profit (+2%)\n\n"
                
                "**📋 Monitoring**\n"
                "`.triggered` — View last 10 triggered games\n"
                "`.resetsessions` — Reset all player sessions"
            )

            embed = discord.Embed(
                title="📊 Profit Control Commands",
                description=desc,
                color=0x5865F2
            )
            embed.set_footer(
                text=f"{self.bot.user.name} • Admin Only",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            view = discord.ui.View(timeout=120)
            view.add_item(AdminHelpSelect(self.author_id, self.bot))
            
            await interaction.response.edit_message(embed=embed, view=view)

        # ----------------------------
        # CATEGORY: PANIC
        # ----------------------------
        elif section == "Panic":
            desc = (
                "**Panic Mode Controls**\n\n"
                "**🚨 Manual Panic Mode**\n"
                "`.panicmode <on/off>` — Toggle manual panic mode\n"
                "• When ON: All commands disabled for regular users\n"
                "• Admins/Owner can still use commands\n"
                "`.panicstatus` — Check manual panic status\n\n"
                
                "**🔒 Cog-Specific Panic**\n"
                "`.paniccog` or `.pc` — View locked cogs\n"
                "`.pc <CogName>` — Lock a specific cog\n"
                "• Example: `.pc Mines` — Lock Mines cog\n"
                "`.pc disable <CogName>` — Unlock a cog\n"
                "• Example: `.pc disable Mines`\n\n"
                
                "**🤖 Auto Panic Mode**\n"
                "`.autopanic <on/off> [limit]` — Toggle auto panic\n"
                "• Example: `.autopanic on 1000` — Auto panic at $1000 withdrawals\n"
                "• Triggers when daily withdrawals exceed limit\n"
                "`.autopanicsettings` — View auto panic settings\n"
                "`.resetautopanic` — Manually reset auto panic\n"
                "• Resets daily withdrawal counter to $0"
            )

            embed = discord.Embed(
                title="🚨 Panic Mode Commands",
                description=desc,
                color=0xED4245
            )
            embed.set_footer(
                text=f"{self.bot.user.name} • Admin Only",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            view = discord.ui.View(timeout=120)
            view.add_item(AdminHelpSelect(self.author_id, self.bot))
            
            await interaction.response.edit_message(embed=embed, view=view)

        # ----------------------------
        # CATEGORY: EXTRA
        # ----------------------------
        else:  # Extra
            desc = (
                "**Provably Fair & Miscellaneous**\n\n"
                "**🔐 Provably Fair System**\n"
                "`.revealseed` — Manually reveal current server seed\n"
                "• Rotates to new seed immediately\n"
                "• Usually auto-rotates daily at 5:30 PM\n"
                "`.setchannel` — Set current channel for PF announcements\n"
                "• Seed reveals will be posted here\n\n"
                
                "**ℹ️ Info Commands**\n"
                "`.pf` or `.provablyfair` — View current server seed info\n"
                "`.verify <game_id>` — Verify a specific game (anyone)\n"
                "`.seeds` or `.mygames` — View recent games (anyone)\n"
                "`.clientseed <seed>` — Set custom client seed (anyone)\n\n"
                
                "**📝 Notes**\n"
                "• Provably Fair system runs automatically\n"
                "• Seeds rotate daily at 5:30 PM\n"
                "• All games are logged for verification"
            )

            embed = discord.Embed(
                title="⚙️ Extra Commands",
                description=desc,
                color=0xFEE75C
            )
            embed.set_footer(
                text=f"{self.bot.user.name} • Admin Only",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            view = discord.ui.View(timeout=120)
            view.add_item(AdminHelpSelect(self.author_id, self.bot))
            
            await interaction.response.edit_message(embed=embed, view=view)


# ----------------------------
# Admin Help Menu View
# ----------------------------
class AdminHelpMenu(discord.ui.View):
    def __init__(self, author_id: int, bot):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.add_item(AdminHelpSelect(author_id, bot))


# ----------------------------
# Admin Help Cog
# ----------------------------
class AdminHelp(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="ahelp")
    async def admin_help(self, ctx):
        """Admin help menu - Admins/Owner only"""
        
        # Check if user is admin or owner
        if not is_admin_or_owner(ctx.author.id):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Access Denied",
                description="This command is only available to bot owners and admins.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Get admin info
        total_cmds = count_admin_commands()
        admin_list = get_admin_list()
        
        desc = (
            f"<:economy:1463920640770969641> **Total Cmds:** {total_cmds}\n"
            f"<:economy:1463920640770969641> **Admins / Owners:**\n{admin_list}\n\n"
            "**Use dropdown menu to navigate**"
        )
        
        embed = discord.Embed(
            title="<:work:1456333910223880193> Admin Help Menu",
            description=desc,
            color=0x5865F2
        )
        embed.set_footer(
            text=f"{self.bot.user.name} • Admin Panel",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )
        
        await ctx.reply(
            embed=embed,
            view=AdminHelpMenu(ctx.author.id, self.bot),
            mention_author=True
        )


async def setup(bot):
    await bot.add_cog(AdminHelp(bot))