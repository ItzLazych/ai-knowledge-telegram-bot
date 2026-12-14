from pathlib import Path

from src.knowledge_base import KnowledgeBase, chunk_text


def test_chunk_text_splits_long_text_with_overlap() -> None:
    text = ("Абзац с описанием условий хранения и доставки товара. " * 25).strip()
    chunks = chunk_text(text, max_chars=250, overlap_chars=40)
    assert len(chunks) >= 4
    assert all(len(c) <= 250 for c in chunks)


def test_knowledge_base_russian_bm25_search() -> None:
    kb_dir = Path(__file__).resolve().parent.parent / "knowledge"
    kb = KnowledgeBase(kb_dir)
    docs_cnt, chunks_cnt = kb.reload()

    assert docs_cnt == 3
    assert chunks_cnt >= 3

    hits_pricing = kb.search("сколько стоит маркировка честный знак")
    assert hits_pricing
    assert hits_pricing[0].chunk.doc_name == "01_pricing_and_tariffs.md"

    hits_pickup = kb.search("забор груза с садовода и южных ворот")
    assert hits_pickup
    assert hits_pickup[0].chunk.doc_name == "02_onboarding_and_rules.md"

    hits_edo = kb.search("закрывающие документы диадок оплата")
    assert hits_edo
    assert hits_edo[0].chunk.doc_name == "03_faq_and_contacts.md"

    assert kb.search("квантовая гравитация нейтронных звёзд") == []


def test_knowledge_base_reload_picks_up_new_txt(tmp_path: Path) -> None:
    (tmp_path / "promo.txt").write_text("Скидка 20% новым клиентам в декабре по коду WINTER20.", encoding="utf-8")
    kb = KnowledgeBase(tmp_path)
    docs_cnt, chunks_cnt = kb.reload()
    assert docs_cnt == 1
    assert chunks_cnt == 1
    hits = kb.search("скидка новым клиентам")
    assert hits and "WINTER20" in hits[0].chunk.text
