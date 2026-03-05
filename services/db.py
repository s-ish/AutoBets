import sqlite3
import os
from datetime import datetime, timedelta
import calendar
import discord 
DB_PATH = "database/wallet.db"
os.makedirs("database", exist_ok=True)

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ======================================================
# INIT DATABASE
# ======================================================

def init_db():
    conn = get_conn()
    c = conn.cursor()

    # USERS 
    c.execute("""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    balance INTEGER DEFAULT 0,
    dep INTEGER DEFAULT 0,
    withs INTEGER DEFAULT 0,
    total_wagered INTEGER DEFAULT 0,
    monthly_wagered REAL DEFAULT 0,
    monthly_games INTEGER DEFAULT 0,
    last_reset_month TEXT,
    tips_sent INTEGER DEFAULT 0,
    tips_received INTEGER DEFAULT 0,
    rakeback REAL DEFAULT 0,
    last_rank_claimed INTEGER DEFAULT -1,
    is_private INTEGER DEFAULT 0,
    total_games INTEGER DEFAULT 0,
    daily_wagered INTEGER DEFAULT 0,
    last_wager_date TEXT
)
""")

    # CLAN TABLES
    c.execute("""
        CREATE TABLE IF NOT EXISTS clans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            owner_id INTEGER,
            clan_id_hex TEXT,
            description TEXT DEFAULT 'No description set.',
            created_at INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS clan_members (
            user_id INTEGER PRIMARY KEY,
            clan_id INTEGER,
            joined_at INTEGER,
            contribution INTEGER DEFAULT 0
        )
    """)

    # CLAN INVITES 
    c.execute("""
        CREATE TABLE IF NOT EXISTS clan_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            clan_id INTEGER NOT NULL,
            inviter_id INTEGER NOT NULL,
            invited_id INTEGER NOT NULL,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            UNIQUE(invited_id)
        )
    """)

    # DEPOSITS 
    c.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            txid TEXT PRIMARY KEY,
            user_id INTEGER,
            ltc REAL,
            points INTEGER,
            timestamp INTEGER DEFAULT 0
        )
    """)

    # WITHDRAWALS
    c.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            points INTEGER,
            addr TEXT
        )
    """)

    # APIRONE DEPOSIT ADDRESSES
    c.execute("""
        CREATE TABLE IF NOT EXISTS deposit_addresses (
            user_id INTEGER PRIMARY KEY,
            address TEXT NOT NULL
        )
    """)

    # CODES
    c.execute("""
        CREATE TABLE IF NOT EXISTS codes (
            code TEXT PRIMARY KEY,
            reward INTEGER NOT NULL,
            max_claims INTEGER NOT NULL,
            wager_req INTEGER NOT NULL,
            claimed INTEGER DEFAULT 0,
            created_by INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS code_claims (
            code TEXT,
            user_id INTEGER,
            PRIMARY KEY (code, user_id)
        )
    """)

    # MONTHLY CLAIMS
    c.execute("""
        CREATE TABLE IF NOT EXISTS monthly_claims (
            user_id INTEGER,
            claimed_month TEXT,
            claimed_at INTEGER,
            PRIMARY KEY (user_id, claimed_month)
        )
    """)

    conn.commit()
    conn.close()

# ======================================================
# USER ENSURE
# ======================================================

def ensure_user(uid: int):
    conn = get_conn()
    c = conn.cursor()
    current_month = datetime.now().strftime("%Y-%m")

    c.execute("""
INSERT OR IGNORE INTO users
(id, balance, dep, withs, total_wagered, monthly_wagered, monthly_games, last_reset_month,
tips_sent, tips_received, rakeback, last_rank_claimed, is_private, total_games, daily_wagered, last_wager_date)
VALUES (?, 0, 0, 0, 0, 0, 0, ?, 0, 0, 0, -1, 0, 0, 0, ?)
""", (uid, current_month, datetime.now().strftime("%Y-%m-%d")))

    conn.commit()
    conn.close()

# ======================================================
# BALANCE
# ======================================================

def get_balance(uid: int) -> int:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r["balance"] if r else 0

