import discord
from discord.ext import commands
import random
import time
import sqlite3
import json
from services.db import get_conn

# ─────────────────────────────────────────────
#    SUBTLE PSYCHOLOGICAL PROFIT CONTROL
#    Players win at start, SLOWLY shift to 51-52% lose
#    Feels natural, not rigged
# ─────────────────────────────────────────────

def load_config():
    """Load config from config/config.json"""
    try:
        with open('config/config.json', 'r') as f:
            return json.load(f)
    except:
        return {'owner_id': None, 'admin_ids': []}

def is_admin(user_id: int) -> bool:
    """Check if user is owner or admin"""
    config = load_config()
    owner_id = config.get('owner_id')
    admin_ids = config.get('admin_ids', [])
    
    return user_id == owner_id or user_id in admin_ids


class ProfitControl(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        
        # Initialize database and load settings
        self._init_db()
        self.profit_mode, self.ultra_profit, self.rig_percentage = self._load_settings()
    
    def _init_db(self):
        """Create all profit control tables"""
        conn = get_conn()
        
        # Settings table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS profit_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                profit_mode INTEGER DEFAULT 0,
                ultra_profit INTEGER DEFAULT 0,
                rig_percentage INTEGER DEFAULT 0
            )
        """)
        
        # Migrate existing table if rig_percentage column doesn't exist
        try:
            conn.execute("SELECT rig_percentage FROM profit_settings LIMIT 1")
        except sqlite3.OperationalError:
            conn.execute("ALTER TABLE profit_settings ADD COLUMN rig_percentage INTEGER DEFAULT 0")
            conn.commit()
        
        # Triggered games table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS triggered_games (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mode TEXT NOT NULL,
                timestamp INTEGER NOT NULL
            )
        """)
        
        # ═══ Per-player session tracking ═══
        conn.execute("""
            CREATE TABLE IF NOT EXISTS player_sessions (
                user_id INTEGER PRIMARY KEY,
                games_played INTEGER DEFAULT 0,
                session_seed_id INTEGER,
                total_wagered INTEGER DEFAULT 0,
                last_reset INTEGER DEFAULT 0
            )
        """)
        
        # ═══ NEW: Per-user custom rigs ═══
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_rigs (
                user_id INTEGER PRIMARY KEY,
                rig_percentage INTEGER DEFAULT 0
            )
        """)
        
        # Insert default settings
        conn.execute("""
            INSERT OR IGNORE INTO profit_settings (id, profit_mode, ultra_profit, rig_percentage)
            VALUES (1, 0, 0, 0)
        """)
        conn.commit()
    
    def _load_settings(self):
        """Load profit settings from database"""
        conn = get_conn()
        row = conn.execute("SELECT profit_mode, ultra_profit, rig_percentage FROM profit_settings WHERE id = 1").fetchone()
        
        if row:
            return bool(row[0]), bool(row[1]), row[2]
        return False, False, 0
    
    def _save_settings(self):
        """Save profit settings to database"""
        conn = get_conn()
        conn.execute("""
            UPDATE profit_settings 
            SET profit_mode = ?, ultra_profit = ?, rig_percentage = ?
            WHERE id = 1
        """, (int(self.profit_mode), int(self.ultra_profit), self.rig_percentage))
        conn.commit()
    
    def _get_user_rig(self, user_id: int) -> int:
        """Get user-specific rig percentage"""
        conn = get_conn()
        row = conn.execute("SELECT rig_percentage FROM user_rigs WHERE user_id = ?", (user_id,)).fetchone()
        return row[0] if row else 0
    
    def _set_user_rig(self, user_id: int, rig_pct: int):
        """Set user-specific rig percentage"""
        conn = get_conn()
        if rig_pct == 0:
            # Remove rig
            conn.execute("DELETE FROM user_rigs WHERE user_id = ?", (user_id,))
        else:
            conn.execute("""
                INSERT OR REPLACE INTO user_rigs (user_id, rig_percentage)
                VALUES (?, ?)
            """, (user_id, rig_pct))
        conn.commit()
    
    def _get_all_rigged_users(self):
        """Get all users with custom rigs"""
        conn = get_conn()
        return conn.execute("SELECT user_id, rig_percentage FROM user_rigs ORDER BY user_id").fetchall()
    
    def _log_trigger(self, mode: str):
        """Log a triggered game to database"""
        conn = get_conn()
        conn.execute("""
            INSERT INTO triggered_games (mode, timestamp)
            VALUES (?, ?)
        """, (mode, int(time.time())))
        conn.commit()
        
        # Keep only last 100 triggers
        conn.execute("""
            DELETE FROM triggered_games
            WHERE id NOT IN (
                SELECT id FROM triggered_games
                ORDER BY id DESC
                LIMIT 100
            )
        """)
        conn.commit()
    
    def _get_current_seed_id(self):
        """Get current active provably fair seed ID"""
        conn = get_conn()
        row = conn.execute("""
            SELECT id FROM server_seeds
            WHERE revealed = 0
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()
        
        return row[0] if row else None
    
    def _get_player_session(self, user_id: int):
        """Get player's session data (resets with new seed)"""
        conn = get_conn()
        current_seed = self._get_current_seed_id()
        
        row = conn.execute("""
            SELECT games_played, session_seed_id, total_wagered, last_reset
            FROM player_sessions
            WHERE user_id = ?
        """, (user_id,)).fetchone()
        
        if row:
            games_played, session_seed_id, total_wagered, last_reset = row
            
            # Check if seed has changed (daily rotation at 5:30 PM)
            if session_seed_id != current_seed:
                # RESET PLAYER'S SESSION - NEW SEED!
                print(f"[Profit Control] Resetting session for user {user_id} (new seed)")
                conn.execute("""
                    UPDATE player_sessions
                    SET games_played = 0,
                        session_seed_id = ?,
                        total_wagered = 0,
                        last_reset = ?
                    WHERE user_id = ?
                """, (current_seed, int(time.time()), user_id))
                conn.commit()
                return {'games': 0, 'wagered': 0}
            
            return {'games': games_played, 'wagered': total_wagered}
        
        # Create new player entry
        conn.execute("""
            INSERT INTO player_sessions (user_id, games_played, session_seed_id, total_wagered, last_reset)
            VALUES (?, 0, ?, 0, ?)
        """, (user_id, current_seed, int(time.time())))
        conn.commit()
        
        return {'games': 0, 'wagered': 0}
    
    def _increment_player_games(self, user_id: int, bet_amount: int):
        """Increment player's game count"""
        conn = get_conn()
        conn.execute("""
            UPDATE player_sessions
            SET games_played = games_played + 1,
                total_wagered = total_wagered + ?
            WHERE user_id = ?
        """, (bet_amount, user_id))
        conn.commit()
    
    def _get_footer(self):
        """Get footer with bot name and avatar"""
        bot_name = self.bot.user.name if self.bot.user else "AutoBet"
        bot_avatar = self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        return {"text": bot_name, "icon_url": bot_avatar}
    
    def get_rig_percentage(self, user_id: int = None, bet_amount: int = 0) -> int:
        """
        NEW METHOD: Returns the actual rig percentage (0-100) instead of True/False
        This allows games to implement gradual rigging
        
        PRIORITY ORDER:
        1. User-specific rig (if set via .riguser)
        2. Global setrig (if set via .setrig)
        3. Ultra/Profit modes (if enabled)
        4. Natural progression (0% = fair play)
        
        Returns:
            int: Rig percentage from 0-100
        """
        
        # If no user_id, check global only
        if user_id is None:
            if self.rig_percentage != 0:
                return abs(self.rig_percentage)
            elif self.ultra_profit:
                return 20
            elif self.profit_mode:
                return 10
            return 0
        
        # ═══ PRIORITY 1: Check user-specific rig ═══
        user_rig = self._get_user_rig(user_id)
        if user_rig != 0:
            return abs(user_rig)  # Return positive percentage
        
        # ═══ PRIORITY 2: Check global rig ═══
        if self.rig_percentage != 0:
            return abs(self.rig_percentage)
        
        # ═══ PRIORITY 3: Check ultra profit ═══
        if self.ultra_profit:
            return 20  # 20% rig
        
        # ═══ PRIORITY 4: Check profit mode ═══
        if self.profit_mode:
            return 10  # 10% rig
        
        # Fair play - no rig
        return 0
    
    def check_if_should_lose(self, user_id: int = None, bet_amount: int = 0) -> bool:
        """
        SUBTLE PSYCHOLOGICAL PROFIT CONTROL
        
        PRIORITY ORDER:
        1. User-specific rig (if set via .riguser)
        2. Global setrig (if set via .setrig)
        3. Ultra/Profit modes (if enabled)
        4. Natural progression (psychological hook system)
        
        Returns:
            True if should force loss, False if fair/win
        """
        
        # If no user_id, use old random system
        if user_id is None:
            return self._old_check_should_lose()
        
        # ═══ PRIORITY 1: Check user-specific rig ═══
        user_rig = self._get_user_rig(user_id)
        if user_rig != 0:
            # Calculate lose chance: +50 = 100% lose, -50 = 0% lose
            lose_chance = max(0.0, min(1.0, 0.50 + (user_rig / 100)))
            should_lose = random.random() < lose_chance
            if should_lose:
                self._log_trigger(f"User Rig {user_rig:+d}%")
            return should_lose
        
        # Get player's session data
        session = self._get_player_session(user_id)
        games_played = session['games']
        
        # Increment game count BEFORE checking
        self._increment_player_games(user_id, bet_amount)
        
        # ═══ NATURAL PSYCHOLOGICAL PROGRESSION ═══
        
        # PHASE 1: Hook them (games 1-20) - Slightly favor player
        if games_played < 20:
            base_lose_chance = 0.48  # 48% lose = They win 52%
            phase = "Hook Phase"
        
        # PHASE 2: Gradual shift (games 21-50) - To house edge
        elif games_played < 50:
            # Slowly increase from 48% to 51%
            progress = (games_played - 20) / 30  # 0.0 to 1.0
            base_lose_chance = 0.48 + (0.03 * progress)  # 48% → 51%
            phase = "Transition"
        
        # PHASE 3: Subtle house edge (games 51+)
        else:
            base_lose_chance = 0.51  # 51% lose - barely noticeable
            phase = "Stable"
        
        # ═══ PRIORITY 2: Apply global setrig (if set) ═══
        if self.rig_percentage != 0:
            # Calculate final chance: +50 = 100% lose, -50 = 0% lose
            final_lose_chance = max(0.0, min(1.0, base_lose_chance + (self.rig_percentage / 100)))
            should_lose = random.random() < final_lose_chance
            if should_lose:
                self._log_trigger(f"Global Rig {self.rig_percentage:+d}% + {phase}")
            return should_lose
        
        # ═══ PRIORITY 3: Apply profit modes ═══
        elif self.ultra_profit:
            # Ultra profit: +2% (so 51% becomes 53%)
            final_lose_chance = base_lose_chance + 0.02
            should_lose = random.random() < final_lose_chance
            if should_lose:
                self._log_trigger(f"Ultra Profit + {phase}")
            return should_lose
        
        elif self.profit_mode:
            # Profit mode: +1% (so 51% becomes 52%)
            final_lose_chance = base_lose_chance + 0.01
            should_lose = random.random() < final_lose_chance
            if should_lose:
                self._log_trigger(f"Profit Mode + {phase}")
            return should_lose
        
        # PRIORITY 4: Default - Use base progression only
        return random.random() < base_lose_chance
    
    def _old_check_should_lose(self) -> bool:
        """Old system for backward compatibility"""
        if self.rig_percentage != 0:
            lose_chance = max(0.0, min(1.0, 0.50 + (self.rig_percentage / 100)))
            return random.random() < lose_chance
        elif self.ultra_profit:
            return random.random() < 0.52
        elif self.profit_mode:
            return random.random() < 0.51
        return random.random() < 0.50
        
    # ═══════════════════════════════════════════
    #                  COMMANDS
    # ═══════════════════════════════════════════
    
    @commands.command(name="setrig")
    async def setrig(self, ctx, percentage: str = None):
        """Set global house edge with +/- support (-50 to +50). Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        if percentage is None:
            if self.rig_percentage > 0:
                actual_chance = 50 + self.rig_percentage
                status = f"🟢 **+{self.rig_percentage}%** ({actual_chance}% lose)"
            elif self.rig_percentage < 0:
                actual_chance = 50 + self.rig_percentage
                status = f"🔵 **{self.rig_percentage}%** ({actual_chance}% lose)"
            else:
                status = "🔴 **OFF** (50% base)"
            
            embed = discord.Embed(
                title="⚙️ Global Rig Status",
                description=(
                    f"**Current Rig:** {status}\n\n"
                    f"**Usage:** `.setrig +10` or `.setrig -10`\n"
                    f"**Range:** -50 to +50\n\n"
                    f"**Examples:**\n"
                    f"`.setrig +2` = 52% lose chance\n"
                    f"`.setrig +50` = 100% lose (always lose)\n"
                    f"`.setrig -2` = 48% lose chance\n"
                    f"`.setrig -50` = 0% lose (always win)\n"
                    f"`.setrig 0` = Reset to 50%"
                ),
                color=0x3498db
            )
            footer = self._get_footer()
            embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
            return await ctx.reply(embed=embed, mention_author=True)
        
        try:
            rig_pct = int(percentage)
        except ValueError:
            return await ctx.reply("❌ Invalid number! Use: `.setrig +10` or `.setrig -10`", mention_author=True)
        
        if rig_pct < -50 or rig_pct > 50:
            return await ctx.reply("❌ Must be between -50 and +50!", mention_author=True)
        
        self.rig_percentage = rig_pct
        if rig_pct != 0:
            self.profit_mode = False
            self.ultra_profit = False
        
        self._save_settings()
        
        if rig_pct == 0:
            embed = discord.Embed(
                title="⚙️ Global Rig Reset",
                description="Back to 50% base + natural progression!",
                color=0xe74c3c
            )
        elif rig_pct > 0:
            actual_chance = 50 + rig_pct
            if rig_pct == 50:
                desc = f"**Global Rig:** 🔴 +{rig_pct}% = {actual_chance}% lose chance (ALWAYS LOSE) 💀"
            else:
                desc = f"**Global Rig:** 🟢 +{rig_pct}% = {actual_chance}% lose chance ✅"
            embed = discord.Embed(title="⚙️ Global Rig Enabled", description=desc, color=0x2ecc71 if rig_pct != 50 else 0xe74c3c)
        else:
            actual_chance = 50 + rig_pct
            if rig_pct == -50:
                desc = f"**Global Rig:** 💚 {rig_pct}% = {actual_chance}% lose chance (ALWAYS WIN) 🎉"
            else:
                desc = f"**Global Rig:** 🔵 {rig_pct}% = {actual_chance}% lose chance ✅"
            embed = discord.Embed(title="⚙️ Global Rig Enabled", description=desc, color=0x2ecc71 if rig_pct == -50 else 0x3498db)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="riguser")
    async def riguser(self, ctx, member: discord.Member = None, percentage: str = None):
        """Set user-specific rig (-50 to +50). Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        if member is None or percentage is None:
            embed = discord.Embed(
                title="⚙️ Rig User Help",
                description=(
                    "**Usage:** `.riguser @user +10` or `.riguser @user -10`\n"
                    "**Range:** -50 to +50\n\n"
                    "**Examples:**\n"
                    "`.riguser @player +3` = 53% lose chance\n"
                    "`.riguser @player +50` = 100% lose (always lose)\n"
                    "`.riguser @player -3` = 47% lose chance\n"
                    "`.riguser @player -50` = 0% lose (always win)\n"
                    "`.riguser @player 0` = Remove custom rig\n\n"
                    "**View all:** `.rigusers`"
                ),
                color=0x3498db
            )
            footer = self._get_footer()
            embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
            return await ctx.reply(embed=embed, mention_author=True)
        
        if percentage.lower() in ["reset", "remove", "clear"]:
            rig_pct = 0
        else:
            try:
                rig_pct = int(percentage)
            except ValueError:
                return await ctx.reply("❌ Invalid number! Use: `.riguser @user +10`", mention_author=True)
        
        if rig_pct < -50 or rig_pct > 50:
            return await ctx.reply("❌ Must be between -50 and +50!", mention_author=True)
        
        self._set_user_rig(member.id, rig_pct)
        
        if rig_pct == 0:
            embed = discord.Embed(
                title="⚙️ User Rig Removed",
                description=f"**{member.display_name}** now uses global settings",
                color=0xe74c3c
            )
        elif rig_pct > 0:
            actual_chance = 50 + rig_pct
            if rig_pct == 50:
                desc = f"**User:** {member.mention}\n**Rig:** 🔴 +{rig_pct}% = {actual_chance}% lose"
                color = 0xe74c3c
            else:
                desc = f"**User:** {member.mention}\n**Rig:** 🟢 +{rig_pct}% = {actual_chance}% lose chance"
                color = 0x2ecc71
            embed = discord.Embed(title="⚙️ User Rig Set", description=desc, color=color)
        else:
            actual_chance = 50 + rig_pct
            if rig_pct == -50:
                desc = f"**User:** {member.mention}\n**Rig:** 🟢 {rig_pct}% = {actual_chance}% lose"
                color = 0x2ecc71
            else:
                desc = f"**User:** {member.mention}\n**Rig:** 🔵 {rig_pct}% = {actual_chance}% lose chance"
                color = 0x3498db
            embed = discord.Embed(title="⚙️ User Rig Set", description=desc, color=color)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="rigusers")
    async def rigusers(self, ctx):
        """View all users with custom rigs. Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        rigged_users = self._get_all_rigged_users()
        
        if not rigged_users:
            embed = discord.Embed(
                title="⚙️ No Rigged Users",
                description="No user-specific rigs set.",
                color=0x95a5a6
            )
        else:
            desc = ""
            for user_id, rig_pct in rigged_users:
                try:
                    user = await self.bot.fetch_user(user_id)
                    name = user.display_name
                except:
                    name = f"User {user_id}"
                
                actual_chance = 50 + rig_pct
                
                if rig_pct == 50:
                    desc += f"• **{name}** → 🔴 +{rig_pct}% ({actual_chance}% lose - ALWAYS) 💀\n"
                elif rig_pct > 0:
                    desc += f"• **{name}** → 🟢 +{rig_pct}% ({actual_chance}% lose)\n"
                elif rig_pct == -50:
                    desc += f"• **{name}** → 💚 {rig_pct}% ({actual_chance}% lose - NEVER) 🎉\n"
                else:
                    desc += f"• **{name}** → 🔵 {rig_pct}% ({actual_chance}% lose)\n"
            
            embed = discord.Embed(title="⚙️ Rigged Users", description=desc, color=0x3498db)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="profitmode")
    async def profitmode(self, ctx, state: str = None):
        """Toggle profit mode (+1%). Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        if state is None:
            status = "🟢 ON" if self.profit_mode else "🔴 OFF"
            embed = discord.Embed(
                title="⚙️ Profit Mode",
                description=f"**Status:** {status}\n**Effect:** +1% lose chance",
                color=0x3498db
            )
            footer = self._get_footer()
            embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
            return await ctx.reply(embed=embed, mention_author=True)
        
        if state.lower() == "on":
            self.profit_mode = True
            self.ultra_profit = False
            self.rig_percentage = 0
            self._save_settings()
            embed = discord.Embed(title="⚙️ Profit Mode Enabled", description="**Effect:** +1% lose chance", color=0x2ecc71)
        elif state.lower() == "off":
            self.profit_mode = False
            self._save_settings()
            embed = discord.Embed(title="⚙️ Profit Mode Disabled", description="Natural progression only", color=0xe74c3c)
        else:
            return await ctx.reply("❌ Use: `.profitmode on/off`", mention_author=True)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="ultraprofit")
    async def ultraprofit(self, ctx, state: str = None):
        """Toggle ultra profit (+2%). Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        if state is None:
            status = "🟢 ON" if self.ultra_profit else "🔴 OFF"
            embed = discord.Embed(
                title="⚙️ Ultra Profit",
                description=f"**Status:** {status}\n**Effect:** +2% lose chance",
                color=0x3498db
            )
            footer = self._get_footer()
            embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
            return await ctx.reply(embed=embed, mention_author=True)
        
        if state.lower() == "on":
            self.ultra_profit = True
            self.profit_mode = False
            self.rig_percentage = 0
            self._save_settings()
            embed = discord.Embed(title="⚙️ Ultra Profit Enabled", description="**Effect:** +2% lose chance", color=0x2ecc71)
        elif state.lower() == "off":
            self.ultra_profit = False
            self._save_settings()
            embed = discord.Embed(title="⚙️ Ultra Profit Disabled", description="Natural progression only", color=0xe74c3c)
        else:
            return await ctx.reply("❌ Use: `.ultraprofit on/off`", mention_author=True)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="triggered")
    async def triggered_games(self, ctx):
        """Show triggered games. Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        conn = get_conn()
        rows = conn.execute("""
            SELECT mode, timestamp FROM triggered_games
            ORDER BY id DESC LIMIT 10
        """).fetchall()
        
        if not rows:
            embed = discord.Embed(
                title="📊 No Triggers Yet",
                description="Natural progression active",
                color=0x95a5a6
            )
        else:
            desc = "\n".join([f"• {mode} • <t:{ts}:R>" for mode, ts in rows])
            embed = discord.Embed(title="📊 Last 10 Triggers", description=desc, color=0x3498db)
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="resetsessions")
    async def reset_sessions(self, ctx):
        """Reset all player sessions. Admin only."""
        
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        conn = get_conn()
        conn.execute("DELETE FROM player_sessions")
        conn.commit()
        
        embed = discord.Embed(
            title="✅ Sessions Reset",
            description="All players will start fresh!",
            color=0x2ecc71
        )
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        await ctx.reply(embed=embed, mention_author=True)


async def setup(bot):
    await bot.add_cog(ProfitControl(bot))