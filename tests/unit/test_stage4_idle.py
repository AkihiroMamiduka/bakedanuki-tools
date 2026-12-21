# coding: utf-8
"""Maya本体を起動せず、専用シーンの遅延処理の記録と打ち切りを確認する。"""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts._stage4_drag import drain_idle_events


def test_idle_events_include_followup_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """後続のコマンドが増えた場合も、空になるまでの各巡を記録する。"""
    calls: list[str] = []
    deferred = Mock(side_effect=[["a"], ["b", "c"], []])
    maya = SimpleNamespace(
        cmds=SimpleNamespace(evalDeferred=deferred),
        utils=SimpleNamespace(processIdleEvents=lambda: calls.append("idle")),
    )
    monkeypatch.setitem(sys.modules, "maya", maya)
    queue, elapsed = drain_idle_events(lambda: calls.append("flush"))
    assert calls == ["idle", "flush", "idle", "flush"]
    assert queue == [1, 2, 0]
    assert len(elapsed) == 2 and all(ms >= 0 for ms in elapsed)


@pytest.mark.parametrize("pending, rounds", [([], 0), (["a"], 512)])
def test_idle_events_stop_at_limit(
    monkeypatch: pytest.MonkeyPatch, pending: list[str], rounds: int
) -> None:
    """開始時に空なら即座に戻り、処理が残り続けるときは残件数を返す。"""
    process, flush = Mock(), Mock()
    maya = SimpleNamespace(
        cmds=SimpleNamespace(evalDeferred=Mock(return_value=pending)),
        utils=SimpleNamespace(processIdleEvents=process),
    )
    monkeypatch.setitem(sys.modules, "maya", maya)
    queue, elapsed = drain_idle_events(flush)
    assert process.call_count == flush.call_count == len(elapsed) == rounds
    assert queue == [len(pending)] * (rounds + 1)
