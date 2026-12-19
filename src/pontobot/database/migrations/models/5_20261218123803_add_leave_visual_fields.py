from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" ADD "leave_banner_url" TEXT;
        ALTER TABLE "guild_module_configs" ADD "leave_embed_color" INT;"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guild_module_configs" DROP COLUMN "leave_banner_url";
        ALTER TABLE "guild_module_configs" DROP COLUMN "leave_embed_color";"""


MODELS_STATE = (
    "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"
)
