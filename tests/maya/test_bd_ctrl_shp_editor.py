# coding: utf-8
"""コントローラーの登録範囲、双方向選択、シーン変更への追従を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor
from bd_util.ui import qt


def _new_scene() -> None:
    """シーンとUndo履歴を初期化する。"""
    cast(Callable[..., str], cmds.file)(new=True, force=True)


def _events() -> None:
    """Maya通知後に予約されたQtの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def controller_scene() -> Iterator[None]:
    """ルートと入れ子の名前空間に同名のコントローラーを用意する。"""
    _new_scene()
    cmds.namespace(addNamespace="Rig")
    cmds.namespace(addNamespace="Sub", parent=":Rig")
    for name in ("arm", "Rig:arm", "Rig:Sub:arm"):
        cmds.createNode("transform", name=name, skipSelect=True)
    cmds.createNode("joint", name="hand", skipSelect=True)
    cmds.createNode("multMatrix", name="armMatrix", skipSelect=True)
    try:
        yield
    finally:
        _new_scene()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """standaloneで実際の編集画面だけを表示し、監視を確実に終了する。"""
    widget = CtrlShpEditorWindow()
    qt.QWidget.setVisible(widget, True)
    widget.dock_attached.emit()
    _events()
    try:
        yield widget
    finally:
        if not widget.is_disposed:
            widget.dock_closed.emit()
        widget.deleteLater()
        _events()


def test_editor_namespace_and_selection() -> None:
    """UIを開かず、対象リグだけの重複しない登録と選択を行う。"""
    editor = Editor()
    assert editor.namespace == ":"
    assert {":", "Rig", "Rig:Sub"}.issubset(editor.namespaces())
    cmds.select("arm", "armMatrix", "Rig:arm", "hand", replace=True)
    editor.add_selection()
    editor.add_controllers(["arm"])
    assert [row.name for row in editor.entries()] == ["arm", "hand"]

    # 子の名前空間も完全一致で区別し、短名から正しい実体を選択する
    editor.set_namespace("Rig")
    assert editor.entries() == ()
    editor.add_selection()
    assert editor.selected_names() == ("arm",)
    editor.set_namespace("Rig:Sub")
    editor.add_controllers(["arm"])
    assert editor.selected_names() == ()
    editor.select_controllers(["arm"])
    assert cmds.ls(selection=True) == ["Rig:Sub:arm"]

    # 登録解除は他の名前空間の登録やシーンのノードに影響しない
    editor.remove_controllers(["arm"])
    assert not editor.entries()
    assert cmds.objExists("Rig:Sub:arm")
    editor.set_namespace("Rig")
    assert [row.name for row in editor.entries()] == ["arm"]
    editor.set_namespace(":")
    assert [row.name for row in editor.entries()] == ["arm", "hand"]


def test_editor_reads_current_identity() -> None:
    """スクリプト単体でも改名・削除・Undo直後に現在の状態を取得する。"""
    editor = Editor()
    editor.add_controllers(["arm"])
    cmds.rename("arm", "upperArm")
    assert editor.entries()[0].name == "upperArm"
    cmds.delete("upperArm")
    assert not editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].name == "arm"


def test_rename_to_missing_name_preserves_undo() -> None:
    """別の登録が一時的に欠損行と同名になっても両方の実体を追跡する。"""
    editor = Editor()
    editor.add_controllers(["arm", "hand"])
    cmds.delete("arm")
    cmds.rename("hand", "arm")
    assert editor.entries()[0].exists
    cmds.undo()
    cmds.undo()
    assert [row.name for row in editor.entries()] == ["arm", "hand"]
    assert all(row.exists for row in editor.entries())


def test_reject_ambiguous_names_before_registering() -> None:
    """リグ内の短名が一意でなければ、先行する登録も追加しない。"""
    group = cmds.createNode("transform", name="group1")
    cmds.createNode("transform", name="arm", parent=group)
    editor = Editor()
    with pytest.raises(ValueError):
        editor.add_controllers(["hand", "arm"])
    assert editor.entries() == ()


