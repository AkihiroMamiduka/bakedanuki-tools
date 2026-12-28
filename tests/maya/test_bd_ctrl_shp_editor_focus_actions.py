# coding: utf-8
"""本体からフォーカスへの範囲取得と変形設定のコピーを確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor, Group
from bd_util.maya.ui import maya_standard_control_height
from bd_util.ui import FloatValueStepSpinBox, qt

_scene = cast(Callable[..., str], cmds.file)
_set = cast(Callable[[str, float], None], cmds.setAttr)
_ARM = "armBDFocusBBShape"
_HAND = "handBDFocusBBShape"
_COPY = "本体の変形設定をコピー"


def _events() -> None:
    """シーン変更の通知とタブの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def scene() -> Iterator[None]:
    """テストごとに親と接続元だけを用意する。"""
    _scene(new=True, force=True)
    try:
        for name in ("arm", "hand", "driver", "other"):
            cmds.createNode("transform", name=name, skipSelect=True)
        yield
    finally:
        _scene(new=True, force=True)


def _rig(editor: Editor) -> Group:
    """幅の異なる変形版と通常版の本体に通常版フォーカスを付ける。"""
    group = editor.create_group("Body")
    editor.add_controllers("arm", "hand", parent=group)
    editor.set_shape("arm", shape_type="Cube", deformable=True)
    editor.set_shape("hand", shape_type="Cube")
    editor.set_values("arm", values={"offset1N": 1.0, "offset1P": 5.0})
    editor.set_values("hand", values={"offset1N": 2.0, "offset1P": 3.0})
    editor.set_focus(group, enabled=True)
    return group


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """両方の親を選び、変形版本体を代表にしてフォーカスタブを開く。"""
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        _rig(widget.editor)
        widget.refresh()
        cmds.select("hand", "arm", replace=True)
        _events()
        widget.tabs.setCurrentIndex(4)
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()


def test_fit_controls_inside_offset(window: CtrlShpEditorWindow) -> None:
    """Offset先頭の方式と取得ボタンを、1行空けた属性欄と一緒に開閉する。"""
    tab = window.focus_tab
    group = tab.attributes.groups["Offset"]
    content = group.content_widget
    combo = tab.fit_combo
    button = tab.fit_button
    first = tab.attributes.rows["offset1P"]
    assert combo.isVisible() and combo.isEnabled()
    assert button.isVisible() and button.isEnabled()
    assert button.text() == "取得"
    assert combo.currentData() == "shape"
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "現在の形状から",
        "ローカル原点を中心に",
        "原点を中心に形状全体を含める",
    ]

    # 同じ行の左側で方式を選び、右側で実行する
    assert content.isAncestorOf(combo) and content.isAncestorOf(button)
    assert content.isAncestorOf(first)
    left = combo.mapTo(content, qt.QPoint())
    right = button.mapTo(content, qt.QPoint())
    assert left.y() == right.y()
    assert left.x() + combo.width() <= right.x()
    bottom = left.y() + max(combo.height(), button.height())
    gap = first.mapTo(content, qt.QPoint()).y() - bottom
    assert gap >= maya_standard_control_height(first)

    # 調整枠の表示はOffsetの開閉に影響されず、方式は再展開しても残る
    combo.setCurrentIndex(1)
    group.set_expanded(False)
    _events()
    assert not combo.isVisible() and not button.isVisible()
    assert tab.show_check.isVisible()
    group.set_expanded(True)
    _events()
    assert combo.isVisible() and button.isVisible()
    assert combo.currentData() == "center"


