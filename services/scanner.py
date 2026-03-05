import os
import logging
from discord.ext import tasks

from services.apirone import get_address_transactions
from services.rates import get_ltc_price, ltc_to_points
from services.db import (
    get_all_users_with_deposit_address,
    tx_exists,
    save_deposit
)
from services.tx_logger import send_tx_log

# ----------------------------
# LOGGING
# ----------------------------
LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    filename=os.path.join(LOG_DIR, "scanner_debug.log"),
    level=logging.DEBUG,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# Also log to console
console = logging.StreamHandler()
console.setLevel(logging.DEBUG)
logging.getLogger('').addHandler(console)

# ----------------------------
# DEPOSIT SCANNER
# ----------------------------
class DepositScanner:
    def __init__(self, bot):
        self.bot = bot

    @tasks.loop(seconds=30)
    async def run(self):
        try:
            logging.info("=== SCANNER LOOP STARTED ===")
            rows = get_all_users_with_deposit_address()
            logging.info(f"Found {len(rows) if rows else 0} users with deposit addresses")
            
            if not rows:
                return

            price = await get_ltc_price()
            logging.info(f"Current LTC price: ${price}")
            
            if price <= 0:
                logging.warning("Invalid LTC price, skipping this scan")
                return

            for row in rows:
                uid = row["user_id"]
                address = row["address"]

                logging.info(f"Checking address for user {uid}: {address}")

                if not address:
                    logging.warning(f"User {uid} has no address, skipping")
                    continue

                txs = await get_address_transactions(address)
                logging.info(f"User {uid} - Found {len(txs) if txs else 0} transactions")
                
                if not txs:
                    continue

                for idx, tx in enumerate(txs):
                    try:
                        logging.debug(f"User {uid} - Processing TX #{idx + 1}: {tx}")
                        
                        # ----------------------------
                        # PARSE APIRONE TX
                        # ----------------------------
                        txid = tx.get("txid") or tx.get("hash")
                        amount = tx.get("amount") or tx.get("value")
                        confirmations = tx.get("confirmations", 0)

                        logging.info(f"TX Details - txid={txid}, amount={amount}, confirmations={confirmations}")

                        if not txid or not amount:
                            logging.warning(f"Missing txid or amount, skipping: txid={txid}, amount={amount}")
                            continue

                        # ✅ FIX: Accept unconfirmed transactions (0 confirmations)
                        logging.info(f"TX {txid[:8]}... has {confirmations} confirmations")
                        
                        # Prevent duplicate credit
                        if tx_exists(txid):
                            logging.info(f"TX {txid[:8]}... already exists in database, skipping")
                            continue

                        # Convert LTC
                        ltc_amount = amount / 1e8
                        logging.info(f"Converted amount: {ltc_amount} LTC")
                        
                        if ltc_amount <= 0:
                            logging.warning(f"Invalid LTC amount: {ltc_amount}")
                            continue

                        points = ltc_to_points(ltc_amount, price)
                        logging.info(f"Points to credit: {points}")
                        
                        if points <= 0:
                            logging.warning(f"Invalid points: {points}")
                            continue

                        # ----------------------------
                        # CREDIT USER
                        # ----------------------------
                        logging.info(f"💰 CREDITING USER {uid}: {points} points ({ltc_amount} LTC)")
                        save_deposit(uid, txid, ltc_amount, points)
                        logging.info(f"✅ Successfully credited user {uid}")

                        # ----------------------------
                        # LOG TRANSACTION
                        # ----------------------------
                        try:
                            user_obj = await self.bot.fetch_user(uid)
                            await send_tx_log(
                                bot=self.bot,
                                user=user_obj,
                                tx_type="Deposit",
                                points=points,
                                ltc_amount=ltc_amount,
                                address=address,
                                txid=txid
                            )
                            logging.info(f"📤 Sent transaction log for user {uid}")
                        except Exception as e:
                            logging.error(f"Failed to send tx log for user {uid}: {e}")

                    except Exception as e:
                        logging.exception(
                            f"❌ Deposit scanner tx error | uid={uid} | address={address} | error={e}"
                        )

            logging.info("=== SCANNER LOOP COMPLETED ===\n")

        except Exception as e:
            logging.exception(f"❌ Deposit scanner loop error: {e}")

    def start(self):
        self.run.start()
        logging.info("🚀 Deposit scanner started")