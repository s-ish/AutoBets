import discord
from discord.ext import commands, tasks
import hashlib
import secrets
import time
import asyncio
import json
from datetime import datetime, timedelta
from services.db import get_conn

# ─────────────────────────────────────────────
#           PROVABLY FAIR SYSTEM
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


class VerifyView(discord.ui.View):
    """View for verify button"""
    def __init__(self, cog, user_id, game_id):
        super().__init__(timeout=180)
        self.cog = cog
        self.user_id = user_id
        self.game_id = game_id
    
    @discord.ui.button(label="Verify Fairness", style=discord.ButtonStyle.secondary, emoji="🔍")
    async def verify_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check if correct user
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("❌ This is not your verification!", ephemeral=True)
        
        conn = get_conn()
        
        # Get game result
        game = conn.execute("""
            SELECT g.*, s.seed, s.hash, s.revealed
            FROM game_results g
            JOIN server_seeds s ON g.seed_id = s.id
            WHERE g.id = ? AND g.user_id = ?
        """, (self.game_id, self.user_id)).fetchone()
        
        if not game:
            return await interaction.response.send_message(
                "❌ Game not found or not yours!",
                ephemeral=True
            )
        
        # Check if revealed (index 14)
        if not game[14]:
            return await interaction.response.send_message(
                "❌ **Server seed not revealed yet!**\n\nWait until the next seed rotation at 5:30 PM tomorrow.",
                ephemeral=True
            )
        
        # Unpack game data
        gid, user_id, game_type, seed_id, client_seed, nonce, game_hash, outcome, outcome_details, bet, payout, timestamp, server_seed, server_hash, revealed = game
        
        # Verify hash
        recalc_hash = self.cog._generate_game_hash(server_seed, client_seed, nonce)
        hash_match = recalc_hash == game_hash
        
        # Verify server seed
        recalc_server_hash = hashlib.sha256(server_seed.encode()).hexdigest()
        seed_match = recalc_server_hash == server_hash
        
        time_str = datetime.fromtimestamp(timestamp).strftime("%B %d, %Y %I:%M %p")
        
        embed = discord.Embed(
            title=f"🔐 Game #{self.game_id} Verification",
            description=f"**Game Type:** {game_type.capitalize()}\n**Result:** {outcome.upper()}",
            color=0x2ecc71 if (hash_match and seed_match) else 0xe74c3c
        )
        
        # Add outcome details if available
        if outcome_details:
            embed.add_field(
                name="📊 Game Outcome",
                value=outcome_details,
                inline=False
            )
        
        embed.add_field(
            name="🔑 Server Seed (Revealed)",
            value=f"```{server_seed[:32]}...```",
            inline=False
        )
        
        embed.add_field(
            name="🎲 Client Seed",
            value=f"```{client_seed}```",
            inline=False
        )
        
        embed.add_field(
            name="🔢 Nonce",
            value=f"```{nonce}```",
            inline=False
        )
        
        embed.add_field(
            name="🔐 Game Hash",
            value=f"```{game_hash[:32]}...```",
            inline=False
        )
        
        embed.add_field(
            name="✅ Verification Result",
            value=(
                f"Server Seed Match: {'✅' if seed_match else '❌'}\n"
                f"Game Hash Match: {'✅' if hash_match else '❌'}\n\n"
                f"**{'This game is PROVABLY FAIR! ✅' if (hash_match and seed_match) else 'VERIFICATION FAILED! ❌'}**"
            ),
            inline=False
        )
        
        embed.set_footer(text=f"Game played on {time_str}")
        
        # Send as ephemeral (only visible to user)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class ProvablyFair(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        
        # ═══ SET YOUR CHANNEL ID HERE ═══
        self.pf_channel_id = None  # CHANGE THIS: Right click channel -> Copy ID
        
        self._init_db()
        self._ensure_active_seed()
        self.seed_rotation_task.start()
    
    def _init_db(self):
        """Create provably fair tables"""
        conn = get_conn()
        
        # Server seeds table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS server_seeds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seed TEXT NOT NULL,
                hash TEXT NOT NULL,
                start_time INTEGER NOT NULL,
                end_time INTEGER,
                revealed INTEGER DEFAULT 0
            )
        """)
        
        # Game results table - ADDED outcome_details column
        conn.execute("""
            CREATE TABLE IF NOT EXISTS game_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                game_type TEXT NOT NULL,
                seed_id INTEGER NOT NULL,
                client_seed TEXT NOT NULL,
                nonce INTEGER NOT NULL,
                game_hash TEXT NOT NULL,
                outcome TEXT NOT NULL,
                outcome_details TEXT,
                bet_amount INTEGER NOT NULL,
                payout INTEGER NOT NULL,
                timestamp INTEGER NOT NULL,
                FOREIGN KEY (seed_id) REFERENCES server_seeds(id)
            )
        """)
        
        # Check if outcome_details column exists, if not add it (migration)
        try:
            conn.execute("SELECT outcome_details FROM game_results LIMIT 1")
        except:
            conn.execute("ALTER TABLE game_results ADD COLUMN outcome_details TEXT")
            conn.commit()
        
        # User client seeds table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_client_seeds (
                user_id INTEGER PRIMARY KEY,
                client_seed TEXT NOT NULL,
                nonce INTEGER DEFAULT 0
            )
        """)
        
        conn.commit()
    
    def _ensure_active_seed(self):
        """Ensure there's always an active server seed"""
        conn = get_conn()
        
        # Check if there's an active seed
        active = conn.execute(
            "SELECT id FROM server_seeds WHERE revealed = 0 ORDER BY id DESC LIMIT 1"
        ).fetchone()
        
        if not active:
            # Create first seed
            self._create_new_seed()
    
    def _create_new_seed(self):
        """Generate new server seed and store it"""
        conn = get_conn()
        
        # Generate random 64-character hex seed
        seed = secrets.token_hex(32)
        
        # Hash it (SHA256)
        seed_hash = hashlib.sha256(seed.encode()).hexdigest()
        
        # Store in database
        now = int(time.time())
        conn.execute("""
            INSERT INTO server_seeds (seed, hash, start_time, revealed)
            VALUES (?, ?, ?, 0)
        """, (seed, seed_hash, now))
        conn.commit()
        
        return seed, seed_hash
    
    def _get_active_seed(self):
        """Get the current active server seed"""
        conn = get_conn()
        row = conn.execute("""
            SELECT id, seed, hash, start_time 
            FROM server_seeds 
            WHERE revealed = 0 
            ORDER BY id DESC 
            LIMIT 1
        """).fetchone()
        
        if row:
            return {
                'id': row[0],
                'seed': row[1],
                'hash': row[2],
                'start_time': row[3]
            }
        return None
    
    def _get_user_client_seed(self, user_id):
        """Get or create user's client seed"""
        conn = get_conn()
        
        row = conn.execute(
            "SELECT client_seed, nonce FROM user_client_seeds WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        
        if row:
            return row[0], row[1]
        
        # Create new client seed (use user ID as seed for consistency)
        client_seed = str(user_id)
        conn.execute(
            "INSERT INTO user_client_seeds (user_id, client_seed, nonce) VALUES (?, ?, 0)",
            (user_id, client_seed)
        )
        conn.commit()
        
        return client_seed, 0
    
    def _increment_nonce(self, user_id):
        """Increment user's nonce"""
        conn = get_conn()
        conn.execute(
            "UPDATE user_client_seeds SET nonce = nonce + 1 WHERE user_id = ?",
            (user_id,)
        )
        conn.commit()
    
    def _generate_game_hash(self, server_seed, client_seed, nonce):
        """Generate game hash from seeds and nonce"""
        combined = f"{server_seed}:{client_seed}:{nonce}"
        return hashlib.sha256(combined.encode()).hexdigest()
    
    def _get_footer(self):
        """Get footer with bot name and avatar"""
        bot_name = self.bot.user.name if self.bot.user else "AutoBet"
        bot_avatar = self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        return {"text": f"{bot_name} • Provably Fair", "icon_url": bot_avatar}
    
    @tasks.loop(minutes=1)
    async def seed_rotation_task(self):
        """Check every minute if it's 5:30 PM to rotate seeds"""
        now = datetime.now()
        
        # Check if it's 5:30 PM (17:30)
        if now.hour == 17 and now.minute == 30:
            await self._rotate_seed()
    
    async def _rotate_seed(self):
        """Rotate server seed - reveal old, create new"""
        conn = get_conn()
        
        # Get current active seed
        active = self._get_active_seed()
        
        if not active:
            return
        
        # Mark it as revealed and set end time
        now = int(time.time())
        conn.execute("""
            UPDATE server_seeds 
            SET revealed = 1, end_time = ?
            WHERE id = ?
        """, (now, active['id']))
        conn.commit()
        
        # Create new seed
        new_seed, new_hash = self._create_new_seed()
        
        # Post to channel if set
        if self.pf_channel_id:
            channel = self.bot.get_channel(self.pf_channel_id)
            if channel:
                # Send revealed seed embed
                await self._post_revealed_seed(channel, active)
                
                # Send new seed embed
                await self._post_new_seed(channel, new_hash)
    
    async def _post_revealed_seed(self, channel, seed_data):
        """Post revealed seed embed"""
        conn = get_conn()
        seed_id = seed_data['id']
        
        # Get full seed data
        row = conn.execute("""
            SELECT seed, hash, start_time, end_time 
            FROM server_seeds 
            WHERE id = ?
        """, (seed_id,)).fetchone()
        
        if not row:
            return
        
        seed, hash_val, start_time, end_time = row
        
        start_str = datetime.fromtimestamp(start_time).strftime("%A, %B %d, %Y %I:%M %p")
        end_str = datetime.fromtimestamp(end_time).strftime("%A, %B %d, %Y %I:%M %p")
        
        embed = discord.Embed(
            title=f"🎲 Daily Server Seed Revealed (ID: {seed_id})",
            description=(
                f"The secret server seed for the period **{start_str}** to **{end_str}** "
                f"is now revealed. You can use this seed to verify game outcomes during that period."
            ),
            color=0x2ecc71
        )
        
        embed.add_field(
            name="📜 Revealed Server Seed (Secret)",
            value=f"```{seed}```",
            inline=False
        )
        
        embed.add_field(
            name="🔒 Original Server Hash (Commitment)",
            value=f"```{hash_val}```",
            inline=False
        )
        
        embed.add_field(
            name="⏰ Period Ended / Seed Revealed At",
            value=f"{end_str}",
            inline=False
        )
        
        embed.add_field(
            name="⚠️ How to Verify",
            value="Verify games by checking SHA256(Revealed Server Seed) matches Original Server Hash, then re-calculate outcome.",
            inline=False
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await channel.send(embed=embed)
    
    async def _post_new_seed(self, channel, new_hash):
        """Post new seed active embed"""
        conn = get_conn()
        
        # Get the new seed ID
        row = conn.execute("""
            SELECT id, start_time 
            FROM server_seeds 
            WHERE revealed = 0 
            ORDER BY id DESC 
            LIMIT 1
        """).fetchone()
        
        if not row:
            return
        
        seed_id, start_time = row
        start_str = datetime.fromtimestamp(start_time).strftime("%A, %B %d, %Y %I:%M %p")
        
        # Calculate time until next reveal (24 hours)
        next_reveal = datetime.fromtimestamp(start_time) + timedelta(hours=24)
        time_diff = next_reveal - datetime.now()
        hours = int(time_diff.total_seconds() // 3600)
        minutes = int((time_diff.total_seconds() % 3600) // 60)
        
        embed = discord.Embed(
            title=f"🔐 New Server Seed Active (ID: {seed_id})",
            description="A new server seed period has started! All games from now until the next rotation will use this seed.",
            color=0x3498db
        )
        
        embed.add_field(
            name="🔒 Server Hash (Commitment)",
            value=f"```{new_hash}```",
            inline=False
        )
        
        embed.add_field(
            name="📅 Period Started",
            value=start_str,
            inline=False
        )
        
        embed.add_field(
            name="⏳ Next Seed Reveal In",
            value=f"{hours} hours, {minutes} minutes (Tomorrow at 5:30 PM)",
            inline=False
        )
        
        embed.add_field(
            name="📢 What This Means",
            value="This hash commits to the secret seed. When revealed tomorrow, you'll be able to verify all games played during this period.",
            inline=False
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await channel.send(embed=embed)
    
    # ═══════════════════════════════════════════
    #           PUBLIC API FOR GAMES
    # ═══════════════════════════════════════════
    
    def get_seeds_for_game(self, user_id):
        """
        Called by games to get seeds before game starts.
        Returns: (server_seed_id, server_seed, client_seed, nonce, game_hash)
        """
        active = self._get_active_seed()
        if not active:
            # Emergency: create seed if none exists
            self._create_new_seed()
            active = self._get_active_seed()
        
        client_seed, nonce = self._get_user_client_seed(user_id)
        game_hash = self._generate_game_hash(active['seed'], client_seed, nonce)
        
        return (
            active['id'],
            active['seed'],
            client_seed,
            nonce,
            game_hash
        )
    
    def log_game_result(self, user_id, game_type, seed_id, client_seed, nonce, 
                       game_hash, outcome, outcome_details, bet_amount, payout):
        """
        Called by games after game ends to log result.
        outcome_details: String with game-specific outcome info
        """
        conn = get_conn()
        now = int(time.time())
        
        conn.execute("""
            INSERT INTO game_results 
            (user_id, game_type, seed_id, client_seed, nonce, game_hash, 
             outcome, outcome_details, bet_amount, payout, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (user_id, game_type, seed_id, client_seed, nonce, game_hash,
              outcome, outcome_details, bet_amount, payout, now))
        conn.commit()
        
        # Increment user's nonce for next game
        self._increment_nonce(user_id)
    
    # ═══════════════════════════════════════════
    #                 COMMANDS
    # ═══════════════════════════════════════════
    
    @commands.command(name="pf", aliases=["provablyfair"])
    async def provably_fair_info(self, ctx):
        """Show current server seed info"""
        active = self._get_active_seed()
        
        if not active:
            return await ctx.reply("❌ No active server seed found!", mention_author=True)
        
        start_str = datetime.fromtimestamp(active['start_time']).strftime("%A, %B %d, %Y %I:%M %p")
        
        # Calculate time until next reveal
        next_reveal = datetime.fromtimestamp(active['start_time']) + timedelta(hours=24)
        time_diff = next_reveal - datetime.now()
        hours = int(time_diff.total_seconds() // 3600)
        minutes = int((time_diff.total_seconds() % 3600) // 60)
        
        embed = discord.Embed(
            title="🔐 Provably Fair - Current Server Seed",
            description="All games use this server seed until the next rotation.",
            color=0x3498db
        )
        
        embed.add_field(
            name="🔒 Server Hash (Commitment)",
            value=f"```{active['hash']}```",
            inline=False
        )
        
        embed.add_field(
            name="📅 Period Started",
            value=start_str,
            inline=False
        )
        
        embed.add_field(
            name="⏳ Next Seed Reveal In",
            value=f"{hours} hours, {minutes} minutes",
            inline=False
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="verify")
    async def verify_game(self, ctx, game_id: int = None):
        """Verify a specific game by ID"""
        if game_id is None:
            embed = discord.Embed(
                description="❌ Usage: `.verify <game_id>`",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=True, delete_after=5)
        
        conn = get_conn()
        
        # Check if game exists
        game_check = conn.execute("""
            SELECT g.id, g.game_type, g.timestamp, s.revealed
            FROM game_results g
            JOIN server_seeds s ON g.seed_id = s.id
            WHERE g.id = ? AND g.user_id = ?
        """, (game_id, ctx.author.id)).fetchone()
        
        if not game_check:
            embed = discord.Embed(
                description="❌ Game not found or not yours!",
                color=0xe74c3c
            )
            return await ctx.reply(embed=embed, mention_author=False, delete_after=5)
        
        gid, game_type, timestamp, revealed = game_check
        time_str = datetime.fromtimestamp(timestamp).strftime("%B %d, %Y at %I:%M %p")
        
        # Create verification prompt embed
        embed = discord.Embed(
            title="🔐 Provably Fair Verification",
            description=(
                f"**Game ID:** #{game_id}\n"
                f"**Game Type:** {game_type.capitalize()}\n"
                f"**Played On:** {time_str}\n\n"
                f"{'✅ Seed revealed - Ready to verify!' if revealed else '⏳ Seed not yet revealed'}\n\n"
                "Click the button below to verify this game's fairness."
            ),
            color=0x3498db
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        # Create view with verify button
        view = VerifyView(self, ctx.author.id, game_id)
        await ctx.reply(embed=embed, view=view, mention_author=True)
    
    @commands.command(name="seeds", aliases=["mygames"])
    async def my_recent_games(self, ctx):
        """Show user's recent games"""
        conn = get_conn()
        
        games = conn.execute("""
            SELECT id, game_type, outcome, bet_amount, payout, timestamp
            FROM game_results
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 10
        """, (ctx.author.id,)).fetchall()
        
        if not games:
            return await ctx.reply("❌ You haven't played any games yet!", mention_author=True)
        
        embed = discord.Embed(
            title="Your Recent Games",
            description="Your last 10 games (use `.verify <game_id>` to verify)",
            color=0x3498db
        )
        
        for game in games:
            game_id, game_type, outcome, bet, payout, timestamp = game
            time_str = f"<t:{timestamp}:R>"
            
            outcome_emoji = "✅" if outcome == "win" else "❌"
            
            embed.add_field(
                name=f"{outcome_emoji} Game #{game_id} - {game_type.capitalize()}",
                value=f"Bet: {bet} | Payout: {payout} | {time_str}",
                inline=False
            )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="clientseed")
    async def set_client_seed(self, ctx, seed: str = None):
        """Set custom client seed"""
        if seed is None:
            return await ctx.reply("❌ Usage: `.clientseed <your_seed>`", mention_author=True)
        
        if len(seed) > 64:
            return await ctx.reply("❌ Client seed must be 64 characters or less!", mention_author=True)
        
        conn = get_conn()
        
        # Update or insert
        conn.execute("""
            INSERT INTO user_client_seeds (user_id, client_seed, nonce)
            VALUES (?, ?, 0)
            ON CONFLICT(user_id) DO UPDATE SET client_seed = ?, nonce = 0
        """, (ctx.author.id, seed, seed))
        conn.commit()
        
        embed = discord.Embed(
            title="Client Seed Updated",
            description=f"Your new client seed: `{seed}`\n\nThis will be used for all future games.",
            color=0x2ecc71
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await ctx.reply(embed=embed, mention_author=True)
    
    @commands.command(name="revealseed")
    async def reveal_seed_manual(self, ctx):
        """Owner/Admin only: Manually reveal current server seed"""
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        try:
            await self._rotate_seed()
            
            embed = discord.Embed(
                title="✅ Server Seed Revealed",
                description=(
                    "Current server seed has been revealed and a new seed has been generated!\n\n"
                    f"Check <#{self.pf_channel_id}> for the revealed seed." if self.pf_channel_id else "Set pf_channel_id to post reveals!"
                ),
                color=0x2ecc71
            )
            
            footer = self._get_footer()
            embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
            
            await ctx.reply(embed=embed, mention_author=True)
        except Exception as e:
            await ctx.reply(f"❌ Error rotating seed: {str(e)}", mention_author=True)
    
    @commands.command(name="setchannel")
    async def set_pf_channel(self, ctx):
        """Owner/Admin only: Set the current channel as PF announcement channel"""
        if not is_admin(ctx.author.id):
            return await ctx.reply("❌ This command is for admins only!", mention_author=True)
        
        self.pf_channel_id = ctx.channel.id
        
        embed = discord.Embed(
            title="✅ Channel Set",
            description=f"Provably Fair announcements will now be posted in {ctx.channel.mention}",
            color=0x2ecc71
        )
        
        footer = self._get_footer()
        embed.set_footer(text=footer["text"], icon_url=footer["icon_url"])
        
        await ctx.reply(embed=embed, mention_author=True)


# ═══════════════════════════════════════════
#       HELPER FUNCTIONS FOR GAME FILES
# ═══════════════════════════════════════════

def get_game_seeds(bot, user_id):
    """Get seeds for a new game (call this at game start)"""
    pf_cog = bot.get_cog("ProvablyFair")
    if pf_cog:
        return pf_cog.get_seeds_for_game(user_id)
    return None

def log_game(bot, user_id, game_type, outcome, bet_amount, payout, 
             seed_id, client_seed, nonce, game_hash, outcome_details=""):
    """
    Log game result (call this at game end)
    
    CORRECT ORDER:
    1. bot
    2. user_id
    3. game_type (e.g. "coinflip")
    4. outcome (e.g. "win" or "loss")
    5. bet_amount
    6. payout
    7. seed_id
    8. client_seed
    9. nonce
    10. game_hash
    11. outcome_details (optional)
    """
    pf_cog = bot.get_cog("ProvablyFair")
    if pf_cog:
        # Map to internal function with correct parameter order
        pf_cog.log_game_result(
            user_id=user_id,
            game_type=game_type,
            seed_id=seed_id,
            client_seed=client_seed,
            nonce=nonce,
            game_hash=game_hash,
            outcome=outcome,
            outcome_details=outcome_details,
            bet_amount=bet_amount,
            payout=payout
        )


async def setup(bot):
    await bot.add_cog(ProvablyFair(bot))