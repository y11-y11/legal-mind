"""检索效果评测脚本

对比「混合检索」(向量 + BM25 + 重排序) 与「单一向量检索」的召回效果，
量化 BM25 关键词召回在法条号、案号等精确查询上的补漏收益，用于把简历里的
「召回命中率提升约 30%」替换成实测数字。

用法：
    1. 先运行 `uv run python scripts/build_index.py` 把 PostgreSQL 案例导入 ChromaDB
    2. 运行 `uv run python scripts/eval_retrieval.py [top_k]`

评测集说明：
    1. 语义查询 —— 用自然语言描述法律诉求（向量检索的主场），当前按 seed_cases 的
       3 条示例预填；扩充案例后请同步在 SEMANTIC_QUERIES 里追加。
    2. 关键词查询 —— 由每条案例的「案号 / 法条」字段自动生成（BM25 的主场），
       无需人工维护，随案例库自动扩展。
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tortoise import Tortoise

from app.agents.retrieval_agent import RetrievalAgent
from app.config import settings
from app.rag.vector_store import get_vector_store

# 评测的 Top-K，默认与线上 RAG_TOP_K 保持一致，可通过命令行参数覆盖
TOP_K = int(sys.argv[1]) if len(sys.argv) > 1 else settings.RAG_TOP_K

# 语义查询（人工整理）：(查询文本, 期望命中的案号)
# 扩充案例后在此追加，案号须与 seed_cases / 数据库里的 case_number 完全一致
SEMANTIC_QUERIES = [
    ("离婚财产怎么分割", "（2023）京0105民初12345号"),
    ("公司拖欠工资被迫离职怎么索赔", "（2022）沪浦劳人仲案字第7890号"),
    ("交通事故赔偿标准", "（2023）粤03民终5678号"),
]


def _db_url() -> str:
    """把 .env 里的 postgresql:// 转成 Tortoise 需要的 postgres://"""
    url = settings.DATABASE_URL
    return url.replace("postgresql://", "postgres://", 1)


async def _load_cases():
    """从 PostgreSQL 加载案例，作为评测集的 ground truth 来源"""
    await Tortoise.init(
        db_url=_db_url(),
        modules={"models": ["app.models.case"]},
    )
    from app.models.case import Case
    return await Case.all()


def build_keyword_queries(cases):
    """由案号 / 法条字段自动生成关键词查询"""
    queries = []
    for case in cases:
        if case.case_number:
            queries.append((case.case_number, case.case_number))
        if case.laws:
            for law in case.laws[:2]:  # 每个案例最多取 2 条法条
                queries.append((law, case.case_number))
    return queries


async def vector_only_retrieve(store, query: str, k: int):
    """单一向量检索（对照组）：直接 top-k 相似性检索"""
    retriever = store.as_retriever(search_kwargs={"k": k})
    docs = await retriever.ainvoke(query)
    return [doc.metadata.get("case_number") for doc in docs]


def reciprocal_rank(hits, expected, k):
    """返回期望案例在 top-k 中的倒数排名（MRR 用），未命中返回 0"""
    for i, cn in enumerate(hits[:k], start=1):
        if cn == expected:
            return 1.0 / i
    return 0.0


async def evaluate():
    cases = await _load_cases()
    if not cases:
        print("❌ 数据库中没有案例，请先运行 scripts/seed_cases.py 插入数据")
        return

    store = get_vector_store()
    # 检查向量库是否已有数据（需先运行 build_index.py）
    existing = store.get()
    if not existing or not existing.get("documents"):
        print("❌ 向量库为空，请先运行 scripts/build_index.py 构建索引")
        return

    hybrid_agent = RetrievalAgent()

    test_sets = [
        ("语义查询", SEMANTIC_QUERIES),
        ("关键词查询", build_keyword_queries(cases)),
    ]

    # 汇总统计：query_type -> {"hybrid_hits": int, "vector_hits": int,
    #                           "hybrid_mrr": float, "vector_mrr": float, "total": int}
    stats = {}

    print(f"评测 Top-K = {TOP_K}\n")
    for qtype, queries in test_sets:
        if not queries:
            continue

        hybrid_hits = vector_hits = 0
        hybrid_mrr = vector_mrr = 0.0

        print(f"━━━ {qtype} ━━━")
        for query, expected in queries:
            # 混合检索（含 BM25 + 重排序）
            hybrid_results = await hybrid_agent.retrieve(query, top_k=TOP_K)
            hybrid_cns = [r.get("case_number") for r in hybrid_results]

            # 单一向量检索（对照组）
            vector_cns = await vector_only_retrieve(store, query, TOP_K)

            h_hit = expected in hybrid_cns[:TOP_K]
            v_hit = expected in vector_cns[:TOP_K]
            hybrid_hits += int(h_hit)
            vector_hits += int(v_hit)
            hybrid_mrr += reciprocal_rank(hybrid_cns, expected, TOP_K)
            vector_mrr += reciprocal_rank(vector_cns, expected, TOP_K)

            print(f"  查询：{query}")
            print(f"    期望案号：{expected}")
            print(f"    混合检索：{'✅ 命中' if h_hit else '❌ 漏检'} | 向量检索：{'✅ 命中' if v_hit else '❌ 漏检'}")

        total = len(queries)
        stats[qtype] = {
            "hybrid_hits": hybrid_hits,
            "vector_hits": vector_hits,
            "hybrid_mrr": hybrid_mrr,
            "vector_mrr": vector_mrr,
            "total": total,
        }
        print()

    # ── 汇总报告 ──
    print("=" * 60)
    print("评测结果汇总")
    print("=" * 60)
    all_hybrid_hits = all_vector_hits = 0
    all_total = 0
    for qtype, s in stats.items():
        total = s["total"]
        all_total += total
        all_hybrid_hits += s["hybrid_hits"]
        all_vector_hits += s["vector_hits"]
        h_recall = s["hybrid_hits"] / total
        v_recall = s["vector_hits"] / total
        h_mrr = s["hybrid_mrr"] / total
        v_mrr = s["vector_mrr"] / total
        print(f"\n【{qtype}】共 {total} 条")
        print(f"  Recall@{TOP_K}：混合 {s['hybrid_hits']}/{total} = {h_recall:.1%} | 向量 {s['vector_hits']}/{total} = {v_recall:.1%}")
        print(f"  MRR：混合 {h_mrr:.3f} | 向量 {v_mrr:.3f}")

    # 总体 + 结论
    if all_total:
        h_recall_all = all_hybrid_hits / all_total
        v_recall_all = all_vector_hits / all_total
        print(f"\n【总体】共 {all_total} 条")
        print(f"  Recall@{TOP_K}：混合 {all_hybrid_hits}/{all_total} = {h_recall_all:.1%} | 向量 {all_vector_hits}/{all_total} = {v_recall_all:.1%}")
        # 相对提升（相对命中率，按「补回漏检的比例」口径）
        if v_recall_all > 0:
            rel_improve = (h_recall_all - v_recall_all) / v_recall_all
            print(f"  相对提升：{(h_recall_all - v_recall_all):.1%}（绝对），{rel_improve:.1%}（相对）")
        print("\n💡 简历口径建议：取【关键词查询】组的提升幅度最有说服力，")
        print("   例如「关键词类查询 Recall@5 由 X% 提升至 Y%」；语义组通常持平。")

    await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(evaluate())
