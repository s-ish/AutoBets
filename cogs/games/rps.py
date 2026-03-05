import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import uuid
from cogs.affiliate import track_affiliate_commission


from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    check_limit,
    add_wager,
    add_rakeback
)

ROCK_EMOJI = "🪨"
PAPER_EMOJI = "📄"
SCISSORS_EMOJI = "✂️"

ACTIVE_GAMES = {}


def footer(embed: discord.Embed):
    embed.set_footer(
        text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}"
    )


def determine_winner(choice1, choice2):
    """Returns 1 if player1 wins, 2 if player2 wins, 0 if draw"""
    if choice1 == choice2:
        return 0
    
    wins = {
        "rock": "scissors",
        "paper": "rock",
        "scissors": "paper"
    }
    
    if wins[choice1] == choice2:
        return 1
    return 2


def get_choice_emoji(choice):
    emojis = {
        "rock": ROCK_EMOJI,
        "paper": PAPER_EMOJI,
        "scissors": SCISSORS_EMOJI
    }
    return emojis.get(choice, "")




class ChallengeView(View):
    def __init__(self, game_id, challenger_id, opponent_id):
        super().__init__(timeout=240)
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
        

        track_affiliate_commission(self.challenger_id, game['bet'])
        track_affiliate_commission(self.opponent_id, game['bet'])

        view = ChoiceView(self.game_id, game["challenger_id"])
        game["view"] = view

        embed = discord.Embed(
            title="<:games:1463927138595115120> Rock Paper Scissors",
            description=(
                f"**{game['challenger_name']}'s turn**\n"
                f"<a:danger:1462728048867807336> Bet: {game['bet']} points\n\n"
                f"Choose your move!"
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
            change_balance(game["challenger_id"], game["bet"])
            change_balance(game["opponent_id"], game["bet"])

        embed = discord.Embed(
            description="❌ Challenge declined. Bets refunded.",
            color=0xff0000
        )
        footer(embed)

        await interaction.response.edit_message(embed=embed, view=None)

    async def on_timeout(self):
        game = ACTIVE_GAMES.pop(self.game_id, None)
        if game:
            bet = game["bet"]
            # Refund both players if game times out before start
            # Wait, looking at the code structure, the money was deducted in the command.
            # So we need to refund both.
            change_balance(game["challenger_id"], bet)
            change_balance(game["opponent_id"], bet)


# =======================
# CHOICE VIEW
# =======================

class ChoiceView(View):
    def __init__(self, game_id, current_player_id):
        super().__init__(timeout=240)
        self.game_id = game_id
        self.current_player_id = current_player_id

    @discord.ui.button(label="Rock", style=discord.ButtonStyle.secondary, emoji=ROCK_EMOJI)
    async def rock(self, interaction: discord.Interaction, button: Button):
        await self.handle_choice(interaction, "rock")

    @discord.ui.button(label="Paper", style=discord.ButtonStyle.secondary, emoji=PAPER_EMOJI)
    async def paper(self, interaction: discord.Interaction, button: Button):
        await self.handle_choice(interaction, "paper")

    @discord.ui.button(label="Scissors", style=discord.ButtonStyle.secondary, emoji=SCISSORS_EMOJI)
    async def scissors(self, interaction: discord.Interaction, button: Button):
        await self.handle_choice(interaction, "scissors")

    async def handle_choice(self, interaction: discord.Interaction, choice: str):
        game = ACTIVE_GAMES.get(self.game_id)
        if not game:
            await interaction.response.send_message("❌ Game expired!", ephemeral=True)
            return

        if interaction.user.id != self.current_player_id:
            await interaction.response.send_message("❌ It's not your turn!", ephemeral=True)
            return

        # First player makes choice
        if game["challenger_choice"] is None:
            game["challenger_choice"] = choice
            
            # Now opponent's turn
            view = ChoiceView(self.game_id, game["opponent_id"])
            game["view"] = view

            embed = discord.Embed(
                title="<:games:1463927138595115120> Rock Paper Scissors",
                description=(
                    f"{game['challenger_name']} has chosen!\n\n"
                    f"Waiting for {game['opponent_name']}...\n"
                    f"<a:danger:1462728048867807336> Bet: {game['bet']} points"
                ),
                color=0x2f3136
            )
            footer(embed)

            await interaction.response.edit_message(embed=embed, view=view)

        # Second player makes choice - end game
        else:
            game["opponent_choice"] = choice
            await end_game(interaction, game)

    async def on_timeout(self):
        game = ACTIVE_GAMES.pop(self.game_id, None)
        if game:
            # Whoever's turn it was loses
            if game["challenger_choice"] is None:
                winner_id = game["opponent_id"]
            else:
                winner_id = game["challenger_id"]
            
            bet = game["bet"]
            rake = int(bet * 0.05)
            payout = bet * 2 - rake
            
            change_balance(winner_id, payout)
            add_wager(game["challenger_id"], bet)
            add_wager(game["opponent_id"], bet)
            add_rakeback(game["challenger_id"], rake / 2)
            add_rakeback(game["opponent_id"], rake / 2)


# =======================
# END GAME
# =======================

async def end_game(interaction, game):
    for btn in game["view"].children:
        btn.disabled = True

    bet = game["bet"]
    rake = int(bet * 0.05)
    payout = bet * 2 - rake

    result = determine_winner(game["challenger_choice"], game["opponent_choice"])

    challenger_emoji = get_choice_emoji(game["challenger_choice"])
    opponent_emoji = get_choice_emoji(game["opponent_choice"])

    if result == 0:  # Draw
        change_balance(game["challenger_id"], bet)
        change_balance(game["opponent_id"], bet)

        embed = discord.Embed(
            title="<:games:1463927138595115120> GAME OVER",
            description=(
                f"Its an Draw!\n"
                f"<:LTC:1462088342504996865> Bets refunded\n\n"
                f"Both chose {challenger_emoji} {game['challenger_choice'].title()}"
            ),
            color=0x2f3136
        )
    else:
        if result == 1:  # Challenger wins
            winner_id = game["challenger_id"]
            winner_name = game["challenger_name"]
            winner_choice = game["challenger_choice"]
            loser_name = game["opponent_name"]
            loser_choice = game["opponent_choice"]
        else:  # Opponent wins
            winner_id = game["opponent_id"]
            winner_name = game["opponent_name"]
            winner_choice = game["opponent_choice"]
            loser_name = game["challenger_name"]
            loser_choice = game["challenger_choice"]

        change_balance(winner_id, payout)
        add_wager(game["challenger_id"], bet)
        add_wager(game["opponent_id"], bet)
        add_rakeback(game["challenger_id"], rake / 2)
        add_rakeback(game["opponent_id"], rake / 2)

        winner_emoji = get_choice_emoji(winner_choice)
        loser_emoji = get_choice_emoji(loser_choice)

        embed = discord.Embed(
            title="<:games:1463927138595115120> GAME OVER",
            description=(
                f"<:economy:1463920640770969641> Winner: {winner_name}\n"
                f"<:LTC:1462088342504996865> Reward: {payout} points\n\n"
                f"{winner_name} chose {winner_emoji} {winner_choice.title()}\n"
                f"{loser_name} chose {loser_emoji} {loser_choice.title()}"
            ),
            color=0x00ff00
        )

    footer(embed)
    await interaction.response.edit_message(embed=embed, view=game["view"])
    ACTIVE_GAMES.pop(game["id"], None)


# =======================
# COMMAND
# =======================

class RPS(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def rps(self, ctx, bet: int = None, opponent: discord.Member = None):
        if bet is None or opponent is None:
            await ctx.reply("❌ Usage: `.rps <bet> @user`", mention_author=True)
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
            "challenger_id": ctx.author.id,
            "opponent_id": opponent.id,
            "challenger_name": ctx.author.display_name,
            "opponent_name": opponent.display_name,
            "challenger_choice": None,
            "opponent_choice": None,
            "bet": bet
        }

        embed = discord.Embed(
            title="<:games:1463927138595115120> Rock Paper Scissors Challenge",
            description=(
                f"{ctx.author.display_name} vs {opponent.display_name}\n\n"
                f"<a:danger:1462728048867807336> Bet: {bet} points\n\n"
                f"Accept the challenge to start!"
            ),
            color=0x2f3136
        )
        footer(embed)

        view = ChallengeView(game_id, ctx.author.id, opponent.id)
        await ctx.reply(f"{opponent.mention}", embed=embed, view=view, mention_author=True)

    @rps.error
    async def rps_error(self, ctx, error):
        await ctx.reply("❌ Usage: `.rps <bet> @user`", mention_author=True)


async def setup(bot):
    await bot.add_cog(RPS(bot))