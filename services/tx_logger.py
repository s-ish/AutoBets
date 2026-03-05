import discord
import json
from pathlib import Path

# ---------------- CONFIG ----------------
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    _config = json.load(f)

TX_LOG_CHANNEL_ID = _config.get("TX_LOG_CHANNEL_ID")


# ---------------- TX LOGGER ----------------
async def send_tx_log(
    bot: discord.Client,
    user: discord.User,
    tx_type: str,
    points: int,
    ltc_amount: float,
    address: str,
    txid: str
):
    if not TX_LOG_CHANNEL_ID:
        return

    channel = bot.get_channel(int(TX_LOG_CHANNEL_ID))
    if not channel:
        return

    embed = discord.Embed(
        title=f"💰 {tx_type} Logged",
        color=discord.Color.white() if tx_type.lower() == "deposit" else discord.Color.orange()
    )

    embed.add_field(name="👥 User", value=f"{user} (`{user.id}`)", inline=False)
    embed.add_field(name="💸 Points", value=str(points), inline=True)
    embed.add_field(name="💎 LTC", value=f"{ltc_amount:.8f}", inline=True)
    embed.add_field(name="📨 Address", value=address, inline=False)
    embed.add_field(name="🌍 TX", value=f"`https://blockchair.com/litecoin/transaction/{txid}`", inline=False)

    await channel.send(embed=embed)