# coding: utf-8
"""リグごとの登録リストとMayaの選択を同期するウィンドウ。"""

from __future__ import annotations

from maya.api import OpenMaya as om

from bd_util.maya.ui import (
    MayaCallbackRegistry,
    MayaDockableWindow,
    register_open_tool,
    unregister_open_tool,
)
from bd_util.ui import qt

from .._dev.reopen_targets import CTRL_SHP_EDITOR_REOPEN
from .editor import ControllerEntry, Editor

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
        self._display_namespace = ":"
        self._entries: tuple[ControllerEntry, ...] = ()
        self._reopen_token = object()

        # 名前空間の切替と登録操作を一覧の上部にまとめる
        self.namespace_combo = _NamespaceCombo(self)
        self.add_button = qt.QPushButton("選択を登録", self)
        self.remove_button = qt.QPushButton("登録解除", self)
        self.controller_list = qt.QListWidget(self)
        self.controller_list.setSelectionMode(
            qt.QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.controller_list.setAccessibleName("コントローラー")
        namespace_row = qt.QHBoxLayout()
        namespace_row.addWidget(qt.QLabel("ネームスペース", self))
        namespace_row.addWidget(self.namespace_combo, 1)
        actions = qt.QHBoxLayout()
        actions.addWidget(self.add_button)
        actions.addWidget(self.remove_button)
        layout = qt.QVBoxLayout(self)
        layout.addLayout(namespace_row)
        layout.addLayout(actions)
        layout.addWidget(self.controller_list, 1)

        # Qtからの明示操作とMayaからの表示更新を分ける
        self.namespace_combo.opening.connect(self.refresh)
        self.namespace_combo.currentIndexChanged.connect(
            self._switch_namespace
        )
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        self.controller_list.itemSelectionChanged.connect(self._select)
        # リスト外のノードを選んだ後は、選択済みの行を再クリックできる
        self.controller_list.itemClicked.connect(self._select)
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

    def _update_rows(self, entries: tuple[ControllerEntry, ...]) -> None:
        """ツリー順で行を更新し、削除中の行を選択不可にする。"""
        switched = self._display_namespace != self.editor.namespace
        if (
            not switched
            and entries == self._entries
            and all(
                entry.key is old.key
                for entry, old in zip(entries, self._entries)
            )
        ):
            return
        rows = self.controller_list
        # リスト外のノードを選択中でも、並び替え前の登録を選択し続ける
        selected = {
            self._entries[rows.row(item)].key for item in rows.selectedItems()
        }
        rebuild = switched or len(self._entries) != len(entries)
        if rebuild:
            rows.clear()
        flags = qt.Qt.ItemFlag
        for index, entry in enumerate(entries):
            if rebuild:
                item = qt.QListWidgetItem(entry.name, rows)
            else:
                item = rows.item(index)
                item.setText(entry.name)
            if entry.exists:
                item.setFlags(flags.ItemIsEnabled | flags.ItemIsSelectable)
                item.setToolTip("")
                item.setSelected(not switched and entry.key in selected)
            else:
                item.setSelected(False)
                item.setFlags(flags.NoItemFlags)
                item.setToolTip("シーンにコントローラーがありません")
        self._display_namespace = self.editor.namespace
        self._entries = entries

    def refresh(self) -> None:
        """シーンと登録の共通部分を反映し、該当する選択がなければ維持する。"""
        if self.is_disposed:
            return
        self._timer.stop()
        self._update_namespaces()
        entries = self.editor.entries()
        selected = self.editor.selected_names()
        rows = self.controller_list
        blocked = rows.blockSignals(True)
        try:
            self._update_rows(entries)
            active = set(selected)
            if selected and active != set(self._selected_rows()):
                # 画面外の行をMayaで選択した場合も、最後の対象が見えるようにする
                for index, entry in enumerate(entries):
                    item = rows.item(index)
                    item.setSelected(entry.name in active)
                    if entry.name == selected[-1]:
                        rows.setCurrentItem(
                            item, qt.QItemSelectionModel.SelectionFlag.NoUpdate
                        )
                        rows.scrollToItem(item)
        finally:
            rows.blockSignals(blocked)
        self.remove_button.setEnabled(bool(rows.selectedItems()))

    def _add(self) -> None:
        """Maya側で選択した現在のリグのコントローラーを登録する。"""
        try:
            self.editor.add_selection()
        except ValueError as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        self.refresh()

    def _selected_rows(self) -> list[str]:
        """リストで選択した登録名を取得する。"""
        return [item.text() for item in self.controller_list.selectedItems()]

    def _remove(self) -> None:
        """現在の選択行を登録から外す。"""
        self.editor.remove_controllers(*self._selected_rows())
        self.refresh()

    def _select(self) -> None:
        """リストからの選択操作だけをMayaへ送る。"""
        names = self._selected_rows()
        self.remove_button.setEnabled(bool(names))
        try:
            self.editor.select_controllers(*names)
        except (ValueError, RuntimeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            self.refresh()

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
