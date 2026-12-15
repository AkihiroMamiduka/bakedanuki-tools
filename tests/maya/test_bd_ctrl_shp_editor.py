# coding: utf-8
"""コントローラーのグループ管理、双方向選択、シーン変更への追従を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import (
    ControllerEntry,
    CtrlShpEditorWindow,
    Editor,
    Group,
)
from bd_util.ui import qt


def _new_scene() -> None:
    """シーンとUndo履歴を初期化する。"""
    cast(Callable[..., str], cmds.file)(new=True, force=True)


def _events() -> None:
    """Maya通知後に予約されたQtの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _press(widget: qt.QWidget, key: int) -> None:
    """グループ名の編集開始・確定に使うキーを送る。"""
    qt.QApplication.sendEvent(
        widget,
        qt.QtGui.QKeyEvent(
            qt.QEvent.Type.KeyPress, key, qt.Qt.KeyboardModifier.NoModifier
        ),
    )
    _events()


def _commit_name(tree: qt.QTreeWidget, name: str) -> None:
    """ツリーに表示された名前の編集欄で入力を確定する。"""
    _events()
    field = tree.findChild(qt.QLineEdit)
    assert isinstance(field, qt.QLineEdit) and field.isVisible()
    field.setText(name)
    _press(field, qt.Qt.Key.Key_Return)


def _trigger(window: CtrlShpEditorWindow, label: str) -> None:
    """現在の選択に対する右クリックメニューから指定した操作を実行する。"""
    menu = window.context_menu()
    (action,) = [item for item in menu.actions() if item.text() == label]
    assert action.isEnabled()
    action.trigger()
    _events()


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
    editor.add_controllers("arm")
    assert [row.name for row in editor.entries()] == ["arm", "hand"]

    # 子の名前空間も完全一致で区別し、短名から正しい実体を選択する
    editor.set_namespace("Rig")
    assert editor.entries() == ()
    editor.add_selection()
    assert editor.selected_names() == ("arm",)
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    assert editor.selected_names() == ()
    editor.select_controllers("arm")
    assert cmds.ls(selection=True) == ["Rig:Sub:arm"]

    # 登録解除は他の名前空間の登録やシーンのノードに影響しない
    editor.remove_controllers("arm")
    assert not editor.entries()
    assert cmds.objExists("Rig:Sub:arm")
    editor.set_namespace("Rig")
    assert [row.name for row in editor.entries()] == ["arm"]
    editor.set_namespace(":")
    assert [row.name for row in editor.entries()] == ["arm", "hand"]


