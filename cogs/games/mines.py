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

def check_profit_loss(bot, user_id=None, bet_amount=0):
    """
    Returns the rig percentage (0-100) instead of True/False
    """
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.get_rig_percentage(user_id, bet_amount)
    return 0


COVERED_EMOJI = "❓"
SAFE_EMOJI = "💎"
BOMB_EMOJI = "<:bomb:1463032561449173101>"

TOTAL_TILES = 25


def calc_multiplier(opened_safe: int, mines: int) -> float:
    if opened_safe <= 0:
        return 1.0

    total = TOTAL_TILES
    safe = TOTAL_TILES - mines
    mult = 1.0

    for _ in range(opened_safe):
        if safe <= 0:
            break
        p_safe = safe / total
        mult *= 1.0 / p_safe
        safe -= 1
        total -= 1

    return mult


def render_board(mine_positions, opened_safe, reveal_all=False):
    rows = []
    for idx in range(TOTAL_TILES):
        col = idx % 5

        if idx in opened_safe:
            cell = SAFE_EMOJI
        else:
            if reveal_all and idx in mine_positions:
                cell = BOMB_EMOJI
            else:
                cell = COVERED_EMOJI

        if col == 0:
            rows.append([])
        rows[-1].append(cell)

    return "\n".join(" ".join(r) for r in rows)


def calculate_max_safe_clicks(rig_percentage: int) -> int:
    """
    Calculate how many safe clicks to allow based on rig percentage
    
    NERFED VERSION (more lenient):
    0% rig   = unlimited (fair)
    10% rig  = ~12 safe clicks
    20% rig  = ~9 safe clicks
    30% rig  = ~7 safe clicks
    40% rig  = ~6 safe clicks
    50% rig  = ~4 safe clicks
    75% rig  = ~2 safe clicks
    100% rig = ~1 click (bomb on click 1-2)
    """
    if rig_percentage <= 0:
        return 999  
    
    #
    max_clicks = max(1, int(15 - (rig_percentage * 0.12)))
    return max_clicks


class MinesGame:
    def __init__(self, user_id: int, username: str, bet: int, mines: int, pf_seeds, rig_percentage: int):
        self.user_id = user_id
        self.username = username
        self.bet = bet
        self.mines = mines
        self.mine_positions = set(random.sample(range(TOTAL_TILES), mines))
        self.opened_safe = set()
        self.game_over = False
        self.hit_bomb = None
        self.message = None
        self.pf_seeds = pf_seeds
        self.rig_percentage = rig_percentage
        self.click_count = 0
        
        # Calculate max safe clicks based on rig
        self.max_safe_clicks = calculate_max_safe_clicks(rig_percentage)


