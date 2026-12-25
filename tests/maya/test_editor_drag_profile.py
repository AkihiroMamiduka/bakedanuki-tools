# coding: utf-8
"""単独選択での左・中ドラッグの初回と反復、計測後の復元を検証する。"""

from collections.abc import Callable
import gc
from typing import cast

import pytest
from maya import cmds

from scripts._stage4_drag import exercise_drag_start
from scripts._stage4_profile import Recorder


def test_editor_drag_profile() -> None:
    """両ボタンの開始から確定までを初回から測り、取消検証を計測から外す。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.ui import qt

    def flush() -> None:
        """選択と値の反映に伴う通知、遅延削除を処理する。"""
        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    node = "sample"
    meter = Recorder(flush, samples=3, warmup=0)
    assert list(meter.trials) == [0, 1, 2]
    # 開始通知の接続先はウィンドウ生成時に決まるため、先に計測を取り付ける
    with meter.profile(editor=True, drag=True):
        panel = CtrlShpEditorWindow()
        try:
            qt.QWidget.setVisible(panel, True)
            panel.dock_attached.emit()
            cmds.createNode("transform", name=node, skipSelect=True)
            panel.editor.add_controllers(node)
            panel.editor.set_shape(node, shape_type="Cube")
            panel.refresh()
            flush()

            # 確定の試行後、両ボタンの取消で開始値に戻り履歴が残らない
            drag = panel.shape_attributes.value_drag
            cancelled: list[bool] = []
            drag.cancelled.connect(lambda: cancelled.append(True))
            trace = exercise_drag_start(
                panel, node, meter, flush, detail=True, idle=False
            )
            assert cancelled == [True, True]
            assert not drag.is_active
            assert cmds.getAttr(node + "BDMainShape.offset1P") == 2.75
            assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        finally:
            panel.dock_closed.emit()
            panel.deleteLater()
            flush()
            scene(new=True, force=True)

    # 開始時に本体を解決して値を読み、確定時に本体を再検証する
    result = meter.report()
    assert trace["deferred"] == {"left": [], "middle": []}
    assert trace["idle_ms"] == trace["idle_queue"] == []
    assert set(result) == {
        f"{button}_{phase}"
        for button in ("left", "middle")
        for phase in ("begin", "move", "commit")
    }
    for name, sample in result.items():
        parts = cast(dict[str, dict[str, list[int]]], sample["parts"])
        begin = int(name.endswith("_begin"))
        commit = int(name.endswith("_commit"))
        expected = {
            "gesture": 1,
            "events": 1,
            "ValueLadder.show": begin,
            "ValueDragInfo.show": begin,
            "_Indicator.show": 0,
            "CtrlShpEditorWindow._begin_value_drag": begin,
            # 移動時にも外部変更を確認し、確定時は仮反映を戻す前にも読む
            "_value_edit.read_value": 1 + commit,
            "attribute_edit._resolve_shape": begin + commit,
            "ValueEdit.commit": commit,
        }
        for label, calls in expected.items():
            assert parts[label]["calls"] == [calls] * 3, (name, label)
        # ラダーを更新するごとに、対応する情報窓の処理も一度だけ測る
        assert (
            parts["ValueDragInfo.display"]["calls"]
            == parts["ValueLadder.display"]["calls"]
        )


def test_editor_drag_profile_restores_methods_on_error() -> None:
    """計測中に例外が起きても、ドラッグの開始処理とGC監視を元に戻す。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow

    name = "_begin_value_drag"
    original = getattr(CtrlShpEditorWindow, name)
    callbacks = list(gc.callbacks)
    meter = Recorder(lambda: None, samples=3, warmup=0)
    with pytest.raises(RuntimeError, match="計測中断"):
        with meter.profile(editor=True, drag=True):
            assert getattr(CtrlShpEditorWindow, name) is not original
            raise RuntimeError("計測中断")
    assert getattr(CtrlShpEditorWindow, name) is original
    assert gc.callbacks == callbacks
