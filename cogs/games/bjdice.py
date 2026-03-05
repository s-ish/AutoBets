import discord
from discord.ext import commands
import random
from datetime import datetime
import asyncio
from cogs.affiliate import track_affiliate_commission 
from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    add_wager,
    check_limit,
    add_rakeback,
    get_conn,
)
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


DICE = {
    1: "<:dice1:1462406439304957972>",
    2: "<:dice2:1462406437031645215>",
    3: "<:dice3:1462406438222561301>",
    4: "<:dice4:1462406439199838374>",
    5: "<:dice5:1462406439808012332>",
    6: "<:dice6:1462406440718172251>",
}

def now_time():
    return datetime.now().strftime("%H:%M")

def roll_die():
    return random.randint(1, 6)

def format_hand(hand):
    return " | ".join(DICE[d] for d in hand)


class BJDiceView(discord.ui.View):
    def __init__(self, bot, user, bet, pf_seeds, force_loss):
        super().__init__(timeout=120)
        self.bot = bot
        self.user = user
        self.bet = bet
        self.done = False
        self.pf_seeds = pf_seeds
        self.force_loss = force_loss

        self.player = [roll_die(), roll_die()]
        self.dealer = [roll_die(), roll_die()]

    def player_total(self):
        return sum(self.player)

    def dealer_total(self):
        return sum(self.dealer)

    def base_embed(self, hide_dealer=True):
        embed = discord.Embed(
            title="🎲 Blackjack Dice",
            color=0x2f3136
        )

        dealer_hand = (
            f"{DICE[self.dealer[0]]} | ❓"
            if hide_dealer
            else format_hand(self.dealer)
        )

        dealer_total = (
            self.dealer[0]
            if hide_dealer
            else self.dealer_total()
        )

        embed.description = (
            f"**Your roll:** → Total: **{self.player_total()}**\n"
            f"{format_hand(self.player)}\n\n"
            f"**Dealer's roll:** → Total: **{dealer_total}**\n"
            f"{dealer_hand}\n\n"
            f"**Bet:** **{self.bet} points**"
        )

        return embed

    async def finish(self, interaction, result):
        self.done = True
        for item in self.children:
            item.disabled = True

        if result == "win":
            win = self.bet * 2
            change_balance(self.user.id, win)
            
            await send_win_notification(self.bot, self.user.id, self.user.display_name, win, "Blackjack Dice")
            
            embed = self.base_embed(hide_dealer=False)
            embed.color = 0x77ff77
            embed.add_field(
                name="Result",
                value=f"You won **{win} points** 🎉",
                inline=False
            )
            outcome = "win"
            payout = win

        elif result == "lose":
            embed = self.base_embed(hide_dealer=False)
            embed.color = 0xff7777
            embed.add_field(
                name="Result",
                value=f"You lost **{self.bet} points**, better luck next time 🍀",
                inline=False
            )
            outcome = "loss"
            payout = 0

        else:
            change_balance(self.user.id, self.bet)
            embed = self.base_embed(hide_dealer=False)
            embed.color = 0xffff77
            embed.add_field(
                name="Result",
                value="It's a **draw**!",
                inline=False
            )
            outcome = "tie"
            payout = self.bet

        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            player_total = self.player_total()
            dealer_total = self.dealer_total()
            player_display = format_hand(self.player)
            dealer_display = format_hand(self.dealer)
            
            outcome_details = (
                f"Player roll: {player_display} (Total: {player_total})\n"
                f"Dealer roll: {dealer_display} (Total: {dealer_total})\n"
                f"Result: {result.upper()}"
            )
            
            log_game(
                self.bot, self.user.id, "bjdice", outcome, self.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[bjdice] Error getting game_id: {e}")

        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(
                text=f"AutoBet • casino | {now_time()}",
                icon_url=bot_avatar
            )

        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.user.id or self.done:
            return

        self.player.append(roll_die())

        if self.player_total() > 21:
            await self.finish(interaction, "lose")
        else:
            await interaction.response.edit_message(
                embed=self.base_embed(),
                view=self
            )

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, _):
        if interaction.user.id != self.user.id or self.done:
            return

        if self.force_loss:
            p = self.player_total()
            
            while self.dealer_total() < p and self.dealer_total() < 21:
                self.dealer.append(roll_die())
            
            if self.dealer_total() <= p and self.dealer_total() < 21:
                needed = min(p - self.dealer_total() + 1, 6)
                if needed <= 6:
                    self.dealer.append(needed)
        else:
            while self.dealer_total() < 17:
                self.dealer.append(roll_die())

        p, d = self.player_total(), self.dealer_total()
  
        if d > 21 or p > d:
            await self.finish(interaction, "win")
        elif p < d:
            await self.finish(interaction, "lose")
        else:
            await self.finish(interaction, "draw")


class BlackjackDice(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(aliases=["blackjackdice"])
    async def bjdice(self, ctx, bet_arg: str = None):
        if bet_arg is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.bjdice <bet>`\n"
                    "**Example:** `.bjdice 100` or `.bjdice max`"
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

        if bet_arg.lower() == "all":
            bet = bal
        elif bet_arg.lower() == "max":
            bet = bal
        elif bet_arg.lower() == "half":
            bet = bal // 2
        else:
            if not bet_arg.isdigit():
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
            bet = int(bet_arg)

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
        add_wager(ctx.author.id, bet)
        
        track_affiliate_commission(ctx.author.id, bet)
        
        add_rakeback(ctx.author.id, bet * 0.01)

        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        force_loss = check_profit_loss(self.bot, ctx.author.id, bet)

        view = BJDiceView(self.bot, ctx.author, bet, pf_seeds, force_loss)
        embed = view.base_embed()

        await ctx.reply(
            embed=embed,
            view=view,
            mention_author=True
        )

async def setup(bot):
    await bot.add_cog(BlackjackDice(bot))