def test_list_selection_sync(window: CtrlShpEditorWindow) -> None:
    """Mayaからは共通部分だけを反映し、リスト外の選択を上書きしない。"""
    rows = window.controller_list
    cmds.select("arm", "hand", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert rows.count() == 2

    # 別リグの同名ノードや接続元だけを選んだ場合には編集対象を保つ
    cmds.select("hand", "armMatrix", replace=True)
    _events()
    assert [item.text() for item in rows.selectedItems()] == ["hand"]
    assert cmds.ls(selection=True) == ["hand", "armMatrix"]
    cmds.select("Rig:arm", "armMatrix", replace=True)
    _events()
    assert [item.text() for item in rows.selectedItems()] == ["hand"]

    # 選択済みの行も再クリックでMaya側の選択を戻せる
    rows.itemClicked.emit(rows.item(1))
    _events()
    assert cmds.ls(selection=True) == ["hand"]

    # UIから複数選択し、登録だけをまとめて解除する
    rows.item(0).setSelected(True)
    _events()
    assert set(cmds.ls(selection=True)) == {"arm", "hand"}
    window.remove_button.click()
    _events()
    assert rows.count() == 0
    assert cmds.objExists("arm") and cmds.objExists("hand")


def test_root_namespace_label(window: CtrlShpEditorWindow) -> None:
    """先頭の空欄と実名がRootのネームスペースを区別して切り替える。"""
    combo = window.namespace_combo
    assert combo.currentIndex() == 0
    assert combo.currentText() == ""
    assert window.editor.namespace == ":"

    # 候補が増えてもルートは空欄のまま選択できる
    cmds.namespace(addNamespace="Root")
    window.refresh()
    assert combo.itemText(0) == ""
    index = combo.findText("Root")
    assert index > 0
    combo.setCurrentIndex(index)
    assert combo.currentText() == "Root"
    assert window.editor.namespace == "Root"
    combo.setCurrentIndex(0)
    assert combo.currentText() == ""
    assert window.editor.namespace == ":"


def test_list_namespace_and_scene_change(window: CtrlShpEditorWindow) -> None:
    """リグ切替時に登録を分け、新規シーンへ以前の登録を持ち越さない。"""
    combo = window.namespace_combo
    cmds.select("arm", "Rig:arm", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert window.controller_list.count() == 1
    combo.setCurrentIndex(combo.findText("Rig"))
    _events()
    assert window.editor.namespace == "Rig"
    assert window.controller_list.count() == 0
    cmds.select("Rig:arm", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert window.controller_list.count() == 1

    # Pythonから同名のルート登録へ切り替えても別リグの選択を引き継がない
    window.editor.set_namespace(":")
    window.refresh()
    assert not window.controller_list.selectedItems()
    assert cmds.ls(selection=True) == ["Rig:arm"]

    _new_scene()
    _events()
    assert window.editor.namespace == ":"
    assert window.controller_list.count() == 0
    assert combo.findText("Rig") == -1


def test_rename_then_delete_without_event_loop(
    window: CtrlShpEditorWindow,
) -> None:
    """一連のスクリプト内で改名・削除した場合も最後の名前を保持する。"""
    cmds.select("arm", replace=True)
    window.add_button.click()
    cmds.rename("arm", "upperArm")
    cmds.delete("upperArm")
    _events()
    assert window.controller_list.item(0).text() == "upperArm"
    cmds.createNode("joint", name="upperArm")
    _events()
    assert window.editor.entries()[0].exists


def test_list_rename_delete_undo_and_close(
    window: CtrlShpEditorWindow,
) -> None:
    """改名・削除後も元の行を保ち、Undoで操作可能に戻す。"""
    rows = window.controller_list
    cmds.select("arm", "hand", replace=True)
    _events()
    window.add_button.click()
    _events()
    cmds.rename("arm", "upperArm")
    _events()
    assert rows.item(0).text() == "upperArm"

    # 削除中の行は選択できず、UndoとRedoで有効状態が戻る
    enabled = qt.Qt.ItemFlag.ItemIsEnabled
    cmds.delete("upperArm")
    _events()
    assert rows.count() == 2
    assert rows.item(0).text() == "upperArm"
    assert not rows.item(0).flags() & enabled
    assert not rows.item(0).isSelected()
    assert rows.item(1).text() == "hand"
    cmds.undo()
    _events()
    assert rows.item(0).flags() & enabled
    cmds.redo()
    _events()
    assert not rows.item(0).flags() & enabled

    # 更新予約が残っていても閉じられる
    cmds.undo()
    window.dock_closed.emit()
    _events()
    assert window.is_disposed
