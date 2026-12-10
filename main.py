import asyncio
from os import getenv

from discord import Intents, MemberCacheFlags
from discord.utils import setup_logging
from discord.ext.commands import Bot, when_mentioned
from dotenv import load_dotenv


load_dotenv()


BOT_TOKEN: str | None = getenv("BOT_TOKEN")


class Ailexyr(Bot):
    async def setup_hook(self) -> None:
        await self.load_extension("features.daily_takeover")
        return await super().setup_hook()


async def main() -> None:
    setup_logging()
    assert BOT_TOKEN is not None
    bot = Ailexyr(
        command_prefix=when_mentioned,
        help_command=None,
        intents=Intents(
            guilds=True,
            guild_messages=True,
            members=True,
        ),
        member_cache_flags=MemberCacheFlags.none(),
        chunk_guilds_at_startup=False,
        max_messages=None,
    )
    async with bot:
        await bot.start(BOT_TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