def test_fit_before_deformation(window: CtrlShpEditorWindow) -> None:
    """親の移動も本体と共通の変形も含めず、三つの取得方法を使い分ける。"""
    tab = window.focus_tab
    window.editor.set_deformable("arm", role="focus", deformable=True)
    _set("arm.translateX", 40.0)
    _set("driver.scaleX", 3.0)
    for shape in ("armBDMainShape", _ARM):
        cmds.connectAttr("driver.matrix", shape + ".deformMatrix")
    _events()
    before = window.editor.get_values("arm", "hand", role="focus")
    for index, mode, arm, hand in (
        (1, "center", (3.0, 3.0), (2.5, 2.5)),
        (2, "contain", (5.0, 5.0), (3.0, 3.0)),
        (0, "shape", (1.0, 5.0), (2.0, 3.0)),
    ):
        # 方式を変えただけでは両方の範囲もUndo履歴も変えない
        cmds.flushUndo()
        tab.fit_combo.setCurrentIndex(index)
        _events()
        assert tab.fit_combo.currentData() == mode
        assert window.editor.get_values("arm", "hand", role="focus") == before
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)

        # 「取得」で各フォーカスの範囲と代表の値欄が同時に更新される
        tab.fit_button.click()
        _events()
        for name, expected in ((_ARM, arm), (_HAND, hand)):
            assert cmds.getAttr(name + ".offset1N") == expected[0]
            assert cmds.getAttr(name + ".offset1P") == expected[1]
        offset = tab.attributes.rows["offset1P"].editor
        assert isinstance(offset, FloatValueStepSpinBox)
        assert offset.spin_box.value() == arm[1]
        assert cmds.isConnected("driver.matrix", _ARM + ".deformMatrix")
        cmds.undo()
        _events()
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert offset.spin_box.value() == 0.5
        assert window.editor.get_values("arm", "hand", role="focus") == before
        assert tab.fit_combo.currentData() == mode


def test_copy_menu_and_sync(window: CtrlShpEditorWindow) -> None:
    """通常版と混在時のメニュー、コピー対象の絞り込みとUndo後の表示を確認する。"""
    tab = window.focus_tab

    def actions() -> dict[str, qt.QAction]:
        """現在の選択に対して変形グループのメニューを開き直す。"""
        menu = tab.deform_group.create_context_menu()
        return {item.text(): item for item in menu.actions()}

    assert _COPY not in actions()
    window.editor.set_deformable("hand", role="focus", deformable=True)
    _events()
    assert _COPY not in actions()
    cmds.select("hand", replace=True)
    _events()
    assert not actions()[_COPY].isEnabled()

    # 通常版本体の親は既存の変形入力を保持する
    _set(_HAND + ".deformType", 1)
    cmds.connectAttr("other.scale", _HAND + ".deformScale")
    window.editor.set_deformable("arm", role="focus", deformable=True)
    main = window.editor.deform_inputs()
    main.set_type("arm", deform_type=1)
    main.connect("arm", destination="deformScale", source="driver.scale")
    cmds.select("hand", "arm", replace=True)
    _events()
    action = actions()[_COPY]
    assert action.isEnabled()
    cmds.flushUndo()
    action.trigger()
    _events()
    panel = tab.deform_panel
    assert panel.type_combo.currentIndex() == 1
    assert panel.rows["deformScale"].node_picker.node_name == "driver"
    assert cmds.isConnected("driver.scale", _ARM + ".deformScale")
    assert cmds.isConnected("other.scale", _HAND + ".deformScale")
    cmds.undo()
    _events()
    assert panel.type_combo.currentIndex() == -1 and not panel.rows
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_group_fit_and_copy() -> None:
    """各本体の接続を同じ親にだけコピーし、範囲を保って独立に再編集する。"""
    editor = Editor()
    group = _rig(editor)
    editor.set_deformable("hand", deformable=True)
    editor.set_deformable(group, role="focus", deformable=True)
    main = editor.deform_inputs()
    main.connect("arm", destination="deformMatrix", source="driver.matrix")
    main.connect("hand", destination="deformMatrix", source="other.matrix")
    result = editor.fit_focus("arm", group, mode="contain")
    assert {item.controller_name for item in result.changed} == {"arm", "hand"}
    ranges = editor.get_values(group, role="focus")
    assert ranges["arm"]["offset1P"] == 5.0
    assert ranges["hand"]["offset1P"] == 3.0

    # 名前とグループが重なっても、両方のコピーを一度で取り消せる
    before = editor.capture_settings(group)
    cmds.flushUndo()
    editor.copy_deformation_to_focus("hand", group)
    assert cmds.isConnected("driver.matrix", _ARM + ".deformMatrix")
    assert cmds.isConnected("other.matrix", _HAND + ".deformMatrix")
    assert editor.get_values(group, role="focus") == ranges
    cmds.undo()
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    main.disconnect("arm", destination="deformMatrix")
    editor.deform_inputs(role="focus").disconnect(
        "hand", destination="deformMatrix"
    )
    assert cmds.isConnected("driver.matrix", _ARM + ".deformMatrix")
    assert cmds.isConnected("other.matrix", "handBDMainShape.deformMatrix")
