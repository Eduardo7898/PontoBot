from typing import TYPE_CHECKING

from .cog import Recruitment
from .views import DecisaoCandidaturaView, PainelEquipeLayout

if TYPE_CHECKING:
    from pontobot import PontoBot


async def setup(bot: "PontoBot") -> None:
    await bot.add_cog(Recruitment(bot))
    bot.add_view(PainelEquipeLayout())
    bot.add_view(DecisaoCandidaturaView())
