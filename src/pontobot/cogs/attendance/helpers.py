# cogs/attendance/helpers.py
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import discord

from pontobot.utils.embeds import create_base_embed, truncate_text

from .views import DAYS_PER_PAGE, PaginationView

logger = logging.getLogger(__name__)

PERIOD_DAYS: dict[str, int] = {"today": 1, "7days": 7, "30days": 30}
PERIOD_LABELS: dict[str, str] = {
    "all": "Histórico Completo",
    "today": "Hoje",
    "7days": "Últimos 7 dias",
    "30days": "Últimos 30 dias",
}


def get_period_label(period: str, date_str: str | None = None) -> str:
    """Returns Portuguese string label for date filter period."""
    if period == "custom" and date_str:
        return f"Dia Específico ({date_str})"
    return PERIOD_LABELS.get(period, period)


def filter_dates_by_period(period: str, tz: ZoneInfo) -> list[date]:
    """Calculates a list of targeted dates based on the defined period window."""
    if period not in PERIOD_DAYS:
        return []
    today_dt = datetime.now(tz)
    return [(today_dt - timedelta(days=i)).date() for i in range(PERIOD_DAYS[period])]


def parse_custom_date(date_str: str) -> date | None:
    """Validates and parses a custom date string into a date object."""
    try:
        return datetime.strptime(date_str.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


async def post_offline_recovery_routine(bot, guild: discord.Guild, guild_data) -> None:
    """Routine for legacy servers: handles time elapsed while the bot was offline."""
    channel = bot.get_channel(guild_data.clock_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return

    server_members: set[int] = {member.id for member in guild.members}
    try:
        await remove_absent_users(bot.db, guild.id, server_members)
        await sync_offline_checkins(bot, guild, channel, server_members, guild_data)
    except Exception as e:
        logger.exception("❌ Erro durante a recuperação do servidor %s: %s", guild.id, e)


async def first_time_guild_onboarding(db, guild: discord.Guild, guild_data) -> None:
    """Routine for new servers: populates the database from scratch without error reports."""
    try:
        logger.info("📥 Populando registros iniciais no banco de dados para o servidor: %s", guild.name)
        tz = ZoneInfo(guild_data.timezone)
        await db.set_last_verification(guild.id, datetime.now(tz))
        logger.info("✅ Configuração inicial concluída com sucesso para %s.", guild.name)
    except Exception as e:
        logger.exception("❌ Erro durante a configuração inicial do servidor %s: %s", guild.id, e)


async def remove_absent_users(db, guild_id: int, server_members: set[int]) -> int:
    logger.info("🧹 Iniciando limpeza do banco de dados para membros que saíram do servidor...")
    db_members = await db.get_guild_members(guild_id)
    removed = [m for m in db_members if m.user.user_id not in server_members]

    for member in removed:
        await db.remove_member(guild_id, member.user.user_id)
        logger.info("🗑️ Membro %s (%s) removido do servidor %s.", member.nick, member.user.user_id, guild_id)

    logger.info("✅ Limpeza concluída. %d membro(s) removido(s).", len(removed))
    return len(removed)


async def sync_offline_checkins(
    bot, guild: discord.Guild, channel: discord.TextChannel, server_members: set[int], guild_data
) -> None:
    logger.info("🔎 Verificando histórico de mensagens por comandos '!ponto' perdidos...")
    tz = ZoneInfo(guild_data.timezone)
    since_when = await bot.db.get_last_verification(guild.id) or (datetime.now(tz) - timedelta(days=7))

    new_records = 0
    report_details = []

    async for msg in channel.history(after=since_when, limit=300, oldest_first=True):
        if (
            msg.author.bot
            or msg.content.strip().lower() not in {"!ponto", "!checkin"}
            or msg.author.id not in server_members
        ):
            continue

        local_dt = msg.created_at.astimezone(tz)
        member = await bot.db.ensure_member(
            guild.id, msg.author.id, msg.author.name, msg.author.display_name, local_dt.date()
        )
        if await bot.db.register_attendance(member, local_dt):
            new_records += 1
            date_str = local_dt.strftime("%d/%m/%Y")
            time_str = local_dt.strftime("%H:%M:%S")
            formatted_time = f"{date_str} às {time_str}"
            report_details.append(f"⏰ {msg.author.mention} (`{msg.author.display_name}`) — {formatted_time}")

    if new_records > 0:
        report_embed = discord.Embed(
            title="📥 Relatório de Sincronização Offline",
            description="Identifiquei membros que registraram ponto enquanto eu estava indisponível:",
            color=bot.embed_colors["info"],
            timestamp=datetime.now(tz),
        ).add_field(
            name=f"📋 Registros Recuperados ({new_records})",
            value=truncate_text("\n".join(report_details)),
            inline=False,
        )
        try:
            await channel.send(embed=report_embed)
        except discord.Forbidden:
            logger.error("❌ Permissões insuficientes para enviar relatórios offline no canal de registro.")

    await bot.db.set_last_verification(guild.id, datetime.now(tz))
    logger.info("✅ Sincronização finalizada: %d registro(s) perdido(s) recuperado(s).", new_records)


async def process_general_report(
    cog, interaction: discord.Interaction, label: str, period: str, dates: list[date], guild_data
) -> None:
    """Internal processor for general global logs output."""
    all_members = await cog.db.get_guild_members(interaction.guild.id)

    if period == "all":
        days_to_check = await cog.db.get_days_with_clock_in(interaction.guild.id, period, dates)
    else:
        days_to_check = dates

    special_role_id = guild_data.special_role_id if guild_data else None

    if not all_members or not days_to_check:
        embed = create_base_embed(
            cog.embed_colors,
            "📋 Relatório Geral de Presença",
            f"🗓️ **Filtro:** {label}\n*Exibindo status de presença organizado por dia.*\n\n"
            "*Nenhum registro ou usuário elegível encontrado para este período.*",
            "info",
        )
        return await interaction.followup.send(embed=embed, ephemeral=False)

    batch_target = list(days_to_check) if period != "all" else None
    all_attendance = await cog.db.get_attendance_for_period(interaction.guild.id, batch_target)

    sorted_days = sorted(days_to_check, reverse=True)
    day_chunks = [sorted_days[i : i + DAYS_PER_PAGE] for i in range(0, len(sorted_days), DAYS_PER_PAGE)]
    total_pages = len(day_chunks)

    guild = interaction.guild
    pages: list[discord.Embed] = []

    for page_idx, chunk in enumerate(day_chunks, start=1):
        embed = create_base_embed(
            cog.embed_colors,
            "📋 Relatório Geral de Presença",
            f"🗓️ **Filtro:** {label}\n*Exibindo status de presença organizado por dia.*",
            "info",
        )
        for day in chunk:
            present, absent = [], []
            day_attendance = all_attendance.get(day, {})

            for member_db in all_members:
                uid = member_db.user.user_id
                nick = member_db.nick or member_db.user.username
                discord_member = guild.get_member(uid) if guild else None

                registration_date = (
                    member_db.registered_at
                    if isinstance(member_db.registered_at, date)
                    else member_db.registered_at.date()
                )

                if (
                    discord_member
                    and special_role_id
                    and any(role.id == special_role_id for role in discord_member.roles)
                ):
                    present.append(f"✅ **{nick}** (`Isento/Especial`)")
                elif uid in day_attendance:
                    present.append(f"✅ **{nick}** (`{day_attendance[uid].strftime('%H:%M')}`)")
                elif day >= registration_date:
                    absent.append(f"❌ {nick}")

            present_text = "\n".join(present) if present else "*Ninguém registrou ponto*"
            absent_text = "\n".join(absent) if absent else "*Nenhuma ausência*"
            field_value = f"**Presentes:**\n{present_text}\n\n**Ausentes:**\n{absent_text}\n"

            date_field_title = f"📅 Data: {day.strftime('%d/%m/%Y')}"
            embed.add_field(name=date_field_title, value=truncate_text(field_value), inline=False)

        embed.set_footer(text=f"Página {page_idx}/{total_pages}")
        pages.append(embed)

    if total_pages > 1:
        view = PaginationView(pages, owner_id=interaction.user.id)
        await interaction.followup.send(embed=pages[0], view=view)
    else:
        await interaction.followup.send(embed=pages[0])


async def process_individual_report(
    cog, interaction: discord.Interaction, user: discord.Member, label: str, period: str, dates: list[date]
) -> None:
    """Internal processor for single target user performance profiles."""
    total_days, checkins = await cog.db.get_user_statistics(interaction.guild.id, user.id, period, dates)
    absences = max(0, total_days - checkins)
    rate = (checkins / total_days * 100) if total_days else 0.0

    embed = create_base_embed(
        cog.embed_colors,
        "📊 Estatísticas Detalhadas de Presença",
        f"👤 **Usuário:** {user.mention}\n🗓️ **Período:** {label}",
        "info",
    )
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="✅ Dias Presentes", value=f"`{checkins} dias`", inline=True)
    embed.add_field(name="❌ Dias Ausentes", value=f"`{absences} dias`", inline=True)
    embed.add_field(name="📈 Taxa de Presença", value=f"`{rate:.1f}% presença`", inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)
