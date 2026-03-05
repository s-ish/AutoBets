import discord
from discord.ext import commands
import random
import asyncio
import time
import os
import datetime
from pathlib import Path
from PIL import Image, ImageSequence
from cogs.affiliate import track_affiliate_commission

from services.db import ensure_user, get_balance, change_balance, add_wager, check_limit
from services.db import add_rakeback


# ─────────────────────────────
# PATHS / CONSTANTS
# ─────────────────────────────

# Base dir detection
try:
    BASE_DIR = Path(__file__).resolve().parents[1]
except Exception:
    BASE_DIR = Path.cwd()

WARD_ASSETS = BASE_DIR / "assets" / "ward"

if not WARD_ASSETS.exists():
    alt_base = Path(__file__).resolve().parent
    WARD_ASSETS = alt_base / "assets" / "ward"
    if not WARD_ASSETS.exists():
        WARD_ASSETS = Path.cwd() / "assets" / "ward"

# Dice images: 1.png..6.png or 1.gif..6.gif
def get_dice_path(num: int) -> Path:
    png = WARD_ASSETS / f"{num}.png"
    gif = WARD_ASSETS / f"{num}.gif"
    if png.exists():
        return png
    return gif


# Dice rectangles on bg: (x1, y1, x2, y2)
PLAYER_BOX = (205, 280, 405, 480)
BANKER_BOX = (675, 280, 875, 480)

# Limit how many frames we use from animated GIFs (for mobile safety)
MAX_DICE_FRAMES = 20


def temp_file(user_id: int, suffix: str) -> Path:
    """Create a temp GIF filename (or PNG later) in assets/ward/."""
    ts = int(time.time() * 1000)
    WARD_ASSETS.mkdir(parents=True, exist_ok=True)
    return WARD_ASSETS / f"ward_{user_id}_{ts}_{suffix}.gif"


def create_base_board():
    """
    Generates a transparent 1000x600 background.
    (0, 0, 0, 0) = Fully Transparent.
    """
    return Image.new("RGBA", (1000, 600), (0, 0, 0, 0))


