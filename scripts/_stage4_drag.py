# coding: utf-8
"""専用の計測シーンで両ツールのドラッグを開始・移動・確定に分ける。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from time import perf_counter_ns
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from bd_tools.bd_channel_box.widget import ChannelBoxWidget
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from scripts._stage4_profile import Recorder

__all__ = [
    "LADDER_DY",
    "LADDER_PAUSE_MS",
    "drain_idle_events",
    "exercise_drags",
    "exercise_drag_start",
    "wait_ladder_unlock",
]

# ラダー導入前の比較対象にも、現行の標準高で1段上がる軌跡を送る
LADDER_DY = -24
# 方向ロックの導入前後で、静止中にQtのイベントを処理する時間も揃える
LADDER_PAUSE_MS = 220


def wait_ladder_unlock() -> None:
    """テストと計測で、方向転換する前に200msの静止判定を進める。"""
    from bd_util.ui import qt

    # 低精度タイマーの早期発火を避け、先に始まった解除タイマーを処理する
    loop = qt.QtCore.QEventLoop()
    timer = qt.QTimer()
    timer.setTimerType(qt.Qt.TimerType.PreciseTimer)
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(LADDER_PAUSE_MS)
    loop.exec()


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
    panel: CtrlShpEditorWindow | ChannelBoxWidget,
    targets: Sequence[str],
    time_step: Callable[[str, Callable[[], None]], None],
    flush: Callable[[], None],
    *,
    cancel: bool = False,
    ladder: bool | None = None,
    response: Literal["continuous", "pause", "step"] | None = None,
) -> None:
    """左・中ドラッグを1回ずつ送り、計測外で対象全件と1操作の履歴を検証する。

    専用シーンのUndo履歴を操作ごとに空にする。time_stepは渡した操作と
    Qtのイベント処理を1回ずつ実行し、その区間の所要時間を記録する。
    cancelの場合は移動後に計測外で取り消し、開始値への復元を確認する。
    ladderを指定した場合は同じ上下・左右操作を追加し、Falseで導入前、
    Trueで導入後の感度を検証する。どちらも方向転換前に計測外で静止する。
    response指定時は連続・同段で静止・段変更後の横移動を3回ずつ測る。
    """
    from maya import cmds

    from bd_tools.bd_channel_box.widget import ChannelBoxWidget
    from bd_util.ui import FloatValueStepSpinBox, qt

    if response is not None and ladder is not True:
        raise ValueError("静止後の応答はラダー導入後の版で計測します")

    if isinstance(panel, ChannelBoxWidget):
        selected = tuple(
            n.rsplit("|", 1)[-1] for n in panel.controller.node_names
        )
        assert selected == tuple(targets)
        row = next(
            r
            for r in panel.row_widgets
            if r.row.attribute.name == "translateX"
        )
        drag = panel.value_drag
        plugs = [name + ".translateX" for name in targets]
    else:
        assert panel.selected_controllers() == tuple(targets)
        row = panel.shape_attributes.rows["offset1P"]
        drag = panel.shape_attributes.value_drag
        plugs = [name + "BDMainShape.offset1P" for name in targets]
    label = row.name_label
    editor = row.editor
    assert isinstance(editor, FloatValueStepSpinBox)
    assert editor.singleStep() == 1
    # 段変更の計測位置を画面中央に固定し、画面端での配置補正を切り分ける
    center = label.rect().center()
    origin = label.mapToGlobal(center)
    if ladder is not None:
        origin = label.screen().availableGeometry().center()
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

    def send(event_type: qt.QEvent.Type, dx: int, dy: int = 0) -> None:
        """属性名の中央からの移動量を論理ピクセルで指定する。"""
        delta = qt.QPoint(dx, dy)
        event = qt.QtGui.QMouseEvent(
            event_type,
            qt.QPointF(center + delta),
            qt.QPointF(origin + delta),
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
            assert drag.is_active
            check_empty("begin")
            check(before)
            time_step(f"{key}_move", partial(send, kind.MouseMove, dx))
            assert drag.is_active
            check_empty("move")
            check(after)
            dy = 0
            if ladder is not None:
                # 静止だけの場合も、段変更時と同じ長さのイベントループを2回通す
                if response != "continuous":
                    wait_ladder_unlock()
                    if response != "pause":
                        dy = LADDER_DY
                        time_step(
                            f"{key}_vertical",
                            partial(send, kind.MouseMove, dx, dy),
                        )
                        assert drag.is_active
                        check_empty("vertical")
                        check(after)
                    wait_ladder_unlock()

                # 連続入力の間は代表値だけを照合し、最後に全件と履歴を検査する
                phases = (
                    ("resume", "next", "last") if response else ("shifted",)
                )
                upper_step = ladder and dy != 0
                for phase in phases:
                    dx += 10 if key == "left" else 150
                    time_step(
                        f"{key}_{phase}", partial(send, kind.MouseMove, dx, dy)
                    )
                    assert drag.is_active
                    if key == "left":
                        after = [v + (10 if upper_step else 1) for v in after]
                    else:
                        after = [v * (10 if upper_step else 2) for v in after]
                    assert editor.spin_box.value() == after[-1]
                check_empty(phases[-1])
                check(after)
            if cancel:
                # 取消後のボタン解放でも仮反映が確定されないことを確認する
                drag.cancel()
                send(kind.MouseButtonRelease, dx, dy)
                flush()
                assert not drag.is_active
                check(before)
                check_empty("cancel")
                continue
            time_step(
                f"{key}_commit", partial(send, kind.MouseButtonRelease, dx, dy)
            )
            assert not drag.is_active
            check(after)
        finally:
            drag.cancel()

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
