import discord
from discord.ext import commands
import random
from PIL import Image, ImageDraw, ImageFont
import io
import os
from pathlib import Path
import asyncio
from cogs.affiliate import track_affiliate_commission
from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit, add_rakeback, get_conn
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game
from services.fontloader import load_font

BASE_DIR = Path(__file__).parents[2]  # Go up 2 levels: cogs/games -> cogs -> root
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
CHEST_DIR = ASSETS_DIR / "chest"
PACIFICO_FONT = FONTS_DIR / "Pacifico-Regular.ttf"

# Chest image paths
LOCK_CHEST_PATH = CHEST_DIR / "lock_chest.png"
GOLD_CHEST_PATH = CHEST_DIR / "gold_chest.png"
EMPTY_CHEST_PATH = CHEST_DIR / "empty_chest.png"

def load_pacifico_font(size):
    """Load Pacifico font with fallback"""
    try:
        return ImageFont.truetype(str(PACIFICO_FONT), size)
    except Exception as e:
        print(f"Failed to load Pacifico font: {e}")
        return load_font(size, bold=True)

# ---------- PROFIT CONTROL HELPER ----------
def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    """Check if should force loss based on profit modes"""
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

ROUND_MULTIPLIERS = {
    1: 2.0,
    2: 3.85,
    3: 5.0,
    4: 7.0,
    5: 10.0
}

ROUND_CHEST_COUNTS = {
    1: 2,
    2: 2,
    3: 3,
    4: 3,
    5: 4
}

def load_chest_image(image_type, size=(200, 200)):
    """Load and resize chest PNG images"""
    try:
        if image_type == "lock":
            img = Image.open(LOCK_CHEST_PATH)
        elif image_type == "gold":
            img = Image.open(GOLD_CHEST_PATH)
        elif image_type == "empty":
            img = Image.open(EMPTY_CHEST_PATH)
        else:
            raise ValueError(f"Unknown image type: {image_type}")
        
        # Resize with high quality
        img = img.resize(size, Image.Resampling.LANCZOS)
        return img
    except Exception as e:
        print(f"Error loading chest image {image_type}: {e}")
        # Return a placeholder colored rectangle
        placeholder = Image.new('RGBA', size, (100, 100, 100, 255))
        return placeholder


