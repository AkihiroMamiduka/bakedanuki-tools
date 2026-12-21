# coding: utf-8
"""専用の計測シーンで形状タブのドラッグを開始・移動・確定に分ける。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from time import perf_counter_ns
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from scripts._stage4_profile import Recorder

__all__ = ["drain_idle_events", "exercise_drags", "exercise_drag_start"]


def drain_idle_events(
    flush: Callable[[], None],
) -> tuple[list[int], list[float]]:
    """専用シーンの遅延処理を進め、各巡の前後の件数と待ち時間を返す。"""
    from maya import cmds, utils

    # 後続の遅延コマンドが追加されることもあるので巡回数に上限を設ける
    queue = [len(cmds.evalDeferred(list=True) or [])]
    idle_ms: list[float] = []
    while queue[-1] and len(idle_ms) < 512:
        start = perf_counter_ns()
        utils.processIdleEvents()
        flush()
        idle_ms.append(round((perf_counter_ns() - start) / 1e6, 3))
        queue.append(len(cmds.evalDeferred(list=True) or []))
    return queue, idle_ms


def exercise_drags(
    panel: CtrlShpEditorWindow,
    targets: Sequence[str],
    time_step: Callable[[str, Callable[[], None]], None],
    flush: Callable[[], None],
    *,
    cancel: bool = False,
) -> None:
    """左・中ドラッグを1回ずつ送り、計測外で対象全件と1操作の履歴を検証する。

    専用シーンのUndo履歴を操作ごとに空にする。time_stepは渡した操作と
    Qtのイベント処理を1回ずつ実行し、その区間の所要時間を記録する。
    cancelの場合は移動後に計測外で取り消し、開始値への復元を確認する。
    """
    from maya import cmds

    from bd_util.ui import FloatValueStepSpinBox, qt

    assert panel.selected_controllers() == tuple(targets)
    shape = panel.shape_attributes
    row = shape.rows["offset1P"]
    label = row.name_label
    editor = row.editor
    assert isinstance(editor, FloatValueStepSpinBox)
    assert editor.singleStep() == 1
    plugs = [name + "BDMainShape.offset1P" for name in targets]
    before = [cmds.getAttr(plug) for plug in plugs]
    assert any(before), "倍率による変化を確認できる開始値が必要です"
    kind = qt.QEvent.Type
    buttons = qt.Qt.MouseButton
    none = buttons.NoButton

    def check(values: list[float]) -> None:
        """全対象の実値と末尾の代表値の表示を照合する。"""
        for plug, expected in zip(plugs, values, strict=True):
            actual = cmds.getAttr(plug)
            assert actual == expected, (plug, actual, expected)
        assert editor.spin_box.value() == values[-1]

    def send(event_type: qt.QEvent.Type, dx: int) -> None:
        """属性名の中央からの横移動量を論理ピクセルで指定する。"""
        point = label.rect().center() + qt.QPoint(dx, 0)
        event = qt.QtGui.QMouseEvent(
            event_type,
            qt.QPointF(point),
            qt.QPointF(label.mapToGlobal(point)),
            none if event_type == kind.MouseMove else button,
            none if event_type == kind.MouseButtonRelease else button,
            qt.Qt.KeyboardModifier.NoModifier,
        )
        qt.QApplication.sendEvent(label, event)

    def begin() -> None:
        """左だけ方向判定の6pxまで進め、まだ値を変えずに編集を開始する。"""
        send(kind.MouseButtonPress, 0)
        if button == buttons.LeftButton:
            send(kind.MouseMove, 6)

    def check_empty(phase: str) -> None:
        """想定外の履歴が入った操作とコマンド名を失敗時に残す。"""
        assert cmds.undoInfo(query=True, undoQueueEmpty=True), (
            key,
            len(targets),
            phase,
            cmds.undoInfo(query=True, undoName=True),
        )

    # 左は方向判定後に右へ10pxで1段、中は押下位置から右へ150pxで2倍にする
    for key, button, dx, after in (
        ("left", buttons.LeftButton, 16, [v + 1 for v in before]),
        ("middle", buttons.MiddleButton, 150, [v * 2 for v in before]),
    ):
        cmds.flushUndo()
        try:
            time_step(f"{key}_begin", begin)
            assert shape.value_drag.is_active
            check_empty("begin")
            check(before)
            time_step(f"{key}_move", partial(send, kind.MouseMove, dx))
            assert shape.value_drag.is_active
            check_empty("move")
            check(after)
            if cancel:
                # 取消後のボタン解放でも仮反映が確定されないことを確認する
                shape.value_drag.cancel()
                send(kind.MouseButtonRelease, dx)
                flush()
                assert not shape.value_drag.is_active
                check(before)
                check_empty("cancel")
                continue
            time_step(
                f"{key}_commit", partial(send, kind.MouseButtonRelease, dx)
            )
            assert not shape.value_drag.is_active
            check(after)
        finally:
            shape.value_drag.cancel()

        # 1回のUndoで全件が戻り、Redo後にも同じ開始値へ復帰できることを確認する
        cmds.undo()
        flush()
        check(before)
        check_empty("undo")
        cmds.redo()
        flush()
        check(after)
        cmds.undo()
        flush()
        check(before)


def exercise_drag_start(
    panel: CtrlShpEditorWindow,
    node: str,
    meter: Recorder,
    flush: Callable[[], None],
    *,
    detail: bool,
    idle: bool,
) -> dict[str, object]:
    """単独選択時の開始を初回から記録し、計測後に両ボタンの取消も検証する。"""
    from maya import cmds

    # アイドル処理を先に進める対照実験では、移した時間とキューの長さを残す
    idle_ms: list[float] = []
    queue: list[int] = []
    if idle:
        queue, idle_ms = drain_idle_events(flush)

    # 先行操作を含む場合も、同じ開始値と選択でドラッグする
    cmds.setAttr(node + "BDMainShape.offset1P", 2.75)
    cmds.select(node, replace=True)
    flush()
    targets = (node,)
    observe = detail and not cmds.about(batch=True)
    pending: dict[str, list[tuple[int, int]]] = {"left": [], "middle": []}

    def time_step(key: str, operation: Callable[[], None]) -> None:
        """Maya本体で開始前後の遅延コマンド数を計測区間外で調べる。"""
        if not observe or not key.endswith("_begin"):
            meter.step(key, operation)
            return
        before = len(cmds.evalDeferred(list=True) or [])
        meter.step(key, operation)
        after = len(cmds.evalDeferred(list=True) or [])
        pending[key.removesuffix("_begin")].append((before, after))

    def check_step(_: str, operation: Callable[[], None]) -> None:
        """取消検証の時間は確定操作の試行に含めない。"""
        operation()
        flush()

    for _ in meter.trials:
        exercise_drags(panel, targets, time_step, flush)
    exercise_drags(panel, targets, check_step, flush, cancel=True)
    return {"deferred": pending, "idle_ms": idle_ms, "idle_queue": queue}
