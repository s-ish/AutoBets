import aiohttp
import json
from pathlib import Path

# ---------------- CONFIG ----------------
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "config.json"

with open(CONFIG_PATH, "r", encoding="utf-8") as f:
    _config = json.load(f)

POINT_VALUE_USD = _config.get("POINT_VALUE_USD", 0.01)

# ---------------- PRICE FETCH ----------------
async def get_ltc_price() -> float:
    """
    Fetch current Litecoin (LTC) price in USD from CoinGecko.
    Returns price as float, or 0.0 if failed.
    """
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.coingecko.com/api/v3/simple/price"
                "?ids=litecoin&vs_currencies=usd",
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return float(data.get("litecoin", {}).get("usd", 0.0))
                else:
                    print(f"[rates] CoinGecko returned status {resp.status}")
                    return 0.0
    except Exception as e:
        print(f"[rates] Error fetching LTC price: {e}")
        return 0.0


# ---------------- CONVERSIONS ----------------
def points_to_usd(points: int) -> float:
    """
    Convert points to USD using config rate.
    """
    return points * POINT_VALUE_USD


def usd_to_points(usd: float) -> int:
    """
    Convert USD to points.
    Floor conversion to avoid rounding up.
    """
    if usd <= 0:
        return 0
    return int(usd / POINT_VALUE_USD)


def ltc_to_usd(ltc: float, ltc_price: float) -> float:
    """
    Convert LTC to USD using current LTC price.
    """
    if ltc <= 0 or ltc_price <= 0:
        return 0.0
    return ltc * ltc_price


def ltc_to_points(ltc: float, ltc_price: float) -> int:
    """
    Convert LTC to points using current price.
    """
    usd = ltc_to_usd(ltc, ltc_price)
    return usd_to_points(usd)


def points_to_ltc(points: int, ltc_price: float) -> float:
    """
    Convert points to LTC using current price.
    """
    if points <= 0 or ltc_price <= 0:
        return 0.0
    usd = points_to_usd(points)
    return usd / ltc_price