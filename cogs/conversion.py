import discord
from discord.ext import commands
from services.rates import get_ltc_price

class Conversion(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.points_per_ltc = 10000

    def format_points(self, amount):
        return "{:,}".format(round(amount, 2)).rstrip('0').rstrip('.')

    @commands.command(name="convert")
    async def convert(self, ctx):
        ltc_price = await get_ltc_price()
        if ltc_price == 0:
            return await ctx.reply("❌ Error fetching live rates. Try again later.")

        embed = discord.Embed(
            title="ℹ️ Current Conversion Rates 💱",
            color=0x2b2d31
        )

        # Block 1: 1 Point
        ltc_val = 1 / self.points_per_ltc
        usd_val = ltc_val * ltc_price
        embed.add_field(
            name="🟡 1 Point:",
            value=f"= **{ltc_val:.4f} LTC**\n(approx. **${usd_val:.4f} USD**)",
            inline=False
        )

        # Block 2: 1 USD
        pts_from_usd = (1 / ltc_price) * self.points_per_ltc
        ltc_from_usd = 1 / ltc_price
        embed.add_field(
            name="💵 1 USD:",
            value=f"= **{pts_from_usd:.2f} Points**\n(approx. **{ltc_from_usd:.8f} LTC**)",
            inline=False
        )

        # Block 3: 1 LTC
        embed.add_field(
            name="💰 1 LTC:",
            value=f"= **{self.points_per_ltc:,} Points**\n(approx. **${ltc_price:,.2f} USD**)",
            inline=False
        )

        # Bottom Tip
        embed.description = "If you want to convert a specific amount, use `.price <amount>`"
        
        embed.set_footer(text=f"AutoBet | Live LTC Rate: 1 LTC / ${ltc_price:,.2f} USD / {self.points_per_ltc} Points")
        await ctx.reply(embed=embed)

    @commands.command(name="price")
    async def price(self, ctx, amount: float = None):
        if amount is None:
            return await ctx.reply("❌ Usage: `.price <amount>`")

        ltc_price = await get_ltc_price()
        if ltc_price == 0:
            return await ctx.reply("❌ Error fetching live rates.")

        embed = discord.Embed(
            title=f"ℹ️ Conversion for {amount:g} 💱",
            color=0x2b2d31
        )

        # Block 1: Points to LTC/USD
        p_ltc = amount / self.points_per_ltc
        p_usd = p_ltc * ltc_price
        embed.add_field(
            name=f"🟡 {amount:g} Points:",
            value=f"= **{p_ltc:g} LTC**\n(approx. **${p_usd:,.2f} USD**)",
            inline=False
        )

        # Block 2: USD to Points/LTC
        u_pts = (amount / ltc_price) * self.points_per_ltc
        u_ltc = amount / ltc_price
        embed.add_field(
            name=f"💵 {amount:g} USD:",
            value=f"= **{u_pts:,.0f} Points**\n(approx. **{u_ltc:.8f} LTC**)",
            inline=False
        )

        # Block 3: LTC to Points/USD
        l_pts = amount * self.points_per_ltc
        l_usd = amount * ltc_price
        embed.add_field(
            name=f"💰 {amount:g} LTC:",
            value=f"= **{l_pts:,.0f} Points**\n(approx. **${l_usd:,.0f} USD**)",
            inline=False
        )

        embed.set_footer(text=f"AutoBet | Live LTC Rate: 1 LTC / ${ltc_price:,.2f} USD / {self.points_per_ltc} Points")
        await ctx.reply(embed=embed)

async def setup(bot):
    await bot.add_cog(Conversion(bot))