def create_chest_image(round_num, bet, current_win, is_result=False, chosen_chest=None, winning_chest=None):
    """Create the chest selection image"""
    width, height = 900, 600
    
    # Black carbon fiber texture background
    img = Image.new('RGB', (width, height), (20, 20, 20))
    draw = ImageDraw.Draw(img)
    
    # Carbon fiber texture pattern
    for y in range(0, height, 10):
        for x in range(0, width, 20):
            if (x + y) % 40 == 0:
                draw.rectangle([x, y, x + 10, y + 5], fill=(25, 25, 25))
    
    # Fonts
    title_font = load_pacifico_font(48)
    round_font = load_pacifico_font(32)
    info_font = load_pacifico_font(24)
    
    # Title
    if is_result:
        if chosen_chest == winning_chest:
            title = "YOU WON!"
            title_color = (46, 204, 113)
        else:
            title = "YOU LOST!"
            title_color = (220, 53, 69)
    else:
        title = "Choose a Chest"
        title_color = (255, 215, 0)
    
    title_bbox = draw.textbbox((0, 0), title, font=title_font)
    title_w = title_bbox[2] - title_bbox[0]
    draw.text((width // 2 - title_w // 2, 30), title, fill=title_color, font=title_font)
    
    # Round info
    round_text = f"Round {round_num}/5"
    round_bbox = draw.textbbox((0, 0), round_text, font=round_font)
    round_w = round_bbox[2] - round_bbox[0]
    draw.text((width // 2 - round_w // 2, 90), round_text, fill=(200, 200, 200), font=round_font)
    
    # Multiplier info
    multi_text = f"Multiplier: {ROUND_MULTIPLIERS[round_num]}x"
    multi_bbox = draw.textbbox((0, 0), multi_text, font=info_font)
    multi_w = multi_bbox[2] - multi_bbox[0]
    draw.text((width // 2 - multi_w // 2, 140), multi_text, fill=(255, 215, 0), font=info_font)
    
    num_chests = ROUND_CHEST_COUNTS[round_num]
    
    if is_result:
        # Show only the chosen chest - BIG and CENTERED
        chest_size = (350, 350)
        chest_x = width // 2 - chest_size[0] // 2
        chest_y = 180
        
        # Determine which chest image to show
        if chosen_chest == winning_chest:
            chest_img = load_chest_image("gold", chest_size)
        else:
            chest_img = load_chest_image("empty", chest_size)
        
        # Paste the chest image
        img.paste(chest_img, (chest_x, chest_y), chest_img if chest_img.mode == 'RGBA' else None)
        
    else:
        # Show locked chests - BIGGER and properly centered
        chest_size = (180, 180)
        chest_spacing = 200
        
        # Calculate total width needed for THIS round's chests only
        total_width = num_chests * chest_size[0] + (num_chests - 1) * (chest_spacing - chest_size[0])
        start_x = (width - total_width) // 2
        chest_y = 200
        
        # Draw chests
        for i in range(num_chests):
            chest_x = start_x + i * chest_spacing
            
            # Load and paste locked chest
            chest_img = load_chest_image("lock", chest_size)
            img.paste(chest_img, (chest_x, chest_y), chest_img if chest_img.mode == 'RGBA' else None)
            
            # Label below each chest
            label_text = f"Chest {i + 1}"
            label_bbox = draw.textbbox((0, 0), label_text, font=info_font)
            label_w = label_bbox[2] - label_bbox[0]
            draw.text((chest_x + chest_size[0] // 2 - label_w // 2, chest_y + chest_size[1] + 20), 
                      label_text, fill=(200, 200, 200), font=info_font)
    
    # Bet and potential win info at bottom
    bet_text = f"Bet: {bet}"
    win_text = f"Potential Win: {current_win}"
    
    draw.text((50, height - 50), bet_text, fill=(241, 196, 15), font=info_font)
    win_bbox = draw.textbbox((0, 0), win_text, font=info_font)
    win_w = win_bbox[2] - win_bbox[0]
    draw.text((width - win_w - 50, height - 50), win_text, fill=(46, 204, 113), font=info_font)
    
    img_bytes = io.BytesIO()
    img.save(img_bytes, format='PNG')
    img_bytes.seek(0)
    return img_bytes


class ChestView(discord.ui.View):
    def __init__(self, bot, user_id, username, bet, pf_seeds, round_num=1, current_win=0, round_history=None):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.username = username
        self.bet = bet
        self.pf_seeds = pf_seeds
        self.round_num = round_num
        self.current_win = current_win if current_win > 0 else int(bet * ROUND_MULTIPLIERS[round_num])
        self.finished = False
        self.processing = False
        self.round_history = round_history or []  # Track round results
        
        # Determine number of chests and winning chest
        num_chests = ROUND_CHEST_COUNTS[round_num]
        self.winning_chest = random.randint(1, num_chests)
        
        # Add buttons based on number of chests
        self.add_chest_buttons(num_chests)
    
    def add_chest_buttons(self, num_chests):
        """Dynamically add chest buttons"""
        for i in range(1, num_chests + 1):
            button = discord.ui.Button(
                label=f"Chest {i}",
                style=discord.ButtonStyle.primary,
                custom_id=f"chest{i}_{self.round_num}"
            )
            button.callback = self.create_callback(i)
            self.add_item(button)
    
    def create_callback(self, chest_num):
        """Create a callback for each chest button"""
        async def callback(interaction: discord.Interaction):
            await self.handle_choice(interaction, chest_num)
        return callback
    
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Not your game.", ephemeral=True)
            return False
        if self.finished:
            await interaction.response.send_message("❌ Game finished.", ephemeral=True)
            return False
        if self.processing:
            await interaction.response.send_message("❌ Please wait...", ephemeral=True)
            return False
        return True
    
    async def handle_choice(self, interaction: discord.Interaction, chosen_chest: int):
        if self.processing:
            return await interaction.response.send_message("❌ Please wait...", ephemeral=True)
        
        self.processing = True
        
        try:
            await interaction.response.defer()
            
            won = (chosen_chest == self.winning_chest)
            
            # Add to round history
            self.round_history.append({
                "round": self.round_num,
                "chosen": chosen_chest,
                "winning": self.winning_chest,
                "won": won
            })
            
            # Create result image
            img_bytes = create_chest_image(self.round_num, self.bet, self.current_win, 
                                           is_result=True, chosen_chest=chosen_chest, 
                                           winning_chest=self.winning_chest)
            file = discord.File(img_bytes, filename="chest_result.png")
            
            if won:
                # Player won this round
                if self.round_num == 5:
                    # Final round - auto sell and log provably fair
                    self.finished = True
                    for item in self.children:
                        item.disabled = True
                    
                    change_balance(self.user_id, self.current_win)
                    await send_win_notification(self.bot, self.username, self.current_win, "Chest")
                    
                    # ═══ LOG PROVABLY FAIR ═══
                    game_id = await self.log_game("win", self.current_win)
                    
                    embed = discord.Embed(
                        title="🎉 Round 5 Complete!",
                        description=f"<:yes:1462481851057967299> **You won {self.current_win} points!**\n<:economy:1463920640770969641> **Final payout:** {self.current_win} points",
                        color=0x2ecc71
                    )
                    embed.set_image(url="attachment://chest_result.png")
                    
                    # ✅ ADD FOOTER WITH GAME ID
                    if game_id:
                        bot_avatar = self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                        embed.set_footer(
                            text=f"🔐 Provably Fair | Game ID: #{game_id}",
                            icon_url=bot_avatar
                        )
                    
                    await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
                else:
                    # Show continue or sell options (NO FOOTER HERE)
                    embed = discord.Embed(
                        title=f"✅ Round {self.round_num} Cleared!",
                        description=f"You found the gold! Current win: **{self.current_win} points**",
                        color=0x2ecc71
                    )
                    embed.set_image(url="attachment://chest_result.png")
                    
                    img_bytes.seek(0)
                    view = ContinueOrSellView(self.bot, self.user_id, self.username, self.bet, 
                                             self.pf_seeds, self.round_num + 1, self.current_win, 
                                             img_bytes, self.round_history)
                    
                    await interaction.edit_original_response(embed=embed, attachments=[file], view=view)
            else:
                # Player lost - log provably fair
                self.finished = True
                for item in self.children:
                    item.disabled = True
                
                # ═══ LOG PROVABLY FAIR ═══
                game_id = await self.log_game("loss", 0)
                
                embed = discord.Embed(
                    title="❌ You Lost!",
                    description=f"<:error_0:1462409087915524282> **You lost {self.bet} points**\nThe gold was in Chest {self.winning_chest}!",
                    color=0xe74c3c
                )
                embed.set_image(url="attachment://chest_result.png")
                
                # ✅ ADD FOOTER WITH GAME ID
                if game_id:
                    bot_avatar = self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                    embed.set_footer(
                        text=f"🔐 Provably Fair | Game ID: #{game_id}",
                        icon_url=bot_avatar
                    )
                
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
        
        except Exception as e:
            print(f"[Chest] Error in handle_choice: {e}")
        finally:
            self.processing = False
    
    async def log_game(self, outcome, payout):
        """Log game to provably fair system"""
        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            # Build outcome details with all rounds
            outcome_details_lines = []
            for r in self.round_history:
                result = "✅ WON" if r["won"] else "❌ LOST"
                outcome_details_lines.append(
                    f"Round {r['round']}: Chose Chest {r['chosen']}, Gold in Chest {r['winning']} - {result}"
                )
            
            outcome_details = "\n".join(outcome_details_lines)
            outcome_details += f"\nFinal Result: {outcome.upper()}"
            
            log_game(
                self.bot, self.user_id, "chest", outcome, self.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user_id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[chest] Error getting game_id: {e}")
        
        return game_id


class ContinueOrSellView(discord.ui.View):
    def __init__(self, bot, user_id, username, bet, pf_seeds, next_round, current_win, last_image_bytes=None, round_history=None):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.username = username
        self.bet = bet
        self.pf_seeds = pf_seeds
        self.next_round = next_round
        self.current_win = current_win
        self.next_win = int(bet * ROUND_MULTIPLIERS[next_round])
        self.last_image_bytes = last_image_bytes
        self.round_history = round_history or []
        self.processing = False
    
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Not your game.", ephemeral=True)
            return False
        if self.processing:
            await interaction.response.send_message("❌ Please wait...", ephemeral=True)
            return False
        return True
    
    async def log_game(self, outcome, payout):
        """Log game to provably fair system"""
        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            
            # Build outcome details with all rounds
            outcome_details_lines = []
            for r in self.round_history:
                result = "✅ WON" if r["won"] else "❌ LOST"
                outcome_details_lines.append(
                    f"Round {r['round']}: Chose Chest {r['chosen']}, Gold in Chest {r['winning']} - {result}"
                )
            
            outcome_details = "\n".join(outcome_details_lines)
            outcome_details += f"\nFinal Result: {outcome.upper()} (Sold at Round {len(self.round_history)})"
            
            log_game(
                self.bot, self.user_id, "chest", outcome, self.bet, payout,
                seed_id, client_seed, nonce, game_hash, outcome_details
            )
            
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user_id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[chest] Error getting game_id: {e}")
        
        return game_id
    
    @discord.ui.button(label="💰 SELL", style=discord.ButtonStyle.success)
    async def sell(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.processing:
            return await interaction.response.send_message("❌ Please wait...", ephemeral=True)
        
        self.processing = True
        
        try:
            await interaction.response.defer()
            
            for item in self.children:
                item.disabled = True
            
            change_balance(self.user_id, self.current_win)
            await send_win_notification(self.bot, self.username, self.current_win, "Chest")
            
            # ═══ LOG PROVABLY FAIR ═══
            game_id = await self.log_game("win", self.current_win)
            
            embed = discord.Embed(
                title="💰 Sold!",
                description=f"<:yes:1462481851057967299> **You sold for {self.current_win} points!**\n<:economy:1463920640770969641> **Payout:** {self.current_win} points",
                color=0x2ecc71
            )
            embed.set_image(url="attachment://chest_result.png")
            
            # ✅ ADD FOOTER WITH GAME ID
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                embed.set_footer(
                    text=f"🔐 Provably Fair | Game ID: #{game_id}",
                    icon_url=bot_avatar
                )
            
            # Keep the same image
            if self.last_image_bytes:
                self.last_image_bytes.seek(0)
                file = discord.File(self.last_image_bytes, filename="chest_result.png")
                await interaction.edit_original_response(embed=embed, attachments=[file], view=self)
            else:
                await interaction.edit_original_response(embed=embed, view=self)
        
        except Exception as e:
            print(f"[Chest] Error in sell: {e}")
        finally:
            self.processing = False
    
    @discord.ui.button(label=f"🎲 CONTINUE", style=discord.ButtonStyle.danger)
    async def continue_game(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.processing:
            return await interaction.response.send_message("❌ Please wait...", ephemeral=True)
        
        self.processing = True
        
        try:
            await interaction.response.defer()
            
            # Start next round (NO FOOTER)
            img_bytes = create_chest_image(self.next_round, self.bet, self.next_win)
            file = discord.File(img_bytes, filename="chest.png")
            
            embed = discord.Embed(
                title=f"🎲 Round {self.next_round}/5",
                description=f"Choose a chest!\n**Potential win:** {self.next_win} points\n**Multiplier:** {ROUND_MULTIPLIERS[self.next_round]}x",
                color=0xFFD700
            )
            embed.set_image(url="attachment://chest.png")
            
            view = ChestView(self.bot, self.user_id, self.username, self.bet, 
                            self.pf_seeds, self.next_round, self.next_win, self.round_history)
            
            await interaction.edit_original_response(embed=embed, attachments=[file], view=view)
        
        except Exception as e:
            print(f"[Chest] Error in continue_game: {e}")
        finally:
            self.processing = False


class ChestGame(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
    
    @commands.command(name="chest")
    async def chest(self, ctx, amount: str = None):
        if amount is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Invalid Usage!**",
                description="**Usage:** `.chest <bet>`\n**Example:** `.chest 100` or `.chest max`",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        ensure_user(ctx.author.id)
        bal = get_balance(ctx.author.id)
        
        if amount.lower() in ["all", "max"]:
            bet = bal
        elif amount.lower() == "half":
            bet = bal // 2
        else:
            try:
                bet = int(amount)
            except ValueError:
                embed = discord.Embed(
                    title="<:error_0:1462409087915524282> **Invalid Bet!**",
                    description="Please enter a valid positive number, `max`, `all`, or `half`.",
                    color=0xe74c3c
                )
                embed.set_footer(
                    text=self.bot.user.name if self.bot.user else "Auto Bet",
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
                return await ctx.reply(embed=embed, mention_author=True)
        
        if bet <= 0:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Invalid Bet!**",
                description="Bet must be greater than 0.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if bet > bal:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Insufficient Balance!**",
                description=f"You only have **{bal}** points.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name if self.bot.user else "Auto Bet",
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            return await ctx.reply(embed=embed, mention_author=True)
        
        if await check_limit(ctx, bet): return
        
        # Deduct bet
        change_balance(ctx.author.id, -bet)
        
        # --- CORRECT PLACEMENT HERE ---
        # Track commission after bet deduction
        track_affiliate_commission(ctx.author.id, bet)
        # ------------------------------
        
        add_wager(ctx.author.id, bet)
        add_rakeback(ctx.author.id, bet * 0.01)
        
        # ═══ GET PROVABLY FAIR SEEDS ═══
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        
        # Start game (NO FOOTER HERE)
        round_1_win = int(bet * ROUND_MULTIPLIERS[1])
        img_bytes = create_chest_image(1, bet, round_1_win)
        file = discord.File(img_bytes, filename="chest.png")
        
        embed = discord.Embed(
            title="🎲 Chest Game - Round 1/5",
            description=f"Choose a chest!\n**Potential win:** {round_1_win} points\n**Multiplier:** {ROUND_MULTIPLIERS[1]}x",
            color=0xFFD700
        )
        embed.set_image(url="attachment://chest.png")
        
        view = ChestView(self.bot, ctx.author.id, ctx.author.display_name, bet, pf_seeds, 1, round_1_win)
        
        await ctx.reply(embed=embed, file=file, view=view, mention_author=True)


async def setup(bot):
    await bot.add_cog(ChestGame(bot))