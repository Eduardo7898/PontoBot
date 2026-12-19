from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guilds" DROP COLUMN "language";"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "guilds" ADD "language" VARCHAR(10) NOT NULL DEFAULT 'en';"""


MODELS_STATE = (
    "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"
)
