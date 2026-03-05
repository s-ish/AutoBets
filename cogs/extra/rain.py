import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime, timedelta
import uuid
import asyncio
import re

from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    get_conn
)

ACTIVE_RAINS = {}


def footer(embed: discord.Embed, bot):
    embed.set_footer(
        text=bot.user.name,
        icon_url=bot.user.avatar.url if bot.user and bot.user.avatar else None
    )


def has_deposited_last_7_days(user_id: int) -> bool:
    """Check if user has deposited in the last 7 days"""
    conn = get_conn()
    c = conn.cursor()
    
    seven_days_ago = int((datetime.now() - timedelta(days=7)).timestamp())
    
    c.execute("""
        SELECT COUNT(*) as count
        FROM deposits
        WHERE user_id = ? AND timestamp >= ?
    """, (user_id, seven_days_ago))
    
    result = c.fetchone()
    conn.close()
    
    return result["count"] > 0


def parse_time(time_str: str) -> int:
    """Parse time string like '1m', '30s', '2m' into seconds"""
    time_str = time_str.lower().strip()
    
    # Match pattern like "30s" or "2m"
    match = re.match(r'^(\d+)([sm])$', time_str)
    if not match:
        return None
    
    amount = int(match.group(1))
    unit = match.group(2)
    
    if unit == 's':
        return amount
    elif unit == 'm':
        return amount * 60
    
    return None


def format_time_remaining(seconds: int) -> str:
    """Format seconds into readable string"""
    if seconds >= 60:
        minutes = seconds // 60
        remaining_seconds = seconds % 60
        if remaining_seconds > 0:
            return f"{minutes} minute{'s' if minutes != 1 else ''} {remaining_seconds} second{'s' if remaining_seconds != 1 else ''}"
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    else:
        return f"{seconds} second{'s' if seconds != 1 else ''}"


# =======================
# RAIN VIEW
# =======================

class RainView(View):
    def __init__(self, rain_id, creator_id, amount, duration):
        super().__init__(timeout=None)  # Disable view timeout, we'll handle it manually
        self.rain_id = rain_id
        self.creator_id = creator_id
        self.amount = amount
        self.duration = duration
        self.participants = []
        self.message = None
        self.start_time = datetime.now()
        self.update_task = None
        self.end_task = None

    @discord.ui.button(label="Join Rain", style=discord.ButtonStyle.primary)
    async def join_rain(self, interaction: discord.Interaction, button: Button):
        user_id = interaction.user.id
        
        # Check if user is the creator
        if user_id == self.creator_id:
            await interaction.response.send_message("❌ You can't join your own rain!", ephemeral=True)
            return
        
        # Check if already joined
        if user_id in self.participants:
            await interaction.response.send_message("❌ You already joined this rain!", ephemeral=True)
            return
        
        # Check if user has deposited in last 7 days
        if not has_deposited_last_7_days(user_id):
            await interaction.response.send_message(
                "❌ You must have deposited in the last 7 days to join rain events!",
                ephemeral=True
            )
            return
        
        # Add participant
        self.participants.append(user_id)
        
        # Update embed
        await self.update_rain_embed(interaction)

    async def update_rain_embed(self, interaction: discord.Interaction):
        """Update the rain embed with current participants"""
        rain = ACTIVE_RAINS.get(self.rain_id)
        if not rain:
            return
        
        # Calculate time remaining
        elapsed = (datetime.now() - self.start_time).total_seconds()
        time_left = max(0, int(self.duration - elapsed))
        
        # Get participant names
        participant_names = []
        for uid in self.participants:
            try:
                user = await interaction.client.fetch_user(uid)
                participant_names.append(user.display_name)
            except:
                participant_names.append(f"User {uid}")
        
        participant_list = ", ".join(participant_names) if participant_names else "No participants yet"
        
        embed = discord.Embed(
            title="<a:hearts1:1462729018104352822> Rain Is Live",
            description=(
                f"**Rain sponsored by {rain['creator_name']}!**\n\n"
                f"<:crypto:1462091052155404447> Total Amount: {self.amount} points\n"
                f"<:Loss:1463923705196449948> Time Remaining: {format_time_remaining(time_left)}\n\n"
                f"<:peoples:1462417223586152630> Participants:\n{participant_list}"
            ),
            color=0x87CEEB  # Sky blue
        )
        footer(embed, interaction.client)
        
        await interaction.response.edit_message(embed=embed, view=self)

    async def start_countdown_updates(self, bot):
        """Update the embed every 10 seconds with countdown"""
        try:
            while True:
                await asyncio.sleep(10)
                
                rain = ACTIVE_RAINS.get(self.rain_id)
                if not rain or not self.message:
                    break
                
                # Calculate time remaining
                elapsed = (datetime.now() - self.start_time).total_seconds()
                time_left = max(0, int(self.duration - elapsed))
                
                # Stop updating if time is up
                if time_left <= 0:
                    break
                
                # Get participant names
                participant_names = []
                for uid in self.participants:
                    try:
                        user = await bot.fetch_user(uid)
                        participant_names.append(user.display_name)
                    except:
                        participant_names.append(f"User {uid}")
                
                participant_list = ", ".join(participant_names) if participant_names else "No participants yet"
                
                embed = discord.Embed(
                    title="<a:hearts1:1462729018104352822> Rain Is Live",
                    description=(
                        f"**Rain sponsored by {rain['creator_name']}!**\n\n"
                        f"<:crypto:1462091052155404447> Total Amount: {self.amount} points\n"
                        f"<:Loss:1463923705196449948> Time Remaining: {format_time_remaining(time_left)}\n\n"
                        f"<:peoples:1462417223586152630> Participants:\n{participant_list}"
                    ),
                    color=0x87CEEB  # Sky blue
                )
                footer(embed, bot)
                
                try:
                    await self.message.edit(embed=embed, view=self)
                except Exception:
                    break
        except asyncio.CancelledError:
            pass
        except Exception:
            pass

    async def on_timeout(self):
        """This won't be called since timeout=None, but keep it just in case"""
        pass

    async def end_rain_after_duration(self, bot):
        """End rain after the specified duration"""
        try:
            await asyncio.sleep(self.duration)
            await self.end_rain(bot)
        except asyncio.CancelledError:
            pass

    async def end_rain(self, bot):
        """Handle rain ending - distribute points"""
        rain = ACTIVE_RAINS.pop(self.rain_id, None)
        if not rain or not self.message:
            return
        
        # Cancel update task
        if self.update_task:
            self.update_task.cancel()
        
        # Disable all buttons
        for item in self.children:
            item.disabled = True
        
        # If no participants, refund creator
        if len(self.participants) == 0:
            change_balance(self.creator_id, self.amount)
            
            embed = discord.Embed(
                title="<a:hearts1:1462729018104352822> Rain Ended",
                description=(
                    f"Rain event by {rain['creator_name']} ended — no participants joined.\n\n"
                    f"**<:crypto:1462091052155404447> {self.amount} points refunded to {rain['creator_name']}**"
                ),
                color=0xff0000
            )
            footer(embed, bot)
            
            try:
                await self.message.edit(embed=embed, view=self)
            except:
                pass
            return
        
        # Calculate amount per person
        amount_per_person = self.amount // len(self.participants)
        
        # Distribute to all participants
        winner_names = []
        for uid in self.participants:
            change_balance(uid, amount_per_person)
            try:
                user = await bot.fetch_user(uid)
                winner_names.append(user.display_name)
            except:
                winner_names.append(f"User {uid}")
        
        winner_list = ", ".join(winner_names)
        
        embed = discord.Embed(
            title="<a:hearts1:1462729018104352822> Rain Ended!",
            description=(
                f"**Rain by {rain['creator_name']} has ended!**\n\n"
                f"<:crypto:1462091052155404447> Total Amount: {self.amount} points\n"
                f"<:peoples:1462417223586152630> Total Participants: {len(self.participants)}\n"
                f"<:Money1:1463919711472455781> Each Received: {amount_per_person} points\n\n"
                f"Winners:\n{winner_list}"
            ),
            color=0x00ff00
        )
        footer(embed, bot)
        
        try:
            await self.message.edit(embed=embed, view=self)
        except:
            pass


# =======================
# COMMAND
# =======================

class Rain(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def rain(self, ctx, amount: int = None, time_str: str = None):
        if amount is None or time_str is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    'Usage: ".rain <amount> <timer>".\n'
                    'Must Specify Timer in minutes!\n'
                    'Example: ".rain 1000 1m"'
                ),
                color=0xff0000
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
            return

        # Parse time
        duration = parse_time(time_str)
        if duration is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    'Usage: ".rain <amount> <timer>".\n'
                    'Must Specify Timer in minutes!\n'
                    'Example: ".rain 1000 1m"'
                ),
                color=0xff0000
            )
            footer(embed, self.bot)
            await ctx.reply(embed=embed, mention_author=True)
            return

        # Check time limits
        if duration < 10:
            await ctx.reply("❌ Rain duration must be at least 10 seconds!", mention_author=True)
            return
        
        if duration > 120:
            await ctx.reply("❌ Rain duration cannot exceed 2 minutes!", mention_author=True)
            return

        # Check amount
        if amount < 10:
            await ctx.reply("❌ Rain amount must be at least 10 points!", mention_author=True)
            return

        ensure_user(ctx.author.id)

        balance = get_balance(ctx.author.id)
        if balance < amount:
            await ctx.reply(f"❌ You don't have enough balance! Your balance: **{balance}** points", mention_author=True)
            return

        # Deduct amount
        change_balance(ctx.author.id, -amount)

        rain_id = str(uuid.uuid4())

        ACTIVE_RAINS[rain_id] = {
            "id": rain_id,
            "creator_id": ctx.author.id,
            "creator_name": ctx.author.display_name,
            "amount": amount,
            "duration": duration,
            "bot": self.bot
        }

        embed = discord.Embed(
            title="<a:hearts1:1462729018104352822> Rain Is Live",
            description=(
                f"**Rain sponsored by {ctx.author.display_name}!**\n\n"
                f"<:crypto:1462091052155404447> Total Amount: {amount} points\n"
                f"<:Loss:1463923705196449948> Time Remaining: {format_time_remaining(duration)}\n\n"
                f"<:peoples:1462417223586152630> Participants:\nNo participants yet"
            ),
            color=0x87CEEB  # Sky blue
        )
        footer(embed, self.bot)

        view = RainView(rain_id, ctx.author.id, amount, duration)
        message = await ctx.reply(embed=embed, view=view, mention_author=True)
        view.message = message
        
        # Start countdown update task
        view.update_task = asyncio.create_task(view.start_countdown_updates(self.bot))
        
        # Start end rain task (like setTimeout in JS)
        view.end_task = asyncio.create_task(view.end_rain_after_duration(self.bot))

    @rain.error
    async def rain_error(self, ctx, error):
        embed = discord.Embed(
            title="<:error_0:1462409087915524282> Invalid Usage!",
            description=(
                'Usage: ".rain <amount> <timer>".\n'
                'Must Specify Timer in minutes!\n'
                'Example: ".rain 1000 1m"'
            ),
            color=0xff0000
        )
        footer(embed, self.bot)
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(Rain(bot))