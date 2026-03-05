import discord
from discord.ext import commands
import random
from PIL import Image, ImageDraw
from io import BytesIO
import datetime
import asyncio
from cogs.affiliate import track_affiliate_commission


from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    check_limit,
    add_wager,
    add_rakeback,
    get_conn,
)
from services.fontloader import load_font
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

ROWS = 8
COLS = 4

MULTIPLIERS = {
    "easy":   [1.15, 1.50, 2.10, 2.85, 3.90, 5.50, 7.20, 9.00],
    "medium": [1.35, 1.90, 2.80, 4.50, 7.20, 11.00, 15.50, 19.00],
    "hard":   [1.80, 3.20, 5.50, 9.00, 14.50, 20.00, 25.00, 29.00],
}

BOMBS = {
    "easy": 1,
    "medium": 2,
    "hard": 3,
}


def render_board(board, reveal, mode, current_row, text=None):
    W, H = 485, 700
    img = Image.new("RGB", (W, H), "#0d1117")
    draw = ImageDraw.Draw(img)

    font_title = load_font(24, bold=True)
    font_mult = load_font(18)

    TILE = 64
    GAP = 12
    RADIUS = 14

    GRID_X = 40
    GRID_Y = 90
    MULT_X = 360

    if text:
        draw.text((W // 2, 40), text, fill="#ffffff",
                  font=font_title, anchor="mm")

    for r in range(ROWS):
        for c in range(COLS):
            x = GRID_X + c * (TILE + GAP)
            y = GRID_Y + r * (TILE + GAP)

            real_row = ROWS - r - 1
            val = board[real_row][c]
            show = reveal or real_row < current_row

            color = "#1a1a1a"
            if real_row == current_row:
                color = "#3aa0ff"
            if show:
                color = "#2ecc71" if val == 0 else "#e74c3c"

            draw.rounded_rectangle(
                [x, y, x + TILE, y + TILE],
                radius=RADIUS,
                fill=color
            )

    for i, mult in enumerate(MULTIPLIERS[mode]):
        y = GRID_Y + (ROWS - i - 1) * (TILE + GAP) + TILE // 2
        col = "#7a7a7a"
        if i < current_row:
            col = "#2ecc71"
        elif i == current_row:
            col = "#3aa0ff"

        draw.text((MULT_X, y), f"{mult}x",
                  fill=col, font=font_mult, anchor="lm")

    buf = BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf


def live_embed(mode, bet, row):
    if row == 0:
        current = 1.00
        next_mult = MULTIPLIERS[mode][0]
        cash = bet
    else:
        current = MULTIPLIERS[mode][row - 1]
        cash = int(bet * current)
        next_mult = MULTIPLIERS[mode][row] if row < ROWS else current

    embed = discord.Embed(
        title=f"🧱 Tower / {mode.capitalize()} Mode",
        description=(
            f"Bet amount: **{bet} points**\n"
            f"Row: **{row} / 8**\n"
            f"Current Multiplier: **x{current:.2f}** "
            f"(Cash Out: **{cash} points**)\n"
            f"Next Multiplier: **x{next_mult:.2f}**"
        ),
        color=0x3aa0ff
    )
    return embed

def bomb_embed(bet, row, mult, game_id, bot):
    embed = discord.Embed(
        title="💥 You've hit a bomb!",
        description=(
            f"Bet amount: **{bet} points**\n"
            f"Row: **{row} / 8**\n"
            f"Multiplier: **x{mult:.2f}** "
            f"(Lost: **{bet} points**)"
        ),
        color=0xe74c3c
    )
    
    if game_id:
        bot_avatar = bot.user.avatar.url if bot.user.avatar else None
        embed.set_footer(
            text=f"🔐 Provably Fair | Game ID: #{game_id}",
            icon_url=bot_avatar
        )

    return embed

def cashout_embed(mode, bet, row, mult, win, game_id, bot):
    embed = discord.Embed(
        title=f"🧱 Successfully cash out Tower / {mode.capitalize()}",
        description=(
            f"Bet amount: **{bet} points**\n"
            f"Row: **{row} / 8**\n"
            f"Multiplier: **x{mult:.2f}** "
            f"(Won: **{win} points**)"
        ),
        color=0x2ecc71
    )
    
    if game_id:
        bot_avatar = bot.user.avatar.url if bot.user.avatar else None
        embed.set_footer(
            text=f"🔐 Provably Fair | Game ID: #{game_id}",
            icon_url=bot_avatar
        )
    
    return embed


class TowerView(discord.ui.View):
    def __init__(self, bot, user, bet, mode, pf_seeds, force_loss):
        super().__init__(timeout=180)
        self.bot = bot
        self.user = user
        self.bet = bet
        self.mode = mode
        self.row = 0
        self.done = False
        self.pf_seeds = pf_seeds
        self.force_loss = force_loss

        self.board = []
        for _ in range(ROWS):
            r = [0] * COLS
            for i in random.sample(range(COLS), BOMBS[mode]):
                r[i] = 1
            self.board.append(r)

    async def update(self, interaction, reveal=False, text=None, embed=None):
        img = render_board(self.board, reveal, self.mode, self.row, text)
        file = discord.File(img, filename="tower.png")

        if not embed:
            embed = live_embed(self.mode, self.bet, self.row)

        embed.set_image(url="attachment://tower.png")

        await interaction.response.edit_message(
            embed=embed,
            attachments=[file],
            view=None if reveal else self
        )

    async def lose(self, interaction):
        self.done = True
        mult = MULTIPLIERS[self.mode][max(self.row - 1, 0)]
        
        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            outcome_details = (
                f"Mode: {self.mode.capitalize()}\n"
                f"Row reached: {self.row} / 8\n"
                f"Multiplier at loss: {mult:.2f}x\n"
                f"Result: Hit bomb"
            )
            
            log_game(
                self.bot, self.user.id, "tower", "loss", self.bet, 0,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[tower] Error getting game_id: {e}")
        
        embed = bomb_embed(self.bet, self.row, mult, game_id, self.bot)
        await self.update(interaction, True, "BOOM — You've hit a BOMB", embed)

    async def cashout(self, interaction):
        self.done = True
        mult = MULTIPLIERS[self.mode][self.row - 1]
        win = int(self.bet * mult)
        change_balance(self.user.id, win)
        
        await send_win_notification(self.bot, self.user.display_name, win, "Tower")
        
        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            outcome_details = (
                f"Mode: {self.mode.capitalize()}\n"
                f"Row reached: {self.row} / 8\n"
                f"Multiplier: {mult:.2f}x\n"
                f"Result: Cashed out successfully"
            )
            
            log_game(
                self.bot, self.user.id, "tower", "win", self.bet, win,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[tower] Error getting game_id: {e}")
        
        embed = cashout_embed(self.mode, self.bet, self.row, mult, win, game_id, self.bot)
        await self.update(interaction, True, "Cashed out", embed)

    async def pick(self, interaction, col):
        if self.done or interaction.user.id != self.user.id:
            return

        if self.force_loss and self.row == 0:
            is_bomb = True
            if self.board[self.row][col] != 1:
                for i in range(COLS):
                    if self.board[self.row][i] == 1:
                        self.board[self.row][i] = 0
                        break
                self.board[self.row][col] = 1
        else:
            is_bomb = self.board[self.row][col] == 1
        
        if is_bomb:
            await self.lose(interaction)
        else:
            self.row += 1
            if self.row >= ROWS:
                await self.cashout(interaction)
            else:
                await self.update(interaction)

    @discord.ui.button(label="1", style=discord.ButtonStyle.secondary)
    async def b1(self, i, _): await self.pick(i, 0)

    @discord.ui.button(label="2", style=discord.ButtonStyle.secondary)
    async def b2(self, i, _): await self.pick(i, 1)

    @discord.ui.button(label="3", style=discord.ButtonStyle.secondary)
    async def b3(self, i, _): await self.pick(i, 2)

    @discord.ui.button(label="4", style=discord.ButtonStyle.secondary)
    async def b4(self, i, _): await self.pick(i, 3)

    @discord.ui.button(label="Cashout", style=discord.ButtonStyle.success, row=1)
    async def cash(self, i, _):
        if self.row == 0:
            return await i.response.send_message("❌ Clear at least 1 row.", ephemeral=True)
        await self.cashout(i)


class DifficultyView(discord.ui.View):
    def __init__(self, bot, author, bet, pf_seeds):
        super().__init__(timeout=60)
        self.bot = bot
        self.author = author
        self.bet = bet
        self.pf_seeds = pf_seeds

    async def start(self, interaction, mode):
        if interaction.user.id != self.author.id:
            return

        force_loss = check_profit_loss(self.bot, self.author.id, self.bet)

        game = TowerView(self.bot, self.author, self.bet, mode, self.pf_seeds, force_loss)
        img = render_board(game.board, False, mode, 0)
        file = discord.File(img, filename="tower.png")

        embed = live_embed(mode, self.bet, 0)
        embed.set_image(url="attachment://tower.png")

        await interaction.response.edit_message(
            embed=embed,
            attachments=[file],
            view=game
        )

    @discord.ui.button(label="Easy (Max 9x)", style=discord.ButtonStyle.success)
    async def easy(self, i, _): await self.start(i, "easy")

    @discord.ui.button(label="Medium (Max 19x)", style=discord.ButtonStyle.primary)
    async def medium(self, i, _): await self.start(i, "medium")

    @discord.ui.button(label="Hard (Max 29x)", style=discord.ButtonStyle.danger)
    async def hard(self, i, _): await self.start(i, "hard")


class Tower(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="tower")
    async def tower(self, ctx, bet: str = None):
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.tower <bet>`\n"
                    "**Example:** `.tower 100` or `.tower max`"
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
        track_affiliate_commission(ctx.author.id, bet_amount)
        # ------------------------------
        
        add_wager(ctx.author.id, bet_amount)
        add_rakeback(ctx.author.id, bet_amount * 0.01)

        pf_seeds = get_game_seeds(self.bot, ctx.author.id)

        embed = discord.Embed(
            title="🧱 Tower — Choose Difficulty",
            description=(
                "Select a mode to begin:\n\n"
                "**Easy:** Max 9x (1 bomb per row)\n"
                "**Medium:** Max 19x (2 bombs per row)\n"
                "**Hard:** Max 29x (3 bombs per row)"
            ),
            color=0x3aa0ff
        )

        await ctx.reply(embed=embed, view=DifficultyView(self.bot, ctx.author, bet_amount, pf_seeds), mention_author=True)

async def setup(bot):
    await bot.add_cog(Tower(bot))