"""基础 RAG：分块、BM25 检索、置信度与抽取式回答。"""
from servicedesk.rag.index import (
    extractive_answer,
    get_index,
    is_confident,
    load_chunks,
    search_kb,
    tokenize,
)


def test_chunks_loaded_with_sections():
    chunks = load_chunks()
    assert len(chunks) >= 25
    doc_sec = {(c.doc, c.section) for c in chunks}
    assert ("VPN 远程接入", "常见故障") in doc_sec
    assert ("企业邮箱配置与密码", "密码规则") in doc_sec


def test_search_hits_expected_doc():
    hits = search_kb("VPN 连接超时怎么办？")
    assert hits and hits[0]["chunk"].doc == "VPN 远程接入"
    assert hits[0]["coverage"] > 0.3
    assert is_confident("VPN 连接超时怎么办？", hits)


def test_out_of_domain_is_not_confident():
    for q in ("食堂今天午餐吃什么", "今天天气怎么样", "公司年会什么时候举办"):
        assert not is_confident(q, search_kb(q)), q


def test_tokenize_drops_stopwords_and_keeps_ascii():
    toks = tokenize("请问 VPN 的密码多少天更换？")
    assert "vpn" in toks and "密码" in toks
    assert "怎么" not in toks and "请问" not in toks


def test_extractive_answer_cites_chunk():
    q = "域账号密码多久需要更换一次？"
    hit = search_kb(q)[0]
    answer = extractive_answer(q, hit)
    assert answer.startswith("根据《企业邮箱配置与密码》")
    assert "90 天" in answer


def test_index_is_cached():
    assert get_index() is get_index()
