# coding: utf-8
"""既存の属性行を常時表示し、属性選択と一括数値入力を管理する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from math import isfinite
from typing import Protocol, cast

from bd_util.maya.ui import MayaAttributeRow
from bd_util.ui import (
    FieldSelectionDrag,
    FieldSelectionTarget,
    FieldTextSelection,
    apply_standard_control_style,
    parse_arithmetic,
    qt,
)

__all__ = ["ChannelTableView", "TableRow"]

_RowKey = tuple[str, str]


class _FontEditor(Protocol):
    """PySide 6.8 stubの曖昧なsetFont overloadを使用範囲だけで閉じる。"""

    def setFont(self, font: qt.QFont, /) -> None:
        """QFontを入力欄へ設定する。"""
        ...


@dataclass(frozen=True)
class TableRow:
    """表示する属性の識別子と、選択を扱う既存部品をまとめる。"""

    key: _RowKey
    widget: qt.QWidget
    name_label: qt.QLabel
    value_field: qt.QDoubleSpinBox | qt.QSpinBox | None = None
    text_field: qt.QLineEdit | None = None
    input_indicator: qt.QWidget | None = None
    select_on_right_click: bool = True
    direct_numeric_input: bool = False
    step_field: qt.QDoubleSpinBox | qt.QSpinBox | None = None

    def input_field(self, column: str) -> FieldSelectionTarget | None:
        """入力を開始した列に対応する欄を返す。一時欄は値欄と同じ列として扱う。"""
        if column == "step":
            return self.step_field
        if column == "text":
            return self.text_field
        return self.value_field


class _RowModel(qt.QtCore.QAbstractTableModel):
    """行の実体と高さだけを持ち、残存editorを保ったまま構成を変更する。"""

    def __init__(self, parent: qt.QObject) -> None:
        """値を複製しない一列のmodelと、行のsize hintを初期化する。"""
        super().__init__(parent)
        self.rows: tuple[TableRow, ...] = ()
        self._sizes: list[qt.QSize] = []

    def rowCount(
        self,
        parent: (
            qt.QModelIndex | qt.QtCore.QPersistentModelIndex
        ) = qt.QModelIndex(),
    ) -> int:
        """rootだけに属性行を持ち、子行は作らない。"""
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(
        self,
        parent: (
            qt.QModelIndex | qt.QtCore.QPersistentModelIndex
        ) = qt.QModelIndex(),
    ) -> int:
        """rootの一列だけを入力行の格納先にする。"""
        return 0 if parent.isValid() else 1

    def data(
        self,
        index: qt.QModelIndex | qt.QtCore.QPersistentModelIndex,
        role: int = int(qt.Qt.ItemDataRole.DisplayRole),
    ) -> object:
        """editorの大きさだけを公開し、値と表示は既存Viewへ委譲する。"""
        if (
            index.isValid()
            and role == qt.Qt.ItemDataRole.SizeHintRole
            and 0 <= index.row() < len(self._sizes)
        ):
            return self._sizes[index.row()]
        return None

    def insert_rows(self, index: int, rows: tuple[TableRow, ...]) -> None:
        """連続する新規行を一度に通知し、残存editorの再配置をまとめる。"""
        if not rows:
            return
        sizes = [row.widget.sizeHint() for row in rows]
        self.beginInsertRows(qt.QModelIndex(), index, index + len(rows) - 1)
        self.rows = self.rows[:index] + rows + self.rows[index:]
        self._sizes[index:index] = sizes
        self.endInsertRows()

    def remove_rows(self, index: int, count: int) -> None:
        """連続する削除行を一度に通知し、そのeditorだけをQtで破棄する。"""
        if not count:
            return
        self.beginRemoveRows(qt.QModelIndex(), index, index + count - 1)
        self.rows = self.rows[:index] + self.rows[index + count :]
        del self._sizes[index : index + count]
        self.endRemoveRows()

    def move_row(self, source: int, destination: int) -> None:
        """Qtの移動通知で、行Widgetとpersistent editorを一緒に移す。"""
        if source == destination:
            return
        destination_child = destination + int(source < destination)
        if not self.beginMoveRows(
            qt.QModelIndex(),
            source,
            source,
            qt.QModelIndex(),
            destination_child,
        ):
            raise RuntimeError("属性行を移動できません")
        rows = list(self.rows)
        rows.insert(destination, rows.pop(source))
        self.rows = tuple(rows)
        self._sizes.insert(destination, self._sizes.pop(source))
        self.endMoveRows()

    def replace_descriptions(self, rows: tuple[TableRow, ...]) -> None:
        """配置済みWidgetの新しい入力対象と操作設定を反映する。"""
        self.rows = rows

    def update_size(self, index: int, size: qt.QSize) -> None:
        """変化したsize hintだけを通知し、同じ配置の再計算を避ける。"""
        if self._sizes[index] == size:
            return
        self._sizes[index] = size
        model_index = self.index(index, 0)
        self.dataChanged.emit(
            model_index, model_index, [int(qt.Qt.ItemDataRole.SizeHintRole)]
        )


class _RowDelegate(qt.QStyledItemDelegate):
    """属性行全体を常時開いたeditorとして配置する。"""

    def __init__(self, table: ChannelTableView) -> None:
        """一覧と同じ寿命で、既存の属性行を参照する。"""
        super().__init__(table)
        self._table = table

    def createEditor(
        self,
        parent: qt.QWidget,
        option: qt.QtWidgets.QStyleOptionViewItem,
        index: qt.QModelIndex | qt.QtCore.QPersistentModelIndex,
    ) -> qt.QWidget:
        """既存Viewの入力機能を維持して、セルの子へ配置する。"""
        del option
        widget = self._table.rows[index.row()].widget
        widget.setParent(parent)
        # 属性名と補助部品の周囲を通常のUI背景で塗り、入力欄と区別する
        widget.setAutoFillBackground(True)
        return widget

    def setEditorData(
        self,
        editor: qt.QWidget,
        index: qt.QModelIndex | qt.QtCore.QPersistentModelIndex,
    ) -> None:
        """既存Bindingが表示を同期するため値を書き込まない。"""
        del editor, index

    def setModelData(
        self,
        editor: qt.QWidget,
        model: qt.QAbstractItemModel,
        index: qt.QModelIndex | qt.QtCore.QPersistentModelIndex,
    ) -> None:
        """既存入力経路と一括入力だけに変更を委譲する。"""
        del editor, model, index

    def eventFilter(self, object: qt.QObject, event: qt.QEvent) -> bool:
        """Enterやフォーカス移動で常時表示の属性行を閉じない。"""
        del object, event
        return False


class ChannelTableView(qt.QTableView):
    """単一列の属性一覧に、独立した複数選択と数値入力を提供する。"""

    selection_changed = qt.Signal()
    numeric_input_requested = qt.Signal(object, float)
    arithmetic_requested = qt.Signal(object, object, str, object)
    numeric_input_rejected = qt.Signal(str)

    def __init__(self, parent: qt.QWidget | None = None) -> None:
        """行の描画と選択を準備し、まだ属性へ入力しない。"""
        super().__init__(parent)
        self._row_model = _RowModel(self)
        self._row_delegate = _RowDelegate(self)
        self._targets: dict[qt.QObject, tuple[int, bool, bool]] = {}
        self._palettes: list[tuple[qt.QWidget, qt.QPalette, bool]] = []
        self._anchor = -1
        self._press_row = -1
        self._press_position = qt.QPoint()
        self._press_editable = False
        self._dragging = False
        self._drag_base: tuple[_RowKey, ...] = ()
        self._numeric_editor: qt.QLineEdit | None = None
        self._numeric_keys: tuple[_RowKey, ...] = ()
        self._numeric_row = -1
        # 一時欄を開閉するたびに全行の監視を付け直さずに済むよう分ける
        self._field_drag = FieldSelectionDrag(self)
        self._draft_drag = FieldSelectionDrag(self)
        self._field_text = FieldTextSelection(self)
        self._field_column = ""
        self._field_end = -1
        for drag in (self._field_drag, self._draft_drag):
            drag.started.connect(self._start_field_range)
            drag.moved.connect(self._extend_field_range)
            drag.cancelled.connect(self._field_text.clear)
        self._disposed = False
        self._selection_update_depth = 0
        self._selection_paint_pending = False

        # 行を一つのセルへ置き、一覧の余剰幅を既存layoutへ配分する
        self.setModel(self._row_model)
        self.setItemDelegate(self._row_delegate)
        self.horizontalHeader().hide()
        self.horizontalHeader().setStretchLastSection(True)
        self.verticalHeader().hide()
        self.verticalHeader().setMinimumSectionSize(1)
        self.setShowGrid(False)
        self.setFrameShape(qt.QFrame.Shape.NoFrame)
        self.viewport().setBackgroundRole(qt.QPalette.ColorRole.Window)
        self.setSelectionMode(
            qt.QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.setSelectionBehavior(
            qt.QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.setEditTriggers(qt.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(
            qt.QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.setHorizontalScrollBarPolicy(
            qt.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.selectionModel().selectionChanged.connect(self._paint_selection)
        self.selectionModel().selectionChanged.connect(self._clear_field_text)
        self.verticalScrollBar().valueChanged.connect(self._scroll_changed)

    def setupViewport(self, viewport: qt.QWidget) -> None:
        """Mayaが表示領域を交換した後も、一覧の余白を通常のUI背景にする。"""
        super().setupViewport(viewport)
        viewport.setBackgroundRole(qt.QPalette.ColorRole.Window)

    @property
    def rows(self) -> tuple[TableRow, ...]:
        """移動通知の途中でもmodelと同じ順序の属性行を返す。"""
        return self._row_model.rows

    def set_rows(
        self, rows: Sequence[TableRow], preserve_selection: bool = True
    ) -> None:
        """旧入力を終了し、同じWidgetの行を残して構成と選択を更新する。"""
        desired = tuple(rows)
        desired_widgets = {id(row.widget) for row in desired}
        if len(desired_widgets) != len(desired):
            raise ValueError("同じ属性行Widgetを複数行へ配置できません")
        targets_unchanged = self.rows == desired
        with self._selection_update():
            selected = self.selected_keys() if preserve_selection else ()
            current = self.currentIndex().row()
            current_key = (
                self.rows[current].key
                if 0 <= current < len(self.rows)
                else None
            )
            self.cancel_input()
            if not targets_unchanged:
                self._remove_targets()
            self._anchor = -1

            # 残存行のeditorは閉じず、削除・移動・追加だけをmodelへ通知する
            index = len(self.rows) - 1
            while index >= 0:
                if id(self.rows[index].widget) in desired_widgets:
                    index -= 1
                    continue
                last = index
                while index >= 0 and (
                    id(self.rows[index].widget) not in desired_widgets
                ):
                    index -= 1
                self._row_model.remove_rows(index + 1, last - index)
            existing_widgets = {id(row.widget) for row in self.rows}
            created_widgets: set[int] = set()
            index = 0
            while index < len(desired):
                row = desired[index]
                if id(row.widget) not in existing_widgets:
                    last = index + 1
                    while last < len(desired) and (
                        id(desired[last].widget) not in existing_widgets
                    ):
                        last += 1
                    added = desired[index:last]
                    self._row_model.insert_rows(index, added)
                    created_widgets.update(id(item.widget) for item in added)
                    existing_widgets.update(created_widgets)
                    index = last
                    continue
                existing = next(
                    (
                        candidate
                        for candidate in range(index, len(self.rows))
                        if self.rows[candidate].widget is row.widget
                    ),
                    None,
                )
                if existing is not None and existing != index:
                    self._row_model.move_row(existing, index)
                index += 1
            self._row_model.replace_descriptions(desired)

            # 行を保持しても、交換した入力部品と新しい行番号へ監視をつなぐ
            for index, row in enumerate(self.rows):
                size = row.widget.sizeHint()
                self._row_model.update_size(index, size)
                height = max(1, size.height())
                if self.rowHeight(index) != height:
                    self.setRowHeight(index, height)
                if self.isRowHidden(index):
                    self.setRowHidden(index, False)
                if not targets_unchanged:
                    self._add_row_targets(row, index)
            if not targets_unchanged:
                self._register_fields()
            # 全行の高さと位置を確定してから、新規editorだけを開く
            for index, row in enumerate(self.rows):
                if id(row.widget) in created_widgets:
                    self.openPersistentEditor(self._row_model.index(index, 0))
            self.select_keys(selected)
            current_survives = any(row.key == current_key for row in self.rows)
            if not preserve_selection or (
                not current_survives and not self.selected_keys()
            ):
                self.setCurrentIndex(qt.QModelIndex())
            elif current_key is not None:
                for index, row in enumerate(self.rows):
                    if row.key == current_key:
                        self._set_current(index)
                        break
            self._paint_selection()

    def _register_fields(self) -> None:
        """値編集モードの文字入力欄だけに、縦横の方向判定を取り付ける。"""
        fields: dict[tuple[int, str], FieldSelectionTarget] = {}
        for index, row in enumerate(self.rows):
            if not row.direct_numeric_input:
                continue
            for column in ("value", "text", "step"):
                field = row.input_field(column)
                if field is not None:
                    fields[index, column] = field
        self._field_drag.set_fields(fields)

    def _add_row_targets(self, row: TableRow, index: int) -> None:
        """新しい行番号と入力部品へ、選択・入力のイベント監視を接続する。"""
        self._add_target(row.widget, index, numeric=False, editable=False)
        self._add_target(row.name_label, index, numeric=False, editable=False)
        self._remember_palette(row.name_label)
        if row.input_indicator is not None:
            self._add_target(
                row.input_indicator, index, numeric=False, editable=False
            )
        if row.value_field is not None:
            self._add_target(
                row.value_field, index, numeric=True, editable=True
            )
            row.value_field.lineEdit().installEventFilter(self)
        if row.text_field is not None:
            self._add_target(
                row.text_field, index, numeric=False, editable=True
            )

    def selected_keys(self) -> tuple[_RowKey, ...]:
        """表示中の選択属性を行順で返し、widgetの寿命から切り離す。"""
        selected = {
            index.row() for index in self.selectionModel().selectedRows()
        }
        return tuple(
            row.key
            for index, row in enumerate(self.rows)
            if index in selected and not self.isRowHidden(index)
        )

    def select_keys(self, keys: Sequence[_RowKey]) -> None:
        """指定した残存属性だけを選択し、属性値を変更しない。"""
        with self._selection_update():
            selected = set(keys)
            selection = qt.QtCore.QItemSelection()
            first = -1
            for index, row in enumerate(self.rows):
                if row.key in selected and not self.isRowHidden(index):
                    model_index = self._row_model.index(index, 0)
                    selection.select(model_index, model_index)
                    if first < 0:
                        first = index
            self.selectionModel().select(
                selection,
                qt.QItemSelectionModel.SelectionFlag.ClearAndSelect
                | qt.QItemSelectionModel.SelectionFlag.Rows,
            )
            if first >= 0:
                self._anchor = first
                self._set_current(first)

    def set_visible_keys(self, keys: Sequence[_RowKey] | None) -> int:
        """指定した行だけを表示し、隠れた行を属性選択から外す。"""
        self._field_drag.cancel()
        self._draft_drag.cancel()
        self._field_text.clear()
        with self._selection_update():
            selected = self.selected_keys()
            current = self.currentIndex().row()
            current_key = (
                self.rows[current].key
                if 0 <= current < len(self.rows)
                else None
            )
            visible = None if keys is None else set(keys)
            visible_count = 0

            # 行WidgetとBindingを維持したまま、Tableの表示だけを切り替える
            for index, row in enumerate(self.rows):
                shown = visible is None or row.key in visible
                self.setRowHidden(index, not shown)
                visible_count += int(shown)

            # 見えない属性を後続の一括操作へ残さない
            self.select_keys(selected)
            current_visible = next(
                (
                    index
                    for index, row in enumerate(self.rows)
                    if row.key == current_key and not self.isRowHidden(index)
                ),
                -1,
            )
            first_visible = next(
                (
                    index
                    for index in range(len(self.rows))
                    if not self.isRowHidden(index)
                ),
                -1,
            )
            if current_visible >= 0:
                self._set_current(current_visible)
            elif first_visible >= 0:
                self._set_current(first_visible)
            else:
                self.setCurrentIndex(qt.QModelIndex())
            if not 0 <= self._anchor < len(self.rows) or self.isRowHidden(
                self._anchor
            ):
                # Shift選択の起点を、検索で隠れた行へ残さない
                self._anchor = (
                    current_visible if current_visible >= 0 else first_visible
                )
            self._paint_selection()
            return visible_count

    def select_key(self, key: _RowKey, *, extend: bool = False) -> None:
        """一つの属性を選択し、指定時は現在の選択へ追加する。"""
        with self._selection_update():
            keys = self.selected_keys() if extend else ()
            self.select_keys((*keys, key))
            for index, row in enumerate(self.rows):
                if row.key == key:
                    self._set_current(index)
                    return

    def focusNextPrevChild(self, next: bool) -> bool:
        """表示順に値欄を移動し、次の入力先だけを属性選択する。"""
        rows = (
            row.widget
            for row in self.rows
            if isinstance(row.widget, MayaAttributeRow)
        )
        target = MayaAttributeRow.focus_adjacent(rows, forward=next)
        if target is None:
            return super().focusNextPrevChild(next)
        index = self._widget_row(target)
        if index >= 0:
            self.select_keys((self.rows[index].key,))
            self.scrollTo(self._row_model.index(index, 0))
        if isinstance(target, (qt.QDoubleSpinBox, qt.QSpinBox, qt.QLineEdit)):
            target.selectAll()
        return True

    def _widget_row(self, widget: qt.QWidget) -> int:
        """指定部品を含む属性行の現在の位置を返す。"""
        for index, row in enumerate(self.rows):
            if widget is row.widget or row.widget.isAncestorOf(widget):
                return index
        return -1

    def ensureWidgetVisible(
        self, widget: qt.QWidget, xmargin: int = 50, ymargin: int = 50
    ) -> None:
        """フォーカスの移動先など、指定部品を含む属性行へスクロールする。"""
        del xmargin, ymargin
        index = self._widget_row(widget)
        if index >= 0:
            self.scrollTo(self._row_model.index(index, 0))

    def _commit_numeric_key(self, *, forward: bool | None = None) -> None:
        """入力開始時の対象に確定し、Enterなら元の値欄、Tabなら隣へ移る。"""
        index = self._numeric_row
        field = self.rows[index].value_field
        from_range = self._field_text.source is self._numeric_editor
        self.finish_numeric_edit(commit=True)
        if (
            self._disposed
            or field is None
            or not qt.isValid(field)
            or not field.isVisible()
            or not field.isEnabled()
        ):
            return

        # 複数選択の先頭と入力元が異なる場合も、入力元をTabの起点にする
        field.setFocus()
        if forward is not None:
            self.focusNextPrevChild(forward)
        elif from_range and self._anchor == index and field.hasFocus():
            # 一時欄を閉じた後は、次の通常入力で編集できる値欄に戻す
            self._field_text.begin(field)
            self._refresh_field_text()
        else:
            field.selectAll()

    def cancel_input(self) -> None:
        """一時入力と、名前欄・入力欄で始めた選択操作を中断する。"""
        self.finish_numeric_edit(commit=False)
        self._finish_drag()
        self._field_drag.cancel()
        self._field_text.clear()

    def finish_numeric_edit(self, *, commit: bool) -> None:
        """明示入力だけを確定し、閉じた後で凍結した対象へ通知する。"""
        editor, self._numeric_editor = self._numeric_editor, None
        keys, self._numeric_keys = self._numeric_keys, ()
        index, self._numeric_row = self._numeric_row, -1
        if editor is None:
            return
        self._field_text.clear()
        self._draft_drag.set_fields({})
        source = self.rows[index]
        entered = editor.text().strip()
        modified = editor.isModified()
        selected = self.selected_keys()
        current = self.currentIndex().row()
        anchor = self._anchor
        editor.removeEventFilter(self)
        editor.hide()
        editor.deleteLater()
        # overlay終了でQtが隣の常時editorへ移すfocusは属性選択にしない
        self.select_keys(selected)
        self._anchor = anchor
        if 0 <= current < len(self.rows):
            self._set_current(current)
        if not commit or self._disposed or not modified:
            return
        # 演算には入力を始めた行の型・単位を使い、確定時のフォーカスには依存しない
        field = source.value_field
        if (
            "=" in entered
            and source.direct_numeric_input
            and field is not None
        ):
            request = parse_arithmetic(
                entered.replace(field.locale().decimalPoint(), "."),
                integer=isinstance(field, qt.QSpinBox),
            )
            if request is None:
                self.numeric_input_rejected.emit(
                    f"有効な演算式を入力してください。{entered}"
                )
            else:
                self.arithmetic_requested.emit(keys, source.key, *request)
            return
        try:
            value = float(entered)
            if not isfinite(value):
                raise ValueError("有限の数値を入力してください")
        except ValueError:
            self.numeric_input_rejected.emit(
                "有限の数値を入力してください: " + entered
            )
            return
        self.numeric_input_requested.emit(keys, value)

    def _add_target(
        self, widget: qt.QWidget, index: int, *, numeric: bool, editable: bool
    ) -> None:
        """属性選択と入力欄の文字選択を区別して監視する。"""
        self._targets[widget] = (index, numeric, editable)
        widget.installEventFilter(self)

    def _remember_palette(self, widget: qt.QWidget) -> None:
        """選択解除で元の表示へ戻すため、部品の配色を保持する。"""
        self._palettes.append(
            (
                widget,
                qt.QPalette(widget.palette()),
                widget.autoFillBackground(),
            )
        )

    def _remove_targets(self) -> None:
        """再構築前にイベント監視と選択の配色を解除する。"""
        self._field_drag.set_fields({})
        for target in self._targets:
            if qt.isValid(target):
                target.removeEventFilter(self)
                if isinstance(target, (qt.QSpinBox, qt.QDoubleSpinBox)):
                    target.lineEdit().removeEventFilter(self)
        self._targets.clear()
        for widget, palette, fill in self._palettes:
            if qt.isValid(widget):
                widget.setPalette(palette)
                widget.setAutoFillBackground(fill)
        self._palettes.clear()

    @contextmanager
    def _selection_update(self) -> Generator[None, None, None]:
        """Qtの選択通知を維持し、複合操作の最終状態だけを描画する。"""
        self._selection_update_depth += 1
        try:
            yield
        finally:
            self._selection_update_depth -= 1
            if (
                not self._selection_update_depth
                and self._selection_paint_pending
            ):
                self._selection_paint_pending = False
                self._paint_selection()

    def _paint_selection(self, *_args: object) -> None:
        """常時表示の属性名だけに選択状態を表示する。"""
        if self._selection_update_depth:
            self._selection_paint_pending = True
            return
        selected = set(self.selected_keys())
        for widget, original, fill in self._palettes:
            if not qt.isValid(widget):
                continue
            target = self._targets.get(widget)
            if target is None or target[0] >= len(self.rows):
                continue
            active = self.rows[target[0]].key in selected
            palette = qt.QPalette(original)
            if active:
                highlight = self.palette().color(
                    qt.QPalette.ColorRole.Highlight
                )
                text = self.palette().color(
                    qt.QPalette.ColorRole.HighlightedText
                )
                for role in (
                    qt.QPalette.ColorRole.Window,
                    qt.QPalette.ColorRole.Base,
                ):
                    palette.setColor(role, highlight)
                for role in (
                    qt.QPalette.ColorRole.WindowText,
                    qt.QPalette.ColorRole.Text,
                ):
                    palette.setColor(role, text)
            widget.setPalette(palette)
            widget.setAutoFillBackground(active or fill)
            widget.update()
        self.selection_changed.emit()

    def _set_current(self, index: int) -> None:
        """選択集合を維持して、操作中の属性だけを移動する。"""
        self.selectionModel().setCurrentIndex(
            self._row_model.index(index, 0),
            qt.QItemSelectionModel.SelectionFlag.NoUpdate,
        )

    def selectionCommand(
        self,
        index: qt.QModelIndex | qt.QtCore.QPersistentModelIndex,
        event: qt.QEvent | None = None,
    ) -> qt.QItemSelectionModel.SelectionFlag:
        """部品間の自動フォーカス移動だけでは属性選択を変更しない。"""
        if event is None or event.type() in (
            qt.QEvent.Type.FocusIn,
            qt.QEvent.Type.FocusOut,
        ):
            return qt.QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    def _select_pressed(
        self, index: int, event: qt.QtGui.QMouseEvent, *, editable: bool
    ) -> None:
        """修飾キーと入力領域に応じて属性の選択を更新する。"""
        self.finish_numeric_edit(commit=True)
        modifiers = event.modifiers()
        key = self.rows[index].key
        selected = self.selected_keys()
        if modifiers & qt.Qt.KeyboardModifier.ShiftModifier:
            anchor = self._anchor if self._anchor >= 0 else index
            start, end = sorted((anchor, index))
            keys = tuple(row.key for row in self.rows[start : end + 1])
            if modifiers & qt.Qt.KeyboardModifier.ControlModifier:
                keys = (*selected, *keys)
            self.select_keys(keys)
            self._anchor = anchor
        elif modifiers & qt.Qt.KeyboardModifier.ControlModifier:
            self.select_keys(
                tuple(item for item in selected if item != key)
                if key in selected
                else (*selected, key)
            )
            self._anchor = index
        elif key not in selected or (
            not editable and event.button() == qt.Qt.MouseButton.LeftButton
        ):
            self.select_keys((key,))
            self._anchor = index
        self._set_current(index)

    def _start_field_range(
        self, key: tuple[int, str], _origin: qt.QPoint
    ) -> None:
        """縦選択に決まったときだけ、拡張前の対象に対する下書きを取り消す。"""
        index, column = key
        row = self.rows[index]
        if column == "draft":
            # 文字欄とフォーカスを保ち、解放後に入力した文字だけを確定する
            assert self._numeric_editor is not None
            assert row.value_field is not None
            self._numeric_editor.setText(row.value_field.cleanText())
            self._numeric_editor.setModified(False)
            field: FieldSelectionTarget = self._numeric_editor
        else:
            if isinstance(row.widget, MayaAttributeRow):
                row.widget.discard_pending_input()
            target = row.input_field(column)
            assert target is not None
            field = target
        self._anchor = index
        self._field_column = column
        self._field_end = -1
        self._field_text.begin(field)

    def _extend_field_range(self, position: qt.QPoint) -> None:
        """列をまたいでも開始行を入力元に保ち、一時欄の次の入力先も揃える。"""
        self._select_to_position(self._anchor, position, from_field=True)

    def _clear_field_text(self) -> None:
        """名前欄などからの行選択に前回の文字選択を持ち越さない。"""
        if not self._field_drag.is_active and not self._draft_drag.is_active:
            self._field_text.clear()

    def _refresh_field_text(self, text: str = "") -> None:
        """同じ列を選び、加減算を入力中は同じ種類の数値だけに絞る。"""
        if self._field_text.source is None:
            return
        source = self._anchor
        additive = text.lstrip().startswith(("+=", "-="))
        fields: list[FieldSelectionTarget] = []
        for index in self.selectionModel().selectedRows():
            if index.row() == source or self.isRowHidden(index.row()):
                continue
            row = self.rows[index.row()]
            if additive and row.key[1] != self.rows[source].key[1]:
                continue
            field = row.input_field(self._field_column)
            if field is not None:
                fields.append(field)
        self._field_text.set_targets(fields)

    def _begin_drag(
        self, index: int, event: qt.QtGui.QMouseEvent, *, editable: bool
    ) -> None:
        """左押下の位置を保持し、文字選択と属性ドラッグを区別する。"""
        self._press_row = index
        self._press_position = event.globalPosition().toPoint()
        self._press_editable = editable
        self._dragging = False
        self._drag_base = (
            self.selected_keys()
            if event.modifiers() & qt.Qt.KeyboardModifier.ControlModifier
            else ()
        )

    def _finish_drag(self) -> None:
        """操作の中断時にも押下状態とアプリケーション監視を解放する。"""
        self._press_row = -1
        self._dragging = False
        application = qt.QApplication.instance()
        if application is not None:
            application.removeEventFilter(self)

    def _drag_move(self, event: qt.QtGui.QMouseEvent) -> bool:
        """名前欄のドラッグと値欄の縦ドラッグで範囲を選択する。"""
        if self._press_row < 0:
            return False
        if not event.buttons() & qt.Qt.MouseButton.LeftButton:
            self._finish_drag()
            return False
        position = event.globalPosition().toPoint()
        delta = position - self._press_position
        if not self._dragging:
            if delta.manhattanLength() < qt.QApplication.startDragDistance():
                return False
            if self._press_editable and abs(delta.y()) <= abs(delta.x()):
                return False
            self._dragging = True
            application = qt.QApplication.instance()
            if application is not None:
                application.installEventFilter(self)
        self._select_to_position(self._press_row, position, from_field=False)
        return True

    def _select_to_position(
        self, source: int, position: qt.QPoint, *, from_field: bool
    ) -> None:
        """属性名・入力欄に共通の行範囲を求め、表示中の行だけを選択する。"""
        local = self.viewport().mapFromGlobal(position)
        row_index = self.rowAt(local.y())
        if row_index < 0 and self.rows:
            row_index = 0 if local.y() < 0 else len(self.rows) - 1
        if row_index >= 0:
            if from_field:
                # 同じ行の中で動く間は、行選択も文字選択も作り直さない
                if self._field_end == row_index:
                    return
                self._field_end = row_index
            start, end = sorted((source, row_index))
            base = () if from_field else self._drag_base
            self.select_keys(
                (
                    *base,
                    *(r.key for r in self.rows[start : end + 1]),
                )
            )
            self._anchor = source
            self._set_current(source if from_field else row_index)
            if from_field:
                if self._numeric_editor is not None:
                    self._numeric_keys = self.selected_keys()
                self._refresh_field_text()
            if self._numeric_editor is None:
                self.scrollTo(self._row_model.index(row_index, 0))

    def _is_numeric_input(self, event: qt.QtGui.QKeyEvent) -> bool:
        """直接の数値文字と貼付けだけを一括入力の開始として扱う。"""
        if event.matches(qt.QKeySequence.StandardKey.Paste):
            return True
        if event.modifiers() & (
            qt.Qt.KeyboardModifier.ControlModifier
            | qt.Qt.KeyboardModifier.AltModifier
            | qt.Qt.KeyboardModifier.MetaModifier
        ):
            return False
        return bool(event.text()) and all(
            character in "0123456789+-.eE*/=" for character in event.text()
        )

    def _start_numeric_edit(
        self, index: int, event: qt.QtGui.QKeyEvent, *, from_field: bool
    ) -> bool:
        """元SpinBoxの制限や書込みを通さず、一括入力用の文字欄を開く。"""
        row = self.rows[index]
        is_input = self._is_numeric_input(event) or (
            row.direct_numeric_input
            and event.matches(qt.QtGui.QKeySequence.StandardKey.Paste)
        )
        if (
            len(self.selected_keys()) < 2 and not row.direct_numeric_input
        ) or not is_input:
            return False
        field = row.value_field
        if field is None or not field.isEnabled():
            return False
        # bindingごとのfindChildの型差を、入力欄の検索境界だけで閉じる
        find_child = cast(
            Callable[[type[qt.QLineEdit]], qt.QLineEdit | None],
            getattr(field, "findChild"),
        )
        source = find_child(qt.QLineEdit)
        if not isinstance(source, qt.QLineEdit):
            source = None
        cursor = source.cursorPosition() if source is not None else 0
        selection = source.selectionStart() if source is not None else -1
        selected_text = source.selectedText() if source is not None else ""
        draft = source.text() if source is not None else field.cleanText()
        self.finish_numeric_edit(commit=True)
        selected = self.selected_keys()
        self._numeric_keys = (
            (row.key,)
            if row.direct_numeric_input and row.key not in selected
            else selected
        )
        self._numeric_row = index
        editor = qt.QLineEdit(self.viewport())
        self._numeric_editor = editor
        editor.setObjectName("channel_batch_numeric_editor")
        editor.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.NoContextMenu)
        editor.setAlignment(field.alignment())
        cast(_FontEditor, editor).setFont(field.font())
        # 元の欄と同じ高さで文字を表示できるよう上下の余白を省く
        apply_standard_control_style(editor, height=field.height())
        editor.setText(draft)
        editor.setGeometry(
            qt.QRect(field.mapTo(self.viewport(), qt.QPoint()), field.size())
        )
        editor.installEventFilter(self)
        self._draft_drag.set_fields({(index, "draft"): editor})
        # 直接入力でフォーカスが一時欄に移る間も、他行の選択表示を保つ
        self._field_text.transfer(field, editor)
        editor.textEdited.connect(self._refresh_field_text)
        editor.show()
        editor.raise_()
        editor.setFocus()
        if (
            from_field
            and row.direct_numeric_input
            and len(self._numeric_keys) == 1
        ):
            # 値欄の直接編集だけは元の部分選択を維持し、一覧からは全体を置き換える
            editor.setCursorPosition(cursor)
            if selection >= 0:
                editor.setSelection(selection, len(selected_text))
        else:
            editor.selectAll()
        forwarded = qt.QtGui.QKeyEvent(
            qt.QEvent.Type.KeyPress,
            event.key(),
            event.modifiers(),
            event.text(),
            event.isAutoRepeat(),
            event.count(),
        )
        qt.QApplication.sendEvent(editor, forwarded)
        return True

    def eventFilter(self, object: qt.QObject, event: qt.QEvent) -> bool:
        """選択対象だけを仲介し、既存部品の通常操作を維持する。"""
        if self._disposed:
            return False
        watched = object
        kind = event.type()
        if watched is self._numeric_editor:
            if isinstance(event, qt.QtGui.QContextMenuEvent):
                # 行外に置いた一括入力欄から元の属性メニューへ通知する
                if 0 <= self._numeric_row < len(self.rows):
                    row = self.rows[self._numeric_row].widget
                    forwarded = qt.QtGui.QContextMenuEvent(
                        event.reason(),
                        row.mapFromGlobal(event.globalPos()),
                        event.globalPos(),
                        event.modifiers(),
                    )
                    qt.QApplication.sendEvent(row, forwarded)
                event.accept()
                return True
            if isinstance(event, qt.QtGui.QKeyEvent):
                if kind == qt.QEvent.Type.KeyPress:
                    if event.key() == qt.Qt.Key.Key_Escape:
                        self.finish_numeric_edit(commit=False)
                        return True
                    if event.key() in (
                        qt.Qt.Key.Key_Return,
                        qt.Qt.Key.Key_Enter,
                    ):
                        self._commit_numeric_key()
                        return True
                    if event.key() in (
                        qt.Qt.Key.Key_Tab,
                        qt.Qt.Key.Key_Backtab,
                    ) and not event.modifiers() & (
                        qt.Qt.KeyboardModifier.ControlModifier
                        | qt.Qt.KeyboardModifier.AltModifier
                        | qt.Qt.KeyboardModifier.MetaModifier
                    ):
                        self._commit_numeric_key(
                            forward=event.key() == qt.Qt.Key.Key_Tab
                            and not event.modifiers()
                            & qt.Qt.KeyboardModifier.ShiftModifier
                        )
                        return True
            elif kind == qt.QEvent.Type.FocusOut:
                self.finish_numeric_edit(commit=True)
            return False

        # ドラッグ開始後だけ領域外の移動と中断も追跡する
        if isinstance(event, qt.QtGui.QMouseEvent):
            if kind == qt.QEvent.Type.MouseMove and self._press_row >= 0:
                if self._drag_move(event):
                    return True
            if kind == qt.QEvent.Type.MouseButtonRelease:
                dragging = self._dragging
                self._finish_drag()
                if dragging:
                    return True
        if self._dragging and kind in (
            qt.QEvent.Type.ApplicationDeactivate,
            qt.QEvent.Type.WindowDeactivate,
            qt.QEvent.Type.UngrabMouse,
        ):
            self._finish_drag()
        target = self._targets.get(watched)
        if target is None and isinstance(watched, qt.QLineEdit):
            # Mayaで内部文字欄のラッパーが変わっても、数値欄の行と列を引ける
            parent = watched.parent()
            if isinstance(parent, (qt.QSpinBox, qt.QDoubleSpinBox)):
                target = self._targets.get(parent)
        if target is None:
            return False
        index, numeric, editable = target
        if not 0 <= index < len(self.rows):
            return False
        if isinstance(event, qt.QtGui.QMouseEvent):
            if kind == qt.QEvent.Type.MouseButtonPress and event.button() in (
                qt.Qt.MouseButton.LeftButton,
                qt.Qt.MouseButton.RightButton,
            ):
                if (
                    event.button() == qt.Qt.MouseButton.RightButton
                    and not self.rows[index].select_on_right_click
                ):
                    return True
                self._select_pressed(index, event, editable=editable)
                if event.button() == qt.Qt.MouseButton.LeftButton:
                    if not editable or event.modifiers() & (
                        qt.Qt.KeyboardModifier.ControlModifier
                        | qt.Qt.KeyboardModifier.ShiftModifier
                    ):
                        self._begin_drag(index, event, editable=editable)
                        self.setFocus()
                        return True
                    if not self.rows[index].direct_numeric_input:
                        self._begin_drag(index, event, editable=True)
        elif isinstance(event, qt.QtGui.QKeyEvent) and numeric:
            if kind == qt.QEvent.Type.ShortcutOverride and (
                self._is_numeric_input(event)
                or (
                    self.rows[index].direct_numeric_input
                    and event.matches(qt.QtGui.QKeySequence.StandardKey.Paste)
                )
            ):
                event.accept()
                return True
            if kind == qt.QEvent.Type.KeyPress:
                return self._start_numeric_edit(index, event, from_field=True)
        return False

    def keyPressEvent(self, event: qt.QtGui.QKeyEvent) -> None:
        """一覧にフォーカスがある場合も選択数値属性へ直接入力する。"""
        if event.key() == qt.Qt.Key.Key_Escape:
            self.cancel_input()
            event.accept()
            return
        index = self.currentIndex().row()
        if 0 <= index < len(self.rows) and self._start_numeric_edit(
            index, event, from_field=False
        ):
            event.accept()
            return
        super().keyPressEvent(event)

    def _scroll_changed(self, _value: int) -> None:
        """入力欄の移動前に一括入力を確定する。"""
        self.finish_numeric_edit(commit=True)

    def hideEvent(self, event: qt.QtGui.QHideEvent) -> None:
        """Windowが隠れた場合は未確定入力とドラッグを破棄する。"""
        self.cancel_input()
        super().hideEvent(event)

    def clear(self) -> None:
        """全属性と未確定入力を破棄する。"""
        self.set_rows((), preserve_selection=False)

    def dispose(self) -> None:
        """入力と監視を終了し、古い属性への遅延書込みを防ぐ。"""
        if self._disposed:
            return
        self._disposed = True
        self.cancel_input()
        self._remove_targets()
