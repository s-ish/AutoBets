import discord
from discord.ext import commands
import datetime
import logging
import time
import json
from pathlib import Path
import os

from services.apirone import send_withdrawal
from services.rates import get_ltc_price, points_to_ltc
from services.db import ensure_user, get_balance, create_withdraw, change_balance
from services.tx_logger import send_tx_log
from cogs.extra.vouches import send_withdrawal_log

# ---------- PATHS ----------
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

MIN_WITHDRAW_POINTS = 80  # Minimum 20 points
WITHDRAW_COOLDOWN = config.get("WITHDRAW_COOLDOWN_MS", 120000) / 1000  # ms → sec
NETWORK_FEE_LTC = 0.0001  # Network fee in LTC
HOUSE_FEE_PERCENT = 0.05  # 5% house fee

# ---------- LOGGING ----------
LOG_DIR = Path("logs")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    filename=str(LOG_DIR / "errors.log"),
    level=logging.ERROR,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# Withdraw-specific log file
WITHDRAW_LOG_FILE = LOG_DIR / "withdrawals.log"


def log_withdrawal_to_file(user_id: int, username: str, points: int, ltc_amount: float, address: str, txid: str, status: str):
    """Log withdrawal details to a dedicated file"""
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_entry = (
        f"[{timestamp}] STATUS: {status} | "
        f"USER: {username} ({user_id}) | "
        f"POINTS: {points} | "
        f"LTC: {ltc_amount:.8f} | "
        f"ADDRESS: {address} | "
        f"TXID: {txid}\n"
    )
    
    with open(WITHDRAW_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(log_entry)


def is_valid_ltc_address(address: str) -> bool:
    """Validate Litecoin address format"""
    if not address:
        return False
    return address.startswith("L") or address.startswith("M") or address.startswith("ltc1")


class Withdraw(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cooldowns = {}  # uid -> last withdraw time

    @commands.command(name="withdraw", aliases=["wd"])
    async def withdraw(self, ctx, amount: str = None, address: str = None):
        uid = ctx.author.id
        ensure_user(uid)

        # ---------- INVALID USAGE ----------
        if amount is None or address is None:
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Usage",
                description=(
                    "<a:danger:1462728048867807336> You must specify the amount and the LTC address.\n\n"
                    "<:economy:1463920640770969641> **Correct Usage:**\n"
                    ".withdraw <amount> <ltc_address>\n\n"
                    "<:settings:1463917178150457365> **Example:**\n"
                    ".withdraw 150 ltc1qxxxx..."
                ),
                color=discord.Color.red()
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            await ctx.reply(embed=embed)
            return

        # ---------- VALIDATE ADDRESS ----------
        if not is_valid_ltc_address(address):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> Invalid Litecoin Address",
                description="Please provide a valid LTC address (starting with L, M, or ltc1).",
                color=discord.Color.red()
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            await ctx.reply(embed=embed)
            return

        # ---------- PARSE AMOUNT ----------
        balance = get_balance(uid)
        
        if amount.lower() == "all":
            points = balance
        else:
            try:
                points = int(amount)
            except ValueError:
                await ctx.reply("❌ Invalid amount. Please enter a number or 'all'.")
                return

        # ---------- VALIDATE AMOUNT ----------
        if points <= 0:
            await ctx.reply("❌ Invalid amount.")
            return

        # ---------- MIN WITHDRAW ----------
        if points < MIN_WITHDRAW_POINTS:
            await ctx.reply(f"❌ Minimum withdraw is **{MIN_WITHDRAW_POINTS}** points.")
            return

        # ---------- BALANCE ----------
        if points > balance:
            await ctx.reply("❌ You don't have enough balance.")
            return

        # ---------- COOLDOWN ----------
        now = time.time()
        if now - self.cooldowns.get(uid, 0) < WITHDRAW_COOLDOWN:
            await ctx.reply("⏳ Please wait before making another withdrawal.")
            return

        # ---------- CALCULATE FEES ----------
        # Apply 5% house fee
        house_fee = int(points * HOUSE_FEE_PERCENT)
        points_after_fee = points - house_fee

        # ---------- CONVERT AND CHECK AMOUNT ----------
        try:
            price = await get_ltc_price()
            total_ltc = points_to_ltc(points_after_fee, price)
            send_amount = total_ltc - NETWORK_FEE_LTC
            
            if send_amount <= 0:
                await ctx.reply("❌ Amount too small after fees deduction.")
                return
        except Exception as e:
            logging.exception("Price conversion error")
            await ctx.reply("❌ Failed to get LTC price. Please try again later.")
            return

        # ---------- PROCESSING ----------
        processing = discord.Embed(
            title="<:crypto:1462091052155404447> Withdraw Request Submitted",
            description=(
                "<:economy:1463920640770969641> Your withdrawal request has been requested via api.\n\n"
                f"<a:danger:1462728048867807336> Amount: `{points}` points\n"
                f"<a:danger:1462728048867807336> LTC Address: `{address}`\n\n"
                "<a:loading:1462410398195122186> Processing your request...\n"
                "Please wait for confirmation."
            ),
            color=discord.Color.orange()
        )
        processing.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        msg = await ctx.reply(embed=processing)

        # ---------- DEDUCT BALANCE FIRST ----------
        change_balance(uid, -points)

        try:
            # ---------- SEND ----------
            txid = await send_withdrawal(address, send_amount)

            if not txid:
                raise RuntimeError("No transaction ID returned")

            # ---------- DB ----------
            create_withdraw(uid, points, address)
            self.cooldowns[uid] = now

            # ---------- LOG TO FILE ----------
            log_withdrawal_to_file(
                user_id=uid,
                username=str(ctx.author),
                points=points,
                ltc_amount=send_amount,
                address=address,
                txid=txid,
                status="SUCCESS"
            )

            # ═══════════════════════════════════════════════════════
            #          ✅ TRACK WITHDRAWAL FOR AUTO PANIC
            # ═══════════════════════════════════════════════════════
            auto_panic_cog = self.bot.get_cog("AutoPanicMode")
            if auto_panic_cog:
                # Calculate USD value (send_amount is in LTC)
                amount_usd = send_amount * price
                auto_panic_cog.track_withdrawal(amount_usd)
                print(f"[AutoPanic] Tracked withdrawal: ${amount_usd:.2f} USD")

            # ---------- VOUCHES CHANNEL LOG ----------
            print(f"[Withdraw] Calling send_withdrawal_log for user {ctx.author.display_name}")
            await send_withdrawal_log(
                bot=self.bot,
                user=ctx.author,
                points=points,
                ltc_amount=send_amount,
                txid=txid,
                address=address
            )

            # ---------- DM SUCCESS ----------
            success_dm = discord.Embed(
                title="<:litecoin:1463922787201847528> Withdrawal Sent Successful",
                description=(
                    "<a:FlyingMoney:1462416858467663893> Your withdrawal has been completed successfully!\n\n"
                    f"<:economy:1463920640770969641> Amount Sent: `{points}` points\n"
                    f"<:economy:1463920640770969641> LTC Sent: `{send_amount:.8f}` LTC\n"
                    f"Address: `{address}`\n"
                    f"<:economy:1463920640770969641> Transaction hash : `{txid}`\n\n"
                    "<a:hearts1:1462729018104352822> Thank you for using AutoBet Casino!"
                ),
                color=discord.Color.green()
            )
            success_dm.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            try:
                await ctx.author.send(embed=success_dm)
            except discord.Forbidden:
                pass

            # ---------- SERVER SUCCESS ----------
            success_server = discord.Embed(
                title="<:yes:1462481851057967299> Withdrawal Sent!",
                description=(
                    "Your withdrawal has been successfully processed via apirone.\n"
                    "Check your DMs for transaction hash and other details!\n"
                    "Thank you for using Our Service."
                ),
                color=discord.Color.green()
            )
            success_server.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            await msg.edit(embed=success_server)

        except Exception as e:
            logging.exception("Withdraw error")
            
            # ---------- LOG FAILURE TO FILE ----------
            log_withdrawal_to_file(
                user_id=uid,
                username=str(ctx.author),
                points=points,
                ltc_amount=send_amount,
                address=address,
                txid="FAILED",
                status="FAILED"
            )
            
            # ---------- REFUND ON FAILURE ----------
            change_balance(uid, points)

            error = discord.Embed(
                title="❌ Withdrawal Failed",
                description=(
                    "Something went wrong while processing your withdrawal.\n"
                    "Your balance has been **refunded**."
                ),
                color=discord.Color.red()
            )
            error.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            await msg.edit(embed=error)


async def setup(bot):
    await bot.add_cog(Withdraw(bot))