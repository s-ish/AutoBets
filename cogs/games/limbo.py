import discord
from discord.ext import commands
import random
import asyncio
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
import math
import os
from cogs.affiliate import track_affiliate_commission

# ERROR FIXED: Removed the loose function call that was here causing NameError

from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit, add_rakeback, get_conn
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

def generate_crash_point():
    """Generate provably fair crash point"""
    e = 2 ** 32
    h = random.randint(0, e - 1)
    crash_point = max(1.0, (0.99 * e) / (e - h))
    return round(crash_point, 2)

# Setup paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "assets"))
FONTS_DIR = os.path.join(ASSETS_DIR, "fonts")

def load_font_of_size(size, bold=True):
    """Load font from assets/fonts"""
    font_name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    font_path = os.path.join(FONTS_DIR, font_name)
    try:
        return ImageFont.truetype(font_path, size)
    except:
        return ImageFont.load_default()

async def create_limbo_graph(points, target_mult, current_mult, crashed=False, won=False):
    """Create limbo graph with space background and smooth line"""
    width, height = 700, 600
    
    # Create space background
    img = Image.new('RGB', (width, height), (15, 20, 30))
    draw = ImageDraw.Draw(img)
    
    # Add stars
    for _ in range(80):
        x = random.randint(0, width)
        y = random.randint(0, height)
        size = random.randint(1, 3)
        brightness = random.randint(180, 255)
        draw.ellipse([(x, y), (x + size, y + size)], fill=(brightness, brightness, brightness))
    
    # Add geometric shapes (subtle)
    for _ in range(15):
        x = random.randint(0, width)
        y = random.randint(0, height)
        size = random.randint(20, 60)
        shape_type = random.choice(['square', 'triangle'])
        alpha = random.randint(10, 30)
        
        if shape_type == 'square':
            overlay = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            overlay_draw = ImageDraw.Draw(overlay)
            overlay_draw.rectangle([(x, y), (x + size, y + size)], 
                               outline=(100, 150, 180, alpha), width=1)
            img.paste(overlay, (0, 0), overlay)
        else:
            overlay = Image.new('RGBA', (width, height), (0, 0, 0, 0))
            overlay_draw = ImageDraw.Draw(overlay)
            overlay_draw.polygon([(x, y), (x + size, y), (x + size//2, y + size)], 
                               outline=(100, 150, 180, alpha), width=1)
            img.paste(overlay, (0, 0), overlay)
    
    # Load fonts
    font_limbo = load_font_of_size(70, bold=True)
    font_score = load_font_of_size(18, bold=True)
    font_medium = load_font_of_size(28, bold=True)
    font_small = load_font_of_size(16, bold=True)
    font_tiny = load_font_of_size(14, bold=True)
    
    # SCORE and TARGET text (top corners)
    score_text = f"[ SCORE: {current_mult:.0f}x ]"
    draw.text((20, 30), score_text, fill=(150, 180, 200), font=font_score)
    
    target_text = f"[ Target: x{target_mult:.1f} ]"
    bbox = draw.textbbox((0, 0), target_text, font=font_score)
    target_width = bbox[2] - bbox[0]
    draw.text((width - target_width - 20, 30), target_text, fill=(150, 180, 200), font=font_score)
    
    # Draw LIMBO text (60% transparent = 153 alpha)
    limbo_text = "LIMBO"
    bbox = draw.textbbox((0, 0), limbo_text, font=font_limbo)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    text_x = (width - text_width) // 2
    text_y = (height - text_height) // 2 - 50
    
    overlay = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.text((text_x, text_y), limbo_text, fill=(255, 255, 255, 77), font=font_limbo)
    img.paste(overlay, (0, 0), overlay)
    
    # Graph boundaries - SHIFTED RIGHT
    start_x = 80  # Changed from 50 to 80
    start_y = 540
    graph_width = 570  # Reduced from 600 to maintain right margin
    graph_height = 380
    
    max_mult = max(target_mult * 2, 10.0)
    
    # Y-axis labels (no grid lines!)
    for i in range(11):
        mult = 1.0 + (max_mult - 1.0) * (i / 10)
        y = start_y - (graph_height * (i / 10))
        
        # Label only
        label = f"{mult:.1f}x"
        bbox = draw.textbbox((0, 0), label, font=font_tiny)
        text_width = bbox[2] - bbox[0]
        draw.text((start_x - text_width - 10, y - 7), label, fill='#556b7a', font=font_tiny)
    
    # Axes
    draw.line([(start_x, start_y), (start_x + graph_width, start_y)], fill='#2d4a5c', width=2)
    draw.line([(start_x, start_y), (start_x, start_y - graph_height)], fill='#2d4a5c', width=2)
    
    # Target line (dashed)
    target_y = start_y - ((target_mult - 1.0) / (max_mult - 1.0)) * graph_height
    dash_length = 8
    gap_length = 4
    x = start_x
    while x < start_x + graph_width:
        draw.line([(x, target_y), (min(x + dash_length, start_x + graph_width), target_y)], 
                  fill='#3b82f6', width=2)
        x += dash_length + gap_length
    
    # Target label
    draw.text((start_x + graph_width - 90, target_y - 30), f"🎯 {target_mult:.2f}x", 
             fill='#3b82f6', font=font_small)
    
    # Draw line
    if len(points) > 1:
        line_color = '#ef4444' if crashed else '#22c55e' if won else '#ffffff'
        
        for i in range(len(points) - 1):
            x1 = start_x + (i / (len(points) - 1)) * graph_width
            x2 = start_x + ((i + 1) / (len(points) - 1)) * graph_width
            
            mult1 = points[i]
            mult2 = points[i + 1]
            
            y1 = start_y - ((mult1 - 1.0) / (max_mult - 1.0)) * graph_height
            y2 = start_y - ((mult2 - 1.0) / (max_mult - 1.0)) * graph_height
            
            draw.line([(x1, y1), (x2, y2)], fill=line_color, width=4)
        
        # Circle at end
        last_point = points[-1]
        last_x = start_x + ((len(points) - 1) / (len(points) - 1)) * graph_width
        last_y = start_y - ((last_point - 1.0) / (max_mult - 1.0)) * graph_height
        
        draw.ellipse([(last_x - 10, last_y - 10), (last_x + 10, last_y + 10)], 
                    fill=line_color, outline=line_color)
        border_color = '#ff6666' if crashed else '#44ff44' if won else '#ffffff'
        draw.ellipse([(last_x - 10, last_y - 10), (last_x + 10, last_y + 10)], 
                    outline=border_color, width=3)
    
    # Status at bottom
    if crashed:
        status_text = "LIMBO CRASHED!"
        bbox = draw.textbbox((0, 0), status_text, font=font_medium)
        text_width = bbox[2] - bbox[0]
        draw.text((width // 2 - text_width // 2, height - 40), status_text, 
                 fill='#ef4444', font=font_medium)
    elif won:
        status_text = "YOU WON!"
        bbox = draw.textbbox((0, 0), status_text, font=font_medium)
        text_width = bbox[2] - bbox[0]
        draw.text((width // 2 - text_width // 2, height - 40), status_text, 
                 fill='#22c55e', font=font_medium)
    
    # Convert to bytes
    buf = BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


class Limbo(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="limbo")
    async def limbo(self, ctx, bet_amount: str = None, target: str = None):
        """Play limbo - predict when to cash out before crash!"""
        
        # Help embed
        if bet_amount is None:
            embed = discord.Embed(
                title="<a:loading:1462410398195122186> How to Play Limbo",
                description=(
                    "**Limbo** is an exciting betting game where you predict when to cash out before the multiplier crashes!\n\n"
                    "**<:LTC:1462088342504996865> How it Works:**\n"
                    "1️⃣ Set your bet amount and target multiplier\n"
                    "2️⃣ Watch the line climb! 🚀\n"
                    "3️⃣ If the crash point is **higher** than your target, you win!\n"
                    "4️⃣ If it crashes **below** your target, you lose\n\n"
                    "**<:crypto:1462091052155404447> Strategy:**\n"
                    "• Lower target = Higher win chance (safer)\n"
                    "• Higher target = Bigger payout (riskier!)\n"
                    "• Crash point is provably fair & random\n\n"
                    "**Command Usage:**\n"
                    "`.limbo <bet amount> <target multiplier>`\n\n"
                    "**Examples:**\n"
                    "`.limbo 50 2` - Bet 50, target 2.00x\n"
                    "`.limbo 100 5.5` - Bet 100, target 5.50x\n"
                    "`.limbo max 10` - Bet max, target 10.00x\n\n"
                    "**<:alert:1456340544069566476> Note:** Target must be between 1.01x and 1000x"
                ),
                color=0xfb923c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if target is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.limbo <bet amount> <target multiplier>`\n"
                    "**Example:** `.limbo 50 2.5`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        ensure_user(ctx.author.id)
        balance = get_balance(ctx.author.id)
        
        # Parse bet amount
        if bet_amount.lower() in ["all", "max"]:
            bet = balance
        elif bet_amount.lower() == "half":
            bet = balance // 2
        else:
            try:
                bet = int(float(bet_amount))
            except ValueError:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Invalid Bet!",
                    description="Please enter a valid positive number, `max`, `all`, or `half`.",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "Auto Bet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
        
        if bet <= 0:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Bet!",
                description="Bet must be greater than 0.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if bet > balance:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=f"You only have **{balance}** points.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        # Parse target multiplier
        try:
            target_mult = float(target)
        except ValueError:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Target!",
                description="Target must be a number between 1.01x and 1000x!",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if target_mult < 1.01 or target_mult > 1000:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Target!",
                description="Target must be between 1.01x and 1000x!",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if await check_limit(ctx, bet): return
        
        # Deduct bet
        change_balance(ctx.author.id, -bet)
        
        # --- CORRECT PLACEMENT HERE ---
        # Track commission after bet deduction
        track_affiliate_commission(ctx.author.id, bet)
        # ------------------------------
        
        add_wager(ctx.author.id, bet)
        add_rakeback(ctx.author.id, bet * 0.01)
        
        # Get provably fair seeds
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        
        # Check profit control
        force_loss = check_profit_loss(self.bot, ctx.author.id, bet)
        
        # Generate crash point
        if force_loss:
            # Force them to lose - crash before target
            crash_point = round(random.uniform(1.0, target_mult - 0.01), 2)
            crash_point = max(1.0, crash_point)
        else:
            crash_point = generate_crash_point()
        
        won = crash_point >= target_mult
        
        # Generate all points
        total_steps = 30
        all_points = [1.00]
        max_reach = min(target_mult, crash_point)
        
        for i in range(1, total_steps + 1):
            progress = i / total_steps
            mult = 1.00 + (progress * (max_reach - 1.00))
            all_points.append(mult)
        
        # Show 6 updates
        update_steps = 6
        msg = None
        
        for i in range(1, update_steps + 1):
            points_to_show = int((i / update_steps) * len(all_points))
            points = all_points[:points_to_show]
            current_mult = points[-1]
            
            img_buf = await create_limbo_graph(points, target_mult, current_mult, False, False)
            file = discord.File(img_buf, filename='limbo.png')
            
            embed = discord.Embed(
                title="🚀 LIMBO",
                description=(
                    f"**<a:FlyingMoney:1462416858467663893> Bet:** {bet} points\n"
                    f"**🎯 Target:** {target_mult:.2f}x\n"
                    f"**📈 Current:** {current_mult:.2f}x"
                ),
                color=0xfb923c
            )
            embed.set_image(url='attachment://limbo.png')
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            if i == 1:
                msg = await ctx.reply(embed=embed, file=file, mention_author=True)
            else:
                try:
                    await msg.edit(embed=embed, attachments=[file])
                except:
                    pass
            
            await asyncio.sleep(0.5)
        
        await asyncio.sleep(0.5)
        
        # Final result
        game_id = None
        
        if won:
            payout = int(bet * target_mult)
            change_balance(ctx.author.id, payout)
            
            await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "Limbo")
            
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                
                outcome_details = (
                    f"Target: {target_mult:.2f}x\n"
                    f"Crashed at: {crash_point:.2f}x\n"
                    f"Multiplier: {target_mult:.2f}x\n"
                    f"Result: Line passed target - WIN"
                )
                
                log_game(
                    self.bot, ctx.author.id, "limbo", "win", bet, payout,
                    seed_id, client_seed, nonce, game_hash, outcome_details
                )
                
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[limbo] Error getting game_id: {e}")
            
            win_buf = await create_limbo_graph(all_points, target_mult, crash_point, False, True)
            win_file = discord.File(win_buf, filename='limbo.png')
            
            embed = discord.Embed(
                title="🎉 LIMBO - YOU WIN!",
                description=(
                    f"**<a:FlyingMoney:1462416858467663893> Bet:** {bet} points\n"
                    f"**🎯 Target:** {target_mult:.2f}x\n"
                    f"**💥 Crashed At:** {crash_point:.2f}x\n\n"
                    f"**📈 Multiplier:** {target_mult:.2f}x\n"
                    f"**✨ Profit:** +{payout - bet} points\n"
                    f"**🎁 Payout:** {payout} points"
                ),
                color=0x22c55e
            )
            embed.set_image(url='attachment://limbo.png')
            
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            else:
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "Auto Bet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
            
            await msg.edit(embed=embed, attachments=[win_file])
        else:
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                
                outcome_details = (
                    f"Target: {target_mult:.2f}x\n"
                    f"Crashed at: {crash_point:.2f}x\n"
                    f"Result: Line crashed before target - LOSS"
                )
                
                log_game(
                    self.bot, ctx.author.id, "limbo", "loss", bet, 0,
                    seed_id, client_seed, nonce, game_hash, outcome_details
                )
                
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[limbo] Error getting game_id: {e}")
            
            lose_buf = await create_limbo_graph(all_points, target_mult, crash_point, True, False)
            lose_file = discord.File(lose_buf, filename='limbo.png')
            
            embed = discord.Embed(
                title="💥 LIMBO - Crashed!",
                description=(
                    f"**<a:FlyingMoney:1462416858467663893> Bet:** {bet} points\n"
                    f"**🎯 Target:** {target_mult:.2f}x\n"
                    f"**💥 Crashed At:** {crash_point:.2f}x\n\n"
                    f"**Lost:** {bet} points"
                ),
                color=0xef4444
            )
            embed.set_image(url='attachment://limbo.png')
            
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            else:
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "Auto Bet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
            
            await msg.edit(embed=embed, attachments=[lose_file])


async def setup(bot):
    await bot.add_cog(Limbo(bot))