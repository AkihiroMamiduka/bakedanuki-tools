# coding: utf-8
"""コントローラーとグループを表示し、登録単位で選択と展開状態を保つ。"""

from __future__ import annotations

from typing import cast

from bd_util.ui import TreeWidget, qt

from .editor import ControllerEntry, Editor, Group

__all__ = ["ControllerTree"]

_Entry = Group | ControllerEntry
_Rows = tuple[tuple[Group | None, _Entry], ...]


def _key(entry: _Entry) -> object:
    """同じ表示名の行も区別して改名・並び替えに追従する。"""
    return entry if isinstance(entry, Group) else entry.key


class _Row(qt.QTreeWidgetItem):
    """表示名から逆引きせずに登録やグループを特定できる行。"""

    entry: _Entry

    @classmethod
    def create(
        cls, parent: qt.QTreeWidgetItem, entry: _Entry, icon: qt.QIcon
    ) -> _Row:
        """グループだけを改名可能にし、フォルダーのアイコンで区別する。"""
        row = cls(parent)
        if isinstance(entry, Group):
            flags = qt.Qt.ItemFlag
            row.setFlags(
                flags.ItemIsEnabled
                | flags.ItemIsSelectable
                | flags.ItemIsEditable
            )
            row.setIcon(0, icon)
            font = row.font(0)
            font.setBold(True)
            row.setData(0, qt.Qt.ItemDataRole.FontRole, font)
        row.update_entry(entry)
        return row

    def update_entry(self, entry: _Entry) -> None:
        """改名を反映し、欠損行は元の位置で選択不可にする。"""
        self.entry = entry
        if self.text(0) != entry.name:
            self.setText(0, entry.name)
        if isinstance(entry, ControllerEntry):
            flags = qt.Qt.ItemFlag
            if entry.exists:
                self.setFlags(flags.ItemIsEnabled | flags.ItemIsSelectable)
                self.setToolTip(0, "")
            else:
                self.setSelected(False)
                self.setFlags(flags.NoItemFlags)
                self.setToolTip(0, "シーンにコントローラーがありません")


