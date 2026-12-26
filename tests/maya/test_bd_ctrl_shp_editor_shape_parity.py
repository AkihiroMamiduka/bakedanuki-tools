# coding: utf-8
"""同じ構成の2つのリグで、画面操作とPython APIの編集結果を照合する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor
from bd_util.ui import FloatValueStepSpinBox, qt

_NAMES = ("box", "movingBox", "ring", "movingRing")


def _events() -> None:
    """Maya通知に続く表示と入力欄の更新を待つ。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """同名の親を別の名前空間に用意し、ルートだけを画面操作の対象にする。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    cmds.namespace(addNamespace="Script")
    for prefix in ("", "Script:"):
        for name in _NAMES:
            kind = "joint" if name.startswith("moving") else "transform"
            cmds.createNode(kind, name=prefix + name, skipSelect=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        scene(new=True, force=True)


def _field(window: CtrlShpEditorWindow, name: str) -> FloatValueStepSpinBox:
    """代表の形状タブから操作できる数値欄を返す。"""
    row = window.shape_attributes.rows[name]
    assert row.isVisible() and isinstance(row.editor, FloatValueStepSpinBox)
    return row.editor


@pytest.mark.parametrize("circle_last", (True, False))
def test_mixed_selection_matches_api_across_reordering_and_reset(
    window: CtrlShpEditorWindow, circle_last: bool
) -> None:
    """代表を入れ替え、固有行の編集と非表示の固有属性を含む区画初期化を比べる。"""
    ui = window.editor
    api = Editor()
    api.set_namespace("Script")
    for editor in (ui, api):
        editor.add_controllers(*_NAMES)
        editor.set_shape("box", shape_type="Cube")
        editor.set_shape("movingBox", shape_type="Cube", deformable=True)
        editor.set_shape("ring", shape_type="Circle")
        editor.set_shape("movingRing", shape_type="Circle", deformable=True)
    defaults = api.get_values(*_NAMES)

    # 本体ごとに開始値を変え、初期化で残す別グループの属性も設定する
    for editor in (ui, api):
        for i, name in enumerate(_NAMES, 1):
            editor.set_values(name, values={"offset1P": i, "rootSize": i})
        editor.set_values(
            *_NAMES, values={"offset2P": 3, "offset2N": -4, "offset2": 5}
        )
    order = _NAMES if circle_last else _NAMES[::-1]
    cmds.select(*order, replace=True)
    window.refresh()
    _events()
    assert window.selected_controllers() == order

    # 共通行の増分は4本へ、代表に固有の行の増分は対応する2本だけへ届く
    unique = "offset2" if circle_last else "offset2P"
    for name in ("offset1P", unique):
        field = _field(window, name)
        field.setSingleStep(0.25)
        field.spin_box.stepBy(2)
        _events()
        api.add_values(*order, values={name: 0.5})
        assert ui.get_values(*order) == api.get_values(*order)

    # 選択集合を保ったまま順を反転すると、先ほどの固有行は代表から消える
    order = order[::-1]
    cmds.select(*order, replace=True)
    _events()
    panel = window.shape_attributes
    assert panel.controller_names == order
    assert unique not in panel.rows
    before = ui.get_values(*order)
    assert (
        before[order[-1]]["offset1P"]
        == _field(window, "offset1P").spin_box.value()
    )

    # 閉じた区画の初期化は各本体の定義に従い、代表にない属性も含めて一度で戻す
    group = panel.groups["Offset"]
    group.set_expanded(False)
    api.reset_values(*order, groups="Offset")
    expected = api.get_values(*order)
    for i, name in enumerate(_NAMES, 1):
        assert expected[name] == {**defaults[name], "rootSize": i}
    menu = group.create_context_menu()
    reset = next(a for a in menu.actions() if a.text() == "初期値に戻す")
    cmds.flushUndo()
    reset.trigger()
    _events()
    assert ui.get_values(*order) == expected
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert ui.get_values(*order) == before
    cmds.redo()
    group.set_expanded(True)
    _events()
    assert panel.controller_names == order
    assert ui.get_values(*order) == expected
    assert _field(window, "offset1P").spin_box.value() == 0.5