class MinesButton(discord.ui.Button):
    def __init__(self, index: int):
        row = index // 5
        super().__init__(
            style=discord.ButtonStyle.blurple,
            label="",
            emoji=COVERED_EMOJI,
            row=row
        )
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        view: "MinesView" = self.view

        if interaction.user.id != view.game.user_id:
            return await interaction.response.send_message(
                "❌ This Mines game is not for you.", ephemeral=True
            )

        if view.game.game_over:
            return await interaction.response.send_message(
                "❌ This game is already finished.", ephemeral=True
            )

        if self.index in view.game.opened_safe:
            return await interaction.response.send_message(
                "❌ You already clicked that tile.", ephemeral=True
            )

        view.game.click_count += 1

        # Smart rig system based on percentage
        is_bomb = False
        
        if view.game.rig_percentage > 0:
            # Check if player exceeded their allowed safe clicks
            if view.game.click_count > view.game.max_safe_clicks:
                # Time to hit a bomb - force it
                is_bomb = True
                
                # If this tile isn't already a bomb, make it one
                if self.index not in view.game.mine_positions:
                    # Remove a random bomb and place it here
                    if view.game.mine_positions:
                        view.game.mine_positions.pop()
                    view.game.mine_positions.add(self.index)
            else:
                # Still within safe clicks - check normally
                is_bomb = self.index in view.game.mine_positions
        else:
            # Fair play - no rig
            is_bomb = self.index in view.game.mine_positions

        if is_bomb:
            view.game.game_over = True
            view.game.hit_bomb = self.index

            for child in view.children:
                if isinstance(child, MinesButton):
                    child.disabled = True

                    if child.index == view.game.hit_bomb:
                        child.style = discord.ButtonStyle.danger
                        child.label = ""
                        child.emoji = BOMB_EMOJI
                    elif child.index in view.game.mine_positions:
                        child.style = discord.ButtonStyle.secondary
                        child.label = ""
                        child.emoji = BOMB_EMOJI
                    elif child.index in view.game.opened_safe:
                        child.style = discord.ButtonStyle.blurple
                        child.label = ""
                        child.emoji = SAFE_EMOJI
                    else:
                        child.style = discord.ButtonStyle.secondary
                        child.label = ""
                        child.emoji = COVERED_EMOJI

            game_id = None
            if view.game.pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = view.game.pf_seeds
                
                opened_count = len(view.game.opened_safe)
                mult = calc_multiplier(opened_count, view.game.mines)
                
                outcome_details = (
                    f"Mines: {view.game.mines}\n"
                    f"Safe tiles opened: {opened_count}\n"
                    f"Multiplier: {mult:.2f}x\n"
                    f"Result: Hit bomb at tile {self.index}"
                )
                
                log_game(
                    view.cog.bot, view.game.user_id, "mines", "loss", 
                    view.game.bet, 0,
                    seed_id, client_seed, nonce, game_hash, outcome_details
                )
                
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (view.game.user_id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[mines] Error getting game_id: {e}")

            embed = discord.Embed(
                title="💣 Mines Games",
                description=(
                    f"**You hit a bomb!** {BOMB_EMOJI}\n\n"
                    f"💣 You lost your bet of **{view.game.bet}** points.\n\n"
                    f"*Verify this game: `.verify {game_id}`*" if game_id else ""
                ),
                colour=0xe74c3c
            )
            
            if game_id:
                bot_avatar = view.cog.bot.user.avatar.url if view.cog.bot.user.avatar else None
                embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            else:
                now = datetime.datetime.now().strftime("%H:%M")
                embed.set_footer(text=f"AutoBet • casino | {now}")

            view.cog.active_games.pop(view.game.user_id, None)
            return await interaction.response.edit_message(embed=embed, view=view)

        view.game.opened_safe.add(self.index)

        self.label = ""
        self.emoji = SAFE_EMOJI
        self.disabled = True

        opened_count = len(view.game.opened_safe)
        mult = calc_multiplier(opened_count, view.game.mines)
        payout = int(view.game.bet * mult)

        embed = discord.Embed(
            title="💣 Mines Games",
            description=(
                f"Bet Amount: **{view.game.bet}** points\n"
                f"Current Multiplier: **{mult:.2f}x**\n"
                f"Profits (if cashout now): **{payout}** points\n"
                f"Mines: **{view.game.mines} 💣 | {TOTAL_TILES - view.game.mines} 💎**\n\n"
                "Click tiles to risk for a higher multiplier!\n"
                "React with 💰 to cashout anytime."
            ),
            colour=0x3498db
        )

        await interaction.response.edit_message(embed=embed, view=view)


class MinesView(discord.ui.View):
    def __init__(self, game, cog):
        super().__init__(timeout=180)
        self.game = game
        self.cog = cog

        for idx in range(TOTAL_TILES):
            self.add_item(MinesButton(idx))

    async def on_timeout(self):
        self.game.game_over = True
        for child in self.children:
            child.disabled = True


class Mines(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.active_games = {}

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction: discord.Reaction, user: discord.User):
        if user.bot:
            return
        
        if str(reaction.emoji) != "💰":
            return
        
        game = self.active_games.get(user.id)
        
        if not game or game.game_over:
            return
        
        if game.message and reaction.message.id != game.message.id:
            return
        
        if len(game.opened_safe) == 0:
            return
        
        opened_count = len(game.opened_safe)
        mult = calc_multiplier(opened_count, game.mines)
        payout = int(game.bet * mult)
        
        game.game_over = True
        change_balance(user.id, payout)
        
        await send_win_notification(self.bot, game.user_id, game.username, payout, "Mines")
        
        game_id = None
        if game.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = game.pf_seeds
            
            outcome_details = (
                f"Mines: {game.mines}\n"
                f"Safe tiles opened: {opened_count}\n"
                f"Multiplier: {mult:.2f}x\n"
                f"Result: Cashed out successfully"
            )
            
            log_game(
                self.bot, user.id, "mines", "win", 
                game.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (user.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[mines] Error getting game_id: {e}")
        
        self.active_games.pop(user.id, None)
        
        now = datetime.datetime.now().strftime("%H:%M")
        
        try:
            new_view = discord.ui.View(timeout=None)
            
            for idx in range(TOTAL_TILES):
                row = idx // 5
                
                if idx in game.opened_safe:
                    btn = discord.ui.Button(
                        style=discord.ButtonStyle.success,
                        label="",
                        emoji=SAFE_EMOJI,
                        disabled=True,
                        row=row
                    )
                else:
                    if idx in game.mine_positions:
                        emoji = BOMB_EMOJI
                    else:
                        emoji = COVERED_EMOJI
                    
                    btn = discord.ui.Button(
                        style=discord.ButtonStyle.primary,
                        label="",
                        emoji=emoji,
                        disabled=True,
                        row=row
                    )
                
                new_view.add_item(btn)
            
            embed = discord.Embed(
                title="💣 Mines Games - Cashed Out!",
                description=(
                    f"✅ **Cashout Successful!**\n\n"
                    f"Bet: **{game.bet}**\n"
                    f"Multiplier: **{mult:.2f}x**\n"
                    f"Winnings: **{payout}** points\n\n"
                    f"Safe tiles opened: {len(game.opened_safe)}\n"
                    f"Bombs avoided: {game.mines} 💣\n\n"
                    f"*Verify this game: `.verify {game_id}`*" if game_id else ""
                ),
                colour=0x2ecc71
            )
            
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            else:
                embed.set_footer(text=f"AutoBet • casino | {now}")
            
            await reaction.message.edit(embed=embed, view=new_view)
        except Exception as e:
            print(f"Error in reaction cashout: {e}")

    @commands.command(name="mines")
    async def mines(self, ctx: commands.Context, bet_amount: str = None, mines: int = None):
        if bet_amount is None or mines is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.mines <bet> <mines>`\n"
                    "**Example:** `.mines 100 5` or `.mines max 10`"
                ),
                color=0xe74c3c
            )
            embed.set_footer(
                text="AutoBet",
                icon_url=self.bot.user.avatar.url if self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)

        if mines < 1 or mines > 15:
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

        if bet_amount.lower() == "all":
            bet = balance
        elif bet_amount.lower() == "max":
            bet = balance
        elif bet_amount.lower() == "half":
            bet = balance // 2
        else:
            try:
                bet = int(bet_amount)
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

        if ctx.author.id in self.active_games and not self.active_games[ctx.author.id].game_over:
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

        if bet > balance:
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

        if await check_limit(ctx, bet): return
        
        change_balance(ctx.author.id, -bet)
        

        track_affiliate_commission(ctx.author.id, bet)
        
        add_wager(ctx.author.id, bet)
        add_rakeback(ctx.author.id, bet * 0.01)

        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        rig_percentage = check_profit_loss(self.bot, ctx.author.id, bet)

        game = MinesGame(ctx.author.id, ctx.author.display_name, bet, mines, pf_seeds, rig_percentage)
        self.active_games[ctx.author.id] = game

        embed = discord.Embed(
            title="💣 Mines Games",
            description=(
                f"Bet Amount: **{bet}** points\n"
                f"Current Multiplier: **1.00x**\n"
                f"Profits (if cashout now): **{bet}** points\n"
                f"Mines: **{mines} 💣 | {TOTAL_TILES - mines} 💎**\n\n"
                "Click a tile to begin!\n"
                "React with 💰 to cashout anytime."
            ),
            colour=0x3498db
        )

        view = MinesView(game, self)
        msg = await ctx.reply(embed=embed, view=view, mention_author=True)
        
        game.message = msg
        await msg.add_reaction("💰")

    @commands.command(name="mcashout")
    async def mcashout(self, ctx: commands.Context):
        game = self.active_games.get(ctx.author.id)

        if not game or game.game_over:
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

        if len(game.opened_safe) == 0:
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

        opened_count = len(game.opened_safe)
        mult = calc_multiplier(opened_count, game.mines)
        payout = int(game.bet * mult)

        game.game_over = True
        change_balance(ctx.author.id, payout)

        await send_win_notification(self.bot, game.user_id, game.username, payout, "Mines")

        game_id = None
        if game.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = game.pf_seeds
            
            outcome_details = (
                f"Mines: {game.mines}\n"
                f"Safe tiles opened: {opened_count}\n"
                f"Multiplier: {mult:.2f}x\n"
                f"Result: Cashed out successfully"
            )
            
            log_game(
                self.bot, ctx.author.id, "mines", "win", 
                game.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[mines] Error getting game_id: {e}")

        self.active_games.pop(ctx.author.id, None)

        now = datetime.datetime.now().strftime("%H:%M")

        if game.message:
            try:
                new_view = discord.ui.View(timeout=None)
                
                for idx in range(TOTAL_TILES):
                    row = idx // 5
                    
                    if idx in game.opened_safe:
                        btn = discord.ui.Button(
                            style=discord.ButtonStyle.success,
                            label="",
                            emoji=SAFE_EMOJI,
                            disabled=True,
                            row=row
                        )
                    elif idx in game.mine_positions:
                        btn = discord.ui.Button(
                            style=discord.ButtonStyle.primary,
                            label="",
                            emoji=BOMB_EMOJI,
                            disabled=True,
                            row=row
                        )
                    else:
                        btn = discord.ui.Button(
                            style=discord.ButtonStyle.primary,
                            label="",
                            emoji=SAFE_EMOJI,
                            disabled=True,
                            row=row
                        )
                    
                    new_view.add_item(btn)
                
                embed = discord.Embed(
                    title="💣 Mines Games - Cashed Out!",
                    description=(
                        f"✅ **Cashout Successful!**\n\n"
                        f"Bet: **{game.bet}**\n"
                        f"Multiplier: **{mult:.2f}x**\n"
                        f"Winnings: **{payout}** points\n\n"
                        f"Safe tiles opened: {len(game.opened_safe)}\n"
                        f"Bombs avoided: {game.mines} 💣\n\n"
                        f"*Verify this game: `.verify {game_id}`*" if game_id else ""
                    ),
                    colour=0x2ecc71
                )
                
                if game_id:
                    bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                    embed.set_footer(
                        text=f"🔐 Provably Fair | Game ID: #{game_id}",
                        icon_url=bot_avatar
                    )
                else:
                    embed.set_footer(text=f"AutoBet • casino | {now}")
                
                await game.message.edit(embed=embed, view=new_view)
                return
            except Exception as e:
                print(f"Error editing message in .mcashout: {e}")
        
        embed = discord.Embed(
            title="💣 Mines Games - Cashed Out!",
            description=(
                f"✅ **Cashout Successful!**\n\n"
                f"Bet: **{game.bet}**\n"
                f"Multiplier: **{mult:.2f}x**\n"
                f"Winnings: **{payout}** points\n\n"
                f"Safe tiles opened: {len(game.opened_safe)}\n"
                f"Bombs avoided: {game.mines} 💣\n\n"
                f"*Verify this game: `.verify {game_id}`*" if game_id else ""
            ),
            colour=0x2ecc71
        )
        
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(
                text=f"🔐 Provably Fair | Game ID: #{game_id}",
                icon_url=bot_avatar
            )
        else:
            embed.set_footer(text=f"AutoBet • casino | {now}")

        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Mines(bot))