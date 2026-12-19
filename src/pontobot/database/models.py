# database/models.py
from datetime import datetime

from dateutil.parser import isoparse
from tortoise import fields
from tortoise.models import Model

# ----------------------------------------------------------------------
# CUSTOM FIELDS
# ----------------------------------------------------------------------


class SafeDateTimeField(fields.DatetimeField):
    """Custom field to safely parse SQLite ISO timestamps into Python datetime objects."""

    def to_python_value(self, value: object) -> datetime | None:
        if value is None or isinstance(value, datetime):
            return value

        if isinstance(value, str):
            try:
                return isoparse(value.strip())
            except (ValueError, TypeError):
                return None

        return super().to_python_value(value)


# ----------------------------------------------------------------------
# TABLES
# ----------------------------------------------------------------------


class Guild(Model):
    guild_id = fields.BigIntField(primary_key=True)
    master_role_id = fields.BigIntField(null=False)
    special_role_id = fields.BigIntField(null=False)
    clock_channel_id = fields.BigIntField(null=False)
    timezone = fields.CharField(max_length=100, null=False)
    language = fields.CharField(max_length=10, default="en", null=False)

    class Meta:
        table = "guilds"


class User(Model):
    user_id = fields.BigIntField(primary_key=True)
    username = fields.CharField(max_length=255, null=False)

    class Meta:
        table = "users"


class Member(Model):
    id = fields.IntField(primary_key=True)
    user = fields.ForeignKeyField("models.User", related_name="guild_memberships", on_delete=fields.CASCADE)
    guild = fields.ForeignKeyField("models.Guild", related_name="guild_members", on_delete=fields.CASCADE)

    nick = fields.CharField(max_length=255, null=False)
    registered_at = fields.DateField(auto_now_add=False)

    class Meta:
        table = "members"
        unique_together = (("user", "guild"),)


class Attendance(Model):
    id = fields.IntField(primary_key=True)
    date = fields.DateField(null=False)
    member = fields.ForeignKeyField("models.Member", related_name="attendances", on_delete=fields.CASCADE)
    checked_in_at = SafeDateTimeField(null=False)

    class Meta:
        table = "attendances"
        unique_together = (("date", "member"),)


class Metadata(Model):
    guild = fields.ForeignKeyField("models.Guild", related_name="metadata", on_delete=fields.CASCADE)
    key = fields.CharField(max_length=255, null=False)
    value = SafeDateTimeField(null=False)

    class Meta:
        table = "metadata"
        unique_together = (("guild", "key"),)


class GuildModuleConfig(Model):
    """Configurações e flags de módulos ativáveis/desativáveis por servidor."""

    guild_id = fields.BigIntField(primary_key=True)
    mod_security_enabled = fields.BooleanField(default=True)
    mod_tickets_enabled = fields.BooleanField(default=True)
    mod_presence_enabled = fields.BooleanField(default=True)
    mod_welcome_enabled = fields.BooleanField(default=True)
    mod_recruitment_enabled = fields.BooleanField(default=True)

    # Segurança
    antiraid_channel_id = fields.BigIntField(null=True)
    raid_protection_enabled = fields.BooleanField(default=True)
    antiraid_punish_mode = fields.CharField(max_length=32, default="strip_roles")
    anti_spam_enabled = fields.BooleanField(default=True)
    antinuke_enabled = fields.BooleanField(default=True)
    antinuke_punish_mode = fields.CharField(max_length=32, default="strip_roles")
    antinuke_timeout_minutes = fields.IntField(default=30)
    antinuke_window_seconds = fields.IntField(default=10)
    antinuke_auto_recovery = fields.BooleanField(default=True)
    antinuke_log_channel_id = fields.BigIntField(null=True)
    antinuke_whitelist_users = fields.TextField(default="[]")
    antinuke_whitelist_roles = fields.TextField(default="[]")
    antinuke_action_limits = fields.TextField(default="{}")

    # Boas-vindas e Saídas
    welcome_channel_id = fields.BigIntField(null=True)
    leave_channel_id = fields.BigIntField(null=True)
    welcome_embed_color = fields.IntField(null=True)
    welcome_banner_url = fields.TextField(null=True)
    leave_embed_color = fields.IntField(null=True)
    leave_banner_url = fields.TextField(null=True)

    # Tickets
    ticket_category_id = fields.BigIntField(null=True)
    ticket_support_role_id = fields.BigIntField(null=True)
    ticket_log_channel_id = fields.BigIntField(null=True)

    # Recrutamento de Equipe
    recruitment_team_role_id = fields.BigIntField(null=True)
    recruitment_approved_role_id = fields.BigIntField(null=True)
    recruitment_form_category_id = fields.BigIntField(null=True)
    recruitment_answers_channel_id = fields.BigIntField(null=True)
    recruitment_results_channel_id = fields.BigIntField(null=True)
    recruitment_roblox_enabled = fields.BooleanField(default=True)

    class Meta:
        table = "guild_module_configs"


class Ticket(Model):
    """Registro de tickets abertos e fechados por servidor."""

    id = fields.IntField(primary_key=True)
    guild_id = fields.BigIntField(index=True)
    ticket_number = fields.IntField()
    channel_id = fields.BigIntField(null=True)
    opener_id = fields.BigIntField(index=True)
    staff_id = fields.BigIntField(null=True, index=True)
    category = fields.CharField(max_length=64)
    status = fields.CharField(max_length=20, default="open")
    rating = fields.SmallIntField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    closed_at = fields.DatetimeField(null=True)

    class Meta:
        table = "tickets"


class TicketStaffStat(Model):
    """Métricas de atendimento e avaliações da equipe em tickets."""

    id = fields.IntField(primary_key=True)
    guild_id = fields.BigIntField(index=True)
    staff_id = fields.BigIntField(index=True)
    atendimentos = fields.IntField(default=0)
    total_ratings = fields.IntField(default=0)
    rating_sum = fields.IntField(default=0)

    class Meta:
        table = "ticket_staff_stats"
        unique_together = (("guild_id", "staff_id"),)
