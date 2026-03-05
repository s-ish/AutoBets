import discord
from discord.ext import commands
import json
from pathlib import Path

# ═══════════════════════════════════════════════════════
#               PANIC MODE SYSTEM
# ═══════════════════════════════════════════════════════

class PanicMode(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.config_path = Path("config/config.json")
        self.panic_data_path = Path("data/panic_data.json")
        
        # Ensure data directory exists
        self.panic_data_path.parent.mkdir(exist_ok=True)
        
        # Load panic data
        self.panic_data = self.load_panic_data()
        
    def load_config(self):
        """Load config.json to get owner/admin IDs"""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    
    def load_panic_data(self):
        """Load panic mode data"""
        if self.panic_data_path.exists():
            try:
                with open(self.panic_data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        
        # Default data
        return {
            "manual_panic": False,
            "panic_cogs": []
        }
    
    def save_panic_data(self):
        """Save panic mode data"""
        with open(self.panic_data_path, "w", encoding="utf-8") as f:
            json.dump(self.panic_data, f, indent=4)
    
    def is_owner_or_admin(self, user_id: int) -> bool:
        """Check if user is owner or admin"""
        config = self.load_config()
        owner_id = config.get("owner_id")
        admin_ids = config.get("admin_ids", [])
        return user_id == owner_id or user_id in admin_ids
    
    def check_manual_panic(self, user_id: int):
        """
        Check if manual panic mode is active
        Returns: (is_blocked: bool, embed: discord.Embed or None)
        """
        # Owner/admin can always use commands
        if self.is_owner_or_admin(user_id):
            return False, None
        
        # Check if manual panic is active
        if self.panic_data.get("manual_panic", False):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> PANIC MODE ACTIVE",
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
    
    def check_cog_panic(self, cog_name: str, user_id: int):
        """
        Check if a specific cog is in panic mode
        Returns: (is_blocked: bool, embed: discord.Embed or None)
        """
        # Owner/admin can always use commands
        if self.is_owner_or_admin(user_id):
            return False, None
        
        # Check if this cog is in panic mode
        panic_cogs = self.panic_data.get("panic_cogs", [])
        if cog_name.lower() in [c.lower() for c in panic_cogs]:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> COG PANIC MODE",
                description=(
                    f"Commands in **{cog_name}** are temporarily locked.\n"
                    "Contact staff if this seems wrong."
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return True, embed
        
        return False, None
    
    @commands.command(name="panicmode")
    async def panicmode(self, ctx, status: str = None):
        """Toggle manual panic mode on/off"""
        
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
                    "**Usage:** `.panicmode <on/off>`\n\n"
                    "**Examples:**\n"
                    "`.panicmode on` - Enable panic mode\n"
                    "`.panicmode off` - Disable panic mode"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Toggle panic mode
        new_status = status.lower() == "on"
        self.panic_data["manual_panic"] = new_status
        self.save_panic_data()
        
        if new_status:
            # Panic mode enabled
            embed = discord.Embed(
                title="🚨 PANIC MODE ENABLED",
                description=(
                    "**Manual panic mode is now ACTIVE.**\n\n"
                    "✅ All commands are disabled for regular users.\n"
                    "✅ Only owners and admins can use commands.\n\n"
                    "Use `.panicmode off` to disable."
                ),
                color=0xff0000
            )
        else:
            # Panic mode disabled
            embed = discord.Embed(
                title="✅ PANIC MODE DISABLED",
                description=(
                    "**Manual panic mode is now INACTIVE.**\n\n"
                    "All commands are now available for everyone."
                ),
                color=0x2ecc71
            )
        
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="panicstatus")
    async def panicstatus(self, ctx):
        """Check panic mode status"""
        
        manual_status = "🔴 ACTIVE" if self.panic_data.get("manual_panic", False) else "🟢 INACTIVE"
        
        embed = discord.Embed(
            title="🚨 Panic Mode Status",
            description=(
                f"**Manual Panic Mode:** {manual_status}\n\n"
                "Use `.panicmode on/off` to toggle manual panic mode."
            ),
            color=0xff0000 if self.panic_data.get("manual_panic", False) else 0x2ecc71
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="paniccog", aliases=["pc"])
    async def paniccog(self, ctx, action: str = None, *, cog_name: str = None):
        """Lock/unlock specific cogs or check status"""
        
        # Check if user is owner/admin
        if not self.is_owner_or_admin(ctx.author.id):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Access Denied",
                description="This command is restricted to owners and admins only.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Show status if no arguments
        if action is None:
            panic_cogs = self.panic_data.get("panic_cogs", [])
            
            if not panic_cogs:
                # Show available cogs
                available = list(self.bot.cogs.keys())
                cog_list = ", ".join([f"`{c}`" for c in available[:10]])
                
                embed = discord.Embed(
                    title="🚨 Cog Panic Status",
                    description=f"No cogs are currently locked.\nAll cog commands are working normally.\n\n**Available cogs:**\n{cog_list}",
                    color=0x2ecc71
                )
            else:
                cog_list = "\n".join([f"• `{cog}`" for cog in panic_cogs])
                embed = discord.Embed(
                    title="🚨 Cog Panic Status",
                    description=f"**Locked Cogs:**\n{cog_list}\n\nUse `.pc disable <cog>` to unlock.",
                    color=0xff0000
                )
            
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        panic_cogs = self.panic_data.get("panic_cogs", [])
        
        # Handle DISABLE command
        if action.lower() == "disable":
            # Need cog name for disable
            if cog_name is None:
                available = list(self.bot.cogs.keys())
                cog_list = ", ".join([f"`{c}`" for c in available[:10]])
                
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Missing Cog Name",
                    description=(
                        "**Usage:** `.pc disable <cog_name>`\n\n"
                        f"**Available cogs:**\n{cog_list}"
                    ),
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name,
                    icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
            
            # Check if cog exists
            if cog_name not in self.bot.cogs:
                available = list(self.bot.cogs.keys())
                cog_list = ", ".join([f"`{c}`" for c in available[:10]])
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Cog Not Found",
                    description=f"**{cog_name}** doesn't exist.\n\n**Available cogs:**\n{cog_list}",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name,
                    icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
            
            # Check if it's actually locked
            if cog_name.lower() not in [c.lower() for c in panic_cogs]:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Not Locked",
                    description=f"**{cog_name}** isn't locked right now.",
                    color=0xe74c3c
                )
            else:
                # Remove the cog (case insensitive)
                panic_cogs = [c for c in panic_cogs if c.lower() != cog_name.lower()]
                self.panic_data["panic_cogs"] = panic_cogs
                self.save_panic_data()
                
                embed = discord.Embed(
                    title="✅ COG UNLOCKED",
                    description=f"**{cog_name}** commands are now available to everyone.",
                    color=0x2ecc71
                )
            
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Handle LOCK command (single argument like .pc Mines)
        else:
            # The action IS the cog name to lock
            target_cog = action
            
            # Check if cog exists
            if target_cog not in self.bot.cogs:
                available = list(self.bot.cogs.keys())
                cog_list = ", ".join([f"`{c}`" for c in available[:10]])
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Cog Not Found",
                    description=f"**{target_cog}** doesn't exist.\n\n**Available cogs:**\n{cog_list}",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name,
                    icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
            
            # Check if already locked
            if target_cog.lower() in [c.lower() for c in panic_cogs]:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Already Locked",
                    description=f"**{target_cog}** is already in panic mode.",
                    color=0xe74c3c
                )
            else:
                # Lock the cog
                panic_cogs.append(target_cog)
                self.panic_data["panic_cogs"] = panic_cogs
                self.save_panic_data()
                
                embed = discord.Embed(
                    title="🚨 COG LOCKED",
                    description=(
                        f"**{target_cog}** is now locked.\n\n"
                        f"Regular users can't use {target_cog} commands anymore.\n"
                        f"Use `.pc disable {target_cog}` to unlock it."
                    ),
                    color=0xff0000
                )
            
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(PanicMode(bot))