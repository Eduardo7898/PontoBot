from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return r"""
        CREATE TABLE IF NOT EXISTS "guild_module_configs" (
    "guild_id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "mod_security_enabled" INT NOT NULL,
    "mod_tickets_enabled" INT NOT NULL,
    "mod_presence_enabled" INT NOT NULL,
    "mod_welcome_enabled" INT NOT NULL,
    "mod_recruitment_enabled" INT NOT NULL,
    "antiraid_channel_id" BIGINT,
    "raid_protection_enabled" INT NOT NULL,
    "antiraid_punish_mode" VARCHAR(32) NOT NULL,
    "anti_spam_enabled" INT NOT NULL,
    "welcome_channel_id" BIGINT,
    "leave_channel_id" BIGINT,
    "welcome_embed_color" INT,
    "welcome_banner_url" TEXT,
    "ticket_category_id" BIGINT,
    "ticket_support_role_id" BIGINT,
    "ticket_log_channel_id" BIGINT,
    "recruitment_team_role_id" BIGINT,
    "recruitment_approved_role_id" BIGINT,
    "recruitment_form_category_id" BIGINT,
    "recruitment_answers_channel_id" BIGINT,
    "recruitment_results_channel_id" BIGINT,
    "recruitment_roblox_enabled" INT NOT NULL
) /* Configurações e flags de módulos ativáveis\/desativáveis por servidor. */;
        CREATE TABLE IF NOT EXISTS "tickets" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "guild_id" BIGINT NOT NULL,
    "ticket_number" INT NOT NULL,
    "channel_id" BIGINT,
    "opener_id" BIGINT NOT NULL,
    "staff_id" BIGINT,
    "category" VARCHAR(64) NOT NULL,
    "status" VARCHAR(20) NOT NULL,
    "rating" SMALLINT,
    "created_at" TIMESTAMP NOT NULL,
    "closed_at" TIMESTAMP
) /* Registro de tickets abertos e fechados por servidor. */;
CREATE INDEX IF NOT EXISTS "idx_tickets_guild_i_55a096" ON "tickets" ("guild_id");
CREATE INDEX IF NOT EXISTS "idx_tickets_opener__e6c081" ON "tickets" ("opener_id");
CREATE INDEX IF NOT EXISTS "idx_tickets_staff_i_c86e24" ON "tickets" ("staff_id");
        CREATE TABLE IF NOT EXISTS "ticket_staff_stats" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "guild_id" BIGINT NOT NULL,
    "staff_id" BIGINT NOT NULL,
    "atendimentos" INT NOT NULL,
    "total_ratings" INT NOT NULL,
    "rating_sum" INT NOT NULL,
    CONSTRAINT "uid_ticket_staf_guild_i_f16f03" UNIQUE ("guild_id", "staff_id")
) /* Métricas de atendimento e avaliações da equipe em tickets. */;
CREATE INDEX IF NOT EXISTS "idx_ticket_staf_guild_i_46cbfd" ON "ticket_staff_stats" ("guild_id");
CREATE INDEX IF NOT EXISTS "idx_ticket_staf_staff_i_5c6fdd" ON "ticket_staff_stats" ("staff_id");"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "ticket_staff_stats";
        DROP TABLE IF EXISTS "guild_module_configs";
        DROP TABLE IF EXISTS "tickets";"""


MODELS_STATE = (
    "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"
    "laGP9cWn5VDR1RcnP72A307e0rT0b9+T9/NFeG"
)
