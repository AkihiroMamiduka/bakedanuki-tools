# coding: utf-8
"""専用の計測シーンで形状タブのドラッグを開始・移動・確定に分ける。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow

__all__ = ["exercise_drags"]


def exercise_drags(
    panel: CtrlShpEditorWindow,
    targets: Sequence[str],
    time_step: Callable[[str, Callable[[], None]], None],
    flush: Callable[[], None],
) -> None:
    """左・中ドラッグを1回ずつ送り、計測外で対象全件と1操作の履歴を検証する。

    専用シーンのUndo履歴を操作ごとに空にする。time_stepは渡した操作と
    Qtのイベント処理を1回ずつ実行し、その区間の所要時間を記録する。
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
