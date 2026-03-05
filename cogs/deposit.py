import discord
from discord.ext import commands
import datetime
import logging
import os

from services.apirone import create_deposit_address
from services.rates import get_ltc_price
from services.db import (
    ensure_user,
    get_deposit_address,
    set_deposit_address
)

# ---------- LOGGING ----------
LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    filename=os.path.join(LOG_DIR, "deposit.log"),
    level=logging.DEBUG,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


class Deposit(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="deposit", aliases=["dep"])
    async def deposit(self, ctx):
        ensure_user(ctx.author.id)

        # ---------- SERVER EMBED ----------
        embed = discord.Embed(
            title="<:crypto:1462091052155404447> Select Crypto!",
            description=(
                "<:Money1:1463919711472455781> Choose Your Preferred Cryptocurrency "
                "For Deposit From The Options Below! Each Option Provides Secure "
                "And Fast Transactions With Real-Time Conversion Rates!\n\n"
                "<:ltc:1444670686194041013> **LTC**"
            ),
            color=discord.Color.green()
        )

        # ✅ FIXED FOOTER
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await ctx.reply(
            embed=embed,
            view=DepositServerView(self.bot, ctx.author.id)
        )


# ---------- SERVER VIEW ----------
class DepositServerView(discord.ui.View):
    def __init__(self, bot, uid: int):
        super().__init__(timeout=60)
        self.bot = bot
        self.uid = uid

    @discord.ui.button(
        label="LTC",
        emoji="<:ltc:1444670686194041013>",
        style=discord.ButtonStyle.primary
    )
    async def ltc(self, interaction: discord.Interaction, button):
        if interaction.user.id != self.uid:
            await interaction.response.send_message(
                "❌ This button is not for you.",
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        try:
            ensure_user(self.uid)

            address = get_deposit_address(self.uid)
            if not address:
                logging.info(f"Creating new deposit address for user {self.uid}")
                address = await create_deposit_address()
                set_deposit_address(self.uid, address)
                logging.info(f"Created address {address} for user {self.uid}")

            price = await get_ltc_price()
            price_text = f"${price:.2f}" if price > 0 else "Unavailable"

            # ---------- DM EMBED ----------
            dm_embed = discord.Embed(
                title="<:ltc:1444670686194041013> LiteCoin Deposit address",
                description=(
                    "<:peoples:1462417223586152630> **Your Permanent Deposit Address:**\n"
                    f"`{address}`\n\n"
                    "<:economy:1463920640770969641> **Conversion Rate:** $1 = 100 points\n"
                    f"<:ltc:1444670686194041013> **Current LTC Price:** {price_text}\n"
                    "<:deposito:1463919241093714023> **Minimum Deposit:** $0.10 (10 points)\n"
                    "<:Loss:1463923705196449948> **Processing:** Instant via webhook\n\n"
                    "<:litecoin:1463922787201847528> This address is permanent and stays forever!\n"
                    "Deposits are credited instantly when detected by Apirone."
                ),
                color=discord.Color.green()
            )

            # ✅ FIXED FOOTER
            dm_embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            try:
                user = await self.bot.fetch_user(self.uid)
                
                # Send DM embed
                await user.send(embed=dm_embed)
                
                # Send follow-up message with just the address
                await user.send(f"{address}")

                await interaction.followup.send(
                    "⚠️ Deposit information sent to your DMs, if you dont get it pls enable DMs."
                )

            except discord.Forbidden:
                await interaction.followup.send(
                    "❌ I can't DM you. Please enable DMs and try again.",
                    ephemeral=True
                )

        except Exception as e:
            logging.exception(f"Deposit button error for user {self.uid}: {e}")
            await interaction.followup.send(
                "❌ Failed to generate deposit address.",
                ephemeral=True
            )


async def setup(bot):
    await bot.add_cog(Deposit(bot))