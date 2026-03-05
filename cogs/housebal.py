import discord
from discord.ext import commands
import aiohttp
import json
from pathlib import Path
from PIL import Image, ImageDraw
from io import BytesIO
import datetime

from services.rates import get_ltc_price
from services.fontloader import load_font

BASE_DIR = Path(__file__).parents[1]
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))

APIRONE_WALLET_ID = config["APIRONE_WALLET_ID"]
APIRONE_BASE = "https://apirone.com/api/v2"

RATE_POINTS_PER_USD = 100  # $1 = 100 points

# Fake house balance storage
FAKE_HOUSE_FILE = BASE_DIR / "logs" / "fakehouse.json"

def load_fake_balance():
    if FAKE_HOUSE_FILE.exists():
        try:
            data = json.load(open(FAKE_HOUSE_FILE, "r"))
            return data.get("fake_usd", 0.0)
        except:
            return 0.0
    return 0.0

def save_fake_balance(fake_usd: float):
    FAKE_HOUSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FAKE_HOUSE_FILE, "w") as f:
        json.dump({"fake_usd": fake_usd}, f)


def format_number(num: float) -> str:
    """Format number with commas and always show 2 decimal places"""
    return f"{num:,.2f}"


# ✅ FINAL, BULLETPROOF BALANCE FUNCTION
async def get_wallet_balance():
    url = f"{APIRONE_BASE}/wallets/{APIRONE_WALLET_ID}/balance"

    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=10) as resp:
            if resp.status != 200:
                raise RuntimeError("Failed to fetch wallet balance")

            data = await resp.json()
            print("[HOUSEBAL DEBUG] Balance response:", data)

            # Prefer available, fallback to balance
            raw = data.get("available", data.get("balance", 0))
            raw = float(raw)

            # 🔥 SATOSHI → LTC CONVERSION
            # Apirone returns SATOSHIS when value > 1
            if raw > 1:
                ltc_balance = raw / 100_000_000
            else:
                ltc_balance = raw

            print("[HOUSEBAL DEBUG] Converted LTC:", ltc_balance)
            return ltc_balance


async def create_housebal_card(ltc_balance: float, ltc_price: float, bot) -> BytesIO:
    width, height = 700, 400
    img = Image.new("RGB", (width, height), "#000000")
    draw = ImageDraw.Draw(img)

    for y in range(height):
        ratio = y / height
        r = int(26 * (1 - ratio))
        g = int(82 * (1 - ratio))
        b = int(118 * (1 - ratio))
        draw.rectangle([(0, y), (width, y + 1)], fill=(r, g, b))

    title_font = load_font(36, bold=True)
    main_font = load_font(70, bold=True)
    label_font = load_font(24)
    small_font = load_font(20)
    tiny_font = load_font(14)

    draw.text((width // 2, 50), bot.user.name.upper() if bot.user else "Auto Bet", fill="#ffffff", font=title_font, anchor="mm")
    draw.text((width // 2, 90), "House Balance", fill="#60a7db", font=label_font, anchor="mm")
    draw.line((80, 120, width - 80, 120), fill="#1a5280", width=3)

    usd_balance = ltc_balance * ltc_price
    points_balance = usd_balance * RATE_POINTS_PER_USD

    draw.text((width // 2, 200), f"{ltc_balance:.4f}", fill="#60a7db", font=main_font, anchor="mm")
    draw.text((width // 2, 250), "LITECOIN", fill="#7a7a7a", font=small_font, anchor="mm")

    y_bottom = 310

    draw.text((width // 2 - 150, y_bottom), format_number(points_balance),
              fill="#ffffff", font=label_font, anchor="mm")
    draw.text((width // 2 - 150, y_bottom + 30), "POINTS",
              fill="#7a7a7a", font=tiny_font, anchor="mm")

    draw.text((width // 2 + 150, y_bottom), f"${format_number(usd_balance)}",
              fill="#ffffff", font=label_font, anchor="mm")
    draw.text((width // 2 + 150, y_bottom + 30), "USD",
              fill="#7a7a7a", font=tiny_font, anchor="mm")

    now = datetime.datetime.now().strftime("%b %d, %Y • %I:%M %p")
    draw.text((40, height - 25), bot.user.name if bot.user else "Auto Bet",
              fill="#4a4a4a", font=small_font, anchor="lm")
    draw.text((width - 40, height - 25), now,
              fill="#4a4a4a", font=tiny_font, anchor="rm")

    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


class HouseBal(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def is_authorized(self, user_id: int) -> bool:
        owner_id = config.get("owner_id")
        admin_ids = config.get("admin_ids", [])
        
        return user_id == owner_id or user_id in admin_ids

    @commands.command(name="fakehouse")
    async def fakehouse(self, ctx, amount: float = None):
        # Silent fail for unauthorized users
        if not self.is_authorized(ctx.author.id):
            return
        
        if amount is None:
            fake_usd = load_fake_balance()
            await ctx.reply(
                f"Current fake house balance: **${format_number(fake_usd)}**\n"
                f"Usage: `.fakehouse <amount>` to set fake USD offset",
                mention_author=True
            )
            return
        
        save_fake_balance(amount)
        await ctx.reply(
            f"✅ Fake house balance set to **${format_number(amount)}**",
            mention_author=True
        )

    @commands.command(name="housebal")
    async def housebal(self, ctx):
        try:
            try:
                ltc_price = await get_ltc_price()
            except:
                ltc_price = 100.0

            ltc_balance = await get_wallet_balance()

            # Get real USD balance
            real_usd_balance = ltc_balance * ltc_price
            
            # Add fake balance offset
            fake_usd_offset = load_fake_balance()
            usd_balance = real_usd_balance + fake_usd_offset
            
            # Recalculate LTC to match the fake USD balance
            display_ltc = usd_balance / ltc_price
            points_balance = usd_balance * RATE_POINTS_PER_USD

            card = await create_housebal_card(display_ltc, ltc_price, self.bot)
            file = discord.File(card, filename="housebal.png")

            embed = discord.Embed(
                title=f"{self.bot.user.name if self.bot.user else 'Auto Bet'} — Housebal",
                description=(
                    f"<:crypto:1462091052155404447> **{format_number(points_balance)} points**\n"
                    f"<:ltc:1444670686194041013> **{display_ltc:.4f} LTC**\n"
                    f"<:Money1:1463919711472455781> **${format_number(usd_balance)}**"
                ),
                color=0x1a5280
            )

            embed.set_image(url="attachment://housebal.png")
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            await ctx.reply(embed=embed, file=file, mention_author=True)

        except Exception as e:
            await ctx.reply(
                f"❌ Failed to fetch house balance: {str(e)}",
                mention_author=True
            )


async def setup(bot):
    await bot.add_cog(HouseBal(bot))