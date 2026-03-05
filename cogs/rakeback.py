import discord
from discord.ext import commands
from discord.ui import View, Button
import datetime

from services.db import (
    ensure_user,
    get_rakeback,
    reset_rakeback,
    change_balance
)

# -------------------- CLAIM BUTTON --------------------
class ClaimRakebackButton(View):
    def __init__(self, user_id: int, amount: float, bot):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.amount = amount
        self.bot = bot

    async def on_timeout(self):
        # Disable button when timeout
        for item in self.children:
            item.disabled = True
        
        # Edit only if message still exists
        if hasattr(self, "message"):
            try:
                await self.message.edit(view=self)
            except:
                pass

    @discord.ui.button(
        label="Claim Rakeback",
        style=discord.ButtonStyle.green
    )
    async def claim(self, interaction: discord.Interaction, button: Button):

        # Only the user who ran command can claim
        if interaction.user.id != self.user_id:
            return await interaction.response.send_message(
                "❌ This reward is not for you.",
                ephemeral=True
            )

        now = datetime.datetime.now().strftime("%I:%M %p")

        # Add points & reset rakeback
        change_balance(self.user_id, self.amount)
        reset_rakeback(self.user_id)

        # Disable button
        for item in self.children:
            item.disabled = True

        # Success embed
        embed = discord.Embed(
            title="<:crypto:1462091052155404447> Rakeback Claimed!",
            description=(
                f"<:Money1:1463919711472455781> You successfully claimed **{self.amount:.2f} points** from rakeback.\n\n"
                f"Your rakeback rewards have been added to your balance."
            ),
            colour=discord.Color.from_rgb(0, 255, 120)
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        await interaction.response.edit_message(embed=embed, view=self)


# -------------------- MAIN COG --------------------
class Rakeback(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="rb", aliases=["rakeback"])
    async def rakeback(self, ctx: commands.Context):

        user_id = ctx.author.id
        ensure_user(user_id)

        amount = get_rakeback(user_id)
        now = datetime.datetime.now().strftime("%I:%M %p")

        # If user can't claim yet
        if amount < 1:
            embed = discord.Embed(
                title="<:crypto:1462091052155404447> Rakeback Rewards",
                description=(
                    f"<:LTC:1462088342504996865> You have **{amount:.2f} points** available.\n\n"
                    f"<:Money1:1463919711472455781> Rakeback is generated automatically:\n"
                    f"You earn **1% of every bet**.\n"
                    f"-# You need **1 point** to claim rewards."
                ),
                colour=discord.Color.from_rgb(160, 160, 160)
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )

            return await ctx.reply(embed=embed, mention_author=True)

        # User CAN claim
        embed = discord.Embed(
            title="<:crypto:1462091052155404447> Rakeback Rewards",
            description=(
                f"<:LTC:1462088342504996865> You have **{amount:.2f} points** available.\n\n"
                f"<:Money1:1463919711472455781> Rakeback is generated automatically:\n"
                f"You earn **1% of every bet**.\n"
                f"-# Press below to claim your rewards."
            ),
            colour=discord.Color.from_rgb(160, 160, 160)
        )
        embed.set_footer(
            text=self.bot.user.name,
            icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
        )

        view = ClaimRakebackButton(user_id, amount, self.bot)
        msg = await ctx.reply(embed=embed, view=view, mention_author=True)

        view.message = msg  # store message reference safely


async def setup(bot):
    await bot.add_cog(Rakeback(bot))