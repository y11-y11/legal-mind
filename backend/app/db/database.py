"""数据库连接管理 - Tortoise ORM"""
from tortoise import Tortoise

from app.config import settings


async def init_db():
    db_url = settings.DATABASE_URL

    # Tortoise 使用 postgres:// 格式，而 .env 里写的是 postgresql://
    if db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgres://")

    await Tortoise.init(
        db_url=db_url,
        modules={
            "models": [
                "app.models.user",
                "app.models.case",
                "app.models.chat",
                "app.models.document",
            ]
        },
        use_tz=False,   # Windows 下不设置时区避免报错
        # Tortoise 1.x 用 contextvar 管理状态，lifespan 和请求运行在不同的 asyncio task 中，
        # 需要开启全局兜底，否则请求里会报 "No TortoiseContext is currently active"
        _enable_global_fallback=True,
    )
    await Tortoise.generate_schemas(safe=True)

async def close_db():
    '''关闭数据库连接'''
    await Tortoise.close_connections()
