import discord
from discord.ext import commands
import random
import datetime
from PIL import Image, ImageDraw, ImageFont
import io
import os
import asyncio
from cogs.affiliate import track_affiliate_commission
from services.db import ensure_user, get_balance, get_conn, add_wager, change_balance, check_limit
from services.db import add_rakeback
from cogs.extra.vouches import send_win_notification
from cogs.provably_fair import get_game_seeds, log_game

def check_profit_loss(bot, user_id=None, bet_amount=0) -> bool:
    profit_cog = bot.get_cog("ProfitControl")
    if profit_cog:
        return profit_cog.check_if_should_lose(user_id, bet_amount)
    return False

RANKS = ["ace", "2", "3", "4", "5", "6", "7", "8", "9", "10", "jack", "queen", "king"]
SUITS = ["clubs", "diamonds", "hearts", "spades"]

CARD_VALUES = {
    "ace": 11, "king": 10, "queen": 10, "jack": 10,
    "10": 10, "9": 9, "8": 8, "7": 7, "6": 6, "5": 5, "4": 4, "3": 3, "2": 2,
}

SUIT_SYMBOLS = {
    "clubs": "♣",
    "diamonds": "♦",
    "hearts": "♥",
    "spades": "♠"
}

RANK_DISPLAY = {
    "ace": "A", "jack": "J", "queen": "Q", "king": "K",
    "2": "2", "3": "3", "4": "4", "5": "5", "6": "6",
    "7": "7", "8": "8", "9": "9", "10": "10"
}

def draw_card():
    return (random.choice(RANKS), random.choice(SUITS))

def format_card_display(cards):
    return " ".join(f"{RANK_DISPLAY[rank]}{SUIT_SYMBOLS[suit]}" for rank, suit in cards)

def hand_value(cards):
    total = 0
    aces = 0
    for rank, _ in cards:
        total += CARD_VALUES[rank]
        if rank == "ace":
            aces += 1
    while total > 21 and aces > 0:
        total -= 10
        aces -= 1
    return total

def is_blackjack(cards):
    return len(cards) == 2 and hand_value(cards) == 21

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "assets"))
BLACKJACK_ASSETS = os.path.join(ASSETS_DIR, "blackjack")
FONTS_DIR = os.path.join(ASSETS_DIR, "fonts")

PRIMARY_FONT = os.path.join(FONTS_DIR, "DejaVuSans-Bold.ttf")
PACIFICO_FONT = os.path.join(FONTS_DIR, "Pacifico-Regular.ttf")

def load_font_of_size(size):
    try:
        return ImageFont.truetype(PRIMARY_FONT, size)
    except:
        return ImageFont.load_default()

def load_pacifico_font(size):
    try:
        return ImageFont.truetype(PACIFICO_FONT, size)
    except:
        return ImageFont.load_default()

def add_rounded_corners(img, radius):
    mask = Image.new('L', img.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), img.size], radius, fill=255)
    output = Image.new('RGBA', img.size, (0, 0, 0, 0))
    output.paste(img, (0, 0))
    output.putalpha(mask)
    return output

