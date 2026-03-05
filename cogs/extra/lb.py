import discord
from discord.ext import commands
import sqlite3
from datetime import datetime, timedelta
import calendar
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
import os
import json
from services.db import get_conn

BASE_DIR = Path(__file__).resolve().parents[2]
FONTS_DIR = BASE_DIR / "assets" / "fonts"
CONFIG_FILE = BASE_DIR / "config" / "config.json"

config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

# ✅ FIX: Handle owner_id as LIST or single value
_owner_id = config["owner_id"]
OWNER_ID = _owner_id[0] if isinstance(_owner_id, list) else _owner_id

# ✅ FIX: Handle admin_ids properly
_admin_ids = config.get("admin_ids", [])
ADMIN_IDS = [int(x) for x in _admin_ids] if isinstance(_admin_ids, list) else []


def load_font(size, bold=False):
    font_name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    path = FONTS_DIR / font_name
    if path.exists():
        try:
            return ImageFont.truetype(str(path), size)
        except:
            pass
    return ImageFont.load_default()


# ✅ FIXED: get_daily_leaderboard
def get_daily_leaderboard(limit=10):
    conn = get_conn()
    c = conn.cursor()
    
    now = datetime.now()
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_timestamp = int(start_of_day.timestamp())
    
    # Build exclusion list: [owner_id, *admin_ids, limit]
    excluded_ids = [OWNER_ID] + ADMIN_IDS
    params = tuple(excluded_ids + [limit])
    
    placeholders = ','.join('?' * len(excluded_ids))
    
    c.execute(f"""
        SELECT id, total_wagered
        FROM users
        WHERE total_wagered > 0
        AND id NOT IN ({placeholders})
        ORDER BY total_wagered DESC
        LIMIT ?
    """, params)
    
    rows = c.fetchall()
    conn.close()
    return [(row["id"], row["total_wagered"]) for row in rows]


# ✅ FIXED: get_weekly_leaderboard
def get_weekly_leaderboard(limit=10):
    conn = get_conn()
    c = conn.cursor()
    
    excluded_ids = [OWNER_ID] + ADMIN_IDS
    params = tuple(excluded_ids + [limit])
    
    placeholders = ','.join('?' * len(excluded_ids))
    
    c.execute(f"""
        SELECT id, total_wagered
        FROM users
        WHERE total_wagered > 0
        AND id NOT IN ({placeholders})
        ORDER BY total_wagered DESC
        LIMIT ?
    """, params)
    
    rows = c.fetchall()
    conn.close()
    return [(row["id"], row["total_wagered"]) for row in rows]


# ✅ FIXED: get_monthly_leaderboard
def get_monthly_leaderboard(limit=10):
    conn = get_conn()
    c = conn.cursor()
    
    excluded_ids = [OWNER_ID] + ADMIN_IDS
    params = tuple(excluded_ids + [limit])
    
    placeholders = ','.join('?' * len(excluded_ids))
    
    c.execute(f"""
        SELECT id, total_wagered
        FROM users
        WHERE total_wagered > 0
        AND id NOT IN ({placeholders})
        ORDER BY total_wagered DESC
        LIMIT ?
    """, params)
    
    rows = c.fetchall()
    conn.close()
    return [(row["id"], row["total_wagered"]) for row in rows]


# ✅ FIXED: get_balance_leaderboard
def get_balance_leaderboard(limit=10):
    conn = get_conn()
    c = conn.cursor()
    
    excluded_ids = [OWNER_ID] + ADMIN_IDS
    params = tuple(excluded_ids + [limit])
    
    placeholders = ','.join('?' * len(excluded_ids))
    
    c.execute(f"""
        SELECT id, balance
        FROM users
        WHERE balance > 0
        AND id NOT IN ({placeholders})
        ORDER BY balance DESC
        LIMIT ?
    """, params)
    
    rows = c.fetchall()
    conn.close()
    return [(row["id"], row["balance"]) for row in rows]


