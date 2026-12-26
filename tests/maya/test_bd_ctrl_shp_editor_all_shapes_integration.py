# coding: utf-8
"""全32形状の両版を同時に選び、変形入力とフォーカスを保って置換する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.ui import FloatValueStepSpinBox, qt

_PARENTS = tuple(
    prefix + name
    for name in ctrl_shp.shape_names()
    for prefix in ("regular", "deform")
)


def _events() -> None:
    """選択通知と属性行の差し替え、古い行の破棄を反映する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """各型の親に固有のサイズを設定し、変形版には親ごとの入力を接続する。"""
    scene = cast(Callable[..., str], cmds.file)
    set_value = cast(Callable[[str, float], None], cmds.setAttr)
    scene(new=True, force=True)
    widget = CtrlShpEditorWindow()
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        for index, name in enumerate(_PARENTS):
            definition = ctrl_shp.shape_definition(
                ctrl_shp.shape_names()[index // 2]
            )
            deformable = index % 2 == 1
            cmds.createNode("transform", name=name, skipSelect=True)
            body = name + "BDMainShape"
            cmds.createNode(
                definition.node_type_for(deformable=deformable),
                name=body,
                parent=name,
                skipSelect=True,
            )
            set_value(body + ".rootSize", 1.0 + index / 8)
            if deformable:
                driver = name + "Driver"
                cmds.createNode("transform", name=driver, skipSelect=True)
                cmds.connectAttr(driver + ".scale", body + ".deformScale")
                if definition.has_deform_type:
                    cmds.connectAttr(
                        driver + ".matrix", body + ".deformMatrix"
                    )

        # 本体と同じ版のフォーカスへ、各親の範囲と入力を一括でコピーする
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        editor = widget.editor
        editor.add_controllers(*_PARENTS)
        editor.set_focus(*_PARENTS, enabled=True)
        editor.set_deformable(*_PARENTS[1::2], role="focus", deformable=True)
        editor.fit_focus(*_PARENTS)
        editor.copy_deformation_to_focus(*_PARENTS)
        cmds.select(*_PARENTS, replace=True)
        widget.refresh()
        _events()
        cmds.flushUndo()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        scene(new=True, force=True)


def test_mixed_shapes_keep_individual_inputs_after_redo(
    window: CtrlShpEditorWindow,
) -> None:
    """64型の混在から軸カラーを経由し、履歴を往復して選び直さずに編集する。"""
    editor = window.editor
    assert len(_PARENTS) == 64
    assert window.shape_combo.placeholderText() == "Mixed"
    before = editor.capture_settings(*_PARENTS)
    for settings in before.values():
        assert settings.focus is not None and settings.main is not None
        assert settings.focus.deformation == settings.main.deformation

    # 軸カラーの間は本体から退避したMatrixもフォーカスでは接続を維持する
    history = [before]
    for shape in ("ColorCube", "Gear"):
        window.shape_icons.buttons[shape].click()
        _events()
        assert window.shape_combo.currentText() == shape
        current = editor.capture_settings(*_PARENTS)
        for index, name in enumerate(_PARENTS):
            settings = current[name]
            assert settings.focus == before[name].focus
            main = settings.main
            assert main is not None and main.shape_type == shape
            assert dict(main.values)["rootSize"] == 1.0 + index / 8
            original = before[name].main
            assert original is not None
            expected = original.deformation
            if shape == "ColorCube" and expected is not None:
                expected = expected.for_scale()
            assert main.deformation == expected, name
        history.append(current)

    # 一括置換ごとに1回の履歴で設定と選択が復元される
    for expected_state in reversed(history[:-1]):
        cmds.undo()
        _events()
        assert editor.capture_settings(*_PARENTS) == expected_state
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for expected_state in history[1:]:
        cmds.redo()
        _events()
        assert editor.capture_settings(*_PARENTS) == expected_state
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)
    assert window.selected_controllers() == _PARENTS
    assert all(s.focus_is_first for s in editor.shape_states(*_PARENTS))

    # 再構築した入力行が復元後の全本体へ書き込む
    size = window.shape_attributes.rows["rootSize"].editor
    assert isinstance(size, FloatValueStepSpinBox)
    size.spin_box.setValue(12.0)
    for name in _PARENTS:
        assert cmds.getAttr(name + "BDMainShape.rootSize") == 12.0
