import discord
from discord.ext import commands
from datetime import datetime
import json
from pathlib import Path
from services.rates import get_ltc_price, points_to_ltc, points_to_usd
from cogs.privacy import is_user_private

# ---------------- CONFIG ----------------
BASE_DIR = Path(__file__).resolve().parent.parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

WINS_CHANNEL_ID = config.get("WINS_CHANNEL_ID")

# ======================================================
# WIN NOTIFICATION
# ======================================================

async def send_win_notification(bot, user_id: int, user_name: str, won_amt: int, game: str):
    """
    Send a win notification to the wins channel
    
    Args:
        bot: Discord bot instance
        user_id: Winner's user ID
        user_name: Winner's display name
        won_amt: Amount won in points
        game: Game name (e.g., "Tic Tac Toe", "Roulette", etc.)
    """
    
    # --- ADDED PRIVACY LOGIC ---
    # We pass user_id now to check database
    if is_user_private(user_id):
        display_name = "Anonymous"
    else:
        display_name = user_name
    # ---------------------------
    
    if not WINS_CHANNEL_ID:
        return
    
    try:
        channel = bot.get_channel(int(WINS_CHANNEL_ID))
        if not channel:
            return
        
        # Update the message string to use display_name instead of user_name
        message = f"<:Money1:1463919711472455781> **{display_name}** just won **{won_amt}** points in **{game}**!"
        await channel.send(message)
    except Exception as e:
        print(f"Error sending win notification: {e}")

# ======================================================
# WITHDRAWAL LOG
# ======================================================

async def send_withdrawal_log(bot, user, points: int, ltc_amount: float, txid: str, address: str):
    """
    Send a withdrawal log embed to the wins channel
    
    Args:
        bot: Discord bot instance
        user: Discord user object
        points: Points withdrawn
        ltc_amount: LTC amount sent
        txid: Transaction ID
        address: Litecoin address
    """
    
    if not WINS_CHANNEL_ID:
        print("[Withdrawal Log] WINS_CHANNEL_ID not set in config")
        return
    
    try:
        channel = bot.get_channel(int(WINS_CHANNEL_ID))
        if not channel:
            print(f"[Withdrawal Log] Channel {WINS_CHANNEL_ID} not found")
            return
        
        # Get USD value
        try:
            ltc_price = await get_ltc_price()
            usd_value = ltc_amount * ltc_price
        except:
            usd_value = 0.0
        
        # Create blockchair link
        blockchair_link = f"https://blockchair.com/litecoin/transaction/{txid}"
        
        embed = discord.Embed(
            description=(
                f"<:yes:1462481851057967299> **{user.display_name}** has successfully withdrawn **{points}** points, "
                f"approx **{ltc_amount:.8f} LTC** (${usd_value:.2f} USD)!\n\n"
                f"<:games:1463927138595115120> **TX HASH:** `{txid}`\n"
                f"<:games:1463927138595115120> **View TX:** [Blockchair]({blockchair_link})"
            ),
            color=0x00ff00  # Green
        )
        
        # ✅ FIXED FOOTER
        embed.set_footer(
            text=bot.user.name,
            icon_url=bot.user.avatar.url if bot.user and bot.user.avatar else None
        )
        
        await channel.send(embed=embed)
        print(f"[Withdrawal Log] Sent log for {user.display_name} - {points} points")
    except Exception as e:
        print(f"[Withdrawal Log] Error sending withdrawal log: {e}")

# ======================================================
# COG (for bot loading)
# ======================================================

class Vouches(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

async def setup(bot):
    await bot.add_cog(Vouches(bot))