import discord
from discord.ext import commands
import time
import subprocess
import platform
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO
import json
from pathlib import Path
import math

# Try to import psutil
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

# ======================
# CONFIG & PATHS
# ======================
# Adjust parents[2] if your folder structure is different (e.g., bot/cogs/ping.py -> root is parents[2])
BASE_DIR = Path(__file__).parents[2] 

# Font Configuration - Change these filenames to match the fonts you want!
FONT_BOLD = "Poppins-Bold.ttf" 
FONT_REGULAR = "Poppins-Regular.ttf"
# Fallback font if custom ones aren't found
FONT_FALLBACK = "arial.ttf" 

# ======================
# GRAPHICS UTILITIES
# ======================
def load_custom_font(name: str, size: int):
    """Robust font loader that tries custom path first, then system fallback"""
    font_path = BASE_DIR / "assets" / "fonts" / name
    try:
        return ImageFont.truetype(str(font_path), size)
    except OSError:
        try:
            # Try loading directly from system/current folder
            return ImageFont.truetype(name, size)
        except OSError:
            # Ultimate fallback to default PIL font
            try:
                return ImageFont.truetype(FONT_FALLBACK, size)
            except:
                return ImageFont.load_default()

def draw_rounded_rect(draw, xy, corner_radius, fill=None, outline=None, width=1):
    """Draws a rounded rectangle"""
    upper_left_point = xy[0]
    bottom_right_point = xy[1]
    draw.rounded_rectangle(
        [upper_left_point, bottom_right_point],
        radius=corner_radius,
        fill=fill,
        outline=outline,
        width=width
    )

def get_status_color(value: float, thresholds: list, inverse: bool = False):
    """
    Returns a hex color based on thresholds.
    thresholds = [warning_level, critical_level]
    inverse = True means higher is better (not used for ping, used for e.g. battery)
    """
    if value == -1: return "#5865F2" # Blurple for N/A
    
    good, warn, bad = "#57F287", "#FEE75C", "#ED4245" # Green, Yellow, Red
    
    if value < thresholds[0]:
        return good
    elif value < thresholds[1]:
        return warn
    else:
        return bad

# ======================
# PING CARD GENERATOR
# ======================
async def create_modern_card(
    bot: discord.Client,
    msg_latency: float,
    api_latency: float,
    internet_latency: float,
    cpu_load: str,
    uptime_str: str,
    status_text: str
) -> BytesIO:
    """Generates a modern, dashboard-style ping card"""
    
    # Canvas Settings
    W, H = 800, 450
    BG_COLOR = "#23272A"       # Very dark grey
    CARD_BG = "#2C2F33"        # Slightly lighter grey
    TEXT_MAIN = "#FFFFFF"
    TEXT_SUB = "#99AAB5"
    ACCENT = "#5865F2"         # Discord Blurple
    
    img = Image.new("RGBA", (W, H), BG_COLOR)
    draw = ImageDraw.Draw(img)
    
    # Load Fonts
    font_title = load_custom_font(FONT_BOLD, 40)
    font_subtitle = load_custom_font(FONT_REGULAR, 20)
    font_metric_label = load_custom_font(FONT_REGULAR, 18)
    font_metric_value = load_custom_font(FONT_BOLD, 32)
    font_small = load_custom_font(FONT_REGULAR, 16)

    # --- Header Section ---
    # Draw Bot Avatar (Placeholder circle if we can't fetch real pixels easily without async http in pillow)
    # Note: Fetching avatar bytes inside a blocking PIL function is slow. 
    # We will draw a stylish placeholder circle with the first letter of bot name.
    
    draw.ellipse((40, 40, 110, 110), fill=ACCENT)
    initial = bot.user.name[0].upper() if bot.user else "B"
    
    # Center letter in circle
    # Using getbbox for precise centering
    bbox = font_title.getbbox(initial)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    draw.text((75 - text_w/2, 75 - text_h/1.5), initial, font=font_title, fill="white")

    # Bot Name & Tagline
    draw.text((130, 45), f"{bot.user.name} Status", font=font_title, fill=TEXT_MAIN)
    draw.text((132, 90), f"System Health Check • {status_text}", font=font_subtitle, fill=TEXT_SUB)

    # --- Metrics Grid Layout ---
    # We will create 4 cards in a 2x2 grid or 1x4 row depending on preference.
    # Let's do a 2x2 grid for a balanced look.
    
    # Grid config
    start_x = 40
    start_y = 150
    card_w = 340
    card_h = 110
    gap_x = 40
    gap_y = 30
    
    metrics = [
        {
            "label": "Message Latency",
            "value": f"{int(msg_latency)} ms",
            "color": get_status_color(msg_latency, [150, 400]),
            "pos": (start_x, start_y)
        },
        {
            "label": "API Latency",
            "value": f"{int(api_latency)} ms",
            "color": get_status_color(api_latency, [150, 400]),
            "pos": (start_x + card_w + gap_x, start_y)
        },
        {
            "label": "Internet / DNS",
            "value": f"{int(internet_latency)} ms",
            "color": get_status_color(internet_latency, [200, 600]),
            "pos": (start_x, start_y + card_h + gap_y)
        },
        {
            "label": "System Uptime",
            "value": uptime_str,
            "color": "#57F287", # Always green for uptime
            "pos": (start_x + card_w + gap_x, start_y + card_h + gap_y)
        }
    ]

    for m in metrics:
        x, y = m["pos"]
        
        # Draw Card Background
        draw_rounded_rect(draw, [(x, y), (x + card_w, y + card_h)], 15, fill=CARD_BG)
        
        # Draw Status Bar (Left decorative strip)
        draw_rounded_rect(draw, [(x, y + 15), (x + 6, y + card_h - 15)], 3, fill=m["color"])
        
        # Draw Label
        draw.text((x + 25, y + 20), m["label"], font=font_metric_label, fill=TEXT_SUB)
        
        # Draw Value
        draw.text((x + 25, y + 50), m["value"], font=font_metric_value, fill=TEXT_MAIN)
        
        # Draw visual "dot" indicator in top right of card
        dot_color = m["color"]
        draw.ellipse((x + card_w - 30, y + 20, x + card_w - 15, y + 35), fill=dot_color)

    # --- Footer ---
    cpu_clean = cpu_load.replace("%", "")
    try:
        cpu_val = float(cpu_clean)
        cpu_color = get_status_color(cpu_val, [60, 85])
    except:
        cpu_val = 0
        cpu_color = "#5865F2"

    # CPU Bar at bottom
    bar_y = 400
    draw.text((40, bar_y - 25), f"CPU Load ({cpu_load})", font=font_small, fill=TEXT_SUB)
    
    # Background bar
    draw_rounded_rect(draw, [(40, bar_y), (W - 40, bar_y + 10)], 5, fill="#202225")
    
    # Fill bar (clamped to 100%)
    fill_width = min(max(cpu_val, 2), 100) / 100 * (W - 80)
    draw_rounded_rect(draw, [(40, bar_y), (40 + fill_width, bar_y + 10)], 5, fill=cpu_color)

    # Finalize
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

