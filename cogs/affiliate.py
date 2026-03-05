import discord
from discord.ext import commands
from discord.ui import View, Button
import sqlite3
import datetime
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import json

# Load Config
BASE_DIR = Path(__file__).resolve().parents[1]
with open(BASE_DIR / "config" / "config.json", "r", encoding="utf-8") as f:
    config = json.load(f)

# Constants
HOUSE_EDGE = 0.05 # 5% house edge assumed
COMMISSION_RATE = 0.33 # 33% of house edge
DB_PATH = "database/wallet.db"

class AffiliateDB:
    @staticmethod
    def get_conn():
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def init_db():
        conn = AffiliateDB.get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS affiliates (
                user_id INTEGER PRIMARY KEY,
                referrer_id INTEGER,
                referral_timestamp INTEGER,
                claimable_balance REAL DEFAULT 0,
                total_claimed REAL DEFAULT 0
            )
        """)
        conn.commit()
        conn.close()

    @staticmethod
    def get_affiliate_data(user_id):
        conn = AffiliateDB.get_conn()
        # Data for the user as a REFERRER
        stats = conn.execute("""
            SELECT 
                (SELECT COUNT(*) FROM affiliates WHERE referrer_id = ?) as total_referrals,
                COALESCE(SUM(claimable_balance), 0) as claimable,
                COALESCE(SUM(total_claimed), 0) as claimed,
                (SELECT referrer_id FROM affiliates WHERE user_id = ?) as referred_by
            FROM affiliates WHERE referrer_id = ?
        """, (user_id, user_id, user_id)).fetchone()
        conn.close()
        return stats

# --- UI GENERATOR ---
async def create_affiliate_card(data):
    # Dimensions match the clean UI in image
    width, height = 600, 300
    img = Image.new("RGB", (width, height), "#0b141a")
    draw = ImageDraw.Draw(img)
    
    # Fonts (Fallbacks to default if path not found)
    try:
        font_main = ImageFont.truetype("assets/fonts/Roboto-Bold.ttf", 32)
        font_label = ImageFont.truetype("assets/fonts/Roboto-Regular.ttf", 16)
        font_value = ImageFont.truetype("assets/fonts/Roboto-Bold.ttf", 24)
        font_footer = ImageFont.truetype("assets/fonts/Roboto-Regular.ttf", 14)
    except:
        font_main = ImageFont.load_default()
        font_label = ImageFont.load_default()
        font_value = ImageFont.load_default()
        font_footer = ImageFont.load_default()

    # Title
    draw.text((width//2, 40), "AutoBet Affiliates", fill="white", font=font_main, anchor="mm")
    
    # Grid Layout
    # Column 1
    draw.text((80, 100), "Referred By", fill="#7a8fa3", font=font_label)
    ref_by = f"{data['referred_by']}" if data['referred_by'] else "N/A"
    draw.text((80, 125), str(ref_by), fill="white", font=font_value)

    draw.text((80, 180), "Claimable Balance", fill="#7a8fa3", font=font_label)
    draw.text((80, 205), f"{data['claimable']:.2f}", fill="white", font=font_value)

    # Column 2
    draw.text((350, 100), "Total Referrals", fill="#7a8fa3", font=font_label)
    draw.text((350, 125), f"{data['total_referrals']} user(s)", fill="white", font=font_value)

    draw.text((350, 180), "Total Claimed", fill="#7a8fa3", font=font_label)
    draw.text((350, 205), f"{data['claimed']:.2f}", fill="white", font=font_value)

    # Footer
    footer_text = "Earn 33% of house edge from your referrals' bets (first 30 days only)"
    draw.text((width//2, 270), footer_text, fill="#1e88e5", font=font_footer, anchor="mm")

    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

# --- BUTTONS ---
class AffiliateView(View):
    def __init__(self, user_id, bot):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.bot = bot

    @discord.ui.button(label="Claim Balance", style=discord.ButtonStyle.success)
    async def claim(self, interaction: discord.Interaction, button: Button):
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message("Not your dashboard.", ephemeral=True)
        
        conn = AffiliateDB.get_conn()
        data = conn.execute("SELECT SUM(claimable_balance) as amt FROM affiliates WHERE referrer_id = ?", (self.user_id,)).fetchone()
        amount = data['amt'] or 0

        if amount <= 0:
            return await interaction.response.send_message("You have no balance to claim!", ephemeral=True)

        # Update Affiliates: Move claimable to claimed
        conn.execute("UPDATE affiliates SET total_claimed = total_claimed + claimable_balance, claimable_balance = 0 WHERE referrer_id = ?", (self.user_id,))
        # Update Main Balance
        conn.execute("UPDATE users SET balance = balance + ? WHERE id = ?", (amount, self.user_id))
        conn.commit()
        conn.close()

        await interaction.response.send_message(f"✅ Successfully claimed **{amount:.2f}** points to your wallet!", ephemeral=True)

    @discord.ui.button(label="Copy Command", style=discord.ButtonStyle.primary)
    async def copy(self, interaction: discord.Interaction, button: Button):
        embed = discord.Embed(title="Your Affiliate Command", color=0x2b2d31)
        embed.description = (
            "Share this command with your friends to get 33% of the "
            "house edge from their bets for 30 days!\n\n"
            f"```.affiliate {interaction.user.id}```"
        )
        embed.set_footer(text="AutoCasino", icon_url=self.bot.user.avatar.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="How It Works", style=discord.ButtonStyle.secondary)
    async def how_it_works(self, interaction: discord.Interaction, button: Button):
        embed = discord.Embed(title="How It Works", color=0x2b2d31)
        embed.add_field(name="1. Invite Friends", value="Ask friends to use your unique affiliate command.", inline=False)
        embed.add_field(name="2. Referral Period", value="You earn commissions from their wagers for the first 30 days of their activity.", inline=False)
        embed.add_field(name="3. 33% Rule", value="We take the house edge (approx 5%) and give you 33% of that value on every bet they make!", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

class Affiliate(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        AffiliateDB.init_db()

    @commands.command(name="affiliate")
    async def affiliate(self, ctx, referrer_id: int = None):
        user_id = ctx.author.id

        # --- LOGIC: LINKING A NEW REFERRAL ---
        if referrer_id:
            if referrer_id == user_id:
                return await ctx.reply("❌ You cannot refer yourself!")
            
            conn = AffiliateDB.get_conn()
            existing = conn.execute("SELECT referrer_id FROM affiliates WHERE user_id = ?", (user_id,)).fetchone()
            
            if existing and existing['referrer_id']:
                conn.close()
                return await ctx.reply("❌ You have already been referred by someone else.")

            # Create the link
            now = int(datetime.datetime.now().timestamp())
            conn.execute("INSERT OR REPLACE INTO affiliates (user_id, referrer_id, referral_timestamp) VALUES (?, ?, ?)", 
                         (user_id, referrer_id, now))
            conn.commit()
            conn.close()
            return await ctx.reply(f"✅ You are now an affiliate of `{referrer_id}`!")

        # --- LOGIC: SHOW DASHBOARD ---
        data = AffiliateDB.get_affiliate_data(user_id)
        card = await create_affiliate_card(data)
        file = discord.File(card, filename="affiliate.png")
        
        embed = discord.Embed(
            description=f"{ctx.author.mention} - Please read the information inside \"How It Works\" before using the affiliate program.",
            color=0x2b2d31
        )
        embed.set_image(url="attachment://affiliate.png")
        
        view = AffiliateView(user_id, self.bot)
        await ctx.reply(embed=embed, file=file, view=view)

# Helper function to be called in game wagers
def track_affiliate_commission(user_id, wager_amount):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    affiliate = conn.execute("SELECT referrer_id, referral_timestamp FROM affiliates WHERE user_id = ?", (user_id,)).fetchone()
    
    if affiliate and affiliate['referrer_id']:
        # Check 30 day limit
        thirty_days_ago = int((datetime.datetime.now() - datetime.timedelta(days=30)).timestamp())
        if affiliate['referral_timestamp'] > thirty_days_ago:
            commission = (wager_amount * HOUSE_EDGE) * COMMISSION_RATE
            conn.execute("UPDATE affiliates SET claimable_balance = claimable_balance + ? WHERE user_id = ?", (commission, user_id))
            conn.commit()
    conn.close()

async def setup(bot):
    await bot.add_cog(Affiliate(bot))