def test_group_edits_leave_maya_unchanged() -> None:
    """グループ操作はMayaのDAG、選択、Undo履歴を変えない。"""
    editor = Editor()
    cmds.select("armMatrix", replace=True)
    before = cmds.ls(long=True)
    cmds.flushUndo()

    # グループ単体を選んで親を作り、子の先頭に別の登録を移す
    names = ["arm", "hand"]
    editor.add_controllers(*names)
    left = editor.group_items("arm", name="L")
    arm = editor.group_items(left, name="Arm")
    editor.move_items("hand", parent=left, index=0)
    editor.rename_group(left, "左")
    assert left.name == "左"
    assert editor.children(parent=arm) == (left,)
    assert editor.tree_rows() == (
        (None, arm),
        (arm, left),
        (left, ControllerEntry("hand", True)),
        (left, ControllerEntry("arm", True)),
    )
    assert [row.name for row in editor.entries()] == ["hand", "arm"]

    # 親だけを解除し、子グループの中身をまとめて登録解除する
    editor.ungroup(arm)
    assert editor.children() == (left,)
    editor.remove_controllers(*names)
    assert editor.children(parent=left) == ()
    assert cmds.ls(long=True) == before
    assert cmds.ls(selection=True) == ["armMatrix"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_group_scope_and_registration() -> None:
    """同じ名前のグループと登録をリグごとに分離し、別の編集対象を拒否する。"""
    editor = Editor()
    root = editor.create_group("Arm")
    cmds.select("arm", "Rig:arm", "armMatrix", replace=True)
    editor.add_selection(parent=root)
    editor.add_controllers("arm")
    assert editor.children() == (root,)
    assert editor.children(parent=root) == (ControllerEntry("arm", True),)

    # リグ外や別のEditorに属するグループには登録できない
    editor.set_namespace("Rig")
    rig = editor.create_group("Arm")
    other = Editor()
    other.set_namespace("Rig")
    for foreign in (root, other.create_group("Arm")):
        with pytest.raises(ValueError):
            editor.add_controllers("arm", parent=foreign)
    assert editor.entries() == ()
    editor.add_controllers("arm", parent=rig)
    editor.select_controllers(rig)
    assert cmds.ls(selection=True) == ["Rig:arm"]
    editor.set_namespace(":")
    editor.select_controllers(root)
    assert cmds.ls(selection=True) == ["arm"]


def test_group_selection_tracks_identity_and_excludes_missing() -> None:
    """親子の混在選択で重複と欠損を除外し、Undo後も同じ階層で復帰する。"""
    editor = Editor()
    arm = editor.create_group("Arm")
    left = editor.create_group("L", parent=arm)
    editor.add_controllers("arm", "hand", parent=left)
    cmds.createNode("transform", name="foot", skipSelect=True)
    editor.add_controllers("foot")
    cmds.rename("arm", "upperArm")
    assert editor.controller_names(arm, left, "hand") == ("upperArm", "hand")

    # 欠損行を残し、有効な子とグループ外の単独指定を選ぶ
    cmds.delete("upperArm")
    assert editor.children(parent=left) == (
        ControllerEntry("upperArm", False),
        ControllerEntry("hand", True),
    )
    editor.select_controllers(arm, left, "hand", "foot")
    assert cmds.ls(selection=True) == ["hand", "foot"]

    # 選択、削除、改名を順に戻す
    cmds.undo()
    cmds.undo()
    assert editor.controller_names(left) == ("upperArm", "hand")
    cmds.undo()
    assert editor.controller_names(left) == ("arm", "hand")


def test_editor_reads_current_identity() -> None:
    """スクリプト単体でも改名・削除・Undo直後に現在の状態を取得する。"""
    editor = Editor()
    editor.add_controllers("arm")
    cmds.rename("arm", "upperArm")
    assert editor.entries()[0].name == "upperArm"
    cmds.delete("upperArm")
    assert not editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].name == "arm"


def test_namespace_rename_restores_group_on_undo() -> None:
    """別リグに移した登録のUndoで元のグループと順番を復元する。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    cmds.undoInfo(openChunk=True)
    try:
        cmds.rename("arm", ":Rig:elbow")
        cmds.rename("hand", ":Rig:wrist")
    finally:
        cmds.undoInfo(closeChunk=True)
    assert editor.controller_names(group) == ()
    editor.set_namespace("Rig")
    assert editor.children() == (
        ControllerEntry("elbow", True),
        ControllerEntry("wrist", True),
    )
    cmds.undo()
    editor.set_namespace(":")
    assert editor.controller_names(group) == ("arm", "hand")
    assert editor.children() == (group,)


def test_unregister_with_shadowed_name() -> None:
    """欠損中の名前と改名後の名前が重なっても登録解除した行を復活させない。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    cmds.delete("arm")
    cmds.rename("hand", "arm")
    editor.remove_controllers("arm")
    assert editor.entries() == ()
    assert cmds.objExists("arm")


def test_rename_to_missing_name_preserves_undo() -> None:
    """別の登録が一時的に欠損行と同名になっても両方の実体を追跡する。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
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
        editor.add_controllers("hand", "arm")
    assert editor.entries() == ()


def test_tree_selection_sync(window: CtrlShpEditorWindow) -> None:
    """Mayaからは共通部分だけを反映し、ツリー外の選択を上書きしない。"""
    tree = window.controller_tree
    cmds.select("arm", "hand", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert tree.topLevelItemCount() == 2

    # 別リグの同名ノードや接続元だけを選んだ場合には編集対象を保つ
    cmds.select("hand", "armMatrix", replace=True)
    _events()
    assert tree.selectedItems() == [tree.topLevelItem(1)]
    assert tree.topLevelItem(1).text(0) == "hand"
    assert cmds.ls(selection=True) == ["hand", "armMatrix"]
    cmds.select("Rig:arm", "armMatrix", replace=True)
    _events()
    assert tree.selectedItems() == [tree.topLevelItem(1)]

    # 選択済みの行も再クリックでMaya側の選択を戻せる
    tree.itemClicked.emit(tree.topLevelItem(1), 0)
    _events()
    assert cmds.ls(selection=True) == ["hand"]

    # UIから複数選択し、登録だけをまとめて解除する
    tree.topLevelItem(0).setSelected(True)
    _events()
    assert set(cmds.ls(selection=True)) == {"arm", "hand"}
    window.remove_button.click()
    _events()
    assert tree.topLevelItemCount() == 0
    assert cmds.objExists("arm") and cmds.objExists("hand")


def test_group_reorder_with_external_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """Mayaでツリー外を選択中に並び替えても元のコントローラーを選択する。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    cmds.select("armMatrix", replace=True)
    window.editor.move_items("arm")
    window.refresh()
    tree = window.controller_tree
    assert tree.topLevelItem(1).text(0) == "arm"
    assert tree.selectedItems() == [tree.topLevelItem(1)]
    assert cmds.ls(selection=True) == ["armMatrix"]