def paste_dice_static(base_img, dice_path: Path, box):
    """Helper to paste a static dice image onto a base image."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    
    try:
        with Image.open(dice_path) as img:
            img = img.convert("RGBA")
            try:
                img_resized = img.resize((w, h), Image.Resampling.LANCZOS)
            except AttributeError:
                img_resized = img.resize((w, h), Image.ANTIALIAS)
            
            base_img.paste(img_resized, (x1, y1), img_resized)
    except Exception as e:
        print(f"[WARD] Error pasting static dice: {e}")


def paste_dice_animated(bg_frames, dice_path: Path, box):
    """
    Paste dice (animated or static) onto background frames.
    Returns (frames, duration_ms) where frames is a list of RGBA images.
    """
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1

    try:
        dice_img = Image.open(dice_path)
    except Exception as e:
        print(f"[WARD] Error opening dice image {dice_path}: {e}")
        return bg_frames, None

    # Try to read original duration
    duration = None
    try:
        duration = dice_img.info.get("duration", None)
    except Exception:
        pass

    # Detect animation
    try:
        is_gif = (dice_img.format == "GIF")
        n_frames = getattr(dice_img, "n_frames", 1)
        is_animated = is_gif and n_frames > 1
    except Exception:
        is_animated = False
        n_frames = 1

    # Build dice frames list
    dice_frames = []

    if is_animated:
        # Handle animated GIF (limit frames for safety)
        frames_to_take = min(n_frames, MAX_DICE_FRAMES)
        try:
            for i, frame in enumerate(ImageSequence.Iterator(dice_img)):
                if i >= frames_to_take:
                    break
                f_rgba = frame.convert("RGBA")
                # Updated resizing logic for compatibility
                try:
                    f_resized = f_rgba.resize((w, h), Image.Resampling.LANCZOS)
                except AttributeError:
                    f_resized = f_rgba.resize((w, h), Image.ANTIALIAS)
                dice_frames.append(f_resized)
        except Exception as e:
            print(f"[WARD] Error processing animated dice frames: {e}")
            dice_img.close()
            return bg_frames, duration
    else:
        # Static (PNG/single-frame GIF)
        try:
            frame = dice_img.convert("RGBA")
            try:
                f_resized = frame.resize((w, h), Image.Resampling.LANCZOS)
            except AttributeError:
                f_resized = frame.resize((w, h), Image.ANTIALIAS)
            dice_frames.append(f_resized)
        except Exception as e:
            print(f"[WARD] Error processing static dice image: {e}")
            dice_img.close()
            return bg_frames, duration

    dice_img.close()

    # If no dice frames, just return bg
    if not dice_frames:
        return bg_frames, duration

    # Build combined frames
    output_frames = []
    bg_count = len(bg_frames)
    dice_count = len(dice_frames)
    max_len = max(bg_count, dice_count)

    for i in range(max_len):
        bg_frame = bg_frames[i % bg_count].copy()
        dice_frame = dice_frames[i % dice_count]
        bg_frame.paste(dice_frame, (x1, y1), dice_frame)
        output_frames.append(bg_frame)

    return output_frames, duration


def build_board(user_id: int, player_roll: int | None, banker_roll: int | None, is_rolling: bool = False) -> Path | None:
    """
    Build the animated or static board:
      - Start with Generated Transparent Background
      - If is_rolling=True, generates a random shuffle animation.
      - Else, optionally paste player + banker dice (animated frames).
      - Save as GIF if multiple frames; PNG if only one
    Returns the final file path.
    """
    
    # ───────── ROLLING ANIMATION LOGIC ─────────
    if is_rolling:
        frames = []
        # Create a shuffling effect (e.g., 10 frames)
        for _ in range(10):
            frame = create_base_board()
            
            # Random dice 1-6
            r_p = random.randint(1, 6)
            r_b = random.randint(1, 6)
            
            p_path = get_dice_path(r_p)
            b_path = get_dice_path(r_b)
            
            if p_path.exists():
                paste_dice_static(frame, p_path, PLAYER_BOX)
            if b_path.exists():
                paste_dice_static(frame, b_path, BANKER_BOX)
                
            frames.append(frame)
            
        out = temp_file(user_id, "rolling")
        try:
            # Save as animated GIF (100ms per frame = fast roll)
            frames[0].save(
                out,
                save_all=True,
                append_images=frames[1:],
                duration=100,
                loop=0,
                disposal=2,
                optimize=False
            )
            return out
        except Exception as e:
            print(f"[WARD] Error saving rolling gif: {e}")
            return None

    # ───────── RESULT / STATIC LOGIC ─────────
    
    # Generate the base background in memory
    bg_img = create_base_board()

    # Start with a single background frame
    frames = [bg_img]
    duration = None  # ms

    # Add player dice
    if player_roll is not None:
        dp = get_dice_path(player_roll)
        if dp.exists():
            frames, duration = paste_dice_animated(frames, dp, PLAYER_BOX)

    # Add banker dice
    if banker_roll is not None:
        dp = get_dice_path(banker_roll)
        if dp.exists():
            frames, dice_duration = paste_dice_animated(frames, dp, BANKER_BOX)
            if duration is None:
                duration = dice_duration

    out = temp_file(user_id, "board")

    try:
        if len(frames) > 1:
            # Animated GIF
            frame_duration = duration if duration is not None else 60  # ms
            frames[0].save(
                out,
                save_all=True,
                append_images=frames[1:],
                duration=frame_duration,
                loop=0,
                disposal=2,
                optimize=False,
            )
        else:
            # Static PNG
            out = out.with_suffix(".png")
            frames[0].save(out, "PNG")
    except Exception as e:
        print(f"[WARD] Error saving board image: {e}")
        try:
            out = out.with_suffix(".png")
            frames[0].save(out, "PNG")
        except Exception as e2:
            print(f"[WARD] PNG fallback failed: {e2}")
            return None
    finally:
        # Close the base image
        bg_img.close()

    if not out.exists():
        print(f"[WARD] Board file not created: {out}")
        return None

    return out


# ─────────────────────────────
# COG
# ─────────────────────────────

class Ward(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        print(f"[WARD] Cog initialized. Assets: {WARD_ASSETS}")

    @commands.command(name="ward")
    async def ward(self, ctx, bet: str):
        """
        Dice War game:
          .ward <amount>
          .ward max
          .ward all
        """
        user_id = ctx.author.id
        ensure_user(user_id)
        balance = get_balance(user_id)

        bet_str = bet.lower()
        if bet_str in ("max", "all"):
            amount = balance
        else:
            if not bet_str.isdigit():
                return await ctx.send("❌ Bet must be a number, `max`, or `all`.")
            amount = int(bet_str)

        if amount <= 0:
            return await ctx.send("❌ Bet must be greater than 0.")
        if amount > balance:
            return await ctx.send(f"❌ You only have **{balance}** points.")

        # Take bet
        if await check_limit(ctx, amount): return
        change_balance(user_id, -amount)
        
        # --- CORRECT PLACEMENT HERE ---
        # Note: variable is 'amount' in this file
        track_affiliate_commission(user_id, amount)
        # ------------------------------
        
        add_wager(user_id, amount)
        add_rakeback(user_id, amount * 0.01)

        now = datetime.datetime.now().strftime("%H:%M")

        # ───────── ROLLING PHASE (rolling animation)
        rolling_img_path = build_board(user_id, None, None, is_rolling=True)
        
        if rolling_img_path is None:
            change_balance(user_id, amount)
            return await ctx.send("❌ Error creating game board. Ask owner to check console.")

        rolling_file = discord.File(rolling_img_path, filename=rolling_img_path.name)

        rolling_embed = discord.Embed(
            title="<a:rollingdice:1462406441993240686> Ward — Rolling dices..",
            description=(
                f"**<a:danger:1462728048867807336> Bet : {amount}**\n"
                "<a:loading:1462410398195122186> The dices are rolling...\n"
                "Please wait a moment!"
            ),
            colour=0x3498db,
        )
        rolling_embed.set_image(url=f"attachment://{rolling_img_path.name}")
        rolling_embed.set_footer(text=f"AutoBet | {now}")

        msg = await ctx.send(embed=rolling_embed, file=rolling_file)

        # Little delay effect
        await asyncio.sleep(2)

        # ───────── RESULT PHASE
        player_roll = random.randint(1, 6)
        banker_roll = random.randint(1, 6)

        result_img_path = build_board(user_id, player_roll, banker_roll)
        if result_img_path is None:
            change_balance(user_id, amount)
            return await ctx.send("❌ Error creating result board. Ask owner to check console.")

        result_file = discord.File(result_img_path, filename=result_img_path.name)

        p_val = player_roll
        b_val = banker_roll

        title = "<a:rollingdice:1462406441993240686> Ward — Results"

        if p_val > b_val:
            mult = 1.98
            payout = int(amount * mult)
            win_amount = payout - amount
            change_balance(user_id, payout)

            desc = (
                f"**<:peoples:1462417223586152630> You: {player_roll} "
                f"<a:rollingdice:1462406441993240686>**\n"
                f"**<:settings:1463917178150457365> Banker: {banker_roll} "
                f"<a:rollingdice:1462406441993240686>**\n\n"
                f"**<:economy:1463920640770969641> You win {win_amount} points\n"
                f"<:economy:1463920640770969641> Payout: {payout} points!**"
            )
            colour = 0x2ecc71

        elif p_val < b_val:
            desc = (
                f"**<:peoples:1462417223586152630> You: {player_roll} "
                f"<a:rollingdice:1462406441993240686>**\n"
                f"**<:settings:1463917178150457365> Banker: {banker_roll} "
                f"<a:rollingdice:1462406441993240686>**\n\n"
                f"**<a:lossahh:1446145651040587786> You lost {amount} points!**"
            )
            colour = 0xe74c3c

        else:
            change_balance(user_id, amount)
            desc = (
                f"**<:peoples:1462417223586152630> You: {player_roll} "
                f"<a:rollingdice:1462406441993240686>**\n"
                f"**<:settings:1463917178150457365> Banker: {banker_roll} "
                f"<a:rollingdice:1462406441993240686>**\n\n"
                "**<:handshake:1462411830180970732>  Match Has been TIE between "
                "player and banker!\n"
                "<:economy:1463920640770969641> Your bet had been refunded**"
            )
            colour = 0xf1c40f

        result_embed = discord.Embed(
            title=title,
            description=desc,
            colour=colour,
        )
        result_embed.set_image(url=f"attachment://{result_img_path.name}")
        result_embed.set_footer(text=f"AutoBet | {now}")

        await msg.edit(embed=result_embed, attachments=[result_file])

        # ───────── AUTO DELETE TEMP FILES ─────────
        for path in (rolling_img_path, result_img_path):
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except Exception as e:
                print(f"[WARD] Failed to delete temp file {path}: {e}")


async def setup(bot: commands.Bot):
    await bot.add_cog(Ward(bot))