def change_balance(uid: int, amount: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET balance = balance + ? WHERE id=?", (amount, uid))
    conn.commit()
    conn.close()

def get_dep(uid: int) -> int:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT dep FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r["dep"] if r else 0

def get_with(uid: int) -> int:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT withs FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r["withs"] if r else 0

# ======================================================
# DEPOSITS / WITHDRAWALS
# ======================================================

def tx_exists(txid: str) -> bool:
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT 1 FROM deposits WHERE txid=?", (txid,))
    r = c.fetchone()
    conn.close()
    return r is not None

def save_deposit(uid: int, txid: str, ltc: float, points: int):
    """
    Saves a deposit and updates user balance.
    """
    ensure_user(uid)
    
    # 🛑 Ensure points is at least 1 if the deposit was valid
    # and force it to be a whole integer.
    actual_points = int(max(1, points))
    
    conn = get_conn()
    c = conn.cursor()

    try:
        # 1. Update User Balance and Total Deposited
        c.execute("""
            UPDATE users
            SET balance = balance + ?, 
                dep = dep + ?
            WHERE id = ?
        """, (actual_points, actual_points, uid))

        # 2. Log the deposit (House balance logic)
        c.execute("""
            INSERT INTO deposits(txid, user_id, ltc, points, timestamp)
            VALUES (?, ?, ?, ?, ?)
        """, (txid, uid, float(ltc), actual_points, int(datetime.now().timestamp())))

        conn.commit()
        print(f"💰 [DEPOSIT SUCCESS] User {uid} credited with {actual_points} points.")
        
    except Exception as e:
        print(f"❌ [DEPOSIT ERROR] {e}")
        conn.rollback()
    finally:
        conn.close()

def create_withdraw(uid: int, points: int, addr: str):
    bal = get_balance(uid)
    if bal < points:
        return False, bal

    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    UPDATE users
    SET balance = balance - ?, withs = withs + ?
    WHERE id=?
    """, (points, points, uid))

    c.execute("""
    INSERT INTO withdrawals(user_id, points, addr)
    VALUES (?, ?, ?)
    """, (uid, points, addr))

    conn.commit()
    conn.close()

    return True, bal - points

# ======================================================
# APIRONE ADDRESS HELPERS
# ======================================================

def get_deposit_address(uid: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT address FROM deposit_addresses WHERE user_id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r["address"] if r else None

def set_deposit_address(uid: int, address: str):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    INSERT INTO deposit_addresses(user_id, address)
    VALUES (?, ?)
    ON CONFLICT(user_id)
    DO UPDATE SET address=excluded.address
    """, (uid, address))

    conn.commit()
    conn.close()

def get_all_users_with_deposit_address():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT user_id, address FROM deposit_addresses")
    rows = c.fetchall()
    conn.close()
    return rows

# ======================================================
# WAGER / TIPS - HOOKED FOR CLAN SYSTEM
# ======================================================

def add_wager(uid: int, amount: int):
    """
    HOOKED: Updates user stats which clans then derive their totals from.
    Also increments clan contribution if user is in a clan.
    Tracks daily wager totals with automatic reset at midnight.
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    
    current_month = datetime.now().strftime("%Y-%m")
    today = datetime.now().strftime("%Y-%m-%d")
    
    # Check if we need to reset monthly stats for this user
    c.execute("SELECT last_reset_month FROM users WHERE id=?", (uid,))
    row = c.fetchone()
    
    if row and row['last_reset_month'] != current_month:
        c.execute("UPDATE users SET monthly_wagered = 0, monthly_games = 0, last_reset_month = ? WHERE id=?", (current_month, uid))
    
    # Check if we need to reset daily wager limit
    c.execute("SELECT last_wager_date FROM users WHERE id=?", (uid,))
    daily_row = c.fetchone()
    
    if daily_row and daily_row['last_wager_date'] != today:
        # It's a new day! Reset daily_wagered to 0
        c.execute("UPDATE users SET daily_wagered = 0, last_wager_date = ? WHERE id=?", (today, uid))
    
    # Increment total, monthly, and daily wagers + games
    c.execute("""
        UPDATE users
        SET total_wagered = total_wagered + ?,
        monthly_wagered = monthly_wagered + ?,
        daily_wagered = daily_wagered + ?,
        total_games = total_games + 1,
        monthly_games = monthly_games + 1,
        last_wager_date = ?
        WHERE id=?
    """, (amount, amount, amount, today, uid))
    
    # CLAN HOOK: If user is in a clan, increment their contribution
    c.execute("SELECT clan_id FROM clan_members WHERE user_id=?", (uid,))
    clan_row = c.fetchone()
    
    if clan_row:
        c.execute("""
            UPDATE clan_members
            SET contribution = contribution + ?
            WHERE user_id=? AND clan_id=?
        """, (amount, uid, clan_row['clan_id']))
    
    conn.commit()
    conn.close()

def add_tip_sent(uid: int, amount: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    UPDATE users
    SET tips_sent = tips_sent + ?
    WHERE id=?
    """, (amount, uid))

    conn.commit()
    conn.close()

