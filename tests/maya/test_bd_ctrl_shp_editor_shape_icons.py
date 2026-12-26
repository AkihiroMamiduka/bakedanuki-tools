# coding: utf-8
"""形状一覧と形状タイプの操作が本体の状態と一致することを確認する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.ui import STANDARD_ATTRIBUTE_EDITOR_WIDTH, qt


def _events() -> None:
    """Maya の変更通知とレイアウトの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@contextmanager
def _open_window() -> Generator[CtrlShpEditorWindow, None, None]:
    """表示時に個人設定を復元し、閉じるときに保存して監視を終了する。"""
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        widget.editor.add_controllers("arm", "hand")
        widget.refresh()
        _events()
        yield widget
    finally:
        if not widget.is_disposed:
            widget.dock_closed.emit()
        widget.deleteLater()
        _events()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """未選択の親を2つ登録し、テストの前後でシーンを初期化する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.createNode("transform", name="arm", skipSelect=True)
        cmds.createNode("joint", name="hand", skipSelect=True)
        with _open_window() as widget:
            yield widget
    finally:
        scene(new=True, force=True)


def _check(window: CtrlShpEditorWindow, label: str) -> None:
    """両方の選択表示と、各候補を確定できるかどうかを照合する。"""
    _events()
    combo = window.shape_combo
    assert (combo.currentText() or combo.placeholderText()) == label
    for index, (name, button) in enumerate(
        window.shape_icons.buttons.items(), start=1
    ):
        assert combo.itemText(index) == name
        assert button.isChecked() == (label == name), name
        assert button.isEnabled() == combo.is_selectable(index), name


def test_icon_grid_and_both_shape_versions(
    window: CtrlShpEditorWindow,
) -> None:
    """未選択から作成し、通常版と変形版を維持して全形状を確定する。"""
    group = window.shape_icons
    buttons = group.buttons
    assert group.is_expanded() and not group.isVisible()

    # カテゴリ順の32形状だけを並べ、削除用のNoneは形状タイプの先頭だけに置く
    names = ctrl_shp.editable_shape_names()
    combo = window.shape_combo
    assert len(names) == 32 and names[0] == "Line" and names[-1] == "Gear"
    assert tuple(buttons) == names
    assert tuple(combo.shape_at(i) for i in range(combo.count())) == (
        None,
        *names,
    )
    _check(window, "")
    assert not any(button.isEnabled() for button in buttons.values())

    # 属性欄を表示しても全ボタンが8列4行で収まる
    cmds.select("arm", "hand", replace=True)
    _check(window, "None")
    assert group.isVisible()
    buttons["Cube"].click()
    window.editor.set_deformable("hand", deformable=True)
    _check(window, "Cube")
    assert window.tabs.width() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
    positions: list[tuple[int, int]] = []
    for name, button in buttons.items():
        assert button.isVisible() and name in button.toolTip()
        assert button.iconSize() == qt.QSize(32, 32)
        assert button.focusPolicy() == qt.Qt.FocusPolicy.ClickFocus
        assert not button.icon().isNull()
        assert group.content_widget.rect().contains(button.geometry())
        positions.append((button.y(), button.x()))
    assert len({x for _, x in positions}) == 8
    assert len({y for y, _ in positions}) == 4
    assert positions == sorted(set(positions))

    # 選択済みのアイコンをもう一度押しても選択が外れず履歴も増えない
    cmds.flushUndo()
    buttons["Cube"].click()
    _check(window, "Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for name, button in buttons.items():
        button.click()
        _check(window, name)
        for i, prefix in enumerate(("", "Deformable")):
            label = prefix + name
            assert window.controller_tree.topLevelItem(i).text(1) == label
            body = ("armBDMainShape", "handBDMainShape")[i]
            assert cmds.nodeType(body) == "bdCtrlShp_" + label


def test_icons_follow_external_selection_and_protection(
    window: CtrlShpEditorWindow,
) -> None:
    """部分置換の結果と履歴を反映し、変更禁止のボタンからは適用しない。"""
    buttons = window.shape_icons.buttons
    window.editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.select("arm", "hand", replace=True)
    _check(window, "Cube")
    cmds.addAttr("armBDMainShape", longName="keep", attributeType="bool")
    _events()
    cmds.flushUndo()
    buttons["Circle"].click()
    _check(window, "Mixed")
    assert cmds.objExists("armBDMainShape.keep")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    assert not buttons["Circle"].isEnabled() and buttons["Gear"].isEnabled()
    cmds.undo()
    _check(window, "Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _check(window, "Mixed")

    # 選択通知の処理前に押しても、選択から外れた親には適用しない
    cmds.select("arm", replace=True)
    buttons["Gear"].click()
    _check(window, "Cube")
    assert not any(b.isEnabled() for b in buttons.values())
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    cmds.select("hand", replace=True)
    _check(window, "Circle")
    cmds.delete("handBDMainShape")
    _check(window, "None")


@pytest.mark.parametrize("tab", (3, 4), ids=("deform", "focus"))
def test_hidden_shape_choices_follow_selection_and_protection(
    window: CtrlShpEditorWindow, tab: int
) -> None:
    """変形・フォーカスの表示中も選択と保護理由を追い、形状に戻って照合する。"""
    editor = window.editor
    editor.set_shape("arm", shape_type="Cube")
    editor.set_shape("hand", shape_type="Circle", deformable=True)
    editor.set_focus("arm", "hand", enabled=True)
    cmds.select("hand", replace=True)
    _check(window, "Circle")
    window.tabs.setCurrentIndex(tab)
    combo = window.shape_combo

    # 代表を変えずにarmを加え、ロックされた本体を残せる候補だけを許可する
    cmds.lockNode("armBDMainShape", lock=True)
    try:
        cmds.select("arm", "hand", replace=True)
        _check(window, "Mixed")
        assert window.tabs.currentIndex() == tab and not combo.isVisible()
        assert [
            combo.itemText(i)
            for i in range(combo.count())
            if combo.is_selectable(i)
        ] == ["Cube"]
        assert "ロック" in combo.toolTip()
    finally:
        cmds.lockNode("armBDMainShape", lock=False)

    # 追加属性ならarmだけを除外し、handの削除と別形状への置換を許可する
    cmds.addAttr("armBDMainShape", longName="keep", attributeType="bool")
    _check(window, "Mixed")
    assert window.tabs.currentIndex() == tab and not combo.isVisible()
    assert combo.is_selectable(0)
    assert combo.is_selectable(combo.findText("Gear"))
    assert not combo.is_selectable(combo.findText("Circle"))
    assert "keep" in combo.toolTip() and "ロック" not in combo.toolTip()

    window.tabs.setCurrentIndex(0)
    _check(window, "Mixed")
    assert combo.isVisible() and combo.is_selectable(0)
    assert not window.shape_icons.buttons["Circle"].isEnabled()
    assert window.shape_icons.buttons["Gear"].isEnabled()


def test_icons_follow_combo_when_collapsed(
    window: CtrlShpEditorWindow,
) -> None:
    """一覧を閉じたまま変更し、再展開時に実際の形状を示す。"""
    cmds.select("arm", replace=True)
    _check(window, "None")
    combo = window.shape_combo
    group = window.shape_icons
    for label in ("Triangle", "None"):
        group.set_expanded(False)
        index = combo.findText(label)
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        _events()
        assert not group.is_expanded() and not group.content_widget.isVisible()
        group.set_expanded(True)
        _check(window, label)

    group.set_expanded(False)
    window.dock_closed.emit()
    with _open_window() as reopened:
        assert not reopened.shape_icons.is_expanded()
        assert not reopened.shape_icons.content_widget.isVisible()
