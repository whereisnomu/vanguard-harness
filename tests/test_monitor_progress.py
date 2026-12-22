import json

from vanguard.monitor import snapshot


def test_snapshot_summarizes_repeated_worker_actions_without_exposing_content(tmp_path):
    repo = tmp_path / 'repo'
    runs = tmp_path / 'runs'
    run = runs / 'one'
    run.mkdir(parents=True)
    (run / 'state.json').write_text(json.dumps({
        'repo': str(repo), 'run_id': 'one', 'status': 'running',
        'tasks': {'task': {'status': 'running', 'attempt': 1}, 'next': {'status': 'pending'}},
    }), encoding='utf-8')
    checkpoint = run / 'checkpoints' / 'task-1'
    checkpoint.mkdir(parents=True)
    event = {'tool': 'read_file', 'args': {'path': 'private.py'},
             'result': 'secret contents', 'error': False}
    (checkpoint / 'state.json').write_text(json.dumps({
        'task_id': 'task', 'session': 2, 'stagnant_sessions': 1, 'events': [event] * 4,
    }), encoding='utf-8')
    result = snapshot(runs, repo)['runs'][0]
    assert result['progress']['counts'] == {'running': 1, 'pending': 1}
    assert result['progress']['workers']['task'] == {
        'tool_calls': 4, 'repeated_calls': 3, 'context_session': 2,
        'stagnant_sessions': 1, 'warning': 'repeated_tool_call',
    }
    assert 'secret contents' not in json.dumps(result)
    assert 'private.py' not in json.dumps(result)


def test_snapshot_does_not_infer_progress_without_a_valid_checkpoint(tmp_path):
    run = tmp_path / 'runs' / 'one'
    run.mkdir(parents=True)
    (run / 'state.json').write_text(json.dumps({
        'repo': str(tmp_path), 'status': 'running',
        'tasks': {'task': {'status': 'running', 'attempt': 1}},
    }), encoding='utf-8')
    result = snapshot(run.parent, tmp_path)['runs'][0]
    assert result['progress']['workers'] == {}


def test_snapshot_distinguishes_changed_observations_and_reports_context_stall(tmp_path):
    run = tmp_path / 'runs' / 'one'
    checkpoint = run / 'checkpoints' / 'task-1'
    checkpoint.mkdir(parents=True)
    (run / 'state.json').write_text(json.dumps({
        'repo': str(tmp_path), 'status': 'paused',
        'tasks': {'task': {'status': 'paused', 'attempt': 1}},
    }), encoding='utf-8')
    events = [{'tool': 'read_file', 'args': {'path': 'a'}, 'result': value, 'error': False}
              for value in ('old', 'old', 'new')]
    (checkpoint / 'state.json').write_text(json.dumps({
        'task_id': 'task', 'session': 4, 'stagnant_sessions': 2, 'events': events,
    }), encoding='utf-8')
    worker = snapshot(run.parent, tmp_path)['runs'][0]['progress']['workers']['task']
    assert worker['repeated_calls'] == 0
    assert worker['warning'] == 'stagnant_contexts'


def test_snapshot_ignores_mismatched_checkpoint(tmp_path):
    run = tmp_path / 'runs' / 'one'
    checkpoint = run / 'checkpoints' / 'task-1'
    checkpoint.mkdir(parents=True)
    (run / 'state.json').write_text(json.dumps({
        'repo': str(tmp_path), 'tasks': {'task': {'status': 'running', 'attempt': 1}},
    }), encoding='utf-8')
    (checkpoint / 'state.json').write_text(json.dumps({
        'task_id': 'other', 'events': [],
    }), encoding='utf-8')
    assert snapshot(run.parent, tmp_path)['runs'][0]['progress']['workers'] == {}
