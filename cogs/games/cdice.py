import discord
from discord.ext import commands
import random
import datetime
import asyncio
from cogs.affiliate import track_affiliate_commission
from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit
from services.db import add_rakeback, get_conn
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

# profit control 
def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


DICE_EMOJIS = {
    1: "<:dice1:1462406439304957972>",
    2: "<:dice2:1462406437031645215>",
    3: "<:dice3:1462406438222561301>",
    4: "<:dice4:1462406439199838374>",
    5: "<:dice5:1462406439808012332>",
    6: "<:dice6:1462406440718172251>",
}

ROLLING_SINGLE = "<a:rollingdice:1462406441993240686>"  # rolling die icon


class CDice(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.command(name="cdice")
    async def cdice(self, ctx: commands.Context, bet: str = None):
        """
        Classic Dice game:
          .cdice <amount>
          .cdice max
          .cdice all
          .cdice half
        """
        # ERROR 1 - Invalid Usage
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.cdice <bet>`\n"
                    "**Example:** `.cdice 100` or `.cdice max`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        user_id = ctx.author.id
        ensure_user(user_id)
        balance = get_balance(user_id)

        bet_str = bet.lower()
        if bet_str in ("max", "all"):
            amount = balance
        elif bet_str == "half":
            amount = balance // 2
        else:
            if not bet_str.isdigit():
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
            amount = int(bet_str)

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
        if amount > balance:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=(
                    f"**Your Bet:** {amount} points\n"
                    f"**Your Balance:** {balance} points\n\n"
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
        change_balance(user_id, -amount)

        track_affiliate_commission(ctx.author.id, amount)
        
        # TRACK WAGER
        add_wager(user_id, amount)
        add_rakeback(user_id, amount * 0.01)

        # ═══ GET PROVABLY FAIR SEEDS ═══
        pf_seeds = get_game_seeds(self.bot, user_id)

        now = datetime.datetime.now().strftime("%H:%M")

        # ───────── ROLLING PHASE (NO FOOTER) ─────────
        rolling_title = "<a:rollingdice:1462406441993240686> Classic Dice — Rolling Dices"
        rolling_desc = (
            f"**<a:danger:1462728048867807336> Bet: {amount} points**\n\n"
            f"Player : {ROLLING_SINGLE} | Banker : {ROLLING_SINGLE}\n\n"
            "**<a:loading:1462410398195122186> The dices are rolling...\n"
            "Please wait a moment!**"
        )

        rolling_embed = discord.Embed(
            title=rolling_title,
            description=rolling_desc,
            colour=0x3498db,
        )

        msg = await ctx.reply(embed=rolling_embed, mention_author=True)

        await asyncio.sleep(2.80)


        should_force_loss = check_profit_loss(self.bot, ctx.author.id, amount)
        
        player_roll = random.randint(1, 6)
        
        if should_force_loss:
            # Force banker to win - banker gets higher roll
            banker_roll = min(player_roll + 1, 6)
            if player_roll == 6:
                banker_roll = 6
                player_roll = random.randint(1, 5)
        else:
            # Fair game
            banker_roll = random.randint(1, 6)

        p_emoji = DICE_EMOJIS[player_roll]
        b_emoji = DICE_EMOJIS[banker_roll]

        title = "<a:rollingdice:1462406441993240686> Classic Dice — Results"

        # Determine outcome
        if player_roll > banker_roll:
            # Player wins
            mult = 1.98
            payout = int(amount * mult)
            win_amount = payout - amount
            change_balance(user_id, payout)

            # Send win notification
            await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "Classic Dice")

            desc = (
                f"<:yes:1462481851057967299> **You won {win_amount} points**\n\n"
                f"Player : {p_emoji}  | Banker : {b_emoji}\n\n"
                f"**<:litecoin:1463922787201847528> Payout : {payout} points!**"
            )
            colour = 0x2ecc71
            outcome = "win"

        elif player_roll < banker_roll:
            # Banker wins
            desc = (
                f"<:Loss:1463923705196449948> **You lost {amount} points**\n\n"
                f"Player : {p_emoji} | Banker : {b_emoji}\n\n"
                f"**<:litecoin:1463922787201847528> Payout : 0 points**"
            )
            colour = 0xe74c3c
            outcome = "loss"
            payout = 0

        else:
            # Tie → refund bet
            change_balance(user_id, amount)
            desc = (
                "<:handshake:1462411830180970732> "
                "**Match had been TIE between player and banker**\n\n"
                f"Player : {p_emoji}  | Banker : {b_emoji}\n\n"
                "**<:litecoin:1463922787201847528> "
                "Payout : Your bet amount had been refunded**"
            )
            colour = 0xf1c40f
            outcome = "tie"
            payout = amount

        # ═══ LOG PROVABLY FAIR ═══
        game_id = None
        if pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
            
            outcome_details = (
                f"Player roll: {player_roll}\n"
                f"Banker roll: {banker_roll}\n"
                f"Result: {outcome.upper()}"
            )
            
            log_game(
                self.bot, ctx.author.id, "cdice", outcome, amount, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[cdice] Error getting game_id: {e}")

        result_embed = discord.Embed(
            title=title,
            description=desc,
            colour=colour,
        )
        
        now2 = datetime.datetime.now().strftime("%H:%M")
        
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            result_embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            result_embed.set_footer(text=f"AutoBet | {now2}")

        await msg.edit(embed=result_embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(CDice(bot))