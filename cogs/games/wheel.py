import discord
from discord.ext import commands
import random
import asyncio
from PIL import Image, ImageDraw
from io import BytesIO
from datetime import datetime

from cogs.affiliate import track_affiliate_commission
from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit, add_rakeback, get_conn
from services.fontloader import load_font
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game


# ==============================
# PROFIT CONTROL
# ==============================
def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


# ==============================
# WHEEL CONFIGURATION
# ==============================
WHEEL_COLORS = [
    {"name": "YELLOW", "multiplier": 0.5, "weight": 30, "color": "#FFD700"},
    {"name": "WHITE", "multiplier": 1.0, "weight": 25, "color": "#FFFFFF"},
    {"name": "GREEN", "multiplier": 2.0, "weight": 20, "color": "#2ECC71"},
    {"name": "BLUE", "multiplier": 5.0, "weight": 4, "color": "#3498DB"},
    {"name": "GOLD", "multiplier": 10.0, "weight": 1, "color": "#FFA500"},
    {"name": "GREY", "multiplier": 0.0, "weight": 20, "color": "#808080"},
]

MIN_BET = 1
MAX_BET = 1000


def spin_wheel():
    """Randomly select a color based on weights"""
    colors = []
    weights = []
    for item in WHEEL_COLORS:
        colors.append(item)
        weights.append(item["weight"])
    
    result = random.choices(colors, weights=weights, k=1)[0]
    
    # Return both the result and its index
    index = WHEEL_COLORS.index(result)
    return result, index


