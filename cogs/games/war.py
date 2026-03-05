import discord
from discord.ext import commands
import random
import asyncio
import os
import time
import datetime
from pathlib import Path
from PIL import Image
from cogs.affiliate import track_affiliate_commission


from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit, get_conn
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

# profit control 
def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


#   paths
BASE_DIR = Path(__file__).resolve().parents[2]  # Go up to Arrow/ root
WAR_ASSETS = BASE_DIR / "assets" / "war"

BG_PATH = WAR_ASSETS / "bg.jpg"
BLANK_PATH = WAR_ASSETS / "blank.png"

RANKS = ["2","3","4","5","6","7","8","9","10","J","Q","K","A"]

RANK_TEXT = {
    "2": "2♠","3": "3♥","4": "4♣","5": "5♦","6": "6♠",
    "7": "7♥","8": "8♣","9": "9♦","10":"10♠",
    "J":"J♥","Q":"Q♣","K":"K♦","A":"A♠",
}

RANK_VALUE = {rank: i for i, rank in enumerate(RANKS, start=2)}

# CORRECTED COORDINATES
PLAYER_RECT = (65, 240, 355, 480)     # (x,y,width,height)
BANKER_RECT = (604, 240, 355, 480)


def temp_file(user_id, suffix):
    ts = int(time.time() * 1000)
    return WAR_ASSETS / f"war_{user_id}_{ts}_{suffix}.png"


# ─────────────────────────────────────────────
#        BUILD BOARD IMAGE (DRAW OR RESULT)
# ─────────────────────────────────────────────
def build_board(user_id, player_rank=None, banker_rank=None, blanks=False):
    bg = Image.open(BG_PATH).convert("RGBA")

    # rectangles
    px, py, pw, ph = PLAYER_RECT
    bx, by, bw, bh = BANKER_RECT

    def paste_card(card_path, x, y, w, h):
        img = Image.open(card_path).convert("RGBA")
        img = img.resize((w, h), Image.LANCZOS)
        bg.paste(img, (x, y), img)

    # PLAYER
    if blanks or player_rank is None:
        paste_card(BLANK_PATH, px, py, pw, ph)
    else:
        paste_card(WAR_ASSETS / f"{player_rank}.png", px, py, pw, ph)

    # BANKER
    if blanks or banker_rank is None:
        paste_card(BLANK_PATH, bx, by, bw, bh)
    else:
        paste_card(WAR_ASSETS / f"{banker_rank}.png", bx, by, bw, bh)

    out = temp_file(user_id, "board")
    bg.save(out, "PNG")
    return out


