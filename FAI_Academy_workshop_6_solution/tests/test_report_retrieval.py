from scripts.retrieval.fase_2 import report_markdown


def test_one_table_per_question_compares_text_not_rank_or_id():
    questions = [{"id": "01", "question": "Hours?", "expected": "hours"}]
    def hit(id, text):
        return {"chunk_id": id, "text": text, "metadata": {"source_path": "A.pdf", "page_numbers": [1]}, "score": 0.9}
    results = {"Small": {"01": [hit("a", "Open 9 to 5"), hit("b", "Closed Sunday")]},
               "Large": {"01": [hit("c", "Open 9  to 5")]}}
    report = report_markdown(questions, results, {"MiniLM": "NOT RUN: empty collection"})
    assert report.count("| Retrieved passage |") == 1
    assert "| Yes | Yes | N/A" in report
    assert "| Yes | No | N/A" in report
    assert "GPT analysis" not in report
    assert "similarit" not in report
    assert report.count("Open 9 to 5") == 1


def test_available_empty_results_are_no_not_unavailable():
    q = [{"id": "01", "question": "Question", "expected": "x"}]
    hit = {"chunk_id": "a", "text": "Text", "metadata": {}}
    report = report_markdown(q, {"Small": {"01": [hit]}, "Large": {"01": []}}, {})
    assert "| Yes | No | N/A" in report
