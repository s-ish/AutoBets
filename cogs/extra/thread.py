import discord
from discord.ext import commands
import json
from pathlib import Path
from cogs.privacy import is_user_private

# Load config
CONFIG_PATH = Path(__file__).parents[2] / "config" / "config.json"
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

OWNER_ID = config["owner_id"]
ADMIN_IDS = config.get("admin_ids", [])

def footer(embed: discord.Embed, bot):
    """Add footer to embed"""
    embed.set_footer(
        text=bot.user.name,
        icon_url=bot.user.avatar.url if bot.user and bot.user.avatar else None
    )

def is_admin_or_owner(user_id: int) -> bool:
    """Check if user is admin or owner"""
    if user_id == OWNER_ID:
        return True
    return user_id in ADMIN_IDS

class ThreadManager(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        # Store user_id -> thread_id mapping
        self.user_threads = {}
    
    @commands.group(name="thread", invoke_without_command=True)
    async def thread(self, ctx):
        """Main thread command - shows help if no subcommand"""
        embed = discord.Embed(
            title="<:work:1456333910223880193> Thread Help",
            description=(
                "`.thread create` — Create a private thread\n"
                "`.thread view` — View your thread\n"
                "`.thread delete/close` — Delete a thread\n"
                "`.thread add @user(s)` — Add users\n"
                "`.thread remove @user(s)` — Remove users\n"
                "`.thread rename <name>` — Rename your thread"
            ),
            color=discord.Color.blue()
        )
        footer(embed, self.bot)
        await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="create")
    async def thread_create(self, ctx):
        """Create a private thread"""
        user_id = ctx.author.id
        
        # Check if user already has a thread
        if user_id in self.user_threads:
            thread_id = self.user_threads[user_id]
            try:
                thread = await self.bot.fetch_channel(thread_id)
                embed = discord.Embed(
                    title="<:yes:1462481851057967299> Thread Already Exists",
                    description=f"Thread already exists {thread.mention}",
                    color=discord.Color.blue()
                )
                footer(embed, self.bot)
                return await ctx.reply(embed=embed, mention_author=True)
            except:
                # Thread was deleted, remove from mapping
                del self.user_threads[user_id]
        
        # Create private thread
        thread = await ctx.channel.create_thread(
            name=f"{ctx.author.display_name}'s Thread",
            type=discord.ChannelType.private_thread,
            invitable=False
        )
        
        # Add owner
        owner = await self.bot.fetch_user(OWNER_ID)
        await thread.add_user(owner)
        
        # Add admins
        for admin_id in ADMIN_IDS:
            try:
                admin = await self.bot.fetch_user(admin_id)
                await thread.add_user(admin)
            except:
                pass
        
        # Add the user who created it
        await thread.add_user(ctx.author)
        
        # Store mapping
        self.user_threads[user_id] = thread.id
        
        # Send success embed
        embed = discord.Embed(
            title="<:yes:1462481851057967299> Thread Created",
            description=f"<:alert:1456340544069566476> Your thread {thread.mention}",
            color=discord.Color.green()
        )
        footer(embed, self.bot)
        await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="view")
    async def thread_view(self, ctx):
        """View your current thread"""
        user_id = ctx.author.id
        
        if user_id not in self.user_threads:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> No Thread Found",
                description="You don't have a thread. Use `.thread create` to create one.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        thread_id = self.user_threads[user_id]
        try:
            thread = await self.bot.fetch_channel(thread_id)
            embed = discord.Embed(
                title="<:work:1456333910223880193> Thread View",
                description=f"{thread.mention}",
                color=discord.Color.blue()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
        except:
            # Thread deleted
            del self.user_threads[user_id]
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Thread Not Found",
                description="Your thread was deleted.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="add")
    async def thread_add(self, ctx, members: commands.Greedy[discord.Member]):
        """Add users to your thread"""
        if not members:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage",
                description="Usage: `.thread add @user1 @user2 ...`",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        user_id = ctx.author.id
        
        if user_id not in self.user_threads:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> No Thread Found",
                description="You don't have a thread. Use `.thread create` to create one.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        thread_id = self.user_threads[user_id]
        try:
            thread = await self.bot.fetch_channel(thread_id)
            added_users = []
            
            for member in members:
                # --- ADDED PRIVACY CHECK ---
                if is_user_private(member.id):
                    continue  # Skip private users
                # ---------------------------
                try:
                    await thread.add_user(member)
                    added_users.append(member.display_name)
                except:
                    pass
            
            if added_users:
                description = "\n".join([f"`{name}` - Added <:yes:1462481851057967299>" for name in added_users])
                embed = discord.Embed(
                    title="<:yes:1462481851057967299> Thread Add",
                    description=description,
                    color=discord.Color.green()
                )
                footer(embed, self.bot)
                await ctx.reply(embed=embed, mention_author=True)
            else:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Failed to Add",
                    description="Could not add any users.",
                    color=discord.Color.red()
                )
                footer(embed, self.bot)
                await ctx.reply(embed=embed, mention_author=True)
        except:
            del self.user_threads[user_id]
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Thread Not Found",
                description="Your thread was deleted.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="remove")
    async def thread_remove(self, ctx, members: commands.Greedy[discord.Member]):
        """Remove users from your thread"""
        if not members:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage",
                description="Usage: `.thread remove @user1 @user2 ...`",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        user_id = ctx.author.id
        
        if user_id not in self.user_threads:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> No Thread Found",
                description="You don't have a thread.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        thread_id = self.user_threads[user_id]
        try:
            thread = await self.bot.fetch_channel(thread_id)
            removed_users = []
            
            for member in members:
                # Can't remove bots, owner, or admins
                if member.bot:
                    continue
                
                if member.id == OWNER_ID:
                    continue
                
                if member.id in ADMIN_IDS:
                    continue
                
                try:
                    await thread.remove_user(member)
                    removed_users.append(member.display_name)
                except:
                    pass
            
            if removed_users:
                description = "\n".join([f"`{name}` - Removed <:error_0:1462409087915524282>" for name in removed_users])
                embed = discord.Embed(
                    title="<:yes:1462481851057967299> Thread Remove",
                    description=description,
                    color=discord.Color.green()
                )
                footer(embed, self.bot)
                await ctx.reply(embed=embed, mention_author=True)
            else:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Failed to Remove",
                    description="Could not remove any users. (Can't remove bots, owner, or admins)",
                    color=discord.Color.red()
                )
                footer(embed, self.bot)
                await ctx.reply(embed=embed, mention_author=True)
        except:
            del self.user_threads[user_id]
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Thread Not Found",
                description="Your thread was deleted.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="rename")
    async def thread_rename(self, ctx, *, new_name: str):
        """Rename your thread"""
        if not new_name:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage",
                description="Usage: `.thread rename <name>`",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        user_id = ctx.author.id
        
        if user_id not in self.user_threads:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> No Thread Found",
                description="You don't have a thread.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        thread_id = self.user_threads[user_id]
        try:
            thread = await self.bot.fetch_channel(thread_id)
            await thread.edit(name=new_name)
            embed = discord.Embed(
                title="<:yes:1462481851057967299> Thread Renamed",
                description=f"Your thread now named `{new_name}`",
                color=discord.Color.green()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
        except:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Failed to Rename",
                description="Could not rename thread. It may have been deleted.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
    
    @thread.command(name="delete", aliases=["close"])
    async def thread_delete(self, ctx):
        """Delete your thread"""
        user_id = ctx.author.id
        
        if user_id not in self.user_threads:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> No Thread Found",
                description="You don't have a thread.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            return await ctx.reply(embed=embed, mention_author=True)
        
        thread_id = self.user_threads[user_id]
        try:
            thread = await self.bot.fetch_channel(thread_id)
            await thread.delete()
            del self.user_threads[user_id]
            embed = discord.Embed(
                title="<:yes:1462481851057967299> Thread Deleted",
                description="Your thread has been deleted.",
                color=discord.Color.green()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
        except:
            del self.user_threads[user_id]
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Thread Not Found",
                description="Thread was already deleted.",
                color=discord.Color.red()
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)

async def setup(bot):
    await bot.add_cog(ThreadManager(bot))