def test_tree_group_creation_and_ungroup(window: CtrlShpEditorWindow) -> None:
    """複数行も単独グループも親にまとめ、解除後に子の登録と順序を保つ。"""
    tree = window.controller_tree
    cmds.select("arm", "hand", replace=True)
    window.add_button.click()
    window.group_button.click()
    _commit_name(tree, "左腕")
    (left,) = window.editor.children()
    assert isinstance(left, Group) and left.name == "左腕"
    assert tree.selectedItems() == [tree.topLevelItem(0)]
    assert not window.remove_button.isEnabled()
    assert window.editor.controller_names(left) == ("arm", "hand")

    # 単独のグループを選んだときも通常の作成では新しい親で包む
    window.group_button.click()
    _commit_name(tree, "Arm")
    assert tree.topLevelItem(0).text(0) == "Arm"
    assert tree.topLevelItem(0).child(0).text(0) == "左腕"
    _trigger(window, "グループ解除")
    assert window.editor.children() == (left,)
    assert tree.topLevelItem(0).text(0) == "左腕"
    assert window.editor.controller_names(left) == ("arm", "hand")
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_empty_child_and_registration(
    window: CtrlShpEditorWindow,
) -> None:
    """閉じた親を展開して空の子を作り、Mayaの未登録の選択をそこに追加する。"""
    tree = window.controller_tree
    window.group_button.click()
    _commit_name(tree, "Arm")
    tree.topLevelItem(0).setExpanded(False)
    _trigger(window, "空の子グループを作成")
    _commit_name(tree, "L")
    parent = tree.topLevelItem(0)
    assert parent.isExpanded()
    assert tree.selectedItems() == [parent.child(0)]
    assert parent.child(0).childCount() == 0

    # 登録先を維持し、単独のグループ以外には子の作成を提示しない
    cmds.select("arm", replace=True)
    _events()
    window.add_button.click()
    _events()
    child = tree.topLevelItem(0).child(0)
    controller = child.child(0)
    assert controller.text(0) == "arm"
    assert not controller.flags() & qt.Qt.ItemFlag.ItemIsEditable
    tree.setCurrentItem(controller)
    child.setSelected(True)
    assert not window.remove_button.isEnabled()
    menu = window.context_menu()
    assert "空の子グループを作成" not in [a.text() for a in menu.actions()]
    cmds.select("hand", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert tree.topLevelItem(1).text(0) == "hand"


def test_tree_group_rename(window: CtrlShpEditorWindow) -> None:
    """改名の各入口を確認し、重複と空欄は元の表示名と構成を維持する。"""
    tree = window.controller_tree
    group = window.editor.create_group("Arm")
    window.editor.create_group("Leg")
    window.editor.add_controllers("arm", parent=group)
    cmds.select("armMatrix", replace=True)
    window.refresh()
    tree.setCurrentItem(tree.topLevelItem(0))
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "腕")
    assert group.name == "腕"
    _trigger(window, "名前の変更")
    _commit_name(tree, "Leg")
    assert group.name == tree.topLevelItem(0).text(0) == "腕"

    # 名前のダブルクリックで開閉せずに編集を始める
    viewport = tree.viewport()
    position = tree.visualItemRect(tree.topLevelItem(0)).center()
    left = qt.Qt.MouseButton.LeftButton
    for kind, buttons in (
        (qt.QEvent.Type.MouseButtonPress, left),
        (qt.QEvent.Type.MouseButtonRelease, qt.Qt.MouseButton.NoButton),
        (qt.QEvent.Type.MouseButtonDblClick, left),
        (qt.QEvent.Type.MouseButtonRelease, qt.Qt.MouseButton.NoButton),
    ):
        event = qt.QtGui.QMouseEvent(
            kind,
            qt.QPointF(position),
            qt.QPointF(viewport.mapToGlobal(position)),
            left,
            buttons,
            qt.Qt.KeyboardModifier.NoModifier,
        )
        qt.QApplication.sendEvent(viewport, event)
    _commit_name(tree, "")
    assert tree.topLevelItem(0).isExpanded()
    assert group.name == tree.topLevelItem(0).text(0) == "腕"
    assert window.editor.controller_names(group) == ("arm",)
    assert cmds.ls(selection=True) == ["armMatrix"]