def create_blackjack_image_sync(player_cards, dealer_cards, hide_dealer=False, username="Player", bet_amount=0, profit_amount=0, base_size=900, card_w=180, card_h=250, spacing=20, corner_radius=15, bg_hex="#1a1a2e"):
    bg_hex = bg_hex.lstrip("#")
    bg_color = tuple(int(bg_hex[i:i+2], 16) for i in (0, 2, 4))
    felt_color = (35, 90, 70)
     
    # Calculate based on actual max cards, but minimum 4 for default width
    max_cards = max(len(player_cards), len(dealer_cards), 4)
    pad_x = 60
    pad_y_top = 100
    pad_y_bottom = 100
    section_gap = 60
    card_area_padding = 25
    label_height = 50
     
    # Use max_cards for width calculation (expands if needed)
    total_cards_width = max_cards * card_w + (max_cards - 1) * spacing
    card_area_width = total_cards_width + card_area_padding * 2
    card_area_height = card_h + card_area_padding * 2 + label_height
    needed_width = card_area_width + pad_x * 2
    width = max(base_size, needed_width)
    height = pad_y_top + card_area_height + section_gap + card_area_height + pad_y_bottom
     
    img = Image.new('RGB', (width, height), bg_color)
    draw = ImageDraw.Draw(img)
     
    font_title = load_pacifico_font(58)
    font_large = load_font_of_size(36)
    font_medium = load_font_of_size(28)
    font_small = load_font_of_size(22)
    font_info = load_font_of_size(24)
     
    title_text = "LOSE" if profit_amount < 0 else "WIN" if profit_amount > 0 else "BLACKJACK!"
    title_color = (220, 53, 69) if profit_amount < 0 else (46, 204, 113) if profit_amount > 0 else (160, 160, 160)
    title_bbox = draw.textbbox((0, 0), title_text, font=font_title)
    title_w = title_bbox[2] - title_bbox[0]
    draw.text((width // 2 - title_w // 2, 11), title_text, fill=title_color, font=font_title)
     
    # PLAYER SECTION (NOW ON TOP)
    player_y = pad_y_top
    player_area_x = (width - card_area_width) // 2
    player_felt = Image.new('RGBA', (card_area_width, card_area_height), felt_color + (255,))
    player_felt = add_rounded_corners(player_felt, corner_radius + 5)
    img.paste(player_felt, (player_area_x, player_y), player_felt)
     
    player_total = hand_value(player_cards)
    player_label = "PLAYER"
    player_value_text = str(player_total)
    label_y = player_y + 15
    draw.text((player_area_x + 20, label_y), player_label, fill=(200, 200, 200), font=font_medium)
    value_bbox = draw.textbbox((0, 0), player_value_text, font=font_large)
    value_w = value_bbox[2] - value_bbox[0]
    draw.text((player_area_x + card_area_width - value_w - 20, label_y - 5), player_value_text, fill=(255, 255, 255), font=font_large)
     
    player_cards_y = player_y + label_height + card_area_padding
    num_player = len(player_cards)
    player_cards_width = num_player * card_w + (num_player - 1) * spacing
    player_cards_x = player_area_x + (card_area_width - player_cards_width) // 2
     
    for i, (rank, suit) in enumerate(player_cards):
        x = player_cards_x + i * (card_w + spacing)
        card_bg = Image.new('RGBA', (card_w, card_h), (255, 255, 255, 255))
        card_bg = add_rounded_corners(card_bg, corner_radius)
        card_img_path = os.path.join(BLACKJACK_ASSETS, f"{rank}_of_{suit}.png")
        try:
            if os.path.exists(card_img_path):
                card_img = Image.open(card_img_path).convert("RGBA")
                card_img = card_img.resize((card_w, card_h), Image.LANCZOS)
                final_card = Image.new('RGBA', (card_w, card_h), (255, 255, 255, 255))
                final_card = add_rounded_corners(final_card, corner_radius)
                final_card.paste(card_img, (0, 0), card_img)
            else:
                final_card = card_bg
        except:
            final_card = card_bg
        img.paste(final_card, (x, player_cards_y), final_card)
     
    # DEALER SECTION (NOW ON BOTTOM)
    dealer_y = player_y + card_area_height + section_gap
    dealer_area_x = (width - card_area_width) // 2
    dealer_felt = Image.new('RGBA', (card_area_width, card_area_height), felt_color + (255,))
    dealer_felt = add_rounded_corners(dealer_felt, corner_radius + 5)
    img.paste(dealer_felt, (dealer_area_x, dealer_y), dealer_felt)
     
    dealer_total = hand_value(dealer_cards)
    dealer_label = "DEALER"
    dealer_value_text = "??" if hide_dealer else str(dealer_total)
    label_y = dealer_y + 15
    draw.text((dealer_area_x + 20, label_y), dealer_label, fill=(200, 200, 200), font=font_medium)
    value_bbox = draw.textbbox((0, 0), dealer_value_text, font=font_large)
    value_w = value_bbox[2] - value_bbox[0]
    draw.text((dealer_area_x + card_area_width - value_w - 20, label_y - 5), dealer_value_text, fill=(255, 255, 255), font=font_large)
     
    dealer_cards_y = dealer_y + label_height + card_area_padding
    num_dealer = len(dealer_cards)
    dealer_cards_width = num_dealer * card_w + (num_dealer - 1) * spacing
    dealer_cards_x = dealer_area_x + (card_area_width - dealer_cards_width) // 2
     
    for i, (rank, suit) in enumerate(dealer_cards):
        x = dealer_cards_x + i * (card_w + spacing)
        if hide_dealer and i == 1:
            card_back = Image.new('RGBA', (card_w, card_h), (70, 90, 120, 255))
            card_back = add_rounded_corners(card_back, corner_radius)
            back_draw = ImageDraw.Draw(card_back)
            pattern_color = (90, 110, 140)
            for y_line in range(15, card_h - 15, 25):
                back_draw.line([(15, y_line), (card_w - 15, y_line)], fill=pattern_color, width=3)
            img.paste(card_back, (x, dealer_cards_y), card_back)
            continue
        card_bg = Image.new('RGBA', (card_w, card_h), (255, 255, 255, 255))
        card_bg = add_rounded_corners(card_bg, corner_radius)
        card_img_path = os.path.join(BLACKJACK_ASSETS, f"{rank}_of_{suit}.png")
        try:
            if os.path.exists(card_img_path):
                card_img = Image.open(card_img_path).convert("RGBA")
                card_img = card_img.resize((card_w, card_h), Image.LANCZOS)
                final_card = Image.new('RGBA', (card_w, card_h), (255, 255, 255, 255))
                final_card = add_rounded_corners(final_card, corner_radius)
                final_card.paste(card_img, (0, 0), card_img)
            else:
                final_card = card_bg
        except:
            final_card = card_bg
        img.paste(final_card, (x, dealer_cards_y), final_card)
     
    info_y = height - 70
    bet_box_width = 200
    bet_box_height = 50
    bet_box_x = 60
    bet_box = Image.new('RGBA', (bet_box_width, bet_box_height), (0, 0, 0, 180))
    bet_box = add_rounded_corners(bet_box, 8)
    img.paste(bet_box, (bet_box_x, info_y), bet_box)
    draw.text((bet_box_x + 15, info_y + 8), "BET", fill=(150, 150, 150), font=font_small)
    bet_text = f"{bet_amount}" if bet_amount > 0 else "0"
    bet_value_bbox = draw.textbbox((0, 0), bet_text, font=font_info)
    bet_value_w = bet_value_bbox[2] - bet_value_bbox[0]
    draw.text((bet_box_x + bet_box_width - bet_value_w - 15, info_y + 5), bet_text, fill=(241, 196, 15), font=font_info)
     
    profit_box_x = width - bet_box_width - 60
    profit_box = Image.new('RGBA', (bet_box_width, bet_box_height), (0, 0, 0, 180))
    profit_box = add_rounded_corners(profit_box, 8)
    img.paste(profit_box, (profit_box_x, info_y), profit_box)
    draw.text((profit_box_x + 15, info_y + 8), "PROFIT", fill=(150, 150, 150), font=font_small)
    profit_sign = "+" if profit_amount > 0 else "-" if profit_amount < 0 else ""
    profit_text = f"{profit_sign}{abs(profit_amount)}" if profit_amount != 0 else "0"
    profit_color = (46, 204, 113) if profit_amount > 0 else (220, 53, 69) if profit_amount < 0 else (200, 200, 200)
    profit_value_bbox = draw.textbbox((0, 0), profit_text, font=font_info)
    profit_value_w = profit_value_bbox[2] - profit_value_bbox[0]
    draw.text((profit_box_x + bet_box_width - profit_value_w - 15, info_y + 5), profit_text, fill=profit_color, font=font_info)
     
    img_bytes = io.BytesIO()
    img.save(img_bytes, format='PNG')
    img_bytes.seek(0)
    return img_bytes


class BlackjackView(discord.ui.View):
    def __init__(self, bot, user_id, bet, player_cards, dealer_cards, username, pf_seeds, force_loss):
        super().__init__(timeout=180)
        self.bot = bot
        self.user_id = user_id
        self.bet = bet
        self.player_cards = player_cards
        self.dealer_cards = dealer_cards
        self.username = username
        self.pf_seeds = pf_seeds
        self.message = None
        self.finished = False
        self.force_loss = force_loss

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("❌ Not your game.", ephemeral=True)
            return False
        if self.finished:
            await interaction.response.send_message("❌ Game finished.", ephemeral=True)
            return False
        return True

    async def update_game_image(self, interaction: discord.Interaction, hide_dealer=True):
        await interaction.response.defer()
        img_bytes = await asyncio.to_thread(create_blackjack_image_sync, self.player_cards, self.dealer_cards, hide_dealer, self.username, self.bet, 0)
        file = discord.File(img_bytes, filename="blackjack.png")
        player_total = hand_value(self.player_cards)
        dealer_total = hand_value(self.dealer_cards)
        player_display = format_card_display(self.player_cards)
        dealer_display = format_card_display(self.dealer_cards[:1]) + " 🂠" if hide_dealer else format_card_display(self.dealer_cards)
        if hide_dealer:
            desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display}"
        else:
            desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display} **(Total: {dealer_total})**"
        embed = discord.Embed(title=f"🃏 Blackjack — Bet: {self.bet} points", description=desc, colour=0x235A46)
        embed.set_image(url="attachment://blackjack.png")
        try:
            orig = await interaction.original_response()
            await orig.edit(embed=embed, attachments=[file], view=self)
        except:
            try:
                await orig.delete()
            except:
                pass
            await interaction.followup.send(embed=embed, file=file, view=self)

    async def end_game(self, interaction: discord.Interaction, result: str):
        if self.finished:
            return
        self.finished = True

        for item in self.children:
            item.disabled = True

        bet = self.bet

        if result == "blackjack":
            win = int(bet * 1.3)
            payout = bet + win
            profit = win
            change_balance(self.user_id, payout)
            await send_win_notification(self.bot, self.username, payout, "Blackjack")
            desc_text = f"<:yes:1462481851057967299> **Blackjack! You won {win} points**\n<:economy:1463920640770969641> **Payout:** {payout} points"
            colour = 0x2ecc71
            outcome = "win"
        elif result == "win":
            win = int(bet * 1.00)
            payout = bet + win
            profit = win
            change_balance(self.user_id, payout)
            await send_win_notification(self.bot, self.username, payout, "Blackjack")
            desc_text = f"<:yes:1462481851057967299> **You won {win} points**\n<:economy:1463920640770969641> **Payout:** {payout} points"
            colour = 0x2ecc71
            outcome = "win"
        elif result == "lose":
            profit = -bet
            desc_text = f"<:error_0:1462409087915524282> **You lose {bet} points**"
            colour = 0xe74c3c
            payout = 0
            outcome = "loss"
        else:
            profit = 0
            change_balance(self.user_id, bet)
            desc_text = f"<:yes:1462481851057967299> **TIE — Bet refunded**"
            colour = 0x3498db
            payout = bet
            outcome = "tie"

        game_id = None
        if self.pf_seeds:
            seed_id, server_seed, client_seed, nonce, game_hash = self.pf_seeds
            player_total = hand_value(self.player_cards)
            dealer_total = hand_value(self.dealer_cards)
            player_display = format_card_display(self.player_cards)
            dealer_display = format_card_display(self.dealer_cards)
            outcome_details = (
                f"Player cards: {player_display} ({player_total})\n"
                f"Dealer cards: {dealer_display} ({dealer_total})\n"
                f"Result: {result.upper()}"
            )
            log_game(self.bot, self.user_id, "blackjack", outcome, bet, payout, seed_id, client_seed, nonce, game_hash, outcome_details)
            await asyncio.sleep(0.1)
            try:
                conn = get_conn()
                row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (self.user_id,)).fetchone()
                game_id = row[0] if row else None
            except Exception as e:
                print(f"[blackjack] Error getting game_id: {e}")

        await interaction.response.defer()
        img_bytes = await asyncio.to_thread(create_blackjack_image_sync, self.player_cards, self.dealer_cards, False, self.username, bet, profit)
        file = discord.File(img_bytes, filename="blackjack_final.png")
        player_total = hand_value(self.player_cards)
        dealer_total = hand_value(self.dealer_cards)
        player_display = format_card_display(self.player_cards)
        dealer_display = format_card_display(self.dealer_cards)
        desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display} **(Total: {dealer_total})**\n\n{desc_text}"
        embed = discord.Embed(title="🃏 Blackjack — Final Result", description=desc, colour=colour)
        embed.set_image(url="attachment://blackjack_final.png")
        if game_id:
            bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
            embed.set_footer(text=f"🔐 Provably Fair | Game ID: #{game_id}", icon_url=bot_avatar)
        else:
            embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
        try:
            orig = await interaction.original_response()
            await orig.edit(embed=embed, attachments=[file], view=self)
        except:
            try:
                await orig.delete()
            except:
                pass
            await interaction.followup.send(embed=embed, file=file)

    def dealer_play(self):
        if self.force_loss:
            player_total = hand_value(self.player_cards)
            target = min(player_total + 1, 21)
            while hand_value(self.dealer_cards) < target:
                self.dealer_cards.append(draw_card())
                dealer_val = hand_value(self.dealer_cards)
                if dealer_val > player_total and dealer_val <= 21:
                    break
                if dealer_val >= 19:
                    break
            dealer_val = hand_value(self.dealer_cards)
            if dealer_val <= player_total:
                needed = min(player_total - dealer_val + 1, 11)
                if needed <= 11:
                    for rank in ["ace", "king", "queen", "jack", "10", "9", "8", "7", "6", "5", "4", "3", "2"]:
                        test_cards = self.dealer_cards + [(rank, "hearts")]
                        test_val = hand_value(test_cards)
                        if test_val > player_total and test_val <= 21:
                            self.dealer_cards.append((rank, "hearts"))
                            break
        else:
            while hand_value(self.dealer_cards) < 17:
                self.dealer_cards.append(draw_card())

    @discord.ui.button(label="HIT", style=discord.ButtonStyle.green)
    async def hit(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.interaction_check(interaction):
            return
        self.player_cards.append(draw_card())
        player_total = hand_value(self.player_cards)
        if player_total > 21:
            await self.end_game(interaction, "lose")
            return
        if player_total == 21:
            self.dealer_play()
            dealer_total = hand_value(self.dealer_cards)
            result = "tie" if (dealer_total == 21 and len(self.dealer_cards) == 2) else "win"
            await self.end_game(interaction, result)
            return
        await self.update_game_image(interaction, hide_dealer=True)

    @discord.ui.button(label="STAND", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.interaction_check(interaction):
            return
        self.dealer_play()
        player_total = hand_value(self.player_cards)
        dealer_total = hand_value(self.dealer_cards)
        if dealer_total > 21:
            result = "win"
        elif dealer_total > player_total:
            result = "lose"
        elif dealer_total < player_total:
            result = "blackjack" if is_blackjack(self.player_cards) else "win"
        else:
            result = "tie"
        await self.end_game(interaction, result)


class Blackjack(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="bj")
    async def bj(self, ctx, amount: str = None):
        if amount is None:
            embed = discord.Embed(title="<:error_0:1462409087915524282> **Invalid Usage!**", description=("**Usage:** `.bj <bet>`\n" "**Example:** `.bj 100` or `.bj max`"), color=0xe74c3c)
            embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
            return await ctx.reply(embed=embed, mention_author=True)

        ensure_user(ctx.author.id)
        bal = get_balance(ctx.author.id)

        if amount.lower() == "all":
            bet = bal
        elif amount.lower() == "max":
            bet = bal
        elif amount.lower() == "half":
            bet = bal // 2
        else:
            try:
                bet = int(amount)
            except ValueError:
                embed = discord.Embed(title="<:error_0:1462409087915524282> **Invalid Bet!**", description="Please enter a valid positive number, `max`, `all`, or `half`.", color=0xe74c3c)
                embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
                return await ctx.reply(embed=embed, mention_author=True)

        if bet <= 0:
            embed = discord.Embed(title="<:error_0:1462409087915524282> **Invalid Bet!**", description="Bet must be greater than 0.", color=0xe74c3c)
            embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
            return await ctx.reply(embed=embed, mention_author=True)

        if bet > bal:
            embed = discord.Embed(title="<:error_0:1462409087915524282> **Insufficient Balance!**", description=f"You only have **{bal}** points.", color=0xe74c3c)
            embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
            return await ctx.reply(embed=embed, mention_author=True)

        if await check_limit(ctx, bet): return
        change_balance(ctx.author.id, -bet)
        add_wager(ctx.author.id, bet)
        
        # --- CORRECT PLACEMENT HERE ---
        # Variable is 'bet', not 'bet_amount'
        track_affiliate_commission(ctx.author.id, bet)
        # ------------------------------
        
        add_rakeback(ctx.author.id, bet * 0.01)
        pf_seeds = get_game_seeds(self.bot, ctx.author.id)
        force_loss = check_profit_loss(self.bot, ctx.author.id, bet)
        player_cards = [draw_card(), draw_card()]
        dealer_cards = [draw_card(), draw_card()]

        if force_loss and is_blackjack(player_cards):
            player_cards = [draw_card(), draw_card()]
            while is_blackjack(player_cards):
                player_cards = [draw_card(), draw_card()]

        player_total = hand_value(player_cards)
        dealer_total = hand_value(dealer_cards)

        if is_blackjack(player_cards):
            img_bytes = await asyncio.to_thread(create_blackjack_image_sync, player_cards, dealer_cards, False, ctx.author.display_name, bet, 0)
            file = discord.File(img_bytes, filename="blackjack_final.png")
            player_display = format_card_display(player_cards)
            dealer_display = format_card_display(dealer_cards)
            game_id = None
            if is_blackjack(dealer_cards):
                change_balance(ctx.author.id, bet)
                desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display} **(Total: {dealer_total})**\n\n<:yes:1462481851057967299> **TIE — Bet refunded**"
                colour = 0x3498db
                outcome = "tie"
                payout = bet
            else:
                win = int(bet * 1.3)
                payout = bet + win
                change_balance(ctx.author.id, payout)
                await send_win_notification(self.bot, ctx.author.id, ctx.author.display_name, payout, "Blackjack")
                desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display} **(Total: {dealer_total})**\n\n<:yes:1462481851057967299> **Blackjack! You won {win} points**\n<:economy:1463920640770969641> **Payout:** {payout} points"
                colour = 0x2ecc71
                outcome = "win"
            if pf_seeds:
                seed_id, server_seed, client_seed, nonce, game_hash = pf_seeds
                outcome_details = (f"Player cards: {player_display} ({player_total})\n" f"Dealer cards: {dealer_display} ({dealer_total})\n" f"Result: BLACKJACK")
                log_game(self.bot, ctx.author.id, "blackjack", outcome, bet, payout, seed_id, client_seed, nonce, game_hash, outcome_details)
                await asyncio.sleep(0.1)
                try:
                    conn = get_conn()
                    row = conn.execute("SELECT MAX(id) FROM game_results WHERE user_id = ?", (ctx.author.id,)).fetchone()
                    game_id = row[0] if row else None
                except Exception as e:
                    print(f"[blackjack] Error getting game_id: {e}")
            embed = discord.Embed(title="🃏 Blackjack — Final Result", description=desc, colour=colour)
            embed.set_image(url="attachment://blackjack_final.png")
            if game_id:
                bot_avatar = self.bot.user.avatar.url if self.bot.user.avatar else None
                embed.set_footer(text=f"🔐 Provably Fair | Game ID: #{game_id}", icon_url=bot_avatar)
            else:
                embed.set_footer(text=self.bot.user.name if self.bot.user else "AutoBet", icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None)
            return await ctx.reply(embed=embed, file=file, mention_author=True)

        img_bytes = await asyncio.to_thread(create_blackjack_image_sync, player_cards, dealer_cards, True, ctx.author.display_name, bet, 0)
        file = discord.File(img_bytes, filename="blackjack.png")
        player_display = format_card_display(player_cards)
        dealer_display = format_card_display(dealer_cards[:1]) + " 🂠"
        desc = f"**Your cards:** {player_display} **(Total: {player_total})**\n**Dealer cards:** {dealer_display}"
        embed = discord.Embed(title=f"🃏 Blackjack — Bet: {bet} points", description=desc, colour=0x235A46)
        embed.set_image(url="attachment://blackjack.png")
        view = BlackjackView(self.bot, ctx.author.id, bet, player_cards, dealer_cards, ctx.author.display_name, pf_seeds, force_loss)
        msg = await ctx.reply(embed=embed, file=file, view=view, mention_author=True)
        view.message = msg

async def setup(bot):
    await bot.add_cog(Blackjack(bot))