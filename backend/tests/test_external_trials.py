from types import SimpleNamespace

import pytest

from scripts import evaluate_external_trials as trials


def test_time_sample_ignores_labels_and_input_order():
    records = {
        'z': {'epoch': 1, 'label': 0},
        'a': {'epoch': 1, 'label': 1},
        'y': {'epoch': 2, 'label': 1},
        'b': {'epoch': 3, 'label': 0},
        'x': {'epoch': 4, 'label': 1},
        'c': {'epoch': 5, 'label': 0},
    }
    selected = trials.sample_members(set(records), records, 3)
    assert selected == ['b', 'c', 'z']
    for row in records.values():
        row['label'] = 1 - row['label']
    assert trials.sample_members(list(reversed(records)), records, 3) == selected
    assert trials.sample_members(records, records, None) == sorted(records)
    assert trials.sample_members(records, records, 20) == sorted(records)
    with pytest.raises(ValueError, match='正整数'):
        trials.sample_members(records, records, 0)


def test_score_all_runs_methods_after_a_failure(monkeypatch, tmp_path):
    seen = []

    def run(command, *, check):
        assert check is False
        assert command[-4:-1] == ['score', str(tmp_path / 'inputs'), str(tmp_path / 'models')]
        seen.append(command[-1])
        return SimpleNamespace(returncode=1 if command[-1] == 'failed-model' else 0)

    monkeypatch.setattr(trials.subprocess, 'run', run)
    methods = ['first-model', 'failed-model', 'later-model']
    result = trials.score_all(tmp_path / 'protocol.json', methods, tmp_path / 'inputs', tmp_path / 'models')
    assert seen == methods
    assert result == ['failed-model']