def add_tip_received(uid: int, amount: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    UPDATE users
    SET tips_received = tips_received + ?
    WHERE id=?
    """, (amount, uid))

    conn.commit()
    conn.close()

# ======================================================
# RAKEBACK
# ======================================================

def add_rakeback(uid: int, amount: float):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    UPDATE users
    SET rakeback = rakeback + ?
    WHERE id=?
    """, (amount, uid))

    conn.commit()
    conn.close()

def get_rakeback(uid: int) -> float:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT rakeback FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return float(r["rakeback"]) if r else 0.0

def reset_rakeback(uid: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET rakeback = 0 WHERE id=?", (uid,))
    conn.commit()
    conn.close()

# ======================================================
# USER STATS
# ======================================================

def get_user_stats(uid: int) -> dict:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    SELECT balance, total_wagered, tips_sent, tips_received, dep, rakeback
    FROM users WHERE id=?
    """, (uid,))

    r = c.fetchone()
    conn.close()

    return {
        "balance": r["balance"],
        "total_wagered": r["total_wagered"],
        "tips_sent": r["tips_sent"],
        "tips_received": r["tips_received"],
        "total_deposited": r["dep"],
        "rakeback": r["rakeback"],
    } if r else {}

# ======================================================
# PRIVACY SYSTEM
# ======================================================

def is_user_private(uid: int) -> bool:
    """
    Check if a user has privacy enabled.
    Args:
        uid: User ID to check
    Returns:
        True if user is private, False otherwise
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT is_private FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return bool(r["is_private"]) if r else False

def set_user_privacy(uid: int, is_private: bool):
    """
    Set a user's privacy status.
    Args:
        uid: User ID
        is_private: True to enable privacy, False to disable
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET is_private = ? WHERE id=?", (1 if is_private else 0, uid))
    conn.commit()
    conn.close()

def toggle_user_privacy(uid: int) -> bool:
    """
    Toggle a user's privacy status (on/off).
    Args:
        uid: User ID
    Returns:
        New privacy status (True if now private, False if now public)
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    # Get current status
    c.execute("SELECT is_private FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    current_status = bool(r["is_private"]) if r else False

    # Toggle it
    new_status = not current_status
    c.execute("UPDATE users SET is_private = ? WHERE id=?", (1 if new_status else 0, uid))
    conn.commit()
    conn.close()

    return new_status

# ======================================================
# RANK SYSTEM (ORIGINAL NAMES)
# ======================================================

RANKS = [
    {"name": "Bronze Gambler", "wager": 100},
    {"name": "Silver Newbie", "wager": 1_000},
    {"name": "Gold Grinder", "wager": 2_200},
    {"name": "Platinum Gambler", "wager": 5_000},
    {"name": "Diamond Degen", "wager": 10_000},
    {"name": "Heavy Spender", "wager": 25_000},
    {"name": "High Roller", "wager": 50_000},
    {"name": "Heavenly Gambler", "wager": 100_000},
    {"name": "Celestial Dragon", "wager": 250_000},
    {"name": "Father of Gamblers", "wager": 500_000},
    {"name": "God of Gambling", "wager": 1_000_000}
]

# COMPATIBILITY: Both old and new function names supported

def get_last_rank(uid: int) -> int:
    """Alias for get_last_claimed_rank (backward compatibility)"""
    return get_last_claimed_rank(uid)

def get_last_claimed_rank(uid: int) -> int:
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT last_rank_claimed FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()
    return r["last_rank_claimed"] if r else -1

# ✅ COMPATIBILITY: Both old and new function names supported

def set_last_rank(uid: int, rank: int):
    """Alias for set_last_claimed_rank (backward compatibility)"""
    set_last_claimed_rank(uid, rank)

def set_last_claimed_rank(uid: int, rank: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET last_rank_claimed = ? WHERE id=?", (rank, uid))
    conn.commit()
    conn.close()

def check_rank_progress(uid: int):
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    SELECT total_wagered, last_rank_claimed
    FROM users WHERE id=?
    """, (uid,))

    r = c.fetchone()
    conn.close()

    next_index = r["last_rank_claimed"] + 1

    if next_index >= len(RANKS):
        return None

    if r["total_wagered"] >= RANKS[next_index]["wager"]:
        return next_index

    return None

# ======================================================
# CODES & PROMO
# ======================================================

def create_code(code: str, reward: int, max_claims: int, wager_req: int, created_by: int):
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    INSERT INTO codes(code, reward, max_claims, wager_req, claimed, created_by)
    VALUES (?, ?, ?, ?, 0, ?)
    """, (code, reward, max_claims, wager_req, created_by))

    conn.commit()
    conn.close()

def get_code(code: str):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM codes WHERE code=?", (code,))
    r = c.fetchone()
    conn.close()
    return dict(r) if r else None

def claim_code(code: str, uid: int) -> bool:
    # Check if user already claimed
    conn = get_conn()
    c = conn.cursor()

    c.execute("SELECT 1 FROM code_claims WHERE code=? AND user_id=?", (code, uid))
    if c.fetchone():
        conn.close()
        return False  # Already claimed

    # Check if code exists and has claims left
    c.execute("SELECT reward, max_claims, claimed FROM codes WHERE code=?", (code,))
    r = c.fetchone()

    if not r or r["claimed"] >= r["max_claims"]:
        conn.close()
        return False

    # Add claim record
    c.execute("INSERT INTO code_claims(code, user_id) VALUES (?, ?)", (code, uid))

    # Update code claim count
    c.execute("UPDATE codes SET claimed = claimed + 1 WHERE code=?", (code,))

    # Add reward to user
    reward = r["reward"]
    ensure_user(uid)
    c.execute("UPDATE users SET balance = balance + ? WHERE id=?", (reward, uid))

    conn.commit()
    conn.close()

    return True

def get_all_codes():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM codes")
    rows = c.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def delete_code(code: str):
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM codes WHERE code=?", (code,))
    c.execute("DELETE FROM code_claims WHERE code=?", (code,))
    conn.commit()
    conn.close()

# ======================================================
# MONTHLY CLAIMS
# ======================================================

def get_monthly_claim_status(uid: int, month: str) -> bool:
    """
    Check if user has claimed monthly reward for a specific month.
    Args:
        uid: User ID
        month: Month in format "YYYY-MM"
    Returns:
        True if already claimed, False otherwise
    """
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT 1 FROM monthly_claims WHERE user_id=? AND claimed_month=?", (uid, month))
    r = c.fetchone()
    conn.close()
    return r is not None

# ✅ COMPATIBILITY: Both old and new function names

def check_monthly_claimed(uid: int) -> bool:
    """Alias for get_monthly_claim_status (backward compatibility)"""
    current_month = datetime.now().strftime("%Y-%m")
    return get_monthly_claim_status(uid, current_month)

def claim_monthly_reward(uid: int, month: str):
    """
    Mark monthly reward as claimed for a user.
    Args:
        uid: User ID
        month: Month in format "YYYY-MM"
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    INSERT INTO monthly_claims(user_id, claimed_month, claimed_at)
    VALUES (?, ?, ?)
    """, (uid, month, int(datetime.now().timestamp())))

    conn.commit()
    conn.close()

# ✅ COMPATIBILITY: Old function name

def claim_monthly(uid: int):
    """Alias for claim_monthly_reward (backward compatibility)"""
    current_month = datetime.now().strftime("%Y-%m")
    claim_monthly_reward(uid, current_month)

# ======================================================
# MONTHLY REWARDS - DEPOSITS
# ======================================================

def get_monthly_deposits(uid: int, last_month: bool = False) -> float:
    """
    Get total LTC deposits for a specific month
    last_month=True: previous month
    last_month=False: current month
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    now = datetime.now()

    if last_month:
        # Get last month's dates
        first_day_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_day_last_month = first_day_this_month - timedelta(days=1)
        first_day_last_month = last_day_last_month.replace(day=1)

        start_timestamp = int(first_day_last_month.timestamp())
        end_timestamp = int(last_day_last_month.replace(hour=23, minute=59, second=59).timestamp())
    else:
        # Get current month's dates
        first_day = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_day = now.replace(day=calendar.monthrange(now.year, now.month)[1], hour=23, minute=59, second=59)

        start_timestamp = int(first_day.timestamp())
        end_timestamp = int(last_day.timestamp())

    c.execute("""
    SELECT SUM(ltc) as total
    FROM deposits
    WHERE user_id=? AND timestamp >= ? AND timestamp <= ?
    """, (uid, start_timestamp, end_timestamp))

    r = c.fetchone()
    conn.close()

    return float(r["total"]) if r and r["total"] else 0.0

def get_monthly_wagers(uid: int, last_month: bool = False) -> int:
    """
    Get total wager points for a specific month
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    now = datetime.now()

    if last_month:
        first_day_this_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_day_last_month = first_day_this_month - timedelta(days=1)
        first_day_last_month = last_day_last_month.replace(day=1)
        month = last_day_last_month.strftime("%Y-%m")
    else:
        month = now.strftime("%Y-%m")

    c.execute("SELECT monthly_wagered FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()

    return int(r["monthly_wagered"]) if r else 0

def get_monthly_games(uid: int, last_month: bool = False) -> int:
    """
    Get total games played for a specific month
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()

    c.execute("SELECT monthly_games FROM users WHERE id=?", (uid,))
    r = c.fetchone()
    conn.close()

    return int(r["monthly_games"]) if r else 0

# ======================================================
# LEADERBOARDS
# ======================================================

def get_top_players(limit: int = 10) -> list:
    """Get top players by total wagered"""
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    SELECT id, total_wagered, is_private
    FROM users
    ORDER BY total_wagered DESC
    LIMIT ?
    """, (limit,))

    rows = c.fetchall()
    conn.close()

    return [dict(r) for r in rows]

def get_top_monthly_players(limit: int = 10) -> list:
    """Get top players by monthly wagers"""
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    SELECT id, monthly_wagered, is_private
    FROM users
    WHERE monthly_wagered > 0
    ORDER BY monthly_wagered DESC
    LIMIT ?
    """, (limit,))

    rows = c.fetchall()
    conn.close()

    return [dict(r) for r in rows]

def get_top_richest(limit: int = 10) -> list:
    """Get top players by balance"""
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
    SELECT id, balance, is_private
    FROM users
    WHERE balance > 0
    ORDER BY balance DESC
    LIMIT ?
    """, (limit,))

    rows = c.fetchall()
    conn.close()

    return [dict(r) for r in rows]

