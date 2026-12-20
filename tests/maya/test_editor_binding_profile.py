# coding: utf-8
"""代表を替えたときだけ属性行の接続処理が計測されることを検証する。"""

from collections.abc import Callable
import gc
from typing import cast

import pytest
from maya import cmds

from scripts._stage4_binding import exercise_binding
from scripts._stage4_profile import Recorder


def test_editor_binding_profile() -> None:
    """通常版Cubeの全46行で、代表変更と代表固定の呼び出し回数を比べる。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya.ui import MayaAttributeRow
    from bd_util.ui import qt

    def flush() -> None:
        """選択通知に伴う属性行の更新と遅延削除を処理する。"""
        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    panel = CtrlShpEditorWindow()
    meter = Recorder(flush, samples=1)
    original = MayaAttributeRow.try_set_binding
    try:
        # 実際のウィンドウを使い、初期登録と初回表示を計測から外す
        qt.QWidget.setVisible(panel, True)
        panel.dock_attached.emit()
        nodes = [f"sample{i:04d}" for i in range(3)]
        for name in nodes:
            cmds.createNode("transform", name=name, skipSelect=True)
        panel.editor.add_controllers(*nodes)
        panel.editor.set_shape(*nodes, shape_type="Cube")
        panel.refresh()
        flush()
        with meter.profile(editor=True, binding=True):
            exercise_binding(panel, nodes, meter, flush)
        assert MayaAttributeRow.try_set_binding is original
    finally:
        panel.dock_closed.emit()
        panel.deleteLater()
        flush()
        scene(new=True, force=True)

    # 同じ代表のまま先頭を替える操作では、再接続をすべて省く
    result = meter.report()
    assert set(result) == {"select_1", "same_2", "change_2"}
    for name, sample in result.items():
        parts = cast(dict[str, dict[str, list[int]]], sample["parts"])
        expected = [0] if name == "same_2" else [46]
        for label in (
            "_shape_attributes._binding",
            "ShapeAttributes._bind_row",
            "MayaAttributeRow.try_set_binding",
            "PlugsStore._register_callbacks",
            "Binding.__init__",
            "Binding.dispose",
            "editor.set_source",
        ):
            assert parts[label]["calls"] == expected, (name, label)
        assert parts["events"]["calls"] == [1]
        assert parts["ShapeAttributes._create_row"]["calls"] == [0]
        # 全46属性を検証しつつ、同じ本体の名前検索は初回だけにする
        assert parts["_ScalarPlugNodes.resolve"]["calls"] == expected
        assert parts["_ScalarPlugNodes._resolve_by_name"]["calls"] == (
            [0] if name == "same_2" else [1]
        )
        # 監視やシグナルの本数は今後の改善に備えて固定しない
        for label in (
            "MayaCallbackRegistry.register",
            "callback._remove_callback",
            "ViewSourceConnections.connect",
            "ViewSourceConnections.clear",
        ):
            assert (parts[label]["calls"][0] > 0) == (name != "same_2")


def test_editor_binding_profile_restores_methods_on_error() -> None:
    """計測を例外で中断した場合も、属性行の接続処理を元に戻す。"""
    from bd_util.maya.ui import MayaAttributeRow
    from bd_util.ui import FloatSpinBox

    original = MayaAttributeRow.try_set_binding
    paint = FloatSpinBox.paintEvent
    callbacks = list(gc.callbacks)
    meter = Recorder(lambda: None, samples=1)
    with pytest.raises(RuntimeError, match="計測中断"):
        with meter.profile(editor=True, binding=True):
            assert MayaAttributeRow.try_set_binding is not original
            raise RuntimeError("計測中断")
    assert MayaAttributeRow.try_set_binding is original
    assert FloatSpinBox.paintEvent is paint
    assert gc.callbacks == callbacks
