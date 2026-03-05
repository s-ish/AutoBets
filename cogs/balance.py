import discord
import json
import datetime
import aiohttp
from io import BytesIO
from pathlib import Path
from discord.ext import commands
from discord.ui import View, Button
from PIL import Image, ImageDraw, ImageFont
from services.db import ensure_user, get_balance
from services.rates import get_ltc_price
from services.fontloader import load_font
from cogs.privacy import is_user_private

BASE_DIR = Path(__file__).parents[1]
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

RATE_POINTS_PER_USD = 100
OWNER_ID = config["owner_id"]
ADMIN_IDS = config.get("admin_ids", [])
ERROR = "<:error_0:1462409087915524282>"

def format_points(points: float) -> str:
    if points < 1:
        return f"{points:.2f}"
    return f"{int(round(points)):,}"

async def create_balance_card(user: discord.User, points: float, ltc_price: float, bot) -> BytesIO:
    """Generate a modern balance card with clean design"""
    width, height = 600, 320
    
    # Load and process background
    bg_path = BASE_DIR / "assets" / "backgrounds" / "image.png"
    try:
        bg = Image.open(bg_path).convert("RGBA")
        
        # Calculate resize dimensions maintaining aspect ratio (Aspect Fill)
        bg_w, bg_h = bg.size
        target_ratio = width / height
        bg_ratio = bg_w / bg_h
        
        if bg_ratio > target_ratio:
            # Image is wider than canvas
            new_h = height
            new_w = int(bg_w * (height / bg_h))
        else:
            # Image is taller than canvas
            new_w = width
            new_h = int(bg_h * (width / bg_w))
            
        # Resize and center crop
        bg = bg.resize((new_w, new_h), getattr(Image, 'Resampling', Image).LANCZOS)
        
        left = (new_w - width) // 2
        top = (new_h - height) // 2
        right = left + width
        bottom = top + height
        
        img = bg.crop((left, top, right, bottom)).convert("RGB")
    except Exception as e:
        print(f"Background load failed: {e}")
        img = Image.new("RGB", (width, height), "#0a1428")

    # Add subtle gradient overlay to lower half for readability
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw_overlay = ImageDraw.Draw(overlay)
    
    gradient_start = 160  # Start from middle
    gradient_end = 320
    max_opacity = 70      # ~27% opacity at bottom
    
    for y in range(gradient_start, gradient_end):
        opacity = int((y - gradient_start) / (gradient_end - gradient_start) * max_opacity)
        draw_overlay.line([(0, y), (width, y)], fill=(0, 0, 0, opacity))
    
    img.paste(overlay, (0, 0), overlay)

    # Avatar - centered at top
    avatar_x = width // 2  # Center horizontally
    avatar_y = 65  # Top positioning
    avatar_radius = 45
    
    # Load and draw circular avatar (NO border, NO outline, NO glow)
    try:
        url = user.display_avatar.with_size(256).url
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as s:
            async with s.get(url) as r:
                data = await r.read()
                avatar = Image.open(BytesIO(data)).convert("RGBA").resize((avatar_radius * 2, avatar_radius * 2))
        
        # Create circular mask for avatar
        mask = Image.new("L", (avatar_radius * 2, avatar_radius * 2), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.ellipse((0, 0, avatar_radius * 2, avatar_radius * 2), fill=255)
        avatar.putalpha(mask)
        
        # Paste avatar centered
        img.paste(avatar, (avatar_x - avatar_radius, avatar_y - avatar_radius), avatar)
    except Exception as e:
        print(f"Error loading avatar: {e}")
        
    # --- NEW: Premium Glass Panel Overlay (Darker Opacity: 70%) ---
    glass = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    glass_draw = ImageDraw.Draw(glass)
    
    # Position: Centered, starting below avatar (115) and covering text area down to 305
    # Width: 500px (leaving 50px margin on each side)
    panel_x1, panel_y1 = 50, 115
    panel_x2, panel_y2 = 550, 305
    
    glass_draw.rounded_rectangle(
        [(panel_x1, panel_y1), (panel_x2, panel_y2)],
        radius=20,
        fill=(30, 30, 30, 178) # Dark Grey with ~70% opacity (178/255)
    )
    img.paste(glass, (0, 0), glass)
    # ----------------------------------------

    draw = ImageDraw.Draw(img)
    
    # Load fonts
    try:
        font_regular = BASE_DIR / "assets" / "fonts" / "Roboto-Regular.ttf"
        font_bold = BASE_DIR / "assets" / "fonts" / "Roboto-Bold.ttf"
        username_font = ImageFont.truetype(str(font_bold), 20)
        points_font = ImageFont.truetype(str(font_bold), 70)
        ltc_font = ImageFont.truetype(str(font_regular), 18)
        usd_font = ImageFont.truetype(str(font_regular), 14)
        small_font = ImageFont.truetype(str(font_regular), 10)
    except:
        username_font = load_font(20, bold=True)
        points_font = load_font(70, bold=True)
        ltc_font = load_font(18)
        usd_font = load_font(14)
        small_font = load_font(10)
    
    # Username - centered below avatar
    display_name = user.display_name
    username_bbox = draw.textbbox((0, 0), display_name, font=username_font)
    username_width = username_bbox[2] - username_bbox[0]
    username_x = (width - username_width) // 2
    draw.text((username_x, 125), display_name, fill="#ffffff", font=username_font)
    
    # User ID - centered below username
    user_id_text = f"ID: {user.id}"
    user_id_bbox = draw.textbbox((0, 0), user_id_text, font=small_font)
    user_id_width = user_id_bbox[2] - user_id_bbox[0]
    user_id_x = (width - user_id_width) // 2
    draw.text((user_id_x, 150), user_id_text, fill="#7a8fa3", font=small_font)
    
    # Main points balance - centered
    formatted_points = format_points(points)
    points_bbox = draw.textbbox((0, 0), formatted_points, font=points_font)
    points_width = points_bbox[2] - points_bbox[0]
    points_x = (width - points_width) // 2
    draw.text((points_x, 170), formatted_points, fill="#38bdf8", font=points_font)
    
    # Calculate LTC + USD
    usd = points / RATE_POINTS_PER_USD
    ltc = usd / ltc_price if ltc_price > 0 else 0
    
    # LTC equivalent - centered below points
    ltc_text = f"{ltc:.7f} LTC"
    ltc_bbox = draw.textbbox((0, 0), ltc_text, font=ltc_font)
    ltc_width = ltc_bbox[2] - ltc_bbox[0]
    ltc_x = (width - ltc_width) // 2
    draw.text((ltc_x, 255), ltc_text, fill="#38bdf8", font=ltc_font)
    
    # USD equivalent - centered below LTC
    usd_text = f"≈ ${usd:.2f} USD"
    usd_bbox = draw.textbbox((0, 0), usd_text, font=usd_font)
    usd_width = usd_bbox[2] - usd_bbox[0]
    usd_x = (width - usd_width) // 2
    draw.text((usd_x, 280), usd_text, fill="#a0aec0", font=usd_font)
    
    # Convert to bytes
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

class DismissView(View):
    def __init__(self, author_id: int, original_msg):
        super().__init__(timeout=300)
        self.author_id = author_id
        self.original_msg = original_msg
    
    @discord.ui.button(label="Dismiss", emoji="🗑", style=discord.ButtonStyle.secondary)
    async def dismiss_button(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Only the command author can dismiss this.", ephemeral=True)
            return
        
        try:
            await interaction.message.delete()
            if self.original_msg:
                await self.original_msg.delete()
        except:
            pass

class BalanceCard(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    
    @commands.command(name="bal", aliases=["balance"])
    async def balance(self, ctx, user: discord.User = None):
        if user is None:
            user = ctx.author
        
        # --- ADDED PRIVACY CHECK ---
        if user.id != ctx.author.id and is_user_private(user.id):
            embed = discord.Embed(
                title="❌ Privacy Restricted",
                description="This user has set their profile to **Private**.",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True)
        # ---------------------------
        
        if user.bot:
            embed = discord.Embed(
                title=f"{ERROR} Invalid Subcommand",
                description="Do `.housebal` to check house balance.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if user.id == OWNER_ID or user.id in ADMIN_IDS:
            if ctx.author.id != OWNER_ID and ctx.author.id not in ADMIN_IDS:
                embed = discord.Embed(
                    title=f"{ERROR} Access Denied",
                    description="You can't view admin's balance.",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "AutoBet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
        
        ensure_user(user.id)
        points = float(get_balance(user.id))
        
        try:
            price = await get_ltc_price()
        except:
            price = 100.0
        
        card = await create_balance_card(user, points, price, self.bot)
        file = discord.File(card, filename="balance.png")
        
        embed = discord.Embed(
            title=f"{user.display_name}'s Balance",
            color=0x2d2d2d
        )
        embed.set_image(url="attachment://balance.png")
        
        view = DismissView(ctx.author.id, ctx.message)
        await ctx.reply(embed=embed, file=file, view=view, mention_author=True)

async def setup(bot):
    await bot.add_cog(BalanceCard(bot))