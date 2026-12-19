from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" ADD "antinuke_whitelist_users" TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE "guild_module_configs" ADD "antinuke_timeout_minutes" INT NOT NULL DEFAULT 30;
        ALTER TABLE "guild_module_configs" ADD "antinuke_whitelist_roles" TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE "guild_module_configs" ADD "antinuke_auto_recovery" INT NOT NULL DEFAULT 1;
        ALTER TABLE "guild_module_configs" ADD "antinuke_action_limits" TEXT NOT NULL DEFAULT '{}';
        ALTER TABLE "guild_module_configs" ADD "antinuke_window_seconds" INT NOT NULL DEFAULT 10;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_whitelist_users";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_timeout_minutes";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_whitelist_roles";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_auto_recovery";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_action_limits";
        ALTER TABLE "guild_module_configs" DROP COLUMN "antinuke_window_seconds";"""


MODELS_STATE = (
    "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"
    "/N7Xwz6sv/AcwGtfI="
)
