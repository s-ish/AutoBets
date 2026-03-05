import discord
from discord.ext import commands
from pathlib import Path
import json

# Load config
CONFIG = json.load(open(Path(__file__).parents[1] / "config" / "config.json"))

# ============================================
# HELPER FUNCTIONS
# ============================================

def footer(embed: discord.Embed, bot):
    """Set embed footer with bot name and avatar"""
    embed.set_footer(
        text=bot.user.name,
        icon_url=bot.user.avatar.url if bot.user and bot.user.avatar else None
    )

def is_admin_or_owner(user_id: int) -> bool:
    """Check if user is either owner or in admin list"""
    if user_id == CONFIG["owner_id"]:
        return True
    return user_id in CONFIG.get("admin_ids", [])

# ============================================
# HELP VIEW - BASE (Reusable)
# ============================================

class HelpView(discord.ui.View):
    """Main reusable help view with dropdown, pagination, and navigation"""
    
    def __init__(self, author_id: int, bot, category: str = None):
        super().__init__(timeout=120)
        self.author_id = author_id
        self.bot = bot
        self.current_category = category or "main"
        self.current_page = 1
        
        # Add category dropdown
        self.add_item(CategorySelect(author_id, bot, self))
    
    async def on_timeout(self):
        """Disable all items after timeout"""
        for item in self.children:
            item.disabled = True
    
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Only allow command author to interact"""
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "❌ This is not your menu. Use `.help` to get your own!",
                ephemeral=True
            )
            return False
        return True
    
    def get_main_embed(self) -> discord.Embed:
        """Create main help menu embed"""
        desc = (
            "Welcome to **AutoCasino**, the best Discord Crypto Casino Bot!\n"
            "<:LTC:1462088342504996865> Instant deposits & withdrawals\n\n"
            "**Rate:** $1 USD = **100 points**\n\n"
            "**Use the dropdown below to navigate!**\n\n"
        )
        embed = discord.Embed(
            title="<:settings:1463917178150457365> **Help Menu**",
            description=desc,
            colour=0x5865F2,
        )
        footer(embed, self.bot)
        return embed
    
    def get_games_embed(self, page: int) -> discord.Embed:
        """Create games category embed with pagination"""
        if page == 1:
            desc = (
                "**Casino Game Commands**\n\n"
                "🎰 **War — Classic card war game**\n"
                "usage : .war <amount>\n"
                "example : .war 50 or .war max\n\n"
                "🃏 **Blackjack — Play blackjack against the dealer**\n"
                "usage : .bj <amount>\n"
                "example : .bj 100\n\n"
                "🪙 **Coinflip — Flip a coin for 1.95x payout**\n"
                "usage : .cf <amount> <h/t>\n"
                "example : .cf 50 h or .cf 100 heads\n\n"
                "🎲 **Classic Dice — Roll dice against banker**\n"
                "usage : .cdice <amount>\n"
                "example : .cdice 50 or .cdice max\n\n"
                "💣 **Mines — Click tiles to avoid mines**\n"
                "usage : .mines <bet> <mines>\n"
                "example : .mines 100 3\n"
                "cashout : .mcashout\n\n"
                "📊 **Hilo ( high-low ) — Guess dealers card win upto 4x**\n"
                "usage : .hilo <bet>\n"
                "example : .hilo 100\n\n"
                "🎯 **Keno — Guess the outcome of tiles**\n"
                "usage : .keno <bet>\n"
                "example : .keno 100\n\n"
                "🎰 **Slots — Spin slots win upto 5x**\n"
                "usage : .slots <bet>\n"
                "example : .slots 100\n\n"
                "🎲 **Bjdice — Play blackjack with dice**\n"
                "usage : .bjdice <bet>\n"
                "example : .bjdice 100"
            )
        else:  # page 2
            desc = (
                "**Page 2**\n\n"
                "⭕ **Tic tac Toe — Challenge other users For tic tac toe game!**\n"
                "usage : .ttt <bet> <@user>\n"
                "example : .ttt 100 @pharaoh.yz\n\n"
                "🪨 **Rock Paper Scissors — Challenge other users for Rock paper scissors game**\n"
                "usage : .rps <bet> <@user>\n"
                "example : .rps 100 @pharaoh.yz\n\n"
                "<:black1cards:1462071082616881374> **Wheel — Spin a wheel for 10x payout**\n"
                "usage : .wheel <bet>\n"
                "example : .wheel 100\n\n"
                "🧱 **Tower — Play tower And win upto 29x**\n"
                "usage : .tower <bet>\n"
                "example : .tower 100\n\n"
                "<:LTC:1462088342504996865> **American Roulette — Spin Roulette to win 2x**\n"
                "usage : .roulette <bet>\n"
                "example : .roulette 100\n\n"
                "-# note : after doing .roulette <bet> you have to choose number Or color before spinning the roulette."
            )
        
        embed = discord.Embed(
            title="<:LTC:1462088342504996865> Game Commands",
            description=desc,
            colour=0x5865F2,
        )
        footer(embed, self.bot)
        return embed
    
    def get_economy_embed(self) -> discord.Embed:
        """Create economy category embed"""
        desc = (
            "**Wallet Commands**\n\n"
            "<:crypto:1462091052155404447> **balance / bal — Check your balance**\n"
            "usage : .bal or .bal @user\n\n"
            "📊 **Stats / Statistics — Look up server stats**\n"
            "usage : .stats or .stats @user\n\n"
            "<:deposito:1463919241093714023> **Deposit / dep — Deposit crypto via LTC**\n"
            "usage : .dep\n\n"
            "<:Withdraw:1463919024361701428> **Withdraw — Withdraw LTC from wallet**\n"
            "usage : .withdraw <amount> <ltc_address>\n"
            "example : .withdraw 150 ltc1qw.....\n\n"
            "<:Money1:1463919711472455781> **Tip users — Tip users to make their day**\n"
            "usage : .tip @user <amount>\n"
            "example : .tip @pharaoh.yz 150\n\n"
            "<:ecm:1463920117166641362> **Rakeback / rb — Get 1% rakeback on every bet**\n"
            "usage : .rb\n\n"
            "<:daily:1463919736810111079> **Daily — Get daily Rewards**\n"
            "usage : .daily\n\n"
            "<:calander:1463919897280253973>  **Monthly — Get rewards based on monthly deposits**\n"
            "usage : .monthly\n\n"
            "🔄 **Convert — View live conversion rates**\n"
            "usage : .convert\n\n"
            "🏷️ **Price — Convert a specific amount**\n"
            "usage : .price <amount>\n"
            "example : .price 100"
        )
        embed = discord.Embed(
            title="<:crypto:1462091052155404447> Economy Commands",
            description=desc,
            colour=0x57F287,
        )
        footer(embed, self.bot)
        return embed
    
    def get_extra_embed(self) -> discord.Embed:
        """Create extra category embed"""
        desc = (
            "🌧️ **Rain — Initiate a rain of points for active users**\n"
            "usage : .rain <amount> <timer>\n"
            "example : .rain 100 1m\n\n"
            "🔥 **Calendar / Streak — View daily streak & calendar**\n"
            "usage : .calendar or .streak\n\n"
            "🤝 **Affiliate — Earn referral rewards**\n"
            "usage : .affiliate\n\n"
            "<:peoples:1462417223586152630> **Rank — Flex Your rank among NOOBS**\n"
            "usage : .rank\n\n"
            "🔐 **Privacy — Control account visibility**\n"
            "usage : .privacy\n\n"
            "🛡️ **Clan — Manage or view your clan**\n"
            "usage : .clan\n\n"
            "🏁 **Race — View weekly race leaderboard**\n"
            "usage : .race\n\n"
            "📜 **Terms of Service**\n"
            "usage : .tos"
        )
        embed = discord.Embed(
            title="<:settings:1463917178150457365> **Extra Commands**",
            description=desc,
            colour=0xFEE75C,
        )
        footer(embed, self.bot)
        return embed
    
    def get_current_embed(self) -> discord.Embed:
        """Get the current embed based on category and page"""
        if self.current_category == "main":
            return self.get_main_embed()
        elif self.current_category == "Games":
            return self.get_games_embed(self.current_page)
        elif self.current_category == "Economy":
            return self.get_economy_embed()
        elif self.current_category == "Extra":
            return self.get_extra_embed()
        else:
            return self.get_main_embed()
    
    def update_button_states(self):
        """Update Previous/Next button states based on category and page"""
        # Find previous and next buttons
        prev_btn = None
        next_btn = None
        
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                if item.emoji == "◀":
                    prev_btn = item
                elif item.emoji == "▶":
                    next_btn = item
        
        # Only enable pagination for Games category
        if self.current_category == "Games":
            if prev_btn:
                prev_btn.disabled = self.current_page <= 1
            if next_btn:
                next_btn.disabled = self.current_page >= 2  # 2 pages for games
        else:
            # Disable both for non-Games categories
            if prev_btn:
                prev_btn.disabled = True
            if next_btn:
                next_btn.disabled = True

# ============================================
# CATEGORY SELECT
# ============================================

class CategorySelect(discord.ui.Select):
    """Dropdown menu for selecting help categories"""
    
    def __init__(self, author_id: int, bot, help_view: HelpView):
        options = [
            discord.SelectOption(
                label="Games",
                value="Games",
                description="Casino game commands",
                emoji="🎮"
            ),
            discord.SelectOption(
                label="Economy",
                value="Economy",
                description="Balance system",
                emoji="💰"
            ),
            discord.SelectOption(
                label="Extra",
                value="Extra",
                description="Extra features",
                emoji="⚙️"
            ),
        ]
        super().__init__(
            placeholder="Select a category…",
            options=options,
            row=0
        )
        self.author_id = author_id
        self.bot = bot
        self.help_view = help_view  # Use different name to avoid conflict
    
    async def callback(self, interaction: discord.Interaction):
        """Handle category selection"""
        if interaction.user.id != self.author_id:
            return await interaction.response.send_message(
                "❌ Not your menu.",
                ephemeral=True
            )
        
        category = self.values[0]
        self.help_view.current_category = category
        self.help_view.current_page = 1
        self.help_view.update_button_states()
        
        embed = self.help_view.get_current_embed()
        await interaction.response.edit_message(embed=embed, view=self.help_view)

# ============================================
# PAGINATION BUTTONS
# ============================================

class PreviousButton(discord.ui.Button):
    """Previous page button"""
    
    def __init__(self, help_view: HelpView):
        super().__init__(label="Previous", emoji="◀", style=discord.ButtonStyle.gray, row=1, disabled=True)
        self.help_view = help_view
    
    async def callback(self, interaction: discord.Interaction):
        if self.help_view.current_page > 1:
            self.help_view.current_page -= 1
            self.help_view.update_button_states()
            embed = self.help_view.get_current_embed()
            await interaction.response.edit_message(embed=embed, view=self.help_view)

class NextButton(discord.ui.Button):
    """Next page button"""
    
    def __init__(self, help_view: HelpView):
        super().__init__(label="Next", emoji="▶", style=discord.ButtonStyle.gray, row=1)
        self.help_view = help_view
    
    async def callback(self, interaction: discord.Interaction):
        # Check if there's a next page (Games has 2 pages)
        if self.help_view.current_category == "Games":
            if self.help_view.current_page < 2:
                self.help_view.current_page += 1
                self.help_view.update_button_states()
                embed = self.help_view.get_current_embed()
                await interaction.response.edit_message(embed=embed, view=self.help_view)

class HomeButton(discord.ui.Button):
    """Home button - return to main menu"""
    
    def __init__(self, help_view: HelpView):
        super().__init__(label="Home", emoji="🏠", style=discord.ButtonStyle.success, row=1)
        self.help_view = help_view
    
    async def callback(self, interaction: discord.Interaction):
        self.help_view.current_category = "main"
        self.help_view.current_page = 1
        self.help_view.update_button_states()
        embed = self.help_view.get_current_embed()
        await interaction.response.edit_message(embed=embed, view=self.help_view)

class TOSButton(discord.ui.Button):
    """Terms of Service button - DM user"""
    
    def __init__(self, help_view: HelpView):
        super().__init__(label="Terms of Service", emoji="📜", style=discord.ButtonStyle.secondary, row=1)
        self.help_view = help_view
    
    async def callback(self, interaction: discord.Interaction):
        tos_embed = discord.Embed(
            title="Terms of Service",
            description=(
                "**AutoBet — Terms of Service**\n\n"
                "By using this bot, you agree to the following terms:\n\n"
                "1. **Age Requirement**: Users must be 18+ to use gambling features.\n\n"
                "2. **Responsible Gambling**: We encourage responsible gambling. Set limits on your spending.\n\n"
                "3. **No Real Money**: This bot uses simulated currency only. Winnings have no real monetary value.\n\n"
                "4. **Fair Play**: All games are provably fair and regularly audited.\n\n"
                "5. **Account Security**: You are responsible for your account security. Protect your account.\n\n"
                "6. **Prohibited Activities**:\n"
                "   • Account sharing is prohibited\n"
                "   • Exploiting bugs is prohibited\n"
                "   • Collusion or cheating will result in a ban\n\n"
                "7. **Liability**: We are not responsible for any losses incurred while using this bot.\n\n"
                "8. **Changes**: We reserve the right to modify these terms at any time.\n\n"
                "For questions, contact support or visit our website."
            ),
            color=discord.Color.red(),
        )
        footer(tos_embed, self.help_view.bot)
        
        try:
            await interaction.user.send(embed=tos_embed)
            await interaction.response.send_message(
                "✅ **TOS Sent** — Check your DMs!",
                ephemeral=True
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Could not send DM. Please enable DMs from server members.",
                ephemeral=True
            )

# ============================================
# ADD BUTTONS TO VIEW
# ============================================

def add_buttons_to_view(view: HelpView):
    """Add navigation buttons to the help view"""
    view.add_item(PreviousButton(view))
    view.add_item(HomeButton(view))
    view.add_item(NextButton(view))
    view.add_item(TOSButton(view))

# ============================================
# ECONOMY COG
# ============================================

class Economy(commands.Cog):
    """Casino economy commands"""
    
    def __init__(self, bot):
        self.bot = bot
    
    # ---- HELP COMMAND ----
    @commands.command(name="help")
    async def help_cmd(self, ctx):
        """Show help menu"""
        view = HelpView(ctx.author.id, self.bot)
        add_buttons_to_view(view)
        view.update_button_states()
        
        embed = view.get_current_embed()
        await ctx.reply(embed=embed, view=view, mention_author=True)
    
    # ---- GAMES COMMAND ----
    @commands.command(name="games")
    async def games_cmd(self, ctx):
        """Show games list with pagination"""
        view = HelpView(ctx.author.id, self.bot, category="Games")
        add_buttons_to_view(view)
        view.update_button_states()
        
        embed = view.get_current_embed()
        await ctx.reply(embed=embed, view=view, mention_author=True)

# ============================================
# SETUP
# ============================================

async def setup(bot):
    await bot.add_cog(Economy(bot))