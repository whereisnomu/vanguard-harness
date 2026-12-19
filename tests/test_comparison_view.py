from vanguard.comparison_view import render_html


def test_html_comparison_escapes_values_and_aligns_tasks():
    report = {"comparable": False, "note": "<script>alert(1)</script>", "runs": [
        {"run_id": "<img src=x>", "status": "complete", "first_pass": {"passed": 1, "known": 1, "unknown": 0},
         "usage": None, "tasks": [{"task_id": "a", "status": "complete", "attempts": 1, "first_pass": True}]},
        {"run_id": "second", "status": "paused", "first_pass": {"passed": 0, "known": 0, "unknown": 1},
         "usage": None, "tasks": [{"task_id": "b", "status": "paused", "attempts": 2, "first_pass": None}]},
    ]}
    html = render_html(report)
    assert "<script>" not in html
    assert "&lt;img src=x&gt;" in html
    assert 'scope="col"' in html
    assert "Missing" in html
