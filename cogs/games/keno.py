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
    check_limit,
    add_rakeback,
)
from cogs.extra.vouches import send_win_notification

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

MAX_PICK = 10
DRAW_COUNT = 10
MAX_NUMBER = 30

PAYOUTS = {
    1: {1: 2.8},
    2: {2: 4.5},
    3: {2: 1.9, 3: 18},
    4: {2: 1.4, 3: 4, 4: 40},
    5: {3: 2.2, 4: 10, 5: 90},
    6: {3: 1.7, 4: 5, 5: 22, 6: 160},
    7: {3: 1.4, 4: 3, 5: 10, 6: 50, 7: 400},
    8: {4: 2.2, 5: 6, 6: 20, 7: 100, 8: 800},
    9: {4: 1.8, 5: 4, 6: 12, 7: 44, 8: 250, 9: 1000},
    10:{5: 2, 6: 5, 7: 20, 8: 80, 9: 500, 10: 2000},
}


class KenoView(discord.ui.View):
    def __init__(self, bot, author, bet):
        super().__init__(timeout=120)
        self.bot = bot
        self.author = author
        self.bet = bet
        self.selected = set()
        self.page = 1

        self.setup_page()

    def setup_page(self):
        self.clear_items()
        
        if self.page == 1:
            for i in range(1, 21):
                self.add_item(KenoButton(i, i in self.selected))
        else:
            for i in range(21, 31):
                self.add_item(KenoButton(i, i in self.selected))

        if self.page == 1:
            self.add_item(NextPageButton())
        else:
            self.add_item(PrevPageButton())
        
        self.add_item(StartButton())
        self.add_item(RandomButton())
        self.add_item(CancelButton())

    async def update(self, interaction):
        embed = discord.Embed(
            title=f"🎲 Keno Game — Page {self.page}/2",
            description=(
                f"Select up to **{MAX_PICK} numbers** (1-{MAX_NUMBER}).\n\n"
                f"**Selected Numbers:** {', '.join(map(str, sorted(self.selected))) or 'None'} "
                f"({len(self.selected)}/{MAX_PICK})"
            ),
            color=0x3aa0ff
        )
        await interaction.response.edit_message(embed=embed, view=self)


class KenoButton(discord.ui.Button):
    def __init__(self, number, is_selected=False):
        super().__init__(
            label=str(number),
            style=discord.ButtonStyle.primary if is_selected else discord.ButtonStyle.secondary
        )
        self.number = number

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)

        if self.number in view.selected:
            view.selected.remove(self.number)
            self.style = discord.ButtonStyle.secondary
        else:
            if len(view.selected) >= MAX_PICK:
                return await interaction.response.send_message(
                    f"❌ You can select up to {MAX_PICK} numbers.", ephemeral=True
                )
            view.selected.add(self.number)
            self.style = discord.ButtonStyle.primary

        await view.update(interaction)

class NextPageButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="→ Next (21-30)", style=discord.ButtonStyle.secondary, row=4)

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)

        view.page = 2
        view.setup_page()
        await view.update(interaction)

class PrevPageButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="← Back (1-20)", style=discord.ButtonStyle.secondary, row=4)

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)

        view.page = 1
        view.setup_page()
        await view.update(interaction)

class StartButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Start", style=discord.ButtonStyle.success, row=4)

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)

        if not view.selected:
            return await interaction.response.send_message(
                "❌ Select at least 1 number.", ephemeral=True
            )

        loading = discord.Embed(
            title="<a:loading:1462410398195122186> Keno — Drawing Numbers",
            description="Numbers are being drawn...\nPlease wait.",
            color=0x3aa0ff
        )
        await interaction.response.edit_message(embed=loading, view=None)

        await asyncio.sleep(2.5)

        force_loss = check_profit_loss(view.bot, view.author.id, view.bet)
        
        if force_loss:
            all_numbers = set(range(1, MAX_NUMBER + 1))
            not_selected = all_numbers - view.selected
            
            if len(not_selected) >= DRAW_COUNT:
                winning = set(random.sample(list(not_selected), DRAW_COUNT))
            else:
                winning = set(random.sample(list(all_numbers), DRAW_COUNT))
        else:
            winning = set(random.sample(range(1, MAX_NUMBER + 1), DRAW_COUNT))

        matches = view.selected & winning
        match_count = len(matches)
        pick_count = len(view.selected)

        multiplier = PAYOUTS.get(pick_count, {}).get(match_count, 0)
        win = int(view.bet * multiplier)

        if win > 0:
            change_balance(view.author.id, win)
            await send_win_notification(view.bot, view.author.display_name, win, "Keno")

        result = discord.Embed(
            title="🎯 Keno Results",
            description=(
                f"**Winning Numbers:** {', '.join(map(str, sorted(winning)))}\n\n"
                f"**Your Numbers:** {', '.join(map(str, sorted(view.selected)))}\n\n"
                f"**Matches ({match_count}):** {', '.join(map(str, sorted(matches))) or 'None'}\n\n"
                f"**Multiplier:** {multiplier}x\n"
                f"**{'You won' if win else 'You lost'}:** {win if win else view.bet} points"
            ),
            color=0x2ecc71 if win else 0xe74c3c
        )
        result.set_footer(text=f"AutoBet • casino | {datetime.datetime.now().strftime('%H:%M')}")

        await interaction.edit_original_response(embed=result)

class RandomButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Random", style=discord.ButtonStyle.primary, row=4)

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)

        view.selected = set(random.sample(range(1, MAX_NUMBER + 1), random.randint(1, MAX_PICK)))

        for item in view.children:
            if isinstance(item, KenoButton):
                item.style = discord.ButtonStyle.primary if item.number in view.selected else discord.ButtonStyle.secondary

        await view.update(interaction)

class CancelButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Cancel", style=discord.ButtonStyle.danger, row=4)

    async def callback(self, interaction):
        view: KenoView = self.view
        if interaction.user.id != view.author.id:
            return await interaction.response.send_message("❌ Not your game.", ephemeral=True)
        
        change_balance(view.author.id, view.bet)
        
        await interaction.response.edit_message(
            content="❌ Keno game cancelled. Bet refunded.",
            embed=None,
            view=None
        )


class Keno(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="keno")
    async def keno(self, ctx, bet: str = None):
        if bet is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage!",
                description=(
                    "**Usage:** `.keno <bet>`\n"
                    "**Example:** `.keno 100` or `.keno max`"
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
        

        track_affiliate_commission(ctx.author.id, bet_amount)
        
        add_wager(ctx.author.id, bet_amount)
        add_rakeback(ctx.author.id, bet_amount * 0.01)

        embed = discord.Embed(
            title="🎲 Keno Game — Page 1/2",
            description=f"Select up to **{MAX_PICK} numbers** (1-{MAX_NUMBER}).",
            color=0x3aa0ff
        )

        await ctx.reply(
            embed=embed,
            view=KenoView(self.bot, ctx.author, bet_amount),
            mention_author=True
        )

async def setup(bot):
    await bot.add_cog(Keno(bot))