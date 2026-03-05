import discord
from discord.ext import commands
from discord.ui import View, Button
from datetime import datetime
import uuid
import random
import asyncio
from cogs.affiliate import track_affiliate_commission


from services.db import (
    ensure_user,
    get_balance,
    change_balance,
    add_wager,
    check_limit,
    add_rakeback,
    get_conn
)
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

ACTIVE_GAMES = {}

RED_NUMBERS = [1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36]
BLACK_NUMBERS = [2, 4, 6, 8, 10, 11, 13, 15, 17, 20, 22, 24, 26, 28, 29, 31, 33, 35]


def get_number_color(number):
    if number in RED_NUMBERS:
        return "Red"
    elif number in BLACK_NUMBERS:
        return "Black"
    else:
        return "Green"


def check_bet_win(bet_type, number):
    if bet_type == "red":
        return number in RED_NUMBERS
    elif bet_type == "black":
        return number in BLACK_NUMBERS
    elif bet_type == "odd":
        return number != 0 and number != 37 and number % 2 == 1
    elif bet_type == "even":
        return number != 0 and number != 37 and number % 2 == 0
    elif bet_type == "1-18":
        return 1 <= number <= 18
    elif bet_type == "19-36":
        return 19 <= number <= 36
    elif bet_type == "0":
        return number == 0
    elif bet_type == "00":
        return number == 37
    return False


def get_payout_multiplier(bet_type):
    return 2


