import discord
from discord.ext import commands
import random
from PIL import Image, ImageDraw
from io import BytesIO
from datetime import datetime
import asyncio
from cogs.affiliate import track_affiliate_commission

# ERROR FIXED: Removed the loose function call that was here causing NameError

from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    add_wager,
    check_limit,
    add_rakeback,
    get_conn,
)
from services.fontloader import load_font
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

CARDS_PATH = "assets/cards"

RANKS = ["2","3","4","5","6","7","8","9","10","jack","queen","king","ace"]
VALUES = {
    "2":2,"3":3,"4":4,"5":5,"6":6,"7":7,"8":8,"9":9,"10":10,
    "jack":11,"queen":12,"king":13,"ace":14
}
SUITS = ["clubs","diamonds","hearts","spades"]

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


def get_multipliers(v):
    if v <= 3:
        return {"lower":4.0,"higher":1.25,"same":3.0}
    if v >= 10:
        return {"higher":4.0,"lower":1.25,"same":3.0}
    return {"lower":1.5,"higher":1.5,"same":3.0}


def load_card(rank=None, suit=None, hidden=False):
    if hidden:
        return Image.open(f"{CARDS_PATH}/black.png").convert("RGBA")
    return Image.open(f"{CARDS_PATH}/{rank}_of_{suit}.png").convert("RGBA")