def create_wheel_image(winning_index: int) -> BytesIO:
    """Create horizontal wheel PNG with winning color highlighted - AutoBet style"""
    
    # Dimensions
    width, height = 700, 200
    padding = 40  # Padding from edges
    gap = 8  # Gap between squares
    
    # Calculate square dimensions
    num_squares = len(WHEEL_COLORS)
    total_gap = gap * (num_squares - 1)
    available_width = width - (2 * padding)
    square_width = (available_width - total_gap) // num_squares
    square_height = 120
    
    # Create image with black background
    img = Image.new("RGB", (width, height), "#000000")
    draw = ImageDraw.Draw(img)
    
    # Font
    mult_font = load_font(28, bold=True)
    
    # Calculate starting position to center the squares
    start_x = padding
    square_y = (height - square_height) // 2 + 20  # Offset down a bit for arrow space
    
    # Draw each color square
    for i, color_data in enumerate(WHEEL_COLORS):
        x1 = start_x + (i * (square_width + gap))
        x2 = x1 + square_width
        y1 = square_y
        y2 = square_y + square_height
        
        # Create rounded rectangle
        radius = 15  # Corner radius
        fill_color = color_data["color"]
        
        # Draw rounded rectangle
        draw.rounded_rectangle(
            [x1, y1, x2, y2],
            radius=radius,
            fill=fill_color,
            outline=None
        )
        
        # If this is the winning square, add a white border
        if i == winning_index:
            draw.rounded_rectangle(
                [x1-3, y1-3, x2+3, y2+3],
                radius=radius+2,
                fill=None,
                outline="#FFFFFF",
                width=4
            )
        
        # Draw multiplier text
        mult_text = f"{color_data['multiplier']}x"
        
        # Text color - black for visibility on light colors
        text_color = "#000000"
        
        # Center text in square
        text_bbox = draw.textbbox((0, 0), mult_text, font=mult_font)
        text_width = text_bbox[2] - text_bbox[0]
        text_height = text_bbox[3] - text_bbox[1]
        text_x = x1 + (square_width - text_width) // 2
        text_y = y1 + (square_height - text_height) // 2
        
        draw.text((text_x, text_y), mult_text, fill=text_color, font=mult_font)
    
    # Add pointer arrow pointing DOWN at the winning square
    # Calculate arrow position above the winning square
    winning_square_center = start_x + (winning_index * (square_width + gap)) + (square_width // 2)
    arrow_y = square_y - 15  # Position above the squares
    arrow_points = [
        (winning_square_center, arrow_y + 25),  # Point (bottom)
        (winning_square_center - 15, arrow_y),  # Left corner (top)
        (winning_square_center + 15, arrow_y)   # Right corner (top)
    ]
    
    draw.polygon(arrow_points, fill="#FFFFFF", outline="#000000")
    
    # Save to buffer
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# ==============================
# WHEEL COG
# ==============================
class Wheel(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    
    @commands.command(name="wheel")
    async def wheel(self, ctx, bet_input: str = None):
        # ERROR 1 - Invalid Usage
        if bet_input is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.wheel <amount>`\n"
                    "**Example:** `.wheel 100` or `.wheel max`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        user = ctx.author
        ensure_user(user.id)
        balance = get_balance(user.id)
        
        # Parse bet input
        if bet_input.lower() in ["all", "max"]:
            bet = min(balance, MAX_BET)
        elif bet_input.lower() == "half":
            bet = min(balance // 2, MAX_BET)
        else:
            try:
                bet = int(bet_input)
            except ValueError:
                # ERROR 2 - Invalid Bet
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Invalid Bet!",
                    description="Please enter a valid positive number, `max`, `all`, or `half`.",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text="AutoBet",
                    icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
        
        # Validate bet
        if bet < MIN_BET:
            # ERROR 2 - Invalid Bet
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Bet!",
                description="Please enter a valid positive number, `max`, `all`, or `half`.",
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if bet > MAX_BET:
            # ERROR 2 - Invalid Bet
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Bet!",
                description="Please enter a valid positive number, `max`, `all`, or `half`.",
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # ERROR 4 - Insufficient Balance
        if bet > balance:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=(
                    f"**Your Bet:** {bet} points\n"
                    f"**Your Balance:** {balance} points\n\n"
                    "You don't have enough points!"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Deduct bet
        change_balance(user.id, -bet)
        add_wager(user.id, bet)
        add_rakeback(user.id, bet * 0.01)
        
        # ═══ TRACK AFFILIATE COMMISSION (MOVED HERE - AFTER BET IS VALIDATED & DEDUCTED) ═══
        track_affiliate_commission(ctx.author.id, bet)
        
        # ═══ GET PROVABLY FAIR SEEDS ═══
        pf_seeds = get_game_seeds(self.bot, user.id)
        
        # Spinning embed (NO FOOTER)
        spinning_embed = discord.Embed(
            title="<:black1cards:1462071082616881374> Wheel — Spinning...",
            description=(
                f" **The wheel is spinning...\n"
                f"Please wait a moment**\n\n"
                f" Your bet: **{bet} points**"
            ),
            color=0x808080
        )
        
        msg = await ctx.reply(embed=spinning_embed, mention_author=True)
        
        # Wait for spin animation
        await asyncio.sleep(2.8)
        
        # ═══ PROFIT CONTROL FIRST ═══
        should_force_loss = check_profit_loss(self.bot, ctx.author.id, bet)
        
        if should_force_loss:
            # Force GREY (0x multiplier) - always lose
            grey_color = [c for c in WHEEL_COLORS if c["name"] == "GREY"][0]
            result = grey_color
            winning_index = WHEEL_COLORS.index(grey_color)
        else:
            # Fair game
            result, winning_index = spin_wheel()
        
        winning_color = result["name"]
        multiplier = result["multiplier"]
        
        # Calculate winnings
        if multiplier == 0:
            # Loss
            winnings = 0
            payout = 0
            new_balance = get_balance(user.id)
            
            # ═══ LOG PROVABLY FAIR (LOSS) ═══
            game_id = None
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                outcome_details = (
                    f"Landed on: {winning_color}\n"
                    f"Multiplier: {multiplier}x\n"
                    f"Result: LOSS"
                )
                log_game(
                    self.bot, user.id, "wheel", "loss", bet, payout,
                    seed_id, client_seed, nonce, game_hash, outcome_details
                )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[wheel] Error getting game_id: {e}")
            
            # Create wheel image
            wheel_img = create_wheel_image(winning_index)
            file = discord.File(wheel_img, filename="wheel_result.png")
            
            loss_embed = discord.Embed(
                title="<:black1cards:1462071082616881374> Wheel — Better Luck Next Time!",
                description=(
                    f"The wheel landed on **{winning_color}** (0x)!\n\n"
                    f"<:LTC:1462088342504996865> Your bet: **{bet} points**\n"
                    f"<:Loss:1463923705196449948> Lost: **{bet} points**"
                ),
                color=0xff6b6b
            )
            loss_embed.set_image(url="attachment://wheel_result.png")
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                loss_embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            
            await msg.edit(embed=loss_embed, attachments=[file])
        
        else:
            # Win
            winnings = int(bet * multiplier)
            payout = winnings
            change_balance(user.id, winnings)
            new_balance = get_balance(user.id)
            
            # Send win notification
            await send_win_notification(self.bot, user.display_name, winnings, "Wheel")
            
            # ═══ LOG PROVABLY FAIR (WIN) ═══
            game_id = None
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                outcome_details = (
                    f"Landed on: {winning_color}\n"
                    f"Multiplier: {multiplier}x\n"
                    f"Result: WIN"
                )
                log_game(
                    self.bot, user.id, "wheel", "win", bet, payout,
                    seed_id, client_seed, nonce, game_hash, outcome_details
                )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[wheel] Error getting game_id: {e}")
            
            # Create wheel image
            wheel_img = create_wheel_image(winning_index)
            file = discord.File(wheel_img, filename="wheel_result.png")
            
            win_embed = discord.Embed(
                title="<:black1cards:1462071082616881374> Wheel — You Won!",
                description=(
                    f"The wheel landed on **{winning_color}**!\n\n"
                    f"<:LTC:1462088342504996865> Your bet: **{bet} points**\n"
                    f"<:economy:1463920640770969641> Multiplier: **{multiplier}x**\n"
                    f"<:economy:1463920640770969641> Winnings: **{winnings} points**\n\n"
                    f"New Balance: **{new_balance} points**"
                ),
                color=0x2ecc71
            )
            win_embed.set_image(url="attachment://wheel_result.png")
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                win_embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            
            await msg.edit(embed=win_embed, attachments=[file])


async def setup(bot):
    await bot.add_cog(Wheel(bot))
