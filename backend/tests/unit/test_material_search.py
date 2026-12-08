from app.domain.material_search import rank_material_chunks


def test_hybrid_search_includes_text_and_vector_matches_and_merges_overlap():
    hits = rank_material_chunks(
        "时间片轮转 ＳＪＦ",
        [
            ("text", "操作系统的时间片轮转和 SJF", 0.2),
            ("vector", "按既定顺序逐个执行", 0.8),
            ("both", "时间片轮转 SJF", 0.9),
            ("weak", "数据库事务", 0.649),
        ],
    )
    assert hits[0] == ("both", 1.0)
    assert {chunk_id for chunk_id, _ in hits[1:]} == {"text", "vector"}


def test_hybrid_search_caps_results_and_orders_ties_by_id():
    chunks = [(f"chunk-{index:02}", "SJF", 0.9) for index in reversed(range(45))]
    hits = rank_material_chunks("SJF", chunks)
    assert [chunk_id for chunk_id, _ in hits] == [f"chunk-{index:02}" for index in range(30)]
    assert rank_material_chunks("TCP", [("weak", "SJF", None)]) == []
