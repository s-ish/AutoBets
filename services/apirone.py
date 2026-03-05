import aiohttp
import logging
import json
from pathlib import Path
from typing import List, Dict, Any

# ---------------- PATHS ----------------
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.json"
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

# ---------------- CONFIG ----------------
with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    config = json.load(f)

APIRONE_WALLET_ID = config["APIRONE_WALLET_ID"]
APIRONE_TRANSFER_KEY = config["APIRONE_TRANSFER_KEY"]
CALLBACK_URL = config.get("CALLBACK_URL", "")

APIRONE_BASE = "https://apirone.com/api/v2"

# ---------------- LOGGING ----------------
logging.basicConfig(
    filename=str(LOG_DIR / "errors.log"),
    level=logging.ERROR,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

# ---------------- API ----------------

async def create_deposit_address() -> str:
    """
    Create a new deposit address with callback URL
    """
    url = f"{APIRONE_BASE}/wallets/{APIRONE_WALLET_ID}/addresses"
    headers = {"Authorization": f"Bearer {APIRONE_TRANSFER_KEY}"}
    
    payload = {}
    
    # Add callback URL if configured
    if CALLBACK_URL:
        payload["callback"] = {
            "url": CALLBACK_URL,
            "data": {}
        }
    
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload, headers=headers, timeout=30) as resp:
            data = await resp.json()
            if resp.status != 200 or "address" not in data:
                logging.error(f"Create address failed: {data}")
                raise RuntimeError("Failed to create deposit address")
            
            logging.info(f"Created address: {data['address']}")
            if CALLBACK_URL:
                logging.info(f"Callback URL set: {CALLBACK_URL}")
            
            return data["address"]


async def get_wallet_history(limit: int = 50) -> List[Dict[str, Any]]:
    """
    Get wallet transaction history from Apirone.
    Returns list of transactions with deposits (type='receipt') and withdrawals (type='payment')
    """
    url = f"{APIRONE_BASE}/wallets/{APIRONE_WALLET_ID}/history"
    headers = {"Authorization": f"Bearer {APIRONE_TRANSFER_KEY}"}
    params = {"limit": limit}

    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, params=params, timeout=30) as resp:
            if resp.status != 200:
                logging.error(f"Get wallet history failed: {resp.status}")
                return []
            data = await resp.json()
            return data.get("items", [])


async def send_withdrawal(address: str, amount_ltc: float) -> str:
    """
    Send LTC withdrawal via Apirone API with transfer-key
    
    Args:
        address: Litecoin address to send to
        amount_ltc: Amount in LTC (will be converted to satoshis)
    
    Returns:
        str: Transaction ID (txid) if successful
    
    Raises:
        RuntimeError: If withdrawal fails
    """
    if not APIRONE_WALLET_ID:
        raise RuntimeError("APIRONE_WALLET_ID not configured")
    
    if not APIRONE_TRANSFER_KEY:
        raise RuntimeError("APIRONE_TRANSFER_KEY not configured")
    
    # Convert LTC to satoshis (1 LTC = 100,000,000 satoshis)
    satoshis = int(amount_ltc * 100_000_000)
    
    if satoshis <= 0:
        raise RuntimeError("Amount too small")
    
    url = f"{APIRONE_BASE}/wallets/{APIRONE_WALLET_ID}/transfer"
    
    headers = {
        "Content-Type": "application/json"
    }
    
    # Payload with transfer-key for protected wallets
    payload = {
        "transfer-key": APIRONE_TRANSFER_KEY,
        "destinations": [
            {
                "address": address,
                "amount": satoshis
            }
        ]
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=30) as response:
                data = await response.json()
                
                print(f"[DEBUG] Withdraw response status: {response.status}")
                print(f"[DEBUG] Withdraw response data: {data}")
                
                if response.status == 200:
                    # Check for txid in different possible locations
                    txid = data.get("txid") or (data.get("txs", [None])[0] if data.get("txs") else None)
                    
                    if txid:
                        print(f"✅ Withdrawal successful: {txid}")
                        logging.info(f"Withdrawal successful: {txid}")
                        return txid
                    else:
                        print(f"⚠️ Success but no txid found in response")
                        raise RuntimeError("No transaction ID in response")
                else:
                    error_msg = data.get("message", f"Status {response.status}")
                    print(f"❌ Withdraw failed: {data}")
                    logging.error(f"Withdraw failed: {data}")
                    raise RuntimeError(f"Withdrawal failed: {error_msg}")
                    
    except aiohttp.ClientError as e:
        print(f"❌ Network error: {e}")
        logging.error(f"Network error: {e}")
        raise RuntimeError(f"Network error: {str(e)}")
    except RuntimeError:
        raise
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        logging.error(f"Unexpected error: {e}")
        raise RuntimeError(f"Unexpected error: {str(e)}")