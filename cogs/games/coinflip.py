import discord
from discord.ext import commands
import random
import os
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
import asyncio
import datetime
import requests
from cogs.affiliate import track_affiliate_commission


# DB functions
from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit, get_conn
from services.db import add_rakeback
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

# ---------- PROFIT CONTROL HELPER ----------
def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

# ---------- ASSETS PATH ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "assets", "coinflip"))
FONTS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "assets", "fonts"))

# ---------- FONT LOADING ----------
def load_font(size, bold=False):
    """Loads DejaVuSans from assets/fonts (BOLD or NORMAL)."""
    font_name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    path = os.path.join(FONTS_DIR, font_name)
    if os.path.exists(path):
        try:
            return ImageFont.truetype(path, size)
        except:
            pass
    return ImageFont.load_default()

# ---------- IMAGE GENERATOR ----------
async def create_result_card(username, user_choice, bet_amount, result, won, delta):
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H), (10, 15, 25))
    draw = ImageDraw.Draw(img)

    # TOP TEXT
    title = f"{username} bet on {user_choice.upper()}"
    subtitle = f"Bet Amount • {bet_amount:.2f} Points"
    title_font = load_font(60, bold=True)
    sub_font = load_font(38, bold=False)

    draw.text((W//2, 80), title, fill=(255,255,255), font=title_font, anchor="mm")
    draw.text((W//2, 150), subtitle, fill=(200,200,200), font=sub_font, anchor="mm")

    # COIN IMAGE
    img_name = "heads.png" if result == "heads" else "tails.png"
    img_path = os.path.join(ASSETS_DIR, img_name)

    try:
        coin = Image.open(img_path).convert("RGBA")
        coin = coin.resize((700, 700))
    except:
        coin = Image.new("RGBA", (700,700), (200,200,200,255))

    img.paste(coin, ((W - 700) // 2, 220), coin)

    # RESULT TEXT
    result_text = f"RESULT • {result.upper()}"
    result_font = load_font(65, bold=True)
    draw.text((W//2, 900), result_text, fill=(255,255,255), font=result_font, anchor="mm")

    # WIN / LOSS TEXT
    info_text = f"You won {delta:.2f} Points" if won else f"You lost {delta:.2f} Points"
    info_font = load_font(42, bold=False)
    draw.text((W//2, 960), info_text, fill=(220,220,220), font=info_font, anchor="mm")

    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

# ---------- COINFLIP COG ----------
class CoinFlip(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="cf", aliases=["coinflip"])
    async def coinflip(self, ctx: commands.Context, amount: str = None, choice: str = None):
        if amount is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Invalid Usage!**",
                description=(
                    "**Usage:** `.cf [heads/tails/random]`\n"
                    "**Examples:**\n"
                    "`.cf 100 heads` - Bet 100 on heads\n"
                    "`.cf max tails` - Bet max on tails\n"
                    "`.cf 50 r` - Bet 50 on random\n"
                    "`.cf 200` - Bet 200 on random (auto)"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        # If no choice given, default to random
        if choice is None:
            choice = "random"

        # CHOICE - Now with random support!
        c = choice.lower()

        # Random pick
        if c in ["r", "random", "rand"]:
            user_choice = random.choice(["heads", "tails"])
            emoji_choice = "<:heads:1462425666535293121>" if user_choice == "heads" else "<:tails:1462425667751903242>"
            was_random = True

        # Heads
        elif c in ["h", "heads"]:
            user_choice = "heads"
            emoji_choice = "<:heads:1462425666535293121>"
            was_random = False

        # Tails
        elif c in ["t", "tails"]:
            user_choice = "tails"
            emoji_choice = "<:tails:1462425667751903242>"
            was_random = False

        else:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Invalid Choice!**",
                description="Please choose either `heads`, `tails`, or `random`.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        ensure_user(ctx.author.id)
        bal = get_balance(ctx.author.id)

        # BET AMOUNT
        if amount.lower() in ["max", "all"]:
            bet_amount = bal
        elif amount.lower() == "half":
            bet_amount = bal // 2
        else:
            try:
                bet_amount = int(float(amount))
            except:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> **Invalid Bet!**",
                    description="Please enter a valid positive number, `max`, `all`, or `half`.",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "AutoBet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)

        if bet_amount <= 0:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Invalid Bet!**",
                description="Bet must be greater than 0.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        if bet_amount > bal:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Insufficient Balance!**",
                description=f"You only have **{bal}** points.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        if await check_limit(ctx, bet_amount): return
        change_balance(ctx.author.id, -bet_amount)
        
        # --- CORRECT PLACEMENT HERE ---
        # Track commission after bet deduction
        track_affiliate_commission(ctx.author.id, bet_amount)
        # ------------------------------
        
        add_wager(ctx.author.id, bet_amount)
        add_rakeback(ctx.author.id, bet_amount * 0.01)

        # Get provably fair seeds
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        waiting_embed = discord.Embed(
            title="Coin Flip",
            description=(
                f"You bet {bet_amount:.2f} points on {emoji_choice} {user_choice.upper()}.\n\n"
                f"Throwing the coin…"
            ),
            color=discord.Color.from_rgb(50, 100, 150)
        )
        waiting_embed.set_footer(
            text="🔐 Provably Fair | Message ID: loading…",
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        msg = await ctx.reply(embed=waiting_embed, mention_author=True)
        

        should_force_loss = check_profit_loss(self.bot, ctx.author.id, bet_amount)

        if should_force_loss:
            # Force them to lose - result is opposite of their choice
            result = "tails" if user_choice == "heads" else "heads"
        else:
            # Fair game - random 50/50
            result = random.choice(["heads", "tails"])

        game_id = None  # Initialize game_id

        if result == user_choice:
            payout = int(bet_amount * 2.00)
            win_amount = payout - bet_amount
            change_balance(ctx.author.id, payout)

            # Send win notification
            await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "Coinflip")

            # Log provably fair result
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                outcome_details = f"You bet: {user_choice.upper()}\nResult: {result.upper()}\nWinner: Player"

                # Log the game
                log_game(
                    self.bot,
                    ctx.author.id,
                    "coinflip",
                    "win",
                    bet_amount,
                    payout,
                    seed_id,
                    client_seed,
                    nonce,
                    game_hash,
                    outcome_details
                )

                # Get the game ID (wait a bit for DB write)
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[coinflip] Error getting game_id: {e}")

            won = True
            delta = win_amount

        else:
            won = False
            delta = bet_amount

            # Log provably fair result
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                outcome_details = f"You bet: {user_choice.upper()}\nResult: {result.upper()}\nWinner: House"

                # Log the game
                log_game(
                    self.bot,
                    ctx.author.id,
                    "coinflip",
                    "loss",
                    bet_amount,
                    0,
                    seed_id,
                    client_seed,
                    nonce,
                    game_hash,
                    outcome_details
                )

                # Get the game ID (wait a bit for DB write)
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[coinflip] Error getting game_id: {e}")


        gif_embed = discord.Embed(
            description="",
            color=discord.Color.from_rgb(50, 100, 150)
        )
        
        gif_path = os.path.join(ASSETS_DIR, "coin-flip.gif")
        
        try:
            gif_file = discord.File(gif_path, filename="coin-flip.gif")
            gif_embed.set_image(url="attachment://coin-flip.gif")
            await msg.edit(embed=gif_embed, attachments=[gif_file])
        except Exception as e:
            print(f"[coinflip] GIF error: {e}")
        
        await asyncio.sleep(1.62)

        try:
            img_buf = await create_result_card(
                ctx.author.display_name,
                user_choice,
                bet_amount,
                result,
                won,
                delta
            )
            file = discord.File(img_buf, filename="coinflip_result.png")
        except Exception as e:
            print("[coinflip] image error:", e)
            file = None

        # RESULT EMBED
        result_embed = discord.Embed(
            title="<:LTC:1462088342504996865> Coinflip — Results",
            description=(
                f"You bet on **{user_choice.upper()}**\n"
                f"Bet Amount • {bet_amount:.2f} Points\n\n"
                f"RESULT • {result.upper()}\n\n"
                f"You {'won' if won else 'lost'} **{delta:.2f}** points"
            ),
            color=discord.Color.from_rgb(120, 200, 120) if won else discord.Color.from_rgb(230, 120, 120)
        )

        if file:
            result_embed.set_image(url="attachment://coinflip_result.png")

        # ALWAYS show game ID in footer if provably fair is active
        if game_id:
            result_embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
        else:
            result_embed.set_footer(
                text=self.bot.user.name if self.bot.user else "AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

        try:
            if file:
                await msg.edit(embed=result_embed, attachments=[file])
            else:
                await msg.edit(embed=result_embed)
        except:
            try:
                await msg.delete()
            except:
                pass

            if file:
                await ctx.reply(embed=result_embed, file=file, mention_author=True)
            else:
                await ctx.reply(embed=result_embed, mention_author=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(CoinFlip(bot))