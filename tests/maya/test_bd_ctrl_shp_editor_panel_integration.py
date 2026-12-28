# coding: utf-8
"""複数の親を選び、形状・表示・フォーカスを往復したときの監視と履歴を調べる。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor
from bd_util.maya.ctrl_shp import ControllerSettings
from bd_util.ui import EnumComboBox, FloatValueStepSpinBox, qt

_PARENTS = ("arm", "hand")


def _events() -> None:
    """選択やUndoの通知を処理し、破棄待ちの行を解放する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _callbacks() -> dict[str, int]:
    """親と本体とフォーカスを個別に照会し、監視の偏りも検出する。"""
    counts: dict[str, int] = {}
    for parent in _PARENTS:
        for suffix in ("", "BDMainShape", "BDFocusBBShape"):
            name = parent + suffix
            nodes = om.MSelectionList()
            nodes.add(name)
            node = nodes.getDependNode(0)
            ids = cast(om.MCallbackIdArray, om.MMessage.nodeCallbacks(node))
            counts[name] = len(ids)
    return counts


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """同じ形状で有効条件の違う2件を用意し、終了後の監視数を照合する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.createNode("transform", name="arm", skipSelect=True)
        cmds.createNode("joint", name="hand", skipSelect=True)
        editor = Editor()
        editor.add_controllers(*_PARENTS)
        editor.set_shape(*_PARENTS, shape_type="CrossLine3Axis")
        editor.set_values(
            "arm", values={"offset1P": 3.0, "overrideDisplayType": 2}
        )
        editor.set_values("hand", values={"wide": True, "wideWidth": 0.25})
        editor.set_focus(*_PARENTS, enabled=True)
        editor.set_values(*_PARENTS, role="focus", values={"offset1P": 9.0})
        cmds.select(*_PARENTS, replace=True)
        baseline = _callbacks()

        widget = CtrlShpEditorWindow()
        try:
            qt.QWidget.setVisible(widget, True)
            widget.dock_attached.emit()
            widget.editor.add_controllers(*_PARENTS)
            widget.refresh()
            _events()
            yield widget
        finally:
            widget.dock_closed.emit()
            widget.deleteLater()
            _events()
        assert _callbacks() == baseline
    finally:
        scene(new=True, force=True)


def test_panel_observers_follow_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """代表を交互に替え、同じ組み合わせに戻ったときに監視が増えない。"""
    shape = window.shape_attributes
    display = window.color_attributes
    focus = window.focus_tab
    counts: dict[tuple[str, int], dict[str, int]] = {}
    for parents in (_PARENTS, ("hand", "arm")) * 2:
        # 同じ代表なら再利用する行も、別の親を代表にした時点で監視を終える
        changing = window.selected_controllers() != parents
        previous = [
            row.binding
            for panel in (shape, display, focus.attributes)
            for row in panel.rows.values()
            if not row.binding.is_disposed
        ]
        cmds.select(*parents, replace=True)
        _events()
        assert window.selected_controllers() == parents
        if changing:
            assert all(binding.is_disposed for binding in previous)
        joint = parents[-1] == "hand"
        for tab in (0, 2, 4):
            window.tabs.setCurrentIndex(tab)
            _events()
            current = _callbacks()
            assert current == counts.setdefault((parents[-1], tab), current)
            if tab == 0:
                assert not focus.names
                assert shape.rows["guideLine"].editor.isEnabled() == joint
                assert shape.rows["offsetLine"].editor.isEnabled() != joint
            elif tab == 2:
                assert ("Joint" in display.groups) == joint
                color = display.sections["Color"].content_widget
                assert color.isEnabled() == joint
                assert display.sections["Display"].content_widget.isEnabled()
            else:
                assert focus.names == parents


def test_reopening_groups_keeps_callback_counts_stable(
    window: CtrlShpEditorWindow,
) -> None:
    """区画の再接続を繰り返しても、監視が積み上がらない。"""
    panels = (
        (0, window.shape_attributes, ("GuideLine", "OffsetLine")),
        (2, window.color_attributes, ("DrawOverride", "Joint")),
        (4, window.focus_tab.attributes, ("Offset",)),
    )
    for tab, panel, groups in panels:
        window.tabs.setCurrentIndex(tab)
        _events()
        counts: dict[bool, dict[str, int]] = {}
        # 初回の一括接続と、開き直した後の区画単位の接続を区別する
        for expanded in (False, True) * 3:
            for name in groups:
                panel.groups[name].set_expanded(expanded)
            _events()
            current = _callbacks()
            assert current == counts.setdefault(expanded, current)
        assert sum(counts[False].values()) < sum(counts[True].values())


def _state(editor: Editor) -> tuple[dict[str, ControllerSettings], int]:
    """シェイプの設定と、同名でも独立した親jointの描画方式を一緒に読む。"""
    style = int(cmds.getAttr("hand.drawStyle"))
    return editor.capture_settings(*_PARENTS), style


def test_panel_undo_redo_while_inactive(window: CtrlShpEditorWindow) -> None:
    """表示と範囲の一括編集を形状タブで取り消し、再実行後の各欄を照合する。"""
    window.tabs.setCurrentIndex(2)
    _events()
    display = window.color_attributes
    style = display.rows["drawStyle"].editor
    kind = display.rows["overrideDisplayType"].editor
    assert isinstance(style, EnumComboBox) and isinstance(kind, EnumComboBox)
    cmds.flushUndo()
    history = [_state(window.editor)]
    for field, index in ((kind, 1), (style, 3)):
        field.setCurrentIndex(index)
        _events()
        assert not display.sections["Color"].content_widget.isEnabled()
        assert style.isEnabled()
        history.append(_state(window.editor))

    # 取得は表示タイプも親の描画方式も維持して両方の枠を更新する
    window.tabs.setCurrentIndex(4)
    _events()
    focus = window.focus_tab
    focus.fit_combo.setCurrentIndex(2)
    focus.fit_button.click()
    _events()
    history.append(_state(window.editor))
    for parent in _PARENTS:
        assert cmds.getAttr(parent + "BDMainShape.overrideDisplayType") == 1
        assert cmds.getAttr(parent + "BDFocusBBShape.offset1P") != 9.0
    assert cmds.getAttr("hand.drawStyle") == 3

    # 編集したタブが非表示でも、各操作が一度ずつ戻り、選択順が保たれる
    window.tabs.setCurrentIndex(0)
    _events()
    for expected in reversed(history[:-1]):
        cmds.undo()
        _events()
        assert _state(window.editor) == expected
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for expected in history[1:]:
        cmds.redo()
        _events()
        assert _state(window.editor) == expected
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)
    assert window.selected_controllers() == _PARENTS
    window.tabs.setCurrentIndex(2)
    _events()
    assert kind.currentIndex() == 1 and style.currentIndex() == 3
    assert not display.sections["Color"].content_widget.isEnabled()
    window.tabs.setCurrentIndex(4)
    _events()
    offset = focus.attributes.rows["offset1P"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    expected_offset = float(cmds.getAttr("handBDFocusBBShape.offset1P"))
    assert offset.spin_box.value() == expected_offset
