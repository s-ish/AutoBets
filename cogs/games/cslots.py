import discord
from discord.ext import commands
import random
import asyncio
import datetime
from cogs.affiliate import track_affiliate_commission


from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    add_wager,
    add_rakeback,
    check_limit,
    get_conn,
)
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

SPIN_EMOJI = "<a:slots:1463039845851988094>"

SYMBOLS = [
    "🍒",  
    "🍋",  
    "🍉",  
    "💎",  
]

TWO_MATCH_MULT = 1.8
THREE_MATCH_MULT = 2.5
DIAMOND_MULT = 5.0


class ClassicSlots(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="cslots", aliases=["classicslots"])
    async def cslots(self, ctx, amount: str = None):
        ensure_user(ctx.author.id)

        if amount is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.cslots <bet>`\n"
                    "**Example:** `.cslots 100` or `.cslots max`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        bal = get_balance(ctx.author.id)

        if amount.lower() in ("all", "max"):
            bet = bal
        elif amount.lower() == "half":
            bet = bal // 2
        else:
            try:
                bet = int(amount)
            except:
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

        if bet <= 0:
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

        if bet > bal:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=(
                    f"**Your Bet:** {bet} points\n"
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

        if await check_limit(ctx, bet): return
        
        change_balance(ctx.author.id, -bet)
        
        # --- CORRECT PLACEMENT HERE ---
        # Note: variable is 'bet'
        track_affiliate_commission(ctx.author.id, bet)
        # ------------------------------
        
        add_wager(ctx.author.id, bet)
        add_rakeback(ctx.author.id, bet * 0.01)

        pf_seeds = get_game_seeds(self.bot, ctx.author.id)

        now = datetime.datetime.now().strftime("%H:%M")

        spinning_embed = discord.Embed(
            title="<a:loading:1462410398195122186> Classic Slots — Spinning",
            description=(
                "<:Loss:1463923705196449948> Slots Are Spinning..\n"
                "please wait a moment\n\n"
                f"{SPIN_EMOJI} | {SPIN_EMOJI} | {SPIN_EMOJI}\n\n"
                f"<a:danger:1462728048867807336> Bet: **{bet} points**"
            ),
            color=0x3aa0ff
        )

        msg = await ctx.reply(embed=spinning_embed, mention_author=True)

        await asyncio.sleep(3)

        should_force_loss = check_profit_loss(self.bot, ctx.author.id, bet)
        
        if should_force_loss:
            reels = [
                random.choice(SYMBOLS),
                random.choice([s for s in SYMBOLS if s != reels[0]]) if 'reels' in locals() else random.choice(SYMBOLS),
                random.choice([s for s in SYMBOLS if s not in (reels[0], reels[1])]) if 'reels' in locals() and len(reels) > 1 else random.choice(SYMBOLS)
            ]
            while len(set(reels)) != 3:
                reels = [random.choice(SYMBOLS) for _ in range(3)]
                if len(set(reels)) == 3:
                    break
        else:
            reels = [random.choice(SYMBOLS) for _ in range(3)]
        
        unique = set(reels)
        win = False
        mult = 0

        if len(unique) == 1:
            win = True
            if reels[0] == "💎":
                mult = DIAMOND_MULT
            else:
                mult = THREE_MATCH_MULT
        elif len(unique) == 2:
            win = True
            mult = TWO_MATCH_MULT

        if win:
            won_amount = int(bet * mult)
            change_balance(ctx.author.id, won_amount)

            await send_win_notification(self.bot, ctx.author.display_name, won_amount, "Classic Slots")

            result_embed = discord.Embed(
                title="<:LTC:1462088342504996865> Classic Slots — Results",
                description=(
                    "You spun :\n"
                    f"{reels[0]} | {reels[1]} | {reels[2]}\n\n"
                    f"<a:danger:1462728048867807336> Bet: **{bet} points**\n"
                    f"<:economy:1463920640770969641> Results: "
                    f"**{'Three matches' if len(unique)==1 else 'Two matches'}** ({mult}x)\n"
                    f"<:Money1:1463919711472455781> Won: **{won_amount} points**"
                ),
                color=0x2ecc71
            )
            outcome = "win"
            payout = won_amount
        else:
            result_embed = discord.Embed(
                title="<:LTC:1462088342504996865> Classic Slots — results",
                description=(
                    "You spun :\n"
                    f"{reels[0]} | {reels[1]} | {reels[2]}\n\n"
                    f"<a:danger:1462728048867807336> Bet: **{bet} points**\n"
                    f"<:economy:1463920640770969641> Result: **No match**\n"
                    f"<:Loss:1463923705196449948> Lost: **{bet} points**"
                ),
                color=0xe74c3c
            )
            outcome = "loss"
            payout = 0

        game_id = None
        if pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
            
            reels_display = f"{reels[0]} | {reels[1]} | {reels[2]}"
            
            if win:
                outcome_details = f"Result: {reels_display}\nMultiplier: {mult}x\nMatch: {'Three' if len(unique)==1 else 'Two'}"
            else:
                outcome_details = f"Result: {reels_display}\nNo match"
            
            log_game(
                self.bot, ctx.author.id, "cslots", outcome, bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[cslots] Error getting game_id: {e}")

        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            result_embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            result_embed.set_footer(text=f"AutoBet • casino | {now}")

        await msg.edit(embed=result_embed)


async def setup(bot):
    await bot.add_cog(ClassicSlots(bot))