from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" ADD "antinuke_enabled" INT NOT NULL DEFAULT 1;
        ALTER TABLE "guild_module_configs" ADD "antinuke_punish_mode" VARCHAR(32) NOT NULL DEFAULT 'strip_roles';
        ALTER TABLE "guild_module_configs" ADD "antinuke_log_channel_id" BIGINT;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_enabled";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_punish_mode";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_log_channel_id";"""


MODELS_STATE = (
    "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"
)
