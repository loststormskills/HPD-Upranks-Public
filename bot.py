import discord
from discord.ext import commands
import json
import os
import database

with open('config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

database.init_db()

class HPDbot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix="!",
            intents=discord.Intents.all()
        )
        self.config = config

    async def setup_hook(self):
        for filename in os.listdir('./cogs'):
            if filename.endswith('.py'):
                await self.load_extension(f'cogs.{filename[:-3]}')
        
        if self.config.get("guild_id"):
            guild = discord.Object(id=self.config["guild_id"])
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self):
        print(f'Logged in as {self.user} (ID: {self.user.id})')
        print('------')

bot = HPDbot()

if __name__ == '__main__':
    import asyncio
    import sys
    if sys.platform == 'win32':
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass

    bot.run(config['bot_token'])