class ControllerTree(TreeWidget):
    """ツリーの表示状態とMayaからの選択通知を管理する。"""

    def __init__(self, parent: qt.QWidget) -> None:
        """グループのインライン編集と範囲選択を有効にする。"""
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setAccessibleName("コントローラー")
        self.setSelectionMode(
            qt.QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.setExpandsOnDoubleClick(False)
        triggers = qt.QAbstractItemView.EditTrigger
        self.setEditTriggers(triggers.DoubleClicked | triggers.EditKeyPressed)
        self.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        # Mayaが起動時に差し替えるスタイルから独立してアイコンを取得する
        self._icon = qt.QtWidgets.QCommonStyle().standardIcon(
            qt.QtWidgets.QStyle.StandardPixmap.SP_DirIcon
        )
        self._rows: dict[object, _Row] = {}
        self._layout: tuple[tuple[Group | None, object], ...] = ()
        self._maya_selection: tuple[object, ...] = ()
        self._namespace = ":"
        self._collapsed: dict[str, set[Group]] = {}
        self.selecting_for_menu = False

    def mousePressEvent(self, event: qt.QtGui.QMouseEvent) -> None:
        """右クリックではQtの行選択を保ち、登録元のMaya選択への書き戻しを防ぐ。"""
        self.selecting_for_menu = (
            event.button() == qt.Qt.MouseButton.RightButton
        )
        try:
            super().mousePressEvent(event)
        finally:
            self.selecting_for_menu = False

    def selection(self) -> tuple[Group | str, ...]:
        """選択行をEditorへ渡せるグループと短名の組に変換する。"""
        return tuple(
            row.entry if isinstance(row.entry, Group) else row.entry.name
            for row in self.selectedItems()
            if isinstance(row, _Row)
        )

    def has_groups(self) -> bool:
        """開閉の対象となるグループが1つ以上あるか返す。"""
        return any(isinstance(key, Group) for key in self._rows)

    def single_group(self) -> Group | None:
        """グループ1つだけを選んでいる場合にそのグループを返す。"""
        items = self.selection()
        if len(items) == 1 and isinstance(items[0], Group):
            return items[0]
        return None

    def group_for(self, row: qt.QTreeWidgetItem) -> Group | None:
        """グループ行の編集に使うインスタンスを返す。"""
        if isinstance(row, _Row) and isinstance(row.entry, Group):
            return row.entry
        return None

    def _rebuild(self, rows: _Rows, namespace: str) -> None:
        """構成が変わったときだけ再配置し、残る行の選択と展開を復元する。"""
        switched = self._namespace != namespace
        scroll = self.verticalScrollBar().value()
        current = self.currentItem()
        current_key = (
            _key(current.entry) if isinstance(current, _Row) else None
        )
        selected = {key for key, row in self._rows.items() if row.isSelected()}
        self._collapsed[self._namespace] = {
            key
            for key, row in self._rows.items()
            if isinstance(key, Group) and not row.isExpanded()
        }
        collapsed = self._collapsed.pop(namespace, set())
        self._namespace = namespace
        self.clear()
        self._rows.clear()

        # 親から順に取り付けた後、子を持つグループの開閉を反映する
        root = self.invisibleRootItem()
        for parent, entry in rows:
            owner = root if parent is None else self._rows[parent]
            self._rows[_key(entry)] = _Row.create(owner, entry, self._icon)
        for key, row in self._rows.items():
            if isinstance(key, Group):
                row.setExpanded(key not in collapsed)
            if not switched and key in selected and not row.isDisabled():
                row.setSelected(True)
        if not switched and current_key in self._rows:
            self.setCurrentItem(
                self._rows[current_key],
                0,
                qt.QItemSelectionModel.SelectionFlag.NoUpdate,
            )
        self.verticalScrollBar().setValue(0 if switched else scroll)

    def sync(self, editor: Editor) -> None:
        """所属と表示名を更新し、Mayaで選択された登録があれば追従する。"""
        rows = editor.tree_rows()
        layout = tuple((parent, _key(entry)) for parent, entry in rows)
        blocked = self.blockSignals(True)
        try:
            if self._namespace != editor.namespace or layout != self._layout:
                self._rebuild(rows, editor.namespace)
                self._layout = layout
            else:
                for _, entry in rows:
                    row = self._rows[_key(entry)]
                    if row.entry != entry or row.text(0) != entry.name:
                        row.update_entry(entry)

            # グループ整理中は同じMaya選択の再通知でグループ行を選び直さない
            by_name = {
                entry.name: entry.key
                for _, entry in rows
                if isinstance(entry, ControllerEntry) and entry.exists
            }
            active = tuple(by_name[name] for name in editor.selected_names())
            if active and active != self._maya_selection:
                self._select_controllers(active)
            self._maya_selection = active
        finally:
            self.blockSignals(blocked)

    def _select_controllers(self, keys: tuple[object, ...]) -> None:
        """選択対象の祖先だけを展開し、最後のコントローラーへスクロールする。"""
        self.clearSelection()
        for key in keys:
            row = self._rows[key]
            self._reveal(row)
            row.setSelected(True)
        last = self._rows[keys[-1]]
        self.setCurrentItem(
            last, 0, qt.QItemSelectionModel.SelectionFlag.NoUpdate
        )
        self.scrollToItem(last)

    def _reveal(self, row: _Row) -> None:
        """指定行が見えるように上位グループを展開する。"""
        parent = cast(qt.QTreeWidgetItem | None, row.parent())
        while parent is not None:
            parent.setExpanded(True)
            parent = cast(qt.QTreeWidgetItem | None, parent.parent())

    def edit_group(self, group: Group) -> None:
        """対象だけを選択し、名前の編集を始める。"""
        row = self._rows[group]
        self._reveal(row)
        self.setCurrentItem(
            row, 0, qt.QItemSelectionModel.SelectionFlag.ClearAndSelect
        )
        self.scrollToItem(row)
        self.setFocus()
        self.editItem(row, 0)

    def reset_scene(self) -> None:
        """前のシーンのグループ参照や選択状態を解放する。"""
        self._collapsed.clear()
        self._maya_selection = ()
        self._rows.clear()
        self._layout = ()
        blocked = self.blockSignals(True)
        try:
            self.clear()
        finally:
            self.blockSignals(blocked)