def render_hilo(player, dealer=None, reveal=False, user=""):
    W, H = 620, 360
    img = Image.new("RGBA", (W, H), "#000000")
    draw = ImageDraw.Draw(img)

    font = load_font(16)
    board = [30, 50, W-30, H-30]
    draw.rounded_rectangle(board, 24, fill="#000000")

    draw.text((150, 65), "Your Card", fill="#ffffff", font=font, anchor="mm")
    draw.text((470, 65), "Dealer Card", fill="#ffffff", font=font, anchor="mm")

    card_bg_width, card_bg_height = 130, 180
    
    player_bg = Image.new("RGBA", (card_bg_width, card_bg_height), (0, 0, 0, 0))
    player_bg_draw = ImageDraw.Draw(player_bg)
    player_bg_draw.rounded_rectangle([0, 0, card_bg_width, card_bg_height], 12, fill="#ffffff")
    img.paste(player_bg, (85, 90), player_bg)
    
    dealer_bg = Image.new("RGBA", (card_bg_width, card_bg_height), (0, 0, 0, 0))
    dealer_bg_draw = ImageDraw.Draw(dealer_bg)
    dealer_bg_draw.rounded_rectangle([0, 0, card_bg_width, card_bg_height], 12, fill="#ffffff")
    img.paste(dealer_bg, (405, 90), dealer_bg)

    p = load_card(*player).resize((120, 170))
    d = load_card(*dealer).resize((120, 170)) if reveal else load_card(hidden=True).resize((120, 170))

    mask = Image.new("L", (120, 170), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle([0, 0, 120, 170], 10, fill=255)

    img.paste(p, (90, 95), mask)
    img.paste(d, (410, 95), mask)

    draw.text((W//2, H-18), f"{user} is playing against dealer!",
              fill="#ffffff80", font=font, anchor="mm")

    buf = BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


class HiloView(discord.ui.View):
    def __init__(self, bot, ctx, bet, pf_seeds):
        super().__init__(timeout=120)
        self.bot = bot
        self.ctx = ctx
        self.user = ctx.author
        self.bet = bet
        self.player = (random.choice(RANKS), random.choice(SUITS))
        self.dealer = None
        self.vals = get_multipliers(VALUES[self.player[0]])
        self.done = False
        self.message = None
        self.pf_seeds = pf_seeds

    async def on_timeout(self):
        if not self.done:
            change_balance(self.user.id, self.bet)
            if self.message:
                try:
                    embed = discord.Embed(
                        title="<:LTC:1462088342504996865> HILO — Game Expired",
                        description=f"⏱️ Game timed out. Your **{self.bet} points** have been refunded.",
                        color=0xffa500
                    )
                    await self.message.edit(embed=embed, view=None)
                except:
                    pass

    async def finish(self, interaction, choice):
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
            
        if self.done:
            return
        self.done = True

        p = VALUES[self.player[0]]
        mult = self.vals[choice]

        force_loss = check_profit_loss(self.bot, self.user.id, self.bet)
        
        if force_loss:
            if choice == "higher":
                possible_ranks = [r for r in RANKS if VALUES[r] <= p]
            elif choice == "lower":
                possible_ranks = [r for r in RANKS if VALUES[r] >= p]
            else:
                possible_ranks = [r for r in RANKS if VALUES[r] != p]
            
            if not possible_ranks:
                possible_ranks = RANKS
            
            dealer_rank = random.choice(possible_ranks)
            self.dealer = (dealer_rank, random.choice(SUITS))
        else:
            self.dealer = (random.choice(RANKS), random.choice(SUITS))

        d = VALUES[self.dealer[0]]

        win = (
            (choice == "higher" and d > p) or
            (choice == "lower" and d < p) or
            (choice == "same" and d == p)
        )

        img = render_hilo(self.player, self.dealer, True, self.user.display_name)
        file = discord.File(img, filename="hilo.png")

        if win:
            winnings = int(self.bet * mult)
            change_balance(self.user.id, winnings)
            
            await send_win_notification(self.bot, self.user.display_name, winnings, "Hilo")
            
            color = 0x7CFC98
            title = "<:LTC:1462088342504996865> HILO — You Won!"
            desc = (
                f"<:peoples:1462417223586152630> Your Card: **{p}**\n"
                f"<:settings:1463917178150457365> Dealer Card: **{d}**\n\n"
                f"Your Choice: **{choice.capitalize()}**\n"
                f"Multiplier: **{mult:.2f}x**\n\n"
                f"🎉 Won: **{winnings} points**"
            )
            outcome = "win"
            payout = winnings
        else:
            color = 0xff6b6b
            title = "<:LTC:1462088342504996865> HILO — You Lost"
            desc = (
                f"<:peoples:1462417223586152630> Your Card: **{p}**\n"
                f"<:settings:1463917178150457365> Dealer Card: **{d}**\n\n"
                f"Your Choice: **{choice.capitalize()}**\n"
                f"Multiplier: **{mult:.2f}x**\n\n"
                f"<a:money:1444671668109840434> Lost: **{self.bet} points**, better luck next time 🍀"
            )
            outcome = "loss"
            payout = 0

        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            outcome_details = (
                f"Your card: {p}\n"
                f"Dealer card: {d}\n"
                f"Choice: {choice.capitalize()}\n"
                f"Multiplier: {mult:.2f}x\n"
                f"Result: {outcome.upper()}"
            )
            
            log_game(
                self.bot, self.user.id, "hilo", outcome, self.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[hilo] Error getting game_id: {e}")

        embed = discord.Embed(title=title, description=desc, color=color)
        embed.set_image(url="attachment://hilo.png")
        
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            embed.set_footer(text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}")

        await interaction.response.edit_message(embed=embed, attachments=[file], view=None)
        img.close()

    @discord.ui.button(label="Lower", style=discord.ButtonStyle.secondary)
    async def lower(self, interaction, _):
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        await self.finish(interaction, "lower")

    @discord.ui.button(label="Higher", style=discord.ButtonStyle.secondary)
    async def higher(self, interaction, _):
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        await self.finish(interaction, "higher")

    @discord.ui.button(label="Same", style=discord.ButtonStyle.secondary)
    async def same(self, interaction, _):
        if interaction.user.id != self.user.id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        await self.finish(interaction, "same")


class Hilo(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="hilo")
    async def hilo(self, ctx, bet: str = None):
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.hilo <bet>`\n"
                    "**Example:** `.hilo 100` or `.hilo max`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        try:
            ensure_user(ctx.author.id)
            bal = get_balance(ctx.author.id)
            
            if bet.lower() in ("all", "max"):
                bet_amount = bal
            elif bet.lower() == "half":
                bet_amount = bal // 2
            else:
                try:
                    bet_amount = int(bet)
                except ValueError:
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

            if bet_amount <= 0:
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
            
            if bet_amount > bal:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> Insufficient Balance!",
                    description=(
                        f"**Your Bet:** {bet_amount} points\n"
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

            if await check_limit(ctx, bet_amount): return
            change_balance(ctx.author.id, -bet_amount)
            
            # --- CORRECT PLACEMENT HERE ---
            # Track commission after bet deduction
            track_affiliate_commission(ctx.author.id, bet_amount)
            # ------------------------------
            
            add_wager(ctx.author.id, bet_amount)
            add_rakeback(ctx.author.id, bet_amount * 0.01)

            pf_seeds = get_game_seeds(self.bot, ctx.author.id)

            view = HiloView(self.bot, ctx, bet_amount, pf_seeds)
            img = render_hilo(view.player, None, False, ctx.author.display_name)
            file = discord.File(img, "hilo.png")

            embed = discord.Embed(
                title="<:LTC:1462088342504996865> HILO — Choose Your Move",
                description=(
                    f"<:peoples:1462417223586152630> Your Card: **{VALUES[view.player[0]]}**\n\n"
                    f"Possible Multipliers:\n"
                    f"↑ Lower: **{view.vals['lower']:.2f}x**\n"
                    f"↓ Higher: **{view.vals['higher']:.2f}x**\n"
                    f"←→ Same: **{view.vals['same']:.2f}x**\n\n"
                    f"Bet: **{bet_amount} points**"
                ),
                color=0x2b2d31
            )

            embed.set_image(url="attachment://hilo.png")

            msg = await ctx.reply(embed=embed, file=file, view=view, mention_author=True)
            view.message = msg
            img.close()
            
        except Exception as e:
            print(f"Error in hilo command: {e}")
            try:
                change_balance(ctx.author.id, bet_amount)
            except:
                pass
            await ctx.reply(f"❌ An error occurred: {str(e)}", mention_author=True)


async def setup(bot):
    await bot.add_cog(Hilo(bot))