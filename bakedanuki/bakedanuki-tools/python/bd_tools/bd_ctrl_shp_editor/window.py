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
from bd_util.ui import (
    TreeReorderRequest,
    add_menu_section,
    confirm_items_near,
    qt,
)

from .._dev.reopen_targets import CTRL_SHP_EDITOR_REOPEN
from ._hierarchy import MoveConflict, MovePreview
from ._preferences import read_preference, save_preference
from ._search import SearchTarget
from .controller_tree import ControllerTree
from .editor import Editor, Group
from .move_dialog import choose_move_conflict, save_move_conflict

__all__ = ["CtrlShpEditorWindow"]

INITIAL_WIDTH = 340
INITIAL_HEIGHT = 480
_SEARCH_TARGETS: tuple[tuple[SearchTarget, str], ...] = (
    ("all", "全て"),
    ("controller", "コントローラー"),
    ("group", "グループ"),
)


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
        self._selection_pending = False
        self._sent_selection: tuple[str, ...] | None = None
        self._reopen_token = object()

        # 名前空間の切替と登録操作を一覧の上部にまとめる
        self.namespace_combo = _NamespaceCombo(self)
        self.add_button = qt.QPushButton("選択を登録", self)
        self.remove_button = qt.QPushButton("登録解除", self)
        self.group_button = qt.QPushButton("グループを作成", self)
        self.group_button.setToolTip(
            "選択項目をまとめます。選択がなければ最上位に空のグループを作ります"
        )
        self.search_target_combo = qt.QComboBox(self)
        self.search_edit = qt.QLineEdit(self)
        self.show_controllers_check = qt.QCheckBox(
            "コントローラーをリストに表示する", self
        )
        # bdChannelBoxと同じMaya標準の目を使い、チェック欄の描画だけを変える
        self.show_controllers_check.setStyleSheet(
            "QCheckBox::indicator {width: 16px; height: 16px;}"
            "QCheckBox::indicator:checked {image:url(:/ghostingVisible.png);}"
            "QCheckBox::indicator:unchecked {image:url(:/ghostingHidden.png);}"
        )
        self.show_controllers_check.setToolTip(
            "OFFにすると、グループのみを表示します。\n"
            "コントローラーの選択・編集やMaya上の表示状態には影響しません。"
        )
        show = read_preference("show_controllers", "true") != "false"
        self.show_controllers_check.setChecked(show)
        self.controller_tree = ControllerTree(self)
        self.controller_tree.set_show_controllers(show)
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
        layout.addLayout(self._search_row())
        layout.addWidget(self.show_controllers_check)
        layout.addWidget(self.controller_tree, 1)

        # Qtからの明示操作とMayaからの表示更新を分ける
        self.namespace_combo.opening.connect(self.refresh)
        self.namespace_combo.currentIndexChanged.connect(
            self._switch_namespace
        )
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        self.group_button.clicked.connect(self._group)
        self.search_edit.textChanged.connect(self._filter_tree)
        self.search_target_combo.currentIndexChanged.connect(
            self._target_changed
        )
        self.show_controllers_check.toggled.connect(
            self._controller_visibility_changed
        )
        self.controller_tree.itemSelectionChanged.connect(self._update_buttons)
        self.controller_tree.selection_requested.connect(self._select)
        self.controller_tree.reorder_requested.connect(self._reorder)
        self.controller_tree.itemChanged.connect(self._name_changed)
        self.controller_tree.itemDelegate().closeEditor.connect(
            self._update_buttons
        )
        self.controller_tree.customContextMenuRequested.connect(
            self._show_context_menu
        )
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

    def _search_row(self) -> qt.QHBoxLayout:
        """前回の検索対象を復元し、ツリー幅に合わせて入力欄を伸縮させる。"""
        combo = self.search_target_combo
        combo.setAccessibleName("検索対象")
        saved = read_preference("search_target", "all")
        for target, label in _SEARCH_TARGETS:
            combo.addItem(label, target)
            if saved == target:
                combo.setCurrentIndex(combo.count() - 1)
        combo.setFixedWidth(combo.sizeHint().width())
        self.search_edit.setAccessibleName("コントローラーとグループの検索")
        self.search_edit.setPlaceholderText("検索 (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setToolTip(
            "空白で区切ったすべての語を含む名前を検索します。Escで解除します"
        )
        layout = qt.QHBoxLayout()
        layout.addWidget(combo)
        layout.addWidget(self.search_edit, 1)

        # このウィンドウの操作中だけ検索キーを受け取り、Maya全体には登録しない
        for widget in (
            self,
            self.namespace_combo,
            self.add_button,
            self.remove_button,
            self.group_button,
            combo,
            self.search_edit,
            self.show_controllers_check,
            self.controller_tree,
        ):
            widget.installEventFilter(self)
        return layout

    def eventFilter(self, watched: qt.QObject, event: qt.QEvent) -> bool:
        """Ctrl+Fで全文を選択し、検索中のEscで通常の表示に戻す。"""
        if isinstance(event, qt.QtGui.QKeyEvent) and event.type() in (
            qt.QEvent.Type.ShortcutOverride,
            qt.QEvent.Type.KeyPress,
        ):
            find = (
                event.key() == qt.Qt.Key.Key_F
                and event.modifiers() == qt.Qt.KeyboardModifier.ControlModifier
            )
            clear = event.key() == qt.Qt.Key.Key_Escape and bool(
                self.search_edit.text()
            )
            if find or clear:
                event.accept()
                if event.type() == qt.QEvent.Type.KeyPress:
                    if find:
                        self.search_edit.setFocus()
                        self.search_edit.selectAll()
                    else:
                        self.search_edit.clear()
                return True
        return super().eventFilter(watched, event)

    def _target_changed(self, index: int) -> None:
        """入力中の文字列で再検索し、選んだ対象だけを個人設定に残す。"""
        self._filter_tree()
        if not save_preference("search_target", _SEARCH_TARGETS[index][0]):
            om.MGlobal.displayWarning(
                "[bdCtrlShpEditor] 検索対象を保存できませんでした"
            )

    def _filter_tree(self) -> None:
        """Mayaの選択通知が先に届いていれば、変更前の検索条件で反映する。"""
        if self._selection_pending:
            self.refresh()
        target = _SEARCH_TARGETS[self.search_target_combo.currentIndex()][0]
        self.controller_tree.set_search(self.search_edit.text(), target)
        self._update_buttons()

    def _controller_visibility_changed(self, show: bool) -> None:
        """直前のMaya選択を反映してから、リストでの表示だけを切り替える。"""
        if self._selection_pending:
            self.refresh()
        self.controller_tree.set_show_controllers(show)
        self._update_buttons()
        if not save_preference(
            "show_controllers", "true" if show else "false"
        ):
            om.MGlobal.displayWarning(
                "[bdCtrlShpEditor] コントローラーの表示設定を保存できませんでした"
            )

    @property
    def is_disposed(self) -> bool:
        """Mayaの監視を終了したか返す。"""
        return self._callbacks.is_disposed

    def register_reopen(self) -> None:
        """開発用のreload後にこのツールを再表示する。"""
        register_open_tool(*CTRL_SHP_EDITOR_REOPEN, token=self._reopen_token)

    def _watch_scene(self) -> None:
        """選択、改名、transform系の増減とシーンの切替を監視する。"""
        self._callbacks.register(
            om.MEventMessage.addEventCallback(
                "SelectionChanged", self._maya_selected
            )
        )
        for event in ("Undo", "Redo"):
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

    def _maya_selected(self, *_args: object) -> None:
        """同じ操作中の選択通知をまとめ、確定した選択との照合を予約する。"""
        self._selection_pending = True
        self._schedule()

    @staticmethod
    def _scene_selection() -> tuple[str, ...]:
        """登録外の追加も区別できるよう、Mayaの選択全体を順序付きで取得する。"""
        return tuple(om.MGlobal.getActiveSelectionList().getSelectionStrings())

    def _scene_changed(self, *_args: object) -> None:
        """新しいシーンには以前の登録を持ち込まない。"""
        self._selection_pending = False
        self._sent_selection = None
        self.editor = Editor()
        self.controller_tree.reset_scene()
        self.search_edit.clear()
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

    def refresh(self, *, edited: bool = False) -> None:
        """登録ツリーの表示を更新し、シーンへの選択の書き戻しを防ぐ。"""
        if self.is_disposed:
            return
        self._timer.stop()
        self._update_namespaces()
        # 自分が送った選択の再通知で、親や部分選択を個別選択に変換しない
        if self._selection_pending:
            self._selection_pending = False
            if (
                self._sent_selection is None
                or self._sent_selection != self._scene_selection()
            ):
                self._sent_selection = None
                self.controller_tree.invalidate_maya_selection()
        self.controller_tree.sync(self.editor, edited=edited)
        self._update_buttons()

    def _update_buttons(self) -> None:
        """検索中の空グループ作成と、グループを含む選択の一括登録解除を防ぐ。"""
        items = self.controller_tree.selection()
        self.group_button.setEnabled(
            bool(items) or not self.controller_tree.is_searching
        )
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
        else:
            self.refresh(edited=True)

    def _remove(self) -> None:
        """コントローラーだけが選択されている場合に登録を解除する。"""
        selected = self.controller_tree.selection()
        names = [item for item in selected if isinstance(item, str)]
        if names and len(names) == len(selected):
            self.editor.remove_controllers(*names)
            self.refresh(edited=True)

    def selected_controllers(self) -> tuple[str, ...]:
        """検索に一致した有効な編集対象を、重複のない短名で選択順に返す。"""
        return self.controller_tree.selected_controllers()

    def _select(self) -> None:
        """明示的に外した行を含めず、有効なコントローラーだけを同期する。"""
        try:
            self.editor.select_controllers(*self.selected_controllers())
            self.controller_tree.record_maya_selection()
            self._sent_selection = self._scene_selection()
            self._selection_pending = False
        except (ValueError, RuntimeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            self.refresh()

    def _choose_conflict(self, preview: MovePreview) -> MoveConflict | None:
        """ウィンドウが確認中に閉じられたときは移動を取り消す。"""
        choice = choose_move_conflict(self, preview)
        return None if self.is_disposed else choice

    def _reorder(self, request: TreeReorderRequest) -> None:
        """中ボタンで指定した移動を、Mayaの選択に書き戻さずに反映する。"""
        if self.is_disposed:
            return
        try:
            choice = self.controller_tree.apply_reorder(
                request, self._choose_conflict
            )
        except (ValueError, RuntimeError) as error:
            if self.is_disposed:
                return
            self.controller_tree.cancel_reorder()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            self.refresh()
            return

        # 確認後に登録が変わって移動できなかった場合も、以前の個人設定を残す
        if choice is not None and not save_move_conflict(choice):
            om.MGlobal.displayWarning(
                "[bdCtrlShpEditor] 移動は完了しましたが、"
                "同名グループの解決方法を保存できませんでした"
            )
        if not self.is_disposed:
            self._update_buttons()

    def _group(self) -> None:
        """選択項目の親を作成し、通常表示でのみ選択なしの作成も受け付ける。"""
        selected = self.controller_tree.selection()
        if not selected and self.controller_tree.is_searching:
            return
        try:
            group = self.editor.group_items(*selected)
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            return
        self.refresh(edited=True)
        self.controller_tree.edit_group(group)
        self._update_buttons()

    def _create_child(self) -> None:
        """単独選択中のグループに空の子を追加して編集を始める。"""
        parent = self.controller_tree.single_group()
        if parent is not None and not self.controller_tree.is_searching:
            group = self.editor.create_group(parent=parent)
            self.refresh()
            self.controller_tree.edit_group(group)
            self._update_buttons()

    def _ungroup(self) -> None:
        """指定したグループだけを解除し、名前の衝突時は階層を保つ。"""
        if self.controller_tree.is_searching:
            return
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
        else:
            self.controller_tree.group_renamed()
            self._update_buttons()

    def _remove_empty_groups(self) -> None:
        """現在のリグで削除する全グループを表示し、承認された場合だけ削除する。"""
        if self.controller_tree.is_searching:
            return
        editor = self.editor
        groups = editor.empty_groups()
        if not groups:
            return
        names = tuple(group.long_name for group in groups)
        if not confirm_items_near(
            self,
            "空グループの削除",
            "空グループを全て削除してよろしいですか？",
            names,
            qt.QCursor.pos(),
            label=f"削除対象（{len(groups)}グループ）",
            warning="この操作は元に戻せません。",
        ):
            return

        # 確認中のシーン変更や同名での作り直しも検出し、未確認の項目は削除しない
        if self.is_disposed:
            return
        if (
            editor is not self.editor
            or groups != editor.empty_groups()
            or names != tuple(group.long_name for group in groups)
        ):
            om.MGlobal.displayWarning(
                "[bdCtrlShpEditor] 確認中に対象が変わったため削除を中止しました"
            )
        else:
            editor.remove_empty_groups()
        self.refresh()

    def context_menu(self) -> qt.QMenu:
        """操作対象ごとに、現在の選択と登録に応じた右クリックメニューを作る。"""
        tree = self.controller_tree
        menu = qt.QMenu(tree)
        add_action = cast(
            Callable[[str], qt.QAction], getattr(menu, "addAction")
        )

        def add(
            label: str, callback: Callable[[], None], enabled: bool = True
        ) -> None:
            """同じ表示名の操作も個別のアクションに結び付ける。"""
            action = add_action(label)
            action.setEnabled(enabled)
            action.triggered.connect(callback)

        selected = tree.selection()
        editable = not tree.is_searching
        has_group = any(isinstance(item, Group) for item in selected)
        single_group = tree.single_group() is not None
        add_menu_section(menu, "コントローラー")
        add("登録", self._add, self.editor.can_add_selection())
        add("解除", self._remove, bool(selected) and not has_group)

        add_menu_section(menu, "グループ")
        add("作成", self._group, editable or bool(selected))
        add("解除", self._ungroup, editable and has_group)
        add("名前の変更", self._rename, single_group)

        add_menu_section(menu, "空グループ")
        if single_group:
            add("子に作成", self._create_child, editable)
        add(
            "全ての空グループを削除",
            self._remove_empty_groups,
            editable and bool(self.editor.empty_groups()),
        )

        add_menu_section(menu, "展開")
        can_expand = tree.has_groups()
        add("全て展開", tree.expandAll, can_expand)
        add("全て折りたたむ", tree.collapseAll, can_expand)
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
        self.controller_tree.cancel_reorder()
        self._timer.stop()
        self._callbacks.dispose()
        owner, tool_id, _, _ = CTRL_SHP_EDITOR_REOPEN
        unregister_open_tool(owner, tool_id, token=self._reopen_token)

    def closeEvent(self, event: qt.QCloseEvent) -> None:
        """Qt側から画面を閉じた場合にも監視を解除する。"""
        self._shutdown()
        super().closeEvent(event)
