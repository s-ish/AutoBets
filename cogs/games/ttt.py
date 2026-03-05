import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import uuid
import asyncio
from cogs.affiliate import track_affiliate_commission


from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    check_limit,
    add_wager,
    add_rakeback
)

X_EMOJI = "❌"
O_EMOJI = "⭕"

ACTIVE_GAMES = {}

WIN_LINES = [
    (0,1,2),(3,4,5),(6,7,8),
    (0,3,6),(1,4,7),(2,5,8),
    (0,4,8),(2,4,6)
]


def footer(embed: discord.Embed):
    embed.set_footer(
        text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}"
    )


def check_win(board):
    for a, b, c in WIN_LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return (a, b, c)  # Return winning line positions
    return None


# =======================
# CHALLENGE VIEW
# =======================

class ChallengeView(View):
    def __init__(self, game_id, challenger_id, opponent_id):
        super().__init__(timeout=240)  # 4 minutes for challenge
        self.game_id = game_id
        self.challenger_id = challenger_id
        self.opponent_id = opponent_id

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success)
    async def accept(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.opponent_id:
            await interaction.response.send_message("❌ This challenge is not for you!", ephemeral=True)
            return

        game = ACTIVE_GAMES.get(self.game_id)
        if not game:
            await interaction.response.send_message("❌ Game expired!", ephemeral=True)
            return

        track_affiliate_commission(game['x_id'], game['bet'])
        track_affiliate_commission(game['o_id'], game['bet'])

        view = GameView(self.game_id)
        game["view"] = view

        embed = discord.Embed(
            title="<:games:1463927138595115120> Tic Tac Toe",
            description=(
                f"Turn: {X_EMOJI} {game['x_name']}\n"
                f"<a:danger:1462728048867807336> Bet: {game['bet']} points"
            ),
            color=0x2f3136
        )
        footer(embed)

        await interaction.response.edit_message(embed=embed, view=view)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.danger)
    async def decline(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.opponent_id:
            await interaction.response.send_message("❌ This challenge is not for you!", ephemeral=True)
            return

        game = ACTIVE_GAMES.pop(self.game_id, None)
        if game:
            change_balance(game["x_id"], game["bet"])
            change_balance(game["o_id"], game["bet"])

        embed = discord.Embed(
            description="❌ Challenge declined. Bets refunded.",
            color=0xff0000
        )
        footer(embed)

        await interaction.response.edit_message(embed=embed, view=None)

    async def on_timeout(self):
        # Challenge timed out - refund both players
        game = ACTIVE_GAMES.pop(self.game_id, None)
        if game:
            change_balance(game["x_id"], game["bet"])
            change_balance(game["o_id"], game["bet"])


# =======================
# GAME VIEW
# =======================

class GameButton(Button):
    def __init__(self, game_id, index):
        super().__init__(
            label="‎",  # Zero-width space - valid but invisible
            style=discord.ButtonStyle.secondary,
            row=index // 3
        )
        self.game_id = game_id
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        game = ACTIVE_GAMES.get(self.game_id)
        if not game:
            await interaction.response.send_message("❌ Game expired!", ephemeral=True)
            return

        if interaction.user.id != game["turn"]:
            await interaction.response.send_message("❌ It's not your turn!", ephemeral=True)
            return

        if game["board"][self.index] is not None:
            await interaction.response.send_message("❌ Space already taken!", ephemeral=True)
            return

        symbol = X_EMOJI if game["turn"] == game["x_id"] else O_EMOJI
        self.label = symbol
        self.disabled = True
        game["board"][self.index] = symbol

        winning_line = check_win(game["board"])
        if winning_line:
            await end_game(interaction, game, winner_id=interaction.user.id, winning_line=winning_line)
            return

        if all(game["board"]):
            await end_game(interaction, game, draw=True)
            return

        game["turn"] = game["o_id"] if game["turn"] == game["x_id"] else game["x_id"]

        name = game["x_name"] if game["turn"] == game["x_id"] else game["o_name"]
        sym = X_EMOJI if game["turn"] == game["x_id"] else O_EMOJI

        embed = discord.Embed(
            title="<:games:1463927138595115120> Tic Tac Toe",
            description=(
                f"Turn: {sym} {name}\n"
                f"<a:danger:1462728048867807336> Bet: {game['bet']} points"
            ),
            color=0x2f3136
        )
        footer(embed)

        await interaction.response.edit_message(embed=embed, view=game["view"])


class GameView(View):
    def __init__(self, game_id):
        super().__init__(timeout=240)  # 4 minutes per turn
        self.game_id = game_id
        for i in range(9):
            self.add_item(GameButton(game_id, i))

    async def on_timeout(self):
        # Game timed out - current turn player loses
        game = ACTIVE_GAMES.pop(self.game_id, None)
        if game:
            # The player whose turn it was loses, other player wins
            winner_id = game["o_id"] if game["turn"] == game["x_id"] else game["x_id"]
            
            bet = game["bet"]
            rake = int(bet * 0.05)
            payout = bet * 2 - rake
            
            change_balance(winner_id, payout)
            add_wager(game["x_id"], bet)
            add_wager(game["o_id"], bet)
            add_rakeback(game["x_id"], rake / 2)
            add_rakeback(game["o_id"], rake / 2)


# =======================
# END GAME
# =======================

async def end_game(interaction, game, winner_id=None, draw=False, winning_line=None):
    # Highlight winning buttons in green
    if winning_line:
        for idx in winning_line:
            for btn in game["view"].children:
                if isinstance(btn, GameButton) and btn.index == idx:
                    btn.style = discord.ButtonStyle.success  # Green
    
    for btn in game["view"].children:
        btn.disabled = True

    bet = game["bet"]
    rake = int(bet * 0.05)
    payout = bet * 2 - rake

    if draw:
        change_balance(game["x_id"], bet)
        change_balance(game["o_id"], bet)

        embed = discord.Embed(
            title="<:games:1463927138595115120> GAME OVER",
            description="🤝 Draw\n<:LTC:1462088342504996865> Bets refunded",
            color=0x2f3136
        )
    else:
        winner_name = game["x_name"] if winner_id == game["x_id"] else game["o_name"]
        winner_symbol = X_EMOJI if winner_id == game["x_id"] else O_EMOJI

        change_balance(winner_id, payout)
        add_wager(game["x_id"], bet)
        add_wager(game["o_id"], bet)
        add_rakeback(game["x_id"], rake / 2)
        add_rakeback(game["o_id"], rake / 2)

        embed = discord.Embed(
            title="<:games:1463927138595115120> GAME OVER",
            description=(
                f"<:economy:1463920640770969641> Winner: {winner_name} {winner_symbol}\n"
                f"<:LTC:1462088342504996865> Reward: {payout} points"
            ),
            color=0x00ff00  # Green color for win
        )

    footer(embed)
    await interaction.response.edit_message(embed=embed, view=game["view"])
    ACTIVE_GAMES.pop(game["id"], None)


# =======================
# COMMAND
# =======================

class TTT(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def ttt(self, ctx, bet: int = None, opponent: discord.Member = None):
        if bet is None or opponent is None:
            await ctx.reply("❌ Usage: `.ttt <bet> @user`", mention_author=True)
            return

        if bet <= 0:
            await ctx.reply("❌ Bet must be greater than 0!", mention_author=True)
            return

        if opponent.bot or opponent.id == ctx.author.id:
            await ctx.reply("❌ You can't play against bots or yourself!", mention_author=True)
            return

        ensure_user(ctx.author.id)
        ensure_user(opponent.id)

        if get_balance(ctx.author.id) < bet:
            await ctx.reply(f"❌ You don't have enough balance! Your balance: **{get_balance(ctx.author.id)}** points", mention_author=True)
            return

        if get_balance(opponent.id) < bet:
            await ctx.reply(f"❌ {opponent.display_name} doesn't have enough balance!", mention_author=True)
            return

        if await check_limit(ctx, bet): return
        
        change_balance(ctx.author.id, -bet)
        change_balance(opponent.id, -bet)

        game_id = str(uuid.uuid4())

        ACTIVE_GAMES[game_id] = {
            "id": game_id,
            "x_id": ctx.author.id,
            "o_id": opponent.id,
            "x_name": ctx.author.display_name,
            "o_name": opponent.display_name,
            "turn": ctx.author.id,
            "board": [None] * 9,
            "bet": bet
        }

        embed = discord.Embed(
            title="<:games:1463927138595115120> Tic Tac Toe Challenge",
            description=(
                f"{ctx.author.display_name} vs {opponent.display_name}\n\n"
                f"<a:danger:1462728048867807336> Bet: {bet} points\n\n"
                f"{ctx.author.display_name} will play {X_EMOJI}\n"
                f"{opponent.display_name} will play {O_EMOJI}"
            ),
            color=0x2f3136
        )
        footer(embed)

        view = ChallengeView(game_id, ctx.author.id, opponent.id)
        await ctx.reply(f"{opponent.mention}", embed=embed, view=view, mention_author=True)

    @ttt.error
    async def ttt_error(self, ctx, error):
        await ctx.reply("❌ Usage: `.ttt <bet> @user`", mention_author=True)


async def setup(bot):
    await bot.add_cog(TTT(bot))