def test_tree_expansion_per_namespace(window: CtrlShpEditorWindow) -> None:
    """同名グループの開閉状態をリグ別に保ち、Maya選択の親だけを開く。"""
    editor = window.editor
    tree = window.controller_tree
    for namespace in (":", "Rig"):
        editor.set_namespace(namespace)
        arm = editor.create_group("Arm")
        left = editor.create_group("L", parent=arm)
        editor.add_controllers("arm", parent=left)
        editor.create_group("R", parent=arm)
        window.refresh()
        assert tree.topLevelItem(0).isExpanded()
        if namespace == ":":
            _trigger(window, "すべて折りたたむ")

    # 別のリグを開いて戻っても折りたたみを維持する
    editor.set_namespace(":")
    window.refresh()
    root = tree.topLevelItem(0)
    assert not root.isExpanded() and not root.child(0).isExpanded()
    cmds.select("arm", replace=True)
    _events()
    assert root.isExpanded() and root.child(0).isExpanded()
    assert not root.child(1).isExpanded()
    assert tree.selectedItems() == [root.child(0).child(0)]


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


def test_tree_namespace_and_scene_change(window: CtrlShpEditorWindow) -> None:
    """リグ切替時に登録を分け、新規シーンへ以前の登録を持ち越さない。"""
    combo = window.namespace_combo
    tree = window.controller_tree
    cmds.select("arm", "Rig:arm", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert tree.topLevelItemCount() == 1
    combo.setCurrentIndex(combo.findText("Rig"))
    _events()
    assert window.editor.namespace == "Rig"
    assert tree.topLevelItemCount() == 0
    cmds.select("Rig:arm", replace=True)
    _events()
    window.add_button.click()
    _events()
    assert tree.topLevelItemCount() == 1

    # Pythonから同名のルート登録へ切り替えても別リグの選択を引き継がない
    window.editor.set_namespace(":")
    window.refresh()
    assert not tree.selectedItems()
    assert cmds.ls(selection=True) == ["Rig:arm"]

    _new_scene()
    _events()
    assert window.editor.namespace == ":"
    assert tree.topLevelItemCount() == 0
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
    assert window.controller_tree.topLevelItem(0).text(0) == "upperArm"
    cmds.createNode("joint", name="upperArm")
    _events()
    assert window.editor.entries()[0].exists


def test_tree_rename_delete_undo_and_close(
    window: CtrlShpEditorWindow,
) -> None:
    """改名・削除後も親と位置を保ち、Undoで操作可能に戻す。"""
    tree = window.controller_tree
    group = window.editor.create_group("Arm")
    window.editor.add_controllers("arm", "hand", parent=group)
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    tree.topLevelItem(0).setExpanded(True)
    cmds.rename("arm", "upperArm")
    _events()
    assert tree.topLevelItem(0).child(0).text(0) == "upperArm"
    assert tree.topLevelItem(0).child(0).isSelected()

    # 削除中の行は選択できず、UndoとRedoで有効状態が戻る
    enabled = qt.Qt.ItemFlag.ItemIsEnabled
    cmds.delete("upperArm")
    _events()
    parent = tree.topLevelItem(0)
    assert parent.isExpanded()
    assert parent.childCount() == 2
    assert parent.child(0).text(0) == "upperArm"
    assert not parent.child(0).flags() & enabled
    assert not parent.child(0).isSelected()
    assert parent.child(1).text(0) == "hand"
    cmds.undo()
    _events()
    assert tree.topLevelItem(0).child(0).flags() & enabled
    cmds.redo()
    _events()
    assert not tree.topLevelItem(0).child(0).flags() & enabled

    # 更新予約が残っていても閉じられる
    cmds.undo()
    window.dock_closed.emit()
    _events()
    assert window.is_disposed
