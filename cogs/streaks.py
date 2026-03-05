import discord
from discord.ext import commands
from discord.ui import View, Button
from pathlib import Path
from datetime import datetime, timedelta
import json
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from services.db import get_conn, ensure_user
from services.fontloader import load_font
import hashlib

BASE_DIR = Path(__file__).parents[1]
CONFIG_FILE = BASE_DIR / "config/config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

# ============================================
# DATABASE & LOGIC
# ============================================

def ensure_wager_table():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS wager_days (
            user_id INTEGER,
            date TEXT,
            PRIMARY KEY (user_id, date)
        )
    """)
    conn.commit()
    conn.close()

def get_wager_days(user_id: int):
    ensure_wager_table()
    ensure_user(user_id)
    # Get last 60 days to be safe for the grid
    since = (datetime.now() - timedelta(days=60)).date().isoformat()
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT date FROM wager_days WHERE user_id=? AND date>=?", (user_id, since))
    rows = c.fetchall()
    conn.close()
    return {r[0] for r in rows}

def calculate_streak(user_id: int) -> int:
    days = get_wager_days(user_id)
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)
    
    # If they haven't wagered today or yesterday, streak is 0
    if today.isoformat() not in days and yesterday.isoformat() not in days:
        return 0

    streak = 0
    curr = today if today.isoformat() in days else yesterday
    while curr.isoformat() in days:
        streak += 1
        curr -= timedelta(days=1)
    return streak

# ============================================
# IMAGE GENERATOR
# ============================================

async def create_wager_calendar(user: discord.User) -> BytesIO:
    # Canvas Settings
    width, height = 960, 1120
    tile_size = 110
    padding = 12
    
    # Color Palette (Exact Match)
    bg_color = "#0b0c0e"
    tile_empty = "#16181a"
    tile_wagered = "#0070f3"
    today_border = "#f5a623"
    text_primary = "#ffffff"
    text_muted = "#666666"

    # Load Fonts
    f_bold = BASE_DIR / "assets/fonts/Roboto-Bold.ttf"
    f_reg = BASE_DIR / "assets/fonts/Roboto-Regular.ttf"
    f_med = BASE_DIR / "assets/fonts/Roboto-Medium.ttf"

    try:
        title_font = ImageFont.truetype(str(f_bold), 82) # Larger title
        header_font = ImageFont.truetype(str(f_reg), 18) # Day headers
        date_font = ImageFont.truetype(str(f_bold), 42)  # Day numbers
        month_font = ImageFont.truetype(str(f_reg), 16)  # Month labels
        footer_font = ImageFont.truetype(str(f_reg), 24)
    except:
        title_font = load_font(82, bold=True)
        header_font = load_font(18)
        date_font = load_font(42, bold=True)
        month_font = load_font(16)
        footer_font = load_font(24)

    wagered = get_wager_days(user.id)
    streak = calculate_streak(user.id)
    today = datetime.now().date()
    
    # Logic: Start from the Monday 4 weeks ago to create a 35-day (5 week) grid
    days_since_monday = today.weekday()
    start_date = today - timedelta(days=days_since_monday + 28)
    
    day_labels = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]

    img = Image.new("RGB", (width, height), bg_color)
    draw = ImageDraw.Draw(img)

    # 1. Draw Title
    title_text = "Wager Calendar"
    tw = draw.textbbox((0, 0), title_text, font=title_font)[2]
    draw.text(((width - tw) // 2, 60), title_text, fill=text_primary, font=title_font)

    # 2. Draw Column Headers
    total_grid_w = 7 * tile_size + 6 * padding
    start_x = (width - total_grid_w) // 2
    header_y = 215

    for i, label in enumerate(day_labels):
        lx = start_x + i * (tile_size + padding)
        lw = draw.textbbox((0, 0), label, font=header_font)[2]
        draw.text((lx + (tile_size - lw) // 2, header_y), label, fill=text_muted, font=header_font)

    # 3. Draw Grid (5 Weeks)
    grid_y = 265
    current_date_ptr = start_date

    for row in range(5):
        for col in range(7):
            tx = start_x + col * (tile_size + padding)
            ty = grid_y + row * (tile_size + padding)
            
            date_str = current_date_ptr.isoformat()
            is_today = current_date_ptr == today
            is_wagered = date_str in wagered
            
            # Tile Background
            t_color = tile_wagered if is_wagered else tile_empty
            draw.rounded_rectangle([tx, ty, tx + tile_size, ty + tile_size], radius=16, fill=t_color)
            
            # Today's Highlight
            if is_today:
                draw.rounded_rectangle([tx, ty, tx + tile_size, ty + tile_size], radius=16, outline=today_border, width=4)

            # Day Number
            d_num = str(current_date_ptr.day)
            dw = draw.textbbox((0, 0), d_num, font=date_font)[2]
            # Center number slightly higher to make room for month
            draw.text((tx + (tile_size - dw) // 2, ty + 18), d_num, fill=text_primary, font=date_font)
            
            # Month Label
            m_label = current_date_ptr.strftime("%b")
            mw = draw.textbbox((0, 0), m_label, font=month_font)[2]
            m_color = text_primary if is_wagered else text_muted
            draw.text((tx + (tile_size - mw) // 2, ty + 70), m_label, fill=m_color, font=month_font)
            
            current_date_ptr += timedelta(days=1)

    # 4. Footer
    footer_text = f"{streak} consecutive days by {user.display_name} | {today.strftime('%b %d, %Y')}"
    fw = draw.textbbox((0, 0), footer_text, font=footer_font)[2]
    draw.text(((width - fw) // 2, height - 60), footer_text, fill=text_muted, font=footer_font)

    # Final Sharper Export
    img = img.resize((width, height), Image.Resampling.LANCZOS)
    
    buf = BytesIO()
    img.save(buf, format="PNG") # Use PNG for perfect clarity
    buf.seek(0)
    return buf

# ============================================
# DISCORD INTERFACE
# ============================================

class DismissView(View):
    def __init__(self, uid):
        super().__init__(timeout=300)
        self.uid = uid

    @discord.ui.button(label="Dismiss", emoji="🗑", style=discord.ButtonStyle.secondary)
    async def dismiss(self, interaction: discord.Interaction, _):
        if interaction.user.id == self.uid:
            await interaction.message.delete()
        else:
            await interaction.response.send_message("Only the command user can dismiss this.", ephemeral=True)

class Streaks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        ensure_wager_table()

    @commands.command(name="streaks", aliases=["calendar", "streak"])
    async def streaks(self, ctx, user: discord.User = None):
        user = user or ctx.author
        
        async with ctx.typing():
            img_data = await create_wager_calendar(user)
            file = discord.File(img_data, filename="calendar.png")

            streak_val = calculate_streak(user.id)
            embed = discord.Embed(
                title="✅ Wager Calendar",
                description=f"### {user.mention} current streak is **{streak_val} consecutive days**!",
                color=0x2f3136
            )
            embed.set_image(url="attachment://calendar.png")
            embed.set_footer(text="AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None)

            await ctx.reply(embed=embed, file=file, view=DismissView(ctx.author.id))

async def setup(bot):
    await bot.add_cog(Streaks(bot))