# ======================
# DATA HELPERS
# ======================
def get_cpu_load():
    """Get CPU load with fallback methods"""
    if PSUTIL_AVAILABLE:
        try:
            return f"{psutil.cpu_percent(interval=None):.1f}%"
        except:
            pass
    try:
        with open('/proc/loadavg', 'r') as f:
            load = float(f.read().split()[0])
            return f"{(load / 4) * 100:.1f}%"
    except:
        return "N/A"

def get_internet_latency() -> float:
    """Ping Google DNS"""
    try:
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        command = ['ping', param, '1', '8.8.8.8']
        
        # Reduced timeout to prevent bot lag
        result = subprocess.run(command, capture_output=True, text=True, timeout=2)
        output = result.stdout
        
        if "time=" in output:
            idx = output.find("time=") + 5
            end = output.find("ms", idx)
            return float(output[idx:end].strip())
        elif "zeit=" in output: # German Windows
            idx = output.find("zeit=") + 5
            end = output.find("ms", idx)
            return float(output[idx:end].strip())
        return -1.0
    except:
        return -1.0

def format_uptime(seconds: float) -> str:
    """Format uptime cleanly"""
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    
    if days > 0: return f"{days}d {hours}h {minutes}m"
    if hours > 0: return f"{hours}h {minutes}m"
    return f"{minutes}m {int(seconds % 60)}s"

