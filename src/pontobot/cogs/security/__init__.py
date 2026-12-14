from typing import TYPE_CHECKING

from .cog import Security

if TYPE_CHECKING:
    from pontobot import PontoBot


async def setup(bot: "PontoBot") -> None:
    await bot.add_cog(Security(bot))