class ConfirmView(View):
    def __init__(self, bot, player_id, bet_amount, max_bets, balance):
        super().__init__(timeout=60)
        self.bot = bot
        self.player_id = player_id
        self.bet_amount = bet_amount
        self.max_bets = max_bets
        self.balance = balance
        self.value = None
        
    @discord.ui.button(label="Continue Anyway", style=discord.ButtonStyle.primary)
    async def continue_btn(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.player_id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        
        self.value = True
        self.stop()
        
        pf_seeds = get_game_seeds(self.bot, self.player_id)
        
        game_id = str(uuid.uuid4())
        ACTIVE_GAMES[game_id] = {
            "id": game_id,
            "player_id": self.player_id,
            "player_name": interaction.user.display_name,
            "bet": self.bet_amount,
            "balance": self.balance,
            "max_bets": self.max_bets,
            "pf_seeds": pf_seeds
        }
        
        embed = discord.Embed(
            title="<:LTC:1462088342504996865> American Roulette",
            description=(
                f"<:crypto:1462091052155404447> Your Balance: {self.balance} points\n"
                f"<a:danger:1462728048867807336> Bet Amount: {self.bet_amount} points per bet\n"
                f"⚠️ Maximum Bets: {self.max_bets}\n\n"
                f"Place your bets on the table!\n"
                f"Each bet costs {self.bet_amount} points."
            ),
            color=0x2f3136
        )
        
        view = RouletteView(self.bot, game_id, self.player_id, self.bet_amount, self.max_bets)
        await interaction.response.edit_message(embed=embed, view=view)
    
    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel_btn(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.player_id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        
        self.value = False
        self.stop()
        
        embed = discord.Embed(
            title="<:error_0:1462409087915524282> Game Cancelled",
            description=(
                f"Roulette game cancelled. No bets were placed.\n\n"
                f"<:crypto:1462091052155404447> Your Balance: **{self.balance} points**"
            ),
            color=0xff0000
        )
        embed.set_footer(
            text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}"
        )
        
        await interaction.response.edit_message(embed=embed, view=None)


class RouletteView(View):
    def __init__(self, bot, game_id, player_id, bet_amount, max_bets=5):
        super().__init__(timeout=240)
        self.bot = bot
        self.game_id = game_id
        self.player_id = player_id
        self.bet_amount = bet_amount
        self.max_bets = max_bets
        self.selected_bets = []
        
        self.add_bet_buttons()
        
        self.spin_btn = Button(label="Spin", style=discord.ButtonStyle.primary, disabled=True, row=2)
        self.spin_btn.callback = self.spin_callback
        self.add_item(self.spin_btn)
        
        self.cancel_btn = Button(label="Cancel", style=discord.ButtonStyle.danger, row=2)
        self.cancel_btn.callback = self.cancel_callback
        self.add_item(self.cancel_btn)

    def add_bet_buttons(self):
        bet_options = [
            ("Red", "red", 0),
            ("Black", "black", 0),
            ("Odd", "odd", 0),
            ("Even", "even", 0),
            ("1-18", "1-18", 1),
            ("19-36", "19-36", 1),
            ("0", "0", 1),
            ("00", "00", 1)
        ]
        
        for label, bet_type, row in bet_options:
            btn = Button(label=label, style=discord.ButtonStyle.secondary, row=row)
            btn.callback = self.create_bet_callback(bet_type, btn)
            self.add_item(btn)

    def create_bet_callback(self, bet_type, button):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.player_id:
                await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
                return
            
            game = ACTIVE_GAMES.get(self.game_id)
            if not game:
                await interaction.response.send_message("❌ Game expired!", ephemeral=True)
                return
            
            if bet_type in self.selected_bets:
                await interaction.response.send_message("❌ You already bet on this!", ephemeral=True)
                return
            
            if len(self.selected_bets) >= self.max_bets:
                await interaction.response.send_message(f"❌ You can only place {self.max_bets} bet(s)!", ephemeral=True)
                return
            
            self.selected_bets.append(bet_type)
            button.style = discord.ButtonStyle.success
            button.disabled = True
            
            self.spin_btn.disabled = False
            
            embed = self.create_bets_embed(game)
            await interaction.response.edit_message(embed=embed, view=self)
        
        return callback

    def create_bets_embed(self, game):
        bet_list = "\n".join([f"• {bet.upper()} ({self.bet_amount} points)" for bet in self.selected_bets])
        
        embed = discord.Embed(
            title="<:LTC:1462088342504996865> American Roulette",
            description=(
                f"<:crypto:1462091052155404447> Your Balance: {game['balance']} points\n"
                f"<a:danger:1462728048867807336> Bet Amount: {self.bet_amount} points per bet\n"
                f"<:black1cards:1462071082616881374> Bets Placed: {len(self.selected_bets)}/{self.max_bets}\n\n"
                f"Your Bets:\n{bet_list if bet_list else 'No bets placed yet'}"
            ),
            color=0x2f3136
        )
        return embed

    async def spin_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.player_id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        
        game = ACTIVE_GAMES.get(self.game_id)
        if not game:
            await interaction.response.send_message("❌ Game expired!", ephemeral=True)
            return
        
        for item in self.children:
            item.disabled = True
        
        bet_list = "\n".join([f"• {bet.upper()}" for bet in self.selected_bets])
        
        embed = discord.Embed(
            title="<:LTC:1462088342504996865> American Roulette",
            description=(
                f"<a:loading:1462410398195122186> Spinning the wheel...\n\n"
                f"Your bets ({self.bet_amount} points each):\n{bet_list}\n\n"
                f"Good luck! <a:hearts1:1462729018104352822>"
            ),
            color=0x2f3136
        )
        
        await interaction.response.edit_message(embed=embed, view=self)
        await self.process_spin(interaction, game)

    async def process_spin(self, interaction, game):
        await asyncio.sleep(3)
        
        force_loss = check_profit_loss(self.bot, self.player_id, self.bet_amount * len(self.selected_bets))
        
        if force_loss:
            all_numbers = list(range(38))
            losing_numbers = [n for n in all_numbers if not any(check_bet_win(bet, n) for bet in self.selected_bets)]
            
            if losing_numbers:
                result_number = random.choice(losing_numbers)
            else:
                result_number = random.randint(0, 37)
        else:
            result_number = random.randint(0, 37)
        
        total_wagered = len(self.selected_bets) * self.bet_amount
        total_payout = 0
        results = []
        
        for bet in self.selected_bets:
            if check_bet_win(bet, result_number):
                multiplier = get_payout_multiplier(bet)
                winnings = self.bet_amount * multiplier
                total_payout += winnings
                results.append((bet, True, winnings))
            else:
                results.append((bet, False, 0))
        
        net = total_payout - total_wagered
        
        change_balance(self.player_id, net)
        add_wager(self.player_id, total_wagered)
        

        track_affiliate_commission(self.player_id, total_wagered)
        
        rake = int(total_wagered * 0.01)
        add_rakeback(self.player_id, rake)
        
        new_balance = get_balance(self.player_id)
        
        if result_number == 37:
            display_number = "00"
        else:
            display_number = str(result_number)
        
        color_name = get_number_color(result_number)
        
        game_id = None
        if game.get("pf_seeds"):
            seed_id, server_seed, client_seed, nonce, game_hash = game["pf_seeds"]
            
            bets_str = ", ".join(self.selected_bets)
            winning_bets = [bet for bet, won, _ in results if won]
            winning_str = ", ".join(winning_bets) if winning_bets else "None"
            
            outcome_details = (
                f"Bets placed: {bets_str}\n"
                f"Result: {display_number} {color_name}\n"
                f"Winning bets: {winning_str}\n"
                f"Total wagered: {total_wagered}\n"
                f"Total payout: {total_payout}"
            )
            
            outcome = "win" if net > 0 else "loss" if net < 0 else "tie"
            
            log_game(
                self.bot, self.player_id, "roulette", outcome,
                total_wagered, total_payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.player_id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[roulette] Error getting game_id: {e}")
        
        if net > 0:
            result_lines = []
            for bet, won, payout in results:
                if won:
                    result_lines.append(f"<:yes:1462481851057967299> {bet.upper()} - +{payout} points (2x)")
                else:
                    result_lines.append(f"<:error_0:1462409087915524282> {bet.upper()} - Lost")
            
            result_text = "\n".join(result_lines)
            
            await send_win_notification(self.bot, game["player_name"], total_payout, "Roulette")
            
            embed = discord.Embed(
                title="<:LTC:1462088342504996865> American Roulette — Results",
                description=(
                    f"<:economy:1463920640770969641> **Winning Number: {display_number}** ({color_name})\n\n"
                    f"<a:hearts1:1462729018104352822> Your Results:\n{result_text}\n\n"
                    f"<:Money1:1463919711472455781> Total Won: {total_payout} points\n"
                    f"Net Profit: +{net} points\n\n"
                    f"<:crypto:1462091052155404447> New Balance: {new_balance} points"
                ),
                color=0x00ff00
            )
        else:
            result_lines = []
            for bet, won, payout in results:
                result_lines.append(f"<:error_0:1462409087915524282> {bet.upper()} - Lost")
            
            result_text = "\n".join(result_lines)
            
            embed = discord.Embed(
                title="<:LTC:1462088342504996865> American Roulette — Results",
                description=(
                    f"<:economy:1463920640770969641> **Winning Number: {display_number}** ({color_name})\n\n"
                    f"<:Loss:1463923705196449948> Your Results:\n{result_text}\n\n"
                    f"<:Loss:1463923705196449948> Total Lost: {abs(net)} points\n\n"
                    f"<:crypto:1462091052155404447> New Balance: {new_balance} points"
                ),
                color=0xff0000
            )
        
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            embed.set_footer(text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}")
        
        await interaction.edit_original_response(embed=embed, view=None)
        ACTIVE_GAMES.pop(self.game_id, None)

    async def cancel_callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.player_id:
            await interaction.response.send_message("❌ This is not your game!", ephemeral=True)
            return
        
        game = ACTIVE_GAMES.pop(self.game_id, None)
        
        embed = discord.Embed(
            title="<:error_0:1462409087915524282> Game Cancelled",
            description=(
                f"Roulette game cancelled. No bets were placed.\n\n"
                f"<:crypto:1462091052155404447> Your Balance: **{game['balance'] if game else 0} points**"
            ),
            color=0xff0000
        )
        embed.set_footer(text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}")
        
        await interaction.response.edit_message(embed=embed, view=None)

    async def on_timeout(self):
        ACTIVE_GAMES.pop(self.game_id, None)


class Roulette(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command()
    async def roulette(self, ctx, bet: int = None):
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.roulette <bet>`\n"
                    "**Example:** `.roulette 100`"
                ),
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

        ensure_user(ctx.author.id)
        balance = get_balance(ctx.author.id)
        
        if balance < bet:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Insufficient Balance!",
                description=(
                    f"**Your Bet:** {bet} points\n"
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
        
        max_affordable = min(5, balance // bet)
        
        if max_affordable < 5:
            embed = discord.Embed(
                title="⚠️ Insufficient Balance",
                description=(
                    f"<:crypto:1462091052155404447> Your Balance: {balance} points\n"
                    f"<a:danger:1462728048867807336> Bet Amount: {bet} points per bet\n\n"
                    f"You can only place **{max_affordable} bet(s)** with your current balance.\n\n"
                    f"Do you want to continue?"
                ),
                color=0xffa500
            )
            embed.set_footer(text=f"AutoBet • casino | {datetime.now().strftime('%H:%M')}")
            
            view = ConfirmView(self.bot, ctx.author.id, bet, max_affordable, balance)
            await ctx.reply(embed=embed, view=view, mention_author=True)
            return
        
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        
        game_id = str(uuid.uuid4())
        ACTIVE_GAMES[game_id] = {
            "id": game_id,
            "player_id": ctx.author.id,
            "player_name": ctx.author.display_name,
            "bet": bet,
            "balance": balance,
            "max_bets": 5,
            "pf_seeds": pf_seeds
        }

        embed = discord.Embed(
            title="<:LTC:1462088342504996865> American Roulette",
            description=(
                f"<:crypto:1462091052155404447> Your Balance: {balance} points\n"
                f"<a:danger:1462728048867807336> Bet Amount: {bet} points per bet\n\n"
                f"Place your bets on the table!\n"
                f"Each bet costs {bet} points."
            ),
            color=0x2f3136
        )

        view = RouletteView(self.bot, game_id, ctx.author.id, bet, 5)
        await ctx.reply(embed=embed, view=view, mention_author=True)

    @roulette.error
    async def roulette_error(self, ctx, error):
        embed = discord.Embed(
            title="<:error_0:1462409087915524282> Invalid Usage!",
            description=(
                "**Usage:** `.roulette <bet>`\n"
                "**Example:** `.roulette 100`"
            ),
            color=0xe74c3c
        )
        embed.set_footer(
            text="AutoBet",
            icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
        )
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(Roulette(bot))