# ======================
# COG CLASS
# ======================
class Ping(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.start_time = time.time()
    
    @commands.command(name="ping", aliases=["latency", "p"])
    async def ping(self, ctx):
        """Check bot health and latency"""
        
        # 1. Initial measurement
        start = time.perf_counter()
        msg = await ctx.reply("Wait a second...", mention_author=False)
        end = time.perf_counter()
        
        # 2. Gather Data
        msg_latency = (end - start) * 1000
        api_latency = self.bot.latency * 1000
        internet_latency = get_internet_latency()
        cpu_load = get_cpu_load()
        uptime_str = format_uptime(time.time() - self.start_time)
        
        # 3. Determine overall status text
        if msg_latency > 300 or api_latency > 300:
            status = "Lag Detected"
            color = 0xFEE75C # Yellow
        elif internet_latency == -1:
            status = "Network Issue"
            color = 0xED4245 # Red
        else:
            status = "Optimal"
            color = 0x57F287 # Green

        # 4. Generate Image
        # Run blocking image generation in executor to prevent freezing bot
        image_buffer = await self.bot.loop.run_in_executor(
            None,
            lambda: create_modern_card_sync(
                self.bot, msg_latency, api_latency, internet_latency, 
                cpu_load, uptime_str, status
            )
        )
        image_buffer.seek(0)

        # 5. Create Embed
        embed = discord.Embed(color=color)
        embed.set_image(url="attachment://ping.png")
        embed.set_footer(text=f"Requested by {ctx.author.display_name}", icon_url=ctx.author.avatar.url if ctx.author.avatar else None)
        
        # 6. Send
        file = discord.File(image_buffer, filename="ping.png")
        await msg.edit(content=None, embed=embed, attachments=[file])

# Wrapper for the sync call in executor
def create_modern_card_sync(*args):
    # This just calls the async-defined function but synchronously 
    # (Since PIL is blocking anyway, we stripped async from the internal logic)
    import asyncio
    return asyncio.run(create_modern_card(*args)) if asyncio.iscoroutinefunction(create_modern_card) else create_modern_card(*args)

# Redefine create_modern_card as sync for PIL efficiency
def create_modern_card(bot, msg_latency, api_latency, internet_latency, cpu_load, uptime_str, status_text) -> BytesIO:
    # Canvas Settings
    W, H = 800, 450
    BG_COLOR = "#23272A"       
    CARD_BG = "#2C2F33"        
    TEXT_MAIN = "#FFFFFF"
    TEXT_SUB = "#B9BBBE"
    
    img = Image.new("RGBA", (W, H), BG_COLOR)
    draw = ImageDraw.Draw(img)
    
    # Load Fonts
    font_title = load_custom_font(FONT_BOLD, 42)
    font_subtitle = load_custom_font(FONT_REGULAR, 20)
    font_label = load_custom_font(FONT_REGULAR, 18)
    font_value = load_custom_font(FONT_BOLD, 36)
    
    # 1. Header
    # Draw a colored sidebar based on status
    status_color = get_status_color(msg_latency, [150, 300])
    draw.rectangle([(0, 0), (15, H)], fill=status_color)
    
    # Title
    draw.text((50, 40), f"{bot.user.name} / System", font=font_title, fill="white")
    draw.text((52, 90), f"Status: {status_text}  •  Uptime: {uptime_str}", font=font_subtitle, fill=TEXT_SUB)

    # 2. Cards (Latency, API, Net)
    metrics = [
        ("Message Latency", msg_latency, [150, 300]),
        ("Discord API", api_latency, [150, 300]),
        ("Internet Latency", internet_latency, [200, 500])
    ]
    
    start_y = 150
    card_height = 80
    
    for i, (label, value, thresholds) in enumerate(metrics):
        y_pos = start_y + (i * (card_height + 20))
        
        # Card Bg
        draw_rounded_rect(draw, [(50, y_pos), (500, y_pos + card_height)], 10, fill=CARD_BG)
        
        # Label
        draw.text((70, y_pos + 25), label, font=font_label, fill=TEXT_SUB)
        
        # Value
        val_str = f"{int(value)} ms" if value != -1 else "N/A"
        val_color = get_status_color(value, thresholds)
        
        # Right align value
        # bbox = font_value.getbbox(val_str)
        # val_w = bbox[2] - bbox[0]
        draw.text((350, y_pos + 15), val_str, font=font_value, fill=val_color)

    # 3. CPU Circle (Right side)
    # Draw a big radial progress bar for CPU
    cx, cy = 650, 275
    radius = 80
    thickness = 15
    
    # Background ring
    draw.arc((cx-radius, cy-radius, cx+radius, cy+radius), start=0, end=360, fill=CARD_BG, width=thickness)
    
    # Progress ring
    try:
        cpu_val = float(cpu_load.replace("%",""))
    except:
        cpu_val = 0
    
    angle = (cpu_val / 100) * 360
    cpu_color = get_status_color(cpu_val, [60, 85])
    
    # -90 is top, pillow arcs are clockwise
    draw.arc((cx-radius, cy-radius, cx+radius, cy+radius), start=-90, end=-90+angle, fill=cpu_color, width=thickness)
    
    # Center text
    draw.text((cx, cy-15), "CPU", font=font_label, fill=TEXT_SUB, anchor="mm")
    draw.text((cx, cy+15), cpu_load, font=font_subtitle, fill="white", anchor="mm")

    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf

async def setup(bot):
    await bot.add_cog(Ping(bot))