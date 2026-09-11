'''
删除旧表脚本
用于解决 checkpoint 表结构版本不匹配问题
'''

import asyncio
import asyncpg
import os
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from app.config import settings

async def drop_tables():
    """删除所有 checkpoint 相关表"""
    conn = None
    try:
        print(f"正在连接数据库: {settings.DATABASE_URL}")
        conn = await asyncpg.connect(settings.DATABASE_URL)
        
        # 检查表是否存在
        tables = await conn.fetch("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_name IN ('checkpoints', 'checkpoint_writes', 'checkpoint_blobs', 'checkpoint_migrations')
            AND table_schema = 'public'
        """)

        if not tables:
            print("⚠️ 没有找到 checkpoint 相关表，无需删除")
            return

        print(f"找到 {len(tables)} 个表: {[t['table_name'] for t in tables]}")

        # 按照依赖顺序删除（先删除有外键依赖的）
        await conn.execute("DROP TABLE IF EXISTS checkpoint_blobs CASCADE")
        await conn.execute("DROP TABLE IF EXISTS checkpoint_writes CASCADE")
        await conn.execute("DROP TABLE IF EXISTS checkpoints CASCADE")
        # 必须同时删除 checkpoint_migrations：LangGraph 的 setup() 靠这张表记录迁移版本，
        # 若保留，下次启动 setup() 读到已是最新版本会跳过所有建表语句，导致 checkpoints 表无法重建。
        await conn.execute("DROP TABLE IF EXISTS checkpoint_migrations CASCADE")

        print("✅ 旧表已成功删除")

        # 验证删除
        remaining = await conn.fetch("""
            SELECT table_name
            FROM information_schema.tables
            WHERE table_name IN ('checkpoints', 'checkpoint_writes', 'checkpoint_blobs', 'checkpoint_migrations')
            AND table_schema = 'public'
        """)
        
        if not remaining:
            print("✅ 验证通过：所有表已删除")
        else:
            print(f"⚠️ 仍有表存在: {[r['table_name'] for r in remaining]}")
            
    except asyncpg.PostgresError as e:
        print(f"❌ PostgreSQL 错误: {e}")
        raise
    except Exception as e:
        print(f"❌ 其他错误: {e}")
        raise
    finally:
        if conn and not conn.is_closed():
            await conn.close()
            print("数据库连接已关闭")

async def main():
    """主函数"""
    print("=" * 50)
    print("删除 Checkpoint 表迁移脚本")
    print("=" * 50)
    
    # 确认操作
    confirm = input("⚠️ 确认要删除所有 checkpoint 表吗？(y/N): ")
    if confirm.lower() != 'y':
        print("操作已取消")
        return
    
    await drop_tables()
    
    print("=" * 50)
    print("下一步：重启应用，让系统自动创建新表")
    print("=" * 50)

if __name__ == "__main__":
    asyncio.run(main())