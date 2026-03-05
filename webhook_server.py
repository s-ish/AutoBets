from aiohttp import web
import discord
import logging
import json
from pathlib import Path
from datetime import datetime

from services.rates import get_ltc_price, ltc_to_points
from services.db import (
    tx_exists,
    save_deposit,
    get_all_users_with_deposit_address
)

# ----------------------------
# LOGGING SETUP
# ----------------------------
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# Main webhook log (errors only)
logging.basicConfig(
    filename=str(LOG_DIR / "webhook.log"),
    level=logging.ERROR,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# Separate callback log (only callback data)
callback_logger = logging.getLogger('callback')
callback_logger.setLevel(logging.INFO)
callback_handler = logging.FileHandler(LOG_DIR / "callback.log")
callback_handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
callback_logger.addHandler(callback_handler)
callback_logger.propagate = False

console = logging.StreamHandler()
console.setLevel(logging.INFO)
logging.getLogger('').addHandler(console)

# ----------------------------
# WEBHOOK HANDLER
# ----------------------------
class WebhookServer:
    def __init__(self, bot, port=10841):
        self.bot = bot
        self.port = port
        self.app = web.Application()
        self.app.router.add_post('/apirone/callback', self.handle_callback)
        self.app.router.add_get('/health', self.health_check)
        
    async def health_check(self, request):
        """Simple health check endpoint"""
        return web.Response(status=200, text="Webhook server is running!")
        
    async def handle_callback(self, request):
        try:
            data = await request.json()
            
            # Log callback to separate file
            callback_logger.info("="*60)
            callback_logger.info("📥 NEW CALLBACK RECEIVED")
            callback_logger.info(json.dumps(data, indent=2))
            callback_logger.info("="*60)
            
            # Apirone field names
            address = data.get("input_address") or data.get("address")
            txid = data.get("input_transaction_hash") or data.get("txid") or data.get("hash")
            amount = data.get("value") or data.get("amount")
            confirmations = data.get("confirmations", 0)
            
            if not address or not txid or amount is None:
                callback_logger.info(f"❌ MISSING FIELDS - address: {address}, txid: {txid}, amount: {amount}")
                return web.Response(status=200, text="OK - Missing fields")
            
            # Check if already processed
            if tx_exists(txid):
                callback_logger.info(f"ℹ️ ALREADY PROCESSED - txid: {txid}")
                return web.Response(status=200, text="OK - already processed")
            
            # Find user by address
            user_id = None
            all_users = get_all_users_with_deposit_address()
            
            for row in all_users:
                if row["address"] == address:
                    user_id = row["user_id"]
                    break
            
            if not user_id:
                callback_logger.info(f"⚠️ ADDRESS NOT FOUND - {address}")
                return web.Response(status=200, text="OK - address not found")
            
            # Convert amount
            ltc_amount = amount / 1e8
            
            # Get price
            price = await get_ltc_price()
            
            if price <= 0:
                logging.error(f"❌ PRICE FETCH FAILED")
                callback_logger.info(f"❌ PRICE UNAVAILABLE")
                return web.Response(status=500, text="Price unavailable")
            
            # Calculate points
            points = ltc_to_points(ltc_amount, price)
            
            if points <= 0:
                callback_logger.info(f"⚠️ AMOUNT TOO SMALL - {ltc_amount} LTC = {points} points")
                return web.Response(status=200, text="OK - amount too small")
            
            # Save deposit
            save_deposit(user_id, txid, ltc_amount, points)
            callback_logger.info(f"✅ CREDITED - User: {user_id} | Points: {points} | LTC: {ltc_amount}")
            
            # Send DM notification to user
            try:
                user_obj = await self.bot.fetch_user(user_id)
                
                dm_embed = discord.Embed(
                    title="<a:money:1444671668109840434> Deposit Confirmed!",
                    description=(
                        f"<:ltc:1444670686194041013> **Deposited:** {ltc_amount} LTC\n"
                        f"<:litecoin:1463922787201847528> **Credited:** {points} points\n\n"
                        f"**Transaction ID:**\n`{txid[:32]}...`\n\n"
                        f"<:Loss:1463923705196449948> Your balance has been updated instantly!"
                    ),
                    color=discord.Color.green()
                )
                dm_embed.set_footer(
                    text=self.bot.user.name,
                    icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
                )
                
                await user_obj.send(embed=dm_embed)
                callback_logger.info(f"📬 DM SENT TO USER")
            except discord.Forbidden:
                callback_logger.info(f"⚠️ Could not DM user (DMs disabled)")
            except Exception as e:
                logging.error(f"Failed to send DM: {e}", exc_info=True)
                callback_logger.info(f"❌ DM FAILED: {str(e)}")
            
            # Send log to channel
            try:
                from services.tx_logger import send_tx_log
                await send_tx_log(
                    bot=self.bot,
                    user=user_obj,
                    tx_type="Deposit",
                    points=points,
                    ltc_amount=ltc_amount,
                    address=address,
                    txid=txid
                )
                callback_logger.info(f"📤 TX LOG SENT TO CHANNEL")
            except Exception as e:
                logging.error(f"Failed to send tx log: {e}", exc_info=True)
                callback_logger.info(f"❌ TX LOG FAILED: {str(e)}")
            
            return web.Response(status=200, text="OK - credited")
            
        except json.JSONDecodeError as e:
            logging.error(f"Invalid JSON: {e}")
            callback_logger.info(f"❌ INVALID JSON")
            return web.Response(status=400, text="Invalid JSON")
        except Exception as e:
            logging.exception(f"Callback error: {e}")
            callback_logger.info(f"❌ ERROR: {str(e)}")
            return web.Response(status=500, text="Internal error")
    
    async def start(self):
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        print(f"🌐 Webhook server started on port {self.port}")
        print(f"📍 Callback endpoint: http://0.0.0.0:{self.port}/apirone/callback")
        print(f"📁 Callback logs: logs/callback.log")
        return runner