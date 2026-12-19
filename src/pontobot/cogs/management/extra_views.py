"""Reexportação das views de gerenciamento de Tickets e Recrutamento de Equipe."""

from .recruitment_config_view import RecruitmentConfigView
from .ticket_config_view import TicketsConfigView

__all__ = ["RecruitmentConfigView", "TicketsConfigView"]
