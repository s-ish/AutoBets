import json
import discord
import datetime
import aiohttp
from io import BytesIO
from pathlib import Path
from discord.ext import commands
from PIL import Image, ImageDraw

from services.db import ensure_user, get_balance, change_balance
from services.fontloader import load_font  # <- NOW CORRECT

BASE_DIR = Path(__file__).parents[1]
CONFIG_FILE = BASE_DIR / "config" / "config.json"
config = json.load(open(CONFIG_FILE, "r", encoding="utf-8"))


# ============================================================
#  IMAGE GENERATOR: TIP CARD
# ============================================================
async def create_tip_card(sender: discord.User, receiver: discord.User, points: int) -> BytesIO:
    """
    Creates a tip transaction card using fontloader.
    """

    width, height = 700, 320
    img = Image.new("RGB", (width, height), "#000000")
    draw = ImageDraw.Draw(img)

    # ---- BACKGROUND GRADIENT ----
    for y in range(height):
        r = int(13 * (y / height))
        g = int(27 * (y / height))
        b = int(46 * (y / height))
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # ---- FONTS (FROM FONTLOADER) ----
    title_font = load_font(28, bold=True)
    main_font = load_font(32, bold=True)
    username_font = load_font(20, bold=False)
    small_font = load_font(18, bold=False)

    # ---- HEADER ----
    now = datetime.datetime.now().strftime("%H:%M %d %B, %Y")
    draw.text((width // 2, 30),
              f"Auto Bet | {now}",
              fill="#7a7a7a",
              font=small_font,
              anchor="mm")

    # ---- AMOUNT ----
    points_text = f"{points:,} points"
    draw.text((width // 2, 75), points_text, fill="#ffffff",
              font=main_font, anchor="mm")

    usd_text = f"(${points / 100:.2f} USD)"
    draw.text((width // 2, 110), usd_text, fill="#7a7a7a",
              font=small_font, anchor="mm")

    # ---- AVATAR DOWNLOADER ----
    async def get_avatar(user, size=90):
        try:
            url = user.display_avatar.with_size(256).url
            timeout = aiohttp.ClientTimeout(total=3)

            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    data = await resp.read()

            img = Image.open(BytesIO(data)).convert("RGBA")
            img = img.resize((size, size), Image.LANCZOS)

            mask = Image.new("L", (size, size), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.ellipse([0, 0, size, size], fill=255)

            final = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            final.paste(img, (0, 0), mask)
            return final

        except:
            placeholder = Image.new("RGBA", (size, size), (100, 100, 100, 255))
            mask = Image.new("L", (size, size))
            m = ImageDraw.Draw(mask)
            m.ellipse([0, 0, size, size], fill=255)
            placeholder.putalpha(mask)
            return placeholder

    sender_avatar = await get_avatar(sender)
    receiver_avatar = await get_avatar(receiver)

    # ---- POSITIONS ----
    sender_x = 130
    receiver_x = width - 130 - 90
    avatar_y = 170

    draw.ellipse([sender_x - 5, avatar_y - 5, sender_x + 95, avatar_y + 95],
                 outline="#BFBFBF", width=3)
    draw.ellipse([receiver_x - 5, avatar_y - 5, receiver_x + 95, avatar_y + 95],
                 outline="#BFBFBF", width=3)

    img.paste(sender_avatar, (sender_x, avatar_y), sender_avatar)
    img.paste(receiver_avatar, (receiver_x, avatar_y), receiver_avatar)

    # ---- ARROW ----
    arrow_y = avatar_y + 45
    start = sender_x + 105
    end = receiver_x - 15

    draw.line([(start, arrow_y), (end, arrow_y)], fill="#60a7db", width=4)

    arrow_head = [
        (end, arrow_y),
        (end - 15, arrow_y - 7),
        (end - 15, arrow_y + 7)
    ]
    draw.polygon(arrow_head, fill="#60a7db")

    # ---- USERNAMES ----
    sname = sender.display_name[:12] + "..." if len(sender.display_name) > 12 else sender.display_name
    rname = receiver.display_name[:12] + "..." if len(receiver.display_name) > 12 else receiver.display_name

    draw.text((sender_x + 45, avatar_y + 105), sname, fill="#ffffff",
              font=username_font, anchor="mm")
    draw.text((receiver_x + 45, avatar_y + 105), rname, fill="#ffffff",
              font=username_font, anchor="mm")

    # ---- FOOTER ----
    draw.text((width // 2, height - 20), "Auto Bet",
              fill="#4a4a4a", font=username_font, anchor="mm")

    out = BytesIO()
    img.save(out, format="PNG", optimize=False)
    out.seek(0)
    return out


# ============================================================
#  TIP COMMAND
# ============================================================
class TipSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="tip")
    async def tip(self, ctx, member: discord.Member = None, amount: str = None):

        sender = ctx.author
        now = datetime.datetime.now().strftime("%H:%M")

        if member is None or amount is None:
            return await ctx.send("❌ Usage: `.tip @user <amount>`")

        if member.id == sender.id:
            return await ctx.send("❌ You can't tip yourself!")

        if member.bot:
            return await ctx.send("❌ You can't tip bots!")

        if not amount.isdigit():
            return await ctx.send("❌ Amount must be numeric.")

        points = int(amount)
        if points <= 0:
            return await ctx.send("❌ Invalid amount.")

        ensure_user(sender.id)
        ensure_user(member.id)

        bal = get_balance(sender.id)
        if points > bal:
            return await ctx.send("❌ Not enough balance.")

        # PROCESS
        change_balance(sender.id, -points)
        change_balance(member.id, points)

        # Create card
        try:
            card = await create_tip_card(sender, member, points)
            file = discord.File(card, filename="tip.png")
        except Exception as e:
            print("[TIP ERROR]", e)
            return await ctx.send("❌ Could not create card.")

        usd = points / 100

        embed = discord.Embed(
            title="💸 Tip Successful!",
            description=f"{sender.mention} sent **{points:,} pts** (${usd:.2f})",
            color=0x2ecc71
        )
        embed.set_image(url="attachment://tip.png")
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

        await ctx.reply(embed=embed, file=file)


async def setup(bot):
    await bot.add_cog(TipSystem(bot))