async def create_leaderboard_image(bot, leaderboard_data, lb_type="Daily", is_balance=False):
    W, H = 800, 900
    bg_color = (30, 32, 36)
    card_color = (40, 43, 48)
    text_color = (255, 255, 255)
    subtext_color = (150, 150, 150)
    gold = (255, 215, 0)
    silver = (192, 192, 192)
    bronze = (205, 127, 50)
    green = (67, 181, 129)

    img = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    title_font = load_font(42, bold=True)
    subtitle_font = load_font(24, bold=False)
    rank_font = load_font(32, bold=True)
    name_font = load_font(28, bold=True)
    id_font = load_font(18, bold=False)
    points_font = load_font(24, bold=True)

    if is_balance:
        title_text = "Top Richest Players"
    else:
        title_text = f"Top Wagerers : {lb_type}"

    draw.text((W//2, 50), title_text, fill=text_color, font=title_font, anchor="mm")

    date_text = datetime.now().strftime("%B %d, %Y")
    draw.text((W//2, 90), date_text, fill=subtext_color, font=subtitle_font, anchor="mm")

    start_y = 140
    entry_height = 70

    for idx, (user_id, amount) in enumerate(leaderboard_data, start=1):
        y_pos = start_y + (idx - 1) * entry_height

        if idx == 1:
            rank_color = gold
        elif idx == 2:
            rank_color = silver
        elif idx == 3:
            rank_color = bronze
        else:
            rank_color = subtext_color

        card_rect = (40, y_pos, W - 40, y_pos + 60)
        draw.rounded_rectangle(card_rect, radius=8, fill=card_color)

        draw.text((70, y_pos + 30), str(idx), fill=rank_color, font=rank_font, anchor="mm")

        try:
            user = await bot.fetch_user(user_id)
            username = user.display_name
            user_id_str = f"ID: {user_id}"
        except:
            username = f"User {user_id}"
            user_id_str = f"ID: {user_id}"

        draw.text((120, y_pos + 20), username, fill=text_color if idx <= 3 else subtext_color, font=name_font, anchor="lm")
        draw.text((120, y_pos + 45), user_id_str, fill=subtext_color, font=id_font, anchor="lm")

        if is_balance:
            points_text = f"{amount:,.2f} points"
        else:
            points_text = f"{amount:,.2f} points"

        draw.text((W - 60, y_pos + 30), points_text, fill=green, font=points_font, anchor="rm")

    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


class LeaderboardView(discord.ui.View):
    def __init__(self, bot, current_type="Daily"):
        super().__init__(timeout=300)
        self.bot = bot
        self.current_type = current_type
        self.update_buttons()

    def update_buttons(self):
        self.clear_items()

        daily_style = discord.ButtonStyle.success if self.current_type == "Daily" else discord.ButtonStyle.primary
        daily_btn = discord.ui.Button(label="Daily", style=daily_style, custom_id="daily")
        daily_btn.callback = self.daily_callback
        self.add_item(daily_btn)

        weekly_style = discord.ButtonStyle.success if self.current_type == "Weekly" else discord.ButtonStyle.primary
        weekly_btn = discord.ui.Button(label="Weekly", style=weekly_style, custom_id="weekly")
        weekly_btn.callback = self.weekly_callback
        self.add_item(weekly_btn)

        monthly_style = discord.ButtonStyle.success if self.current_type == "Monthly" else discord.ButtonStyle.primary
        monthly_btn = discord.ui.Button(label="Monthly", style=monthly_style, custom_id="monthly")
        monthly_btn.callback = self.monthly_callback
        self.add_item(monthly_btn)

    async def daily_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.current_type = "Daily"
        self.update_buttons()

        lb_data = get_daily_leaderboard(10)
        img_buf = await create_leaderboard_image(self.bot, lb_data, "Daily", is_balance=False)
        file = discord.File(img_buf, filename="leaderboard.png")

        embed = discord.Embed(
            title="<:games:1463927138595115120> Leaderboard",
            description=f"Showing top 10 wagerers. Resets daily.",
            color=0x2ecc71
        )

        embed.set_image(url="attachment://leaderboard.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await interaction.message.edit(embed=embed, attachments=[file], view=self)

    async def weekly_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.current_type = "Weekly"
        self.update_buttons()

        lb_data = get_weekly_leaderboard(10)
        img_buf = await create_leaderboard_image(self.bot, lb_data, "Weekly", is_balance=False)
        file = discord.File(img_buf, filename="leaderboard.png")

        embed = discord.Embed(
            title="<:games:1463927138595115120> Leaderboard",
            description=f"Showing top 10 wagerers. Resets weekly.",
            color=0x2ecc71
        )

        embed.set_image(url="attachment://leaderboard.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await interaction.message.edit(embed=embed, attachments=[file], view=self)

    async def monthly_callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.current_type = "Monthly"
        self.update_buttons()

        lb_data = get_monthly_leaderboard(10)
        img_buf = await create_leaderboard_image(self.bot, lb_data, "Monthly", is_balance=False)
        file = discord.File(img_buf, filename="leaderboard.png")

        embed = discord.Embed(
            title="<:games:1463927138595115120> Leaderboard",
            description=f"Showing top 10 wagerers. Resets monthly.",
            color=0x2ecc71
        )

        embed.set_image(url="attachment://leaderboard.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await interaction.message.edit(embed=embed, attachments=[file], view=self)

    def get_reset_timestamp(self, lb_type):
        now = datetime.now()
        if lb_type == "Daily":
            tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            return int(tomorrow.timestamp())
        elif lb_type == "Weekly":
            days_until_monday = (7 - now.weekday()) % 7
            if days_until_monday == 0:
                days_until_monday = 7
            next_monday = now + timedelta(days=days_until_monday)
            next_monday = next_monday.replace(hour=0, minute=0, second=0, microsecond=0)
            return int(next_monday.timestamp())
        elif lb_type == "Monthly":
            if now.month == 12:
                next_month = now.replace(year=now.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            else:
                next_month = now.replace(month=now.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
            return int(next_month.timestamp())
        return int(now.timestamp())


class Leaderboard(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="lb", aliases=["leaderboard"])
    async def leaderboard_cmd(self, ctx, lb_type: str = None):
        if lb_type and lb_type.lower() in ["bal", "balance"]:
            lb_data = get_balance_leaderboard(10)
            img_buf = await create_leaderboard_image(self.bot, lb_data, "Balance", is_balance=True)
            file = discord.File(img_buf, filename="leaderboard.png")

            embed = discord.Embed(
                title="<:games:1463927138595115120> Balance Leaderboard",
                description="Showing top 10 richest players by balance.",
                color=0xf1c40f
            )

            embed.set_image(url="attachment://leaderboard.png")
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            return await ctx.reply(embed=embed, file=file, mention_author=True)

        lb_data = get_daily_leaderboard(10)
        img_buf = await create_leaderboard_image(self.bot, lb_data, "Daily", is_balance=False)
        file = discord.File(img_buf, filename="leaderboard.png")

        now = datetime.now()
        tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        reset_timestamp = int(tomorrow.timestamp())

        embed = discord.Embed(
            title="<:games:1463927138595115120> Leaderboard",
            description=f"Showing top 10 wagerers. Resets <t:{reset_timestamp}:R>.",
            color=0x2ecc71
        )

        embed.set_image(url="attachment://leaderboard.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        view = LeaderboardView(self.bot, "Daily")
        await ctx.reply(embed=embed, file=file, view=view, mention_author=True)


async def setup(bot):
    await bot.add_cog(Leaderboard(bot))