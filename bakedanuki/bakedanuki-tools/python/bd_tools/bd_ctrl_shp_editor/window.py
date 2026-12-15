# coding: utf-8
"""リグごとにコントローラーを登録し、グループを整理するウィンドウ。"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from maya.api import OpenMaya as om

from bd_util.maya.ui import (
    MayaCallbackRegistry,
    MayaDockableWindow,
    register_open_tool,
    unregister_open_tool,
)
from bd_util.ui import qt

from .._dev.reopen_targets import CTRL_SHP_EDITOR_REOPEN
from .controller_tree import ControllerTree
from .editor import Editor, Group

__all__ = ["CtrlShpEditorWindow"]

INITIAL_WIDTH = 340
INITIAL_HEIGHT = 480


class _NamespaceCombo(qt.QComboBox):
    """候補を開く直前に空のネームスペースの追加・削除も反映する。"""

    opening = qt.Signal()

    def showPopup(self) -> None:
        """最新の候補を表示する。"""
        self.opening.emit()
        super().showPopup()


class CtrlShpEditorWindow(MayaDockableWindow):
    """コントローラーを登録し、現在のリグ内で選択する。"""

    def __init__(self, parent: qt.QWidget | None = None) -> None:
        """編集状態、操作部品、Maya通知をまとめて更新するタイマーを用意する。"""
        super().__init__(parent)
        self.setWindowTitle("bdCtrlShpEditor")
        self.resize(INITIAL_WIDTH, INITIAL_HEIGHT)
        self.editor = Editor()
        self._namespaces: tuple[str, ...] = ()
        self._reopen_token = object()

        # 名前空間の切替と登録操作を一覧の上部にまとめる
        self.namespace_combo = _NamespaceCombo(self)
        self.add_button = qt.QPushButton("選択を登録", self)
        self.remove_button = qt.QPushButton("登録解除", self)
        self.group_button = qt.QPushButton("グループを作成", self)
        self.group_button.setToolTip(
            "選択項目をまとめます。選択がなければ最上位に空のグループを作ります"
        )
        self.controller_tree = ControllerTree(self)
        namespace_row = qt.QHBoxLayout()
        namespace_row.addWidget(qt.QLabel("ネームスペース", self))
        namespace_row.addWidget(self.namespace_combo, 1)
        actions = qt.QHBoxLayout()
        actions.addWidget(self.add_button)
        actions.addWidget(self.remove_button)
        actions.addWidget(self.group_button)
        layout = qt.QVBoxLayout(self)
        layout.addLayout(namespace_row)
        layout.addLayout(actions)
        layout.addWidget(self.controller_tree, 1)

        # Qtからの明示操作とMayaからの表示更新を分ける
        self.namespace_combo.opening.connect(self.refresh)
        self.namespace_combo.currentIndexChanged.connect(
            self._switch_namespace
        )
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        self.group_button.clicked.connect(self._group)
        self.controller_tree.itemSelectionChanged.connect(self._select)
        self.controller_tree.itemChanged.connect(self._name_changed)
        self.controller_tree.customContextMenuRequested.connect(
            self._show_context_menu
        )
        # リスト外のノードを選んだ後は、選択済みの行を再クリックできる
        self.controller_tree.itemClicked.connect(self._select)
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.refresh)
        self.dock_closed.connect(self._shutdown)
        self.dock_about_to_dispose.connect(self._shutdown)
        self._callbacks = MayaCallbackRegistry(self)
        try:
            self._watch_scene()
            self.refresh()
        except Exception:
            self._shutdown()
            raise

    @property
    def is_disposed(self) -> bool:
        """Mayaの監視を終了したか返す。"""
        return self._callbacks.is_disposed

    def register_reopen(self) -> None:
        """開発用のreload後にこのツールを再表示する。"""
        register_open_tool(*CTRL_SHP_EDITOR_REOPEN, token=self._reopen_token)

    def _watch_scene(self) -> None:
        """選択、改名、transform系の増減とシーンの切替を監視する。"""
        for event in ("SelectionChanged", "Undo", "Redo"):
            self._callbacks.register(
                om.MEventMessage.addEventCallback(event, self._schedule)
            )
        self._callbacks.register(
            om.MEventMessage.addEventCallback("NameChanged", self._renamed)
        )
        self._callbacks.register(
            om.MDGMessage.addNodeAddedCallback(self._schedule, "transform")
        )
        self._callbacks.register(
            om.MDGMessage.addNodeRemovedCallback(self._schedule, "transform")
        )
        for message in (
            om.MSceneMessage.kAfterNew,
            om.MSceneMessage.kAfterOpen,
        ):
            self._callbacks.register(
                om.MSceneMessage.addCallback(message, self._scene_changed)
            )

    def _scene_changed(self, *_args: object) -> None:
        """新しいシーンには以前の登録を持ち込まない。"""
        self.editor = Editor()
        self.controller_tree.reset_scene()
        self._schedule()

    def _renamed(self, *_args: object) -> None:
        """同じ操作中に削除されても改名後の名前を表示できるようにする。"""
        self.editor.refresh_names()
        self._schedule()

    def _schedule(self, *_args: object) -> None:
        """Undoや複数ノード操作の途中の通知を次のイベントループにまとめる。"""
        if not self.is_disposed and not self._timer.isActive():
            self._timer.start(0)

    def _update_namespaces(self) -> None:
        """選択可能なリグを表示し、対象がなくなったらルートに戻す。"""
        names = self.editor.namespaces()
        if self.editor.namespace not in names:
            self.editor.set_namespace(":")
        index = names.index(self.editor.namespace)
        combo = self.namespace_combo
        blocked = combo.blockSignals(True)
        try:
            if names != self._namespaces:
                self._namespaces = names
                combo.clear()
                for name in names:
                    combo.addItem("" if name == ":" else name)
            combo.setCurrentIndex(index)
        finally:
            combo.blockSignals(blocked)

    def _switch_namespace(self, index: int) -> None:
        """リグを切り替え、別のリグの同名行へ選択を持ち越さない。"""
        if index < 0:
            return
        try:
            self.editor.set_namespace(self._namespaces[index])
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        self.refresh()

    def refresh(self) -> None:
        """登録ツリーの表示を更新し、シーンへの選択の書き戻しを防ぐ。"""
        if self.is_disposed:
            return
        self._timer.stop()
        self._update_namespaces()
        self.controller_tree.sync(self.editor)
        self._update_buttons()

    def _update_buttons(self) -> None:
        """グループを含む選択では配下を誤って登録解除できないようにする。"""
        items = self.controller_tree.selection()
        self.remove_button.setEnabled(
            bool(items) and all(isinstance(item, str) for item in items)
        )

    def _add(self) -> None:
        """グループ単独選択時はその中へ、それ以外は最上位へ登録する。"""
        try:
            self.editor.add_selection(
                parent=self.controller_tree.single_group()
            )
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        self.refresh()

    def _remove(self) -> None:
        """コントローラーだけが選択されている場合に登録を解除する。"""
        selected = self.controller_tree.selection()
        names = [item for item in selected if isinstance(item, str)]
        if names and len(names) == len(selected):
            self.editor.remove_controllers(*names)
            self.refresh()

    def _select(self) -> None:
        """グループの整理中はMayaの選択を保ち、個別の行選択だけを同期する。"""
        self._update_buttons()
        items = self.controller_tree.selection()
        if any(isinstance(item, Group) for item in items):
            return
        try:
            self.editor.select_controllers(*items)
        except (ValueError, RuntimeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            self.refresh()

    def _group(self) -> None:
        """選択項目の親を作成し、選択なしなら最上位に空のグループを作る。"""
        try:
            group = self.editor.group_items(*self.controller_tree.selection())
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            return
        self.refresh()
        self.controller_tree.edit_group(group)

    def _create_child(self) -> None:
        """単独選択中のグループに空の子を追加して編集を始める。"""
        parent = self.controller_tree.single_group()
        if parent is not None:
            group = self.editor.create_group(parent=parent)
            self.refresh()
            self.controller_tree.edit_group(group)

    def _ungroup(self) -> None:
        """指定したグループだけを解除し、名前の衝突時は階層を保つ。"""
        groups = [
            item
            for item in self.controller_tree.selection()
            if isinstance(item, Group)
        ]
        try:
            self.editor.ungroup(*groups)
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        self.refresh()

    def _rename(self) -> None:
        """右クリックしたグループの名前を編集する。"""
        group = self.controller_tree.single_group()
        if group is not None:
            self.controller_tree.edit_group(group)

    def _name_changed(self, item: qt.QTreeWidgetItem, column: int) -> None:
        """インライン編集の確定時に検証し、入力が無効なら元の名前に戻す。"""
        group = self.controller_tree.group_for(item)
        if group is None or column != 0 or item.text(0) == group.name:
            return
        try:
            self.editor.rename_group(group, item.text(0))
        except ValueError as error:
            item.setText(0, group.name)
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    def context_menu(self) -> qt.QMenu:
        """現在の選択で実行できる操作を並べた右クリックメニューを作成する。"""
        tree = self.controller_tree
        menu = qt.QMenu(tree)
        add = cast(Callable[[str], qt.QAction], getattr(menu, "addAction"))
        selected = tree.selection()
        single_group = tree.single_group() is not None
        add("グループを作成").triggered.connect(self._group)
        if single_group:
            add("空の子グループを作成").triggered.connect(self._create_child)
        if any(isinstance(item, Group) for item in selected):
            add("グループ解除").triggered.connect(self._ungroup)
            if single_group:
                add("名前の変更").triggered.connect(self._rename)
        elif selected:
            add("登録解除").triggered.connect(self._remove)
        menu.addSeparator()
        add("すべて展開").triggered.connect(tree.expandAll)
        add("すべて折りたたむ").triggered.connect(tree.collapseAll)
        return menu

    def _show_context_menu(self, position: qt.QPoint) -> None:
        """ツリーの右クリック位置でメニューを開き、閉じたら破棄する。"""
        menu = self.context_menu()
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.controller_tree.viewport().mapToGlobal(position))

    def _shutdown(self) -> None:
        """保留中の表示更新とMayaの監視を終了する。"""
        if self.is_disposed:
            return
        self._timer.stop()
        self._callbacks.dispose()
        owner, tool_id, _, _ = CTRL_SHP_EDITOR_REOPEN
        unregister_open_tool(owner, tool_id, token=self._reopen_token)

    def closeEvent(self, event: qt.QCloseEvent) -> None:
        """Qt側から画面を閉じた場合にも監視を解除する。"""
        self._shutdown()
        super().closeEvent(event)
