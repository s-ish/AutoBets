import discord
from discord.ext import commands
import os


class Extra(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.command(name="ranks", help="Display the server ranks card")
    async def ranks(self, ctx: commands.Context):
        """
        Command that sends the ranks PNG image.
        """
        # Path to the ranks image (relative to bot's root directory)
        ranks_path = "assets/ranks/ranks.png"
        
        # Check if the file exists
        if not os.path.exists(ranks_path):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Error!**",
                description="Ranks image not found! Please contact an administrator.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            await ctx.reply(embed=embed, mention_author=False)
            return
        
        # Send the image
        with open(ranks_path, "rb") as f:
            file = discord.File(f, filename="ranks.png")
            await ctx.reply(file=file, mention_author=False)
        
        # The file is automatically cleaned up from memory when the 'with' block exits
        # and the file object goes out of scope

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error):
        """
        Listener that catches all command errors.
        If the error is CommandNotFound, show the unknown command embed.
        """
        
        # Only handle CommandNotFound errors
        if isinstance(error, commands.CommandNotFound):
            embed = discord.Embed(
                title="<:error_0:1462409087915524282> **Unknown Command!**",
                description="Unknown command! Do `.help` for a list of commands.",
                color=0xe74c3c
            )
            embed.set_footer(
                text=self.bot.user.name,
                icon_url=self.bot.user.avatar.url if self.bot.user and self.bot.user.avatar else None
            )
            
            await ctx.reply(embed=embed, mention_author=True)
        
        # For other errors, let them propagate (or handle them here)
        else:
            # You can add other error handling here if needed
            # For now we will just print it to console
            print(f"[Extra] Unhandled error: {type(error).__name__}: {error}")


async def setup(bot):
    await bot.add_cog(Extra(bot))