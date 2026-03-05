import discord
from discord.ext import commands
import random
import asyncio
import datetime
import time
from cogs.affiliate import track_affiliate_commission


from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit
from services.db import add_rakeback, get_conn
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False


SYMBOLS = ["🚀", "💎", "⚡", "🍒", "✨", "🍀", "🔔", "🎯"]

PAYOUTS = {
    "🚀": 5.0,
    "💎": 2.2,
    "⚡": 1.5,
    "🍒": 1.2,
    "✨": 1.0,
    "🍀": 0.8,
    "🔔": 0.6,
    "🎯": 0.5,
}


def generate_grid():
    return [[random.choice(SYMBOLS) for _ in range(5)] for _ in range(3)]


def generate_losing_grid():
    grid = []
    for row_idx in range(3):
        row = []
        for col_idx in range(5):
            if col_idx == 0:
                symbol = random.choice(SYMBOLS)
            else:
                possible_symbols = [s for s in SYMBOLS if s != row[col_idx - 1]]
                symbol = random.choice(possible_symbols)
            row.append(symbol)
        grid.append(row)
    return grid


def check_wins(grid):
    wins = []
    
    for row_idx, row in enumerate(grid):
        i = 0
        while i < len(row):
            symbol = row[i]
            count = 1
            
            while i + count < len(row) and row[i + count] == symbol:
                count += 1
            
            if count >= 4:
                multi = PAYOUTS[symbol]
                wins.append((row_idx, i, i + count - 1, symbol, multi))
            elif count >= 2:
                multi = PAYOUTS[symbol] * 0.5
                wins.append((row_idx, i, i + count - 1, symbol, multi))
            
            i += count
    
    return wins


def create_buttons(grid, wins):
    win_positions = set()
    for row_idx, col_start, col_end, symbol, multi in wins:
        for col in range(col_start, col_end + 1):
            win_positions.add((row_idx, col))
    
    rows = []
    for row_idx in range(3):
        buttons = []
        for col_idx in range(5):
            symbol = grid[row_idx][col_idx]
            
            if (row_idx, col_idx) in win_positions:
                style = discord.ButtonStyle.success
            else:
                style = discord.ButtonStyle.secondary
            
            button = discord.ui.Button(
                style=style,
                emoji=symbol,
                disabled=True,
                custom_id=f"slot_{row_idx}_{col_idx}"
            )
            buttons.append(button)
        
        rows.append(buttons)
    
    return rows


def create_spinning_buttons():
    rows = []
    
    spinning_emoji = discord.PartialEmoji.from_str("<a:slots:1463039845851988094>")
    
    for row_idx in range(3):
        buttons = []
        for col_idx in range(5):
            button = discord.ui.Button(
                style=discord.ButtonStyle.secondary,
                emoji=spinning_emoji,
                disabled=True,
                custom_id=f"spin_{row_idx}_{col_idx}"
            )
            buttons.append(button)
        rows.append(buttons)
    return rows


class SlotView(discord.ui.View):
    def __init__(self, buttons_rows):
        super().__init__(timeout=None)
        for row in buttons_rows:
            for button in row:
                self.add_item(button)


class SpinningView(discord.ui.View):
    def __init__(self, buttons_rows):
        super().__init__(timeout=None)
        for row in buttons_rows:
            for button in row:
                self.add_item(button)


class Slots(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns = {}

    @commands.command(name="slots", aliases=["slot"])
    async def slots_cmd(self, ctx, bet: str = None):
        user_id = ctx.author.id
        now = time.time()
        
        if user_id in self.cooldowns:
            time_left = 3 - (now - self.cooldowns[user_id])
            if time_left > 0:
                embed = discord.Embed(
                    title="⏰ Slow Down!",
                    description=(
                        f"<a:loading:1462410398195122186> **Cooldown Active**\n\n"
                        f"You're playing too fast!\n"
                        f"Wait **{time_left:.1f}s** before spinning again."
                    ),
                    color=0xe74c3c
                )
                return await ctx.reply(embed=embed, mention_author=True, delete_after=3)
        
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.slots <bet>`\n"
                    "**Example:** `.slots 100` or `.slots max`"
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
        
        if bet == "max" or bet == "all":
            amount = bal
        elif bet == "half":
            amount = bal // 2
        else:
            if not bet.isdigit():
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

        self.cooldowns[user_id] = now

        if await check_limit(ctx, amount): return
        
        change_balance(ctx.author.id, -amount)

        track_affiliate_commission(ctx.author.id, amount)
        
        add_wager(ctx.author.id, amount)
        add_rakeback(ctx.author.id, amount * 0.01)

        pf_seeds = get_game_seeds(self.bot, ctx.author.id)

        spinning_buttons = create_spinning_buttons()
        spinning_view = SpinningView(spinning_buttons)

        spinning_embed = discord.Embed(
            title="<a:loading:1462410398195122186> Slots — Spinning",
            description=(
                f"<a:danger:1462728048867807336> **Bet:** {amount}\n\n"
                "<a:hearts1:1462729018104352822> The Slots are spinning...\n"
                "Good luck!"
            ),
            color=0x3498db
        )

        msg = await ctx.reply(embed=spinning_embed, view=spinning_view, mention_author=True)

        await asyncio.sleep(2)

        force_loss = check_profit_loss(self.bot, ctx.author.id, amount)
        
        if force_loss:
            grid = generate_losing_grid()
            wins = []
        else:
            grid = generate_grid()
            wins = check_wins(grid)
        
        total_multiplier = sum(w[4] for w in wins)
        payout = int(amount * total_multiplier)
        winnings = payout - amount

        button_rows = create_buttons(grid, wins)
        result_view = SlotView(button_rows)

        now = datetime.datetime.now().strftime('%H:%M')

        if total_multiplier >= 1.0:
            change_balance(ctx.author.id, payout)
            
            await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "Slots")
            
            result_embed = discord.Embed(
                title="<:LTC:1462088342504996865> Slots — Results",
                description=(
                    f"<a:FlyingMoney:1462416858467663893> **You won {winnings} points!** (x{total_multiplier:.2f})\n\n"
                    f"<:economy:1463920640770969641> **Payout: {payout}**"
                ),
                color=0x2ecc71
            )
            outcome = "win"

        elif total_multiplier > 0:
            change_balance(ctx.author.id, payout)
            
            result_embed = discord.Embed(
                title="<:LTC:1462088342504996865> Slots — Results",
                description=(
                    f"<a:FlyingMoney:1462416858467663893> **You won {winnings} points!** (x{total_multiplier:.2f})\n\n"
                    f"<:economy:1463920640770969641> **Payout: {payout}**"
                ),
                color=0xf39c12
            )
            outcome = "win"

        else:
            result_embed = discord.Embed(
                title="<:LTC:1462088342504996865> Slots — Results",
                description=(
                    f"<a:money:1444671668109840434> You lost {amount} points.\n\n"
                    "Better luck next time!"
                ),
                color=0xe74c3c
            )
            outcome = "loss"
            payout = 0

        game_id = None
        if pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
            
            grid_str = "\n".join([" ".join(row) for row in grid])
            
            outcome_details = (
                f"Result:\n{grid_str}\n"
                f"Multiplier: {total_multiplier:.2f}x\n"
                f"Wins: {len(wins)}"
            )
            
            log_game(
                self.bot, ctx.author.id, "slots", outcome, amount, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[slots] Error getting game_id: {e}")

        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            result_embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            result_embed.set_footer(text=f"AutoBet • casino | {now}")

        await msg.edit(embed=result_embed, view=result_view)


async def setup(bot):
    await bot.add_cog(Slots(bot))