# ─────────────────────────────────────────────
#                     COG
# ─────────────────────────────────────────────
class War(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="war")
    async def war_cmd(self, ctx, bet: str = None):
        # ERROR 1 - Invalid Usage
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.war <bet>`\n"
                    "**Example:** `.war 100` or `.war max`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        ensure_user(ctx.author.id)
        bal = get_balance(ctx.author.id)

        bet = bet.lower()
        if bet == "max":
            amount = bal
        else:
            if not bet.isdigit():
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
            amount = int(bet)

        # ERROR 2 - Invalid Bet (for amount <= 0)
        if amount <= 0:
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
        if amount > bal:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=(
                    f"**Your Bet:** {amount} points\n"
                    f"**Your Balance:** {bal} points\n\n"
                    "You don't have enough points!"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        # take bet
        if await check_limit(ctx, amount): return
        change_balance(ctx.author.id, -amount)
        add_wager(ctx.author.id, amount)
        
        # --- CORRECT PLACEMENT HERE ---
        # Note: variable is 'amount' in this file
        track_affiliate_commission(ctx.author.id, amount)
        # ------------------------------

        # ═══ GET PROVABLY FAIR SEEDS ═══
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)

        now = datetime.datetime.now().strftime("%H:%M")

        # DRAWING BOARD (blanks) - NO FOOTER
        draw_img = build_board(ctx.author.id, blanks=True)
        draw_file = discord.File(draw_img, filename="war_draw.png")

        draw_embed = discord.Embed(
            description=(
                "<a:loading:1462410398195122186>   **War — Drawing Cards...**\n\n"
                f"<a:danger:1462728048867807336>    **Bet:** {amount}\n\n"
                "<:cards:1463928081646354494>   The cards are being drawn...\n"
                "Please wait a moment!"
            ),
            colour=0x3498db,
        )
        draw_embed.set_image(url="attachment://war_draw.png")

        msg = await ctx.reply(embed=draw_embed, file=draw_file, mention_author=True)

        # FASTER - 1 second instead of 2
        await asyncio.sleep(1)

        # ═══ PROFIT CONTROL FIRST ═══
        should_force_loss = check_profit_loss(self.bot, ctx.author.id, amount)
        
        player_rank = random.choice(RANKS)
        
        if should_force_loss:
            # Force banker to win - banker gets higher card
            better_ranks = [r for r in RANKS if RANK_VALUE[r] > RANK_VALUE[player_rank]]
            if better_ranks:
                banker_rank = random.choice(better_ranks)
            else:
                # Player has Ace, give them a lower card
                banker_rank = "A"
                player_rank = random.choice([r for r in RANKS if r != "A"])
        else:
            # Fair game
            banker_rank = random.choice(RANKS)

        # BUILD RESULT IMAGE
        result_img = build_board(
            ctx.author.id,
            player_rank=player_rank,
            banker_rank=banker_rank,
            blanks=False
        )
        result_file = discord.File(result_img, filename="war_result.png")

        # DETERMINE WINNER
        pv = RANK_VALUE[player_rank]
        bv = RANK_VALUE[banker_rank]

        ptxt = RANK_TEXT[player_rank]
        btxt = RANK_TEXT[banker_rank]

        now2 = datetime.datetime.now().strftime("%H:%M")

        if pv > bv:
            payout = amount * 2
            win_amt = payout - amount
            change_balance(ctx.author.id, payout)

            # Send win notification
            await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "War")

            desc = (
                "<:LTC:1462088342504996865>    **War — Result**\n\n"
                f"<:peoples:1462417223586152630>   **You:** {ptxt}\n"
                f"<:settings:1463917178150457365> **Banker:** {btxt}\n\n"
                f"<:economy:1463920640770969641>    **You win {win_amt} points!**\n"
                f"<:economy:1463920640770969641> **Payout: {payout}**"
            )
            color = 0x2ecc71
            outcome = "win"

        elif pv < bv:
            desc = (
                "<:LTC:1462088342504996865>    **War — Result**\n\n"
                f"<:peoples:1462417223586152630>   **You:** {ptxt}\n"
                f"<:settings:1463917178150457365>   **Banker:** {btxt}\n\n"
                f"<:Loss:1463923705196449948>    You lost {amount} points."
            )
            color = 0xe74c3c
            outcome = "loss"
            payout = 0

        else:  # tie
            change_balance(ctx.author.id, amount)
            desc = (
                "<:LTC:1462088342504996865>   **War — Result**\n\n"
                f"<:peoples:1462417223586152630>   **You:** {ptxt}\n"
                f"<a:bots:1461767345134502093>   **Banker:** {btxt}\n\n"
                "<:economy:1463920640770969641>   It's a tie — your bet has been refunded!"
            )
            color = 0xf1c40f
            outcome = "tie"
            payout = amount

        # ═══ LOG PROVABLY FAIR ═══
        game_id = None
        if pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
            
            outcome_details = (
                f"Your card: {ptxt}\n"
                f"Banker card: {btxt}\n"
                f"Result: {outcome.upper()}"
            )
            
            log_game(
                self.bot, ctx.author.id, "war", outcome, amount, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[war] Error getting game_id: {e}")

        result_embed = discord.Embed(description=desc, colour=color)
        result_embed.set_image(url="attachment://war_result.png")
        
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            result_embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            result_embed.set_footer(text=f"AutoBet • casino | {now2}")

        await msg.edit(embed=result_embed, attachments=[result_file])

        # DELETE TEMP FILES
        for p in (draw_img, result_img):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except:
                pass


async def setup(bot):
    await bot.add_cog(War(bot))