def get_daily_wagered(uid: int) -> int:
    """
    Returns how much the user has wagered today.
    Automatically returns 0 if today is a new day.
    
    Args:
        uid: User ID
        
    Returns:
        Daily wager amount in points
    """
    ensure_user(uid)
    conn = get_conn()
    c = conn.cursor()
    
    today = datetime.now().strftime("%Y-%m-%d")
    
    c.execute("SELECT daily_wagered, last_wager_date FROM users WHERE id=?", (uid,))
    row = c.fetchone()
    conn.close()
    
    if row and row['last_wager_date'] == today:
        return int(row['daily_wagered'])
    return 0

def get_daily_wager_remaining(uid: int, daily_limit: int = 5000) -> int:
    """
    Returns how many points the user can still wager today.
    
    Args:
        uid: User ID
        daily_limit: Daily wager limit in points (default 5000)
        
    Returns:
        Remaining wager amount. Returns 0 if limit reached.
    """
    daily_wagered = get_daily_wagered(uid)
    remaining = max(0, daily_limit - daily_wagered)
    return remaining

def has_daily_limit_exceeded(uid: int, bet_amount: int, daily_limit: int = 5000) -> bool:
    """
    Check if adding a bet would exceed the daily wager limit.
    
    Args:
        uid: User ID
        bet_amount: Amount about to be wagered
        daily_limit: Daily wager limit in points (default 5000)
        
    Returns:
        True if bet would exceed limit, False otherwise
    """
    daily_wagered = get_daily_wagered(uid)
    return (daily_wagered + bet_amount) > daily_limit

async def check_limit(ctx, amount):
    """
    Checks if the user is allowed to bet this amount.
    Usage: if await check_limit(ctx, bet): return
    """
    import json
    try:
        with open("config/config.json", "r") as f:
            config = json.load(f)
    except:
        config = {}
    
    limit = config.get("DAILY_WAGER_LIMIT", 5000)
    
    is_admin = ctx.author.id == config.get("owner_id") or ctx.author.id in config.get("admin_ids", [])
    if is_admin:
        return False
    daily_wagered = get_daily_wagered(ctx.author.id)
    if (daily_wagered + amount) > limit:
        remaining = max(0, limit - daily_wagered)
        
        embed = discord.Embed(
            title="🚫 Daily Limit Reached",
            description=(
                f"You cannot place this bet!\n\n"
                f"**Daily limit:** {limit:,} points\n"
                f"**You already wagered:** {daily_wagered:,} points\n"
                f"**Remaining today:** {remaining:,} points"
            ),
            color=0xe74c3c
        )
        embed.set_footer(text="Resets at midnight server time")
        await ctx.reply(embed=embed)
        return True
    return False
if __name__ == "__main__":
    init_db()
    print("✅ Database initialized successfully!")