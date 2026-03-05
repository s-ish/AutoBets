import discord
from discord.ext import commands
from PIL import Image, ImageDraw
from io import BytesIO
import json
from pathlib import Path
from datetime import datetime, timedelta
import calendar

from services.db import ensure_user, get_balance, change_balance, get_monthly_deposits, claim_monthly, check_monthly_claimed
from services.fontloader import load_font
from services.rates import get_ltc_price

BASE_DIR = Path(__file__).parents[2]
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

MONTHLY_RATE = 0.01  # 1% rakeback


def format_number(num: float) -> str:
    """Format numbers with commas"""
    if num < 1:
        return f"{num:.4f}"
    return f"{int(round(num)):,}"


async def create_monthly_card(claimable_ltc: float, claimable_points: int, next_month_ltc: float, next_month_points: int, ltc_price: float) -> BytesIO:
    """Create monthly rewards card with blue/black theme"""
    width, height = 800, 450
    
    # Blue gradient background
    img = Image.new("RGB", (width, height), "#000000")
    draw = ImageDraw.Draw(img)
    
    # Create gradient effect
    for y in range(height):
        ratio = y / height
        r = int(26 * (1 - ratio))
        g = int(82 * (1 - ratio))
        b = int(118 * (1 - ratio))
        draw.rectangle([(0, y), (width, y + 1)], fill=(r, g, b))
    
    # Fonts
    title_font = load_font(40, bold=True)
    section_font = load_font(28, bold=True)
    value_font = load_font(50, bold=True)
    label_font = load_font(20)
    small_font = load_font(16)
    
    # Title
    draw.text((width // 2, 50), "MONTHLY REWARDS", fill="#ffffff", font=title_font, anchor="mm")
    
    # Divider
    draw.line((60, 100, width - 60, 100), fill="#1a5280", width=3)
    
    # Left side - Claimable
    left_x = width // 4
    draw.text((left_x, 140), "This Month", fill="#60a7db", font=section_font, anchor="mm")
    draw.text((left_x, 180), "Claimable", fill="#7a7a7a", font=label_font, anchor="mm")
    
    claimable_ltc_text = f"{claimable_ltc:.4f}"
    draw.text((left_x, 250), claimable_ltc_text, fill="#60a7db", font=value_font, anchor="mm")
    draw.text((left_x, 295), "LTC", fill="#7a7a7a", font=label_font, anchor="mm")
    
    claimable_points_text = format_number(claimable_points)
    draw.text((left_x, 340), f"{claimable_points_text} pts", fill="#ffffff", font=label_font, anchor="mm")
    
    claimable_usd = claimable_ltc * ltc_price
    draw.text((left_x, 370), f"≈ ${claimable_usd:.2f}", fill="#7a7a7a", font=small_font, anchor="mm")
    
    # Center divider
    draw.line((width // 2, 130, width // 2, 390), fill="#1a5280", width=2)
    
    # Right side - Next Month
    right_x = (width // 4) * 3
    draw.text((right_x, 140), "Next Month", fill="#60a7db", font=section_font, anchor="mm")
    draw.text((right_x, 180), "Estimated", fill="#7a7a7a", font=label_font, anchor="mm")
    
    next_month_ltc_text = f"{next_month_ltc:.4f}"
    draw.text((right_x, 250), next_month_ltc_text, fill="#60a7db", font=value_font, anchor="mm")
    draw.text((right_x, 295), "LTC", fill="#7a7a7a", font=label_font, anchor="mm")
    
    next_month_points_text = format_number(next_month_points)
    draw.text((right_x, 340), f"{next_month_points_text} pts", fill="#ffffff", font=label_font, anchor="mm")
    
    next_month_usd = next_month_ltc * ltc_price
    draw.text((right_x, 370), f"≈ ${next_month_usd:.2f}", fill="#7a7a7a", font=small_font, anchor="mm")
    
    # Watermark
    now = datetime.now().strftime("%b %d, %Y • %I:%M %p")
    draw.text((40, height - 25), "AutoBet • Monthly Rewards", fill="#4a4a4a", font=small_font, anchor="lm")
    draw.text((width - 40, height - 25), now, fill="#4a4a4a", font=small_font, anchor="rm")
    
    # Save to buffer
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


class ClaimMonthlyButton(discord.ui.Button):
    def __init__(self, claimable_points: int):
        super().__init__(label="Claim Monthly", style=discord.ButtonStyle.green, emoji="💰")
        self.claimable_points = claimable_points
    
    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.view.user_id:
            return await interaction.response.send_message("❌ This is not for you!", ephemeral=True)
        
        # Claim the monthly reward
        claim_monthly(interaction.user.id)
        change_balance(interaction.user.id, self.claimable_points)
        
        # Disable button
        self.disabled = True
        await interaction.response.edit_message(view=self.view)
        
        # Send success message
        new_balance = get_balance(interaction.user.id)
        await interaction.followup.send(
            f"<:yes:1462481851057967299> **Monthly reward claimed!**\n"
            f"**+{self.claimable_points} points** added to your balance!\n"
            f"New balance: **{new_balance} points**",
            ephemeral=True
        )


class MonthlyView(discord.ui.View):
    def __init__(self, user_id: int, claimable_points: int):
        super().__init__(timeout=180)
        self.user_id = user_id
        if claimable_points > 0:
            self.add_item(ClaimMonthlyButton(claimable_points))


class Monthly(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    
    @commands.command(name="monthly")
    async def monthly(self, ctx):
        user = ctx.author
        ensure_user(user.id)
        
        try:
            # Get LTC price
            ltc_price = await get_ltc_price()
        except:
            ltc_price = 100.0
        
        # Get last month's deposits (claimable)
        last_month_ltc = get_monthly_deposits(user.id, last_month=True)
        claimable_ltc = last_month_ltc * MONTHLY_RATE
        claimable_points = int((claimable_ltc * ltc_price) * 100)  # $1 = 100 points
        
        # Check if already claimed
        if check_monthly_claimed(user.id):
            claimable_ltc = 0
            claimable_points = 0
        
        # Get current month's deposits (next month preview)
        current_month_ltc = get_monthly_deposits(user.id, last_month=False)
        next_month_ltc = current_month_ltc * MONTHLY_RATE
        next_month_points = int((next_month_ltc * ltc_price) * 100)
        
        # Create card
        card = await create_monthly_card(
            claimable_ltc, 
            claimable_points, 
            next_month_ltc, 
            next_month_points,
            ltc_price
        )
        file = discord.File(card, filename="monthly.png")
        
        # Create embed
        embed = discord.Embed(
            title="<:crypto:1462091052155404447> Monthly Rewards",
            color=0x1a5280
        )
        embed.set_image(url="attachment://monthly.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
        
        # Create view with claim button if rewards available
        view = MonthlyView(user.id, claimable_points)
        
        await ctx.reply(embed=embed, file=file, view=view, mention_author=True)


async def setup(bot):
    await bot.add_cog(Monthly(bot))