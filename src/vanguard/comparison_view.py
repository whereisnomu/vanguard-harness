"""Render a self-contained, accessible comparison of saved run summaries."""

import html
import json


def _escape(value):
    return html.escape(str(value), quote=True)


def _first_pass(value):
    return "Unknown" if value is None else "Passed" if value else "Failed"


def render_html(report):
    runs = report["runs"]
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Vanguard run comparison</title><style>',
             'body{font:1rem system-ui;max-width:90rem;margin:2rem auto;padding:0 1rem}',
             'table{border-collapse:collapse;width:100%;margin:1rem 0}',
             'th,td{border:1px solid #888;padding:.5rem;text-align:left;vertical-align:top}',
             'caption{text-align:left;font-weight:bold}pre{white-space:pre-wrap;overflow-wrap:anywhere}',
             '.scroll{overflow-x:auto}</style><body><main><h1>Vanguard run comparison</h1>',
             '<p>Comparable: ' + ('Yes' if report["comparable"] else 'No') + '</p>',
             '<p>' + _escape(report.get("note", "")) + '</p><div class="scroll"><table>',
             '<caption>Run summaries</caption><thead><tr><th scope="col">Metric</th>']
    parts.extend('<th scope="col">' + _escape(run["run_id"]) + '</th>' for run in runs)
    parts.append('</tr></thead><tbody>')
    for label, key in (("Status", "status"), ("First pass", "first_pass"), ("Usage", "usage")):
        parts.append('<tr><th scope="row">' + label + '</th>')
        for run in runs:
            value = run.get(key)
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False, sort_keys=True)
            parts.append('<td>' + _escape("Unknown" if value is None else value) + '</td>')
        parts.append('</tr>')
    parts.append('</tbody></table></div><div class="scroll"><table><caption>Tasks</caption>'
                 '<thead><tr><th scope="col">Task</th>')
    parts.extend('<th scope="col">' + _escape(run["run_id"]) + '</th>' for run in runs)
    parts.append('</tr></thead><tbody>')
    indexed = [{task["task_id"]: task for task in run["tasks"]} for run in runs]
    for task_id in sorted(set().union(*(set(tasks) for tasks in indexed))):
        parts.append('<tr><th scope="row">' + _escape(task_id) + '</th>')
        for tasks in indexed:
            task = tasks.get(task_id)
            if task is None:
                parts.append('<td>Missing</td>')
            else:
                detail = (f'{task.get("status", "Unknown")}; attempts: {task.get("attempts", "Unknown")}; '
                          f'first pass: {_first_pass(task.get("first_pass"))}')
                parts.append('<td>' + _escape(detail) + '</td>')
        parts.append('</tr>')
    parts.append('</tbody></table></div></main></body></html>')
    return "".join(parts)
