# coding: utf-8
"""コントローラーとグループを表示し、登録単位で選択と展開状態を保つ。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import cast

from bd_util.ui import MiddleDragReorderTreeWidget, TreeReorderRequest, qt

from ._hierarchy import MoveConflict, MovePreview
from ._search import SearchTarget, matching_items
from ._tree_appearance import Appearance, TreeAppearance
from .editor import ControllerEntry, ControllerQuery, Editor, Group

__all__ = ["ControllerTree"]

_Entry = Group | ControllerEntry
_Rows = tuple[tuple[Group | None, _Entry], ...]
_EMPTY_MESSAGES: dict[SearchTarget, str] = {
    "all": "該当する項目がありません",
    "controller": "該当するコントローラーがありません",
    "group": "該当するグループがありません",
}


@dataclass(frozen=True)
class _ViewState:
    """通常表示に戻すための開閉状態、先頭行とその表示位置。"""

    collapsed: frozenset[Group] = frozenset()
    first: object | None = None
    top: int = 0
    scroll: int = 0


def _key(entry: _Entry) -> object:
    """同じ表示名の行も区別して改名・並び替えに追従する。"""
    return entry if isinstance(entry, Group) else entry.key


def _row_state(
    rows: _Rows,
) -> tuple[tuple[Group | None, object, str, bool], ...]:
    """確認中の改名や同名での作り直しを検出できるよう、名前と識別子を残す。"""
    return tuple(
        (
            parent,
            _key(entry),
            entry.name,
            isinstance(entry, Group) or entry.exists,
        )
        for parent, entry in rows
    )


class _Row(qt.QTreeWidgetItem):
    """表示名から逆引きせずに登録やグループを特定できる行。"""

    entry: _Entry
    color_info = ""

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
            row.setFirstColumnSpanned(True)
            font = row.font(0)
            font.setBold(True)
            row.setData(0, qt.Qt.ItemDataRole.FontRole, font)
        else:
            row.setTextAlignment(
                1,
                qt.Qt.AlignmentFlag.AlignRight
                | qt.Qt.AlignmentFlag.AlignVCenter,
            )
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
                self.update_tooltip()
            else:
                self.setSelected(False)
                self.setFlags(flags.NoItemFlags)
                self.update_appearance(Appearance(""))

    def update_appearance(self, view: Appearance) -> None:
        """名前の列に色見本を置き、右の列に本体の形状名を示す。"""
        if self.text(1) != view.label:
            self.setText(1, view.label)
            self.setToolTip(1, view.label)
        self.color_info = view.tooltip
        self.update_tooltip()
        self.setData(0, qt.Qt.ItemDataRole.DecorationRole, view.decoration())

    def update_tooltip(self) -> None:
        """列幅で省略された登録名も色の設定元と一緒に確認できるようにする。"""
        info = (
            self.color_info
            if not self.isDisabled()
            else "シーンにコントローラーがありません"
        )
        self.setToolTip(0, f"{self.entry.name}\n{info}".rstrip())


class ControllerTree(MiddleDragReorderTreeWidget):
    """登録ツリーの表示状態、移動要求とMayaからの選択通知を管理する。"""

    selection_requested = qt.Signal()
    # 空グループや右クリックでも編集対象は変わるため、Maya選択の要求と分ける
    targets_changed = qt.Signal(object)

    def __init__(self, parent: qt.QWidget) -> None:
        """グループのインライン編集と範囲選択を有効にする。"""
        super().__init__(parent)
        self.setColumnCount(2)
        self.setTextElideMode(qt.Qt.TextElideMode.ElideMiddle)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, qt.QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            1, qt.QHeaderView.ResizeMode.ResizeToContents
        )
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setAccessibleName("コントローラー")
        self.setAutoExpandDelay(600)
        self.setAutoExpandBlinkInterval(100)
        self.setAutoExpandBlinkCount(2)
        self.setExpandsOnDoubleClick(False)
        # F2は現在行に依存させず、右クリックと同じ選択条件で処理する
        self.setEditTriggers(qt.QAbstractItemView.EditTrigger.DoubleClicked)
        self.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        # Mayaが起動時に差し替えるスタイルから独立してアイコンを取得する
        self._icon = qt.QtWidgets.QCommonStyle().standardIcon(
            qt.QtWidgets.QStyle.StandardPixmap.SP_DirIcon
        )
        self._rows: dict[object, _Row] = {}
        self.appearance = TreeAppearance(self, self._apply_appearance)
        self._layout: tuple[tuple[Group | None, object], ...] = ()
        self._editor: Editor | None = None
        self._revision: object | None = None
        # 確定した選択を順序と直接選択の区別ごと保持し、検索表示からは独立させる
        self._selected: dict[object, bool] = {}
        self._modifiers: qt.Qt.KeyboardModifier | None = None
        self._maya_selection: tuple[object, ...] = ()
        self._namespace = ":"
        self._views: dict[str, _ViewState] = {}
        self._query = ""
        self._target: SearchTarget = "all"
        self._show_controllers = True
        self._matches: set[object] = set()
        self._new_group: Group | None = None
        # 登録方法や検索結果の案内をツリーの行やマウス操作の対象に含めない
        self._empty = qt.QLabel(self.viewport())
        self._empty.setObjectName("search_empty_message")
        self._empty.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._empty.setAttribute(
            qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        self._empty.setForegroundRole(qt.QPalette.ColorRole.PlaceholderText)
        self._update_controller_rows()
        self._selecting_for_menu = False
        self._changed_on_click = False
        self.itemSelectionChanged.connect(self._selection_changed)
        self.itemClicked.connect(self._clicked)
        self.itemDelegate().closeEditor.connect(self._end_group_edit)

    def resizeEvent(self, event: qt.QtGui.QResizeEvent) -> None:
        """名前の表示幅を確保し、登録や検索の案内を表示領域の中央に保つ。"""
        super().resizeEvent(event)
        # 長い形状名が一つ混ざっても、他の行の登録名を過度に省略しない
        width = self.fontMetrics().horizontalAdvance("DeformableCube") + 10
        self.header().setMaximumSectionSize(
            max(width, self.viewport().width() // 3)
        )
        self._empty.setGeometry(self.viewport().rect())

    @property
    def is_searching(self) -> bool:
        """空白以外の検索語で表示を絞り込んでいるか返す。"""
        return bool(self._query)

    def _view_state(self) -> _ViewState:
        """並びが変わっても先頭行を追跡できるよう、行番号に依存せず記録する。"""
        first = self.itemAt(qt.QPoint(0, 0))
        return _ViewState(
            collapsed=frozenset(
                key
                for key, row in self._rows.items()
                if isinstance(key, Group) and not row.isExpanded()
            ),
            first=_key(first.entry) if isinstance(first, _Row) else None,
            top=(
                self.visualItemRect(first).top()
                if isinstance(first, _Row)
                else 0
            ),
            scroll=self.verticalScrollBar().value(),
        )

    def _restore_position(self, view: _ViewState) -> None:
        """元の先頭行を優先し、行が消えた場合は以前のスクロール量に戻す。"""
        self.doItemsLayout()
        bar = self.verticalScrollBar()
        first = self._rows.get(view.first)
        if first is None or not self.visualItemRect(first).isValid():
            bar.setValue(view.scroll)
            return
        self.scrollToItem(first, qt.QAbstractItemView.ScrollHint.PositionAtTop)
        if (
            self.verticalScrollMode()
            == qt.QAbstractItemView.ScrollMode.ScrollPerPixel
        ):
            bar.setValue(bar.value() - view.top)

    def set_show_controllers(self, show: bool) -> None:
        """検索結果や編集対象を変えず、コントローラー行の表示を切り替える。"""
        if show == self._show_controllers:
            return
        self.cancel_reorder()
        view = self._view_state()
        blocked = self.blockSignals(True)
        try:
            self._show_controllers = show
            self._update_controller_rows()
            self._apply_selection()
            self._restore_position(view)
        finally:
            self.blockSignals(blocked)

    def _in_search(self, key: object) -> bool:
        """グループは祖先も含め、コントローラーは表示設定にかかわらず照合する。"""
        if not self.is_searching:
            return True
        if isinstance(key, Group):
            return not self._rows[key].isHidden()
        return key in self._matches

    def _update_controller_rows(self) -> None:
        """グループの開閉状態を保ち、表示設定と検索条件から行と空欄の案内を決める。"""
        for key, row in self._rows.items():
            if isinstance(key, Group):
                continue
            hidden = not self._show_controllers or not self._in_search(key)
            if row.isHidden() != hidden:
                row.setHidden(hidden)

        # 空グループも含めて登録がない場合だけ、操作の入口を案内する
        if not self._rows:
            self._empty.setText(
                "コントローラーを選択し、\n"
                "右クリックメニューから登録してください\n"
                "（Ctrl + R）"
            )
            self._empty.show()
        elif not self._show_controllers:
            self._empty.setText("表示するグループがありません")
            self._empty.setVisible(not self.has_groups())
        else:
            self._empty.setText(_EMPTY_MESSAGES[self._target])
            self._empty.setVisible(
                self.is_searching
                and not self._matches
                and self._new_group is None
            )

    def set_search(self, query: str, target: SearchTarget) -> None:
        """条件の変更では通常表示の記録を維持し、解除時だけ元の状態に戻す。"""
        query = query.strip()
        if query == self._query and (not query or target == self._target):
            return
        self.cancel_reorder()
        blocked = self.blockSignals(True)
        try:
            if not self.is_searching:
                self._views[self._namespace] = self._view_state()
            self._query, self._target = query, target
            if self.is_searching:
                self._filter_rows(restart=True)
                return

            # 検索中に増えたグループは、通常の新規作成と同じく展開する
            self._matches.clear()
            view = self._views.pop(self._namespace, _ViewState())
            for key, row in self._rows.items():
                if isinstance(key, Group):
                    row.setHidden(False)
                    row.setExpanded(key not in view.collapsed)
            self._update_controller_rows()
            self._selected = dict(self._available_selection())
            self._apply_selection()
            self._restore_position(view)
        finally:
            self.blockSignals(blocked)

    def _filter_rows(self, *, restart: bool) -> None:
        """一致行と祖先を表示し、条件が同じときは新しい一致への経路だけ開く。"""
        rows = (
            (parent, self._rows[key].entry) for parent, key in self._layout
        )
        matches = {
            _key(entry)
            for entry in matching_items(
                rows, self._query, target=self._target, include_missing=True
            )
        }
        visible = matches.copy()
        reveal = matches.copy() if restart else matches - self._matches
        self._matches = matches
        # 共通の親へ移した結果、初期名で一致しなくても名前の入力先を残す
        if self._new_group is not None:
            visible.add(self._new_group)
            reveal.add(self._new_group)

        # 子から親へ一度たどり、同じ祖先を一致行ごとに探し直さない
        for parent, key in reversed(self._layout):
            if parent is not None and key in visible:
                visible.add(parent)
                if key in reveal:
                    reveal.add(parent)
        for key, row in self._rows.items():
            if not isinstance(key, Group):
                continue
            hidden = key not in visible
            if row.isHidden() != hidden:
                row.setHidden(hidden)
            if key in reveal:
                row.setExpanded(True)

        self._update_controller_rows()
        self._apply_selection()
        if restart:
            self.verticalScrollBar().setValue(0)

    def mousePressEvent(self, event: qt.QtGui.QMouseEvent) -> None:
        """移動、登録先の右クリック、空白からのフォーカス取得を区別する。"""
        # 中ボタンの解放は基底クラスが追跡するため、選択用の状態を変更しない
        if event.button() == qt.Qt.MouseButton.MiddleButton:
            super().mousePressEvent(event)
            return
        self._changed_on_click = False
        self._selecting_for_menu = (
            event.button() == qt.Qt.MouseButton.RightButton
        )
        self._modifiers = event.modifiers()
        try:
            # 登録候補をMayaに残したまま、空白から最上位への登録を始められる
            if (
                event.button() == qt.Qt.MouseButton.LeftButton
                and not self._modifiers
                and not self.indexAt(event.position().toPoint()).isValid()
            ):
                self.setFocus(qt.Qt.FocusReason.MouseFocusReason)
                self._selected.clear()
                self._apply_selection()
                self.targets_changed.emit(None)
            super().mousePressEvent(event)
        finally:
            self._selecting_for_menu = False

    def mouseReleaseEvent(self, event: qt.QtGui.QMouseEvent) -> None:
        """選択済みの行を押した場合は、解放時の選択変更まで修飾キーを保つ。"""
        try:
            super().mouseReleaseEvent(event)
        finally:
            self._modifiers = None
            self._changed_on_click = False

    def keyPressEvent(self, event: qt.QtGui.QKeyEvent) -> None:
        """キーボードでの範囲選択と個別の追加・解除を区別する。"""
        self._modifiers = event.modifiers()
        try:
            super().keyPressEvent(event)
        finally:
            self._modifiers = None

    def _available_selection(self) -> Iterator[tuple[object, bool]]:
        """検索対象外と欠損だけを除き、表示設定で隠した行も編集対象に残す。"""
        for key, direct in self._selected.items():
            row = self._rows[key]
            if self._in_search(key) and not row.isDisabled():
                yield key, direct

    def _branches(
        self, keys: set[object], *, include_filtered: bool = False
    ) -> dict[object, bool]:
        """親から順にたどり、指定行とその配下の有効行を重複なく返す。"""
        # コントローラー1件の追加・解除には配下の探索も並べ替えも必要ない
        if len(keys) == 1:
            key = next(iter(keys))
            if not isinstance(key, Group):
                row = self._rows.get(key)
                if row is None or row.isDisabled():
                    return {}
                if not include_filtered and not self._in_search(key):
                    return {}
                return {key: True}
        result: dict[object, bool] = {}
        for parent, key in self._layout:
            if key in keys or parent in result:
                row = self._rows[key]
                if not row.isDisabled() and (
                    include_filtered or self._in_search(key)
                ):
                    result[key] = parent not in result
        return result

    def _apply_selection(self) -> None:
        """内部の選択順を保ち、ツリーに表示する行だけをQtで選択する。"""
        selection = qt.QtCore.QItemSelection()
        for key, _ in self._available_selection():
            if self._rows[key].isHidden():
                continue
            index = self.indexFromItem(self._rows[key])
            selection.select(index, index)
        blocked = self.blockSignals(True)
        try:
            flags = qt.QItemSelectionModel.SelectionFlag
            self.selectionModel().select(
                selection, flags.ClearAndSelect | flags.Current | flags.Rows
            )
        finally:
            self.blockSignals(blocked)

    def _selectable_roots(self) -> Iterator[object]:
        """全選択の起点になる、表示対象の最上位の有効行を返す。"""
        for parent, key in self._layout:
            if parent is None:
                row = self._rows[key]
                if not row.isHidden() and not row.isDisabled():
                    yield key

    def can_select_all(self) -> bool:
        """現在のフィルターで選択可能な行があるか返す。"""
        return next(self._selectable_roots(), None) is not None

    def selectAll(self) -> None:
        """開閉と表示位置を保ち、最上位と検索対象の子孫をツリー順に選択する。"""
        roots = set(self._selectable_roots())
        if not roots:
            return
        # 以前の部分選択や検索で隠れた選択を引き継がず、配下は自動選択にする
        self._selected = self._branches(roots)
        self._apply_selection()
        self.targets_changed.emit(None)
        if self.selected_controllers():
            self.selection_requested.emit()

    def _commit_search_selection(self) -> None:
        """選択や編集を確定した時点で、検索で隠れていた以前の選択を外す。"""
        if self.is_searching:
            self._selected = dict(self._available_selection())

    def _selection_changed(self) -> None:
        """Ctrl操作では変化した枝だけを更新し、他の枝で外した行を維持する。"""
        self._commit_search_selection()
        keys = {
            _key(row.entry)
            for row in self.selectedItems()
            if isinstance(row, _Row)
        }
        previous = self._selected.keys()
        added = keys - previous
        # Ctrlで別の枝を追加しても、表示設定で隠した個別選択は外さない
        removed = {
            key for key in previous - keys if not self._rows[key].isHidden()
        }
        if self._modifiers is None:
            # setSelectedによる追加・解除とsetCurrentItemによる選び直しを区別する
            toggle = not removed or (not added and len(keys) > 1)
        else:
            toggle = bool(
                self._modifiers & qt.Qt.KeyboardModifier.ControlModifier
            )
        if toggle:
            if removed:
                removed = set(self._branches(removed)).intersection(previous)
                for key in removed:
                    self._selected.pop(key, None)
            if added:
                for key, direct in self._branches(added).items():
                    self._selected.setdefault(key, direct)
        else:
            self._selected = self._branches(keys)
        # 範囲選択でQtの内部に残る非表示行も選択から外す
        if (
            self.is_searching
            or not self._show_controllers
            or keys != self._selected.keys()
        ):
            self._apply_selection()

        # 空グループの選択と、最後の有効な行を明示的に外す操作を区別する
        self._changed_on_click = True
        self.targets_changed.emit(None)
        if not self._selecting_for_menu:
            cleared = toggle and any(
                not isinstance(key, Group) for key in removed
            )
            if cleared or not self._selected or self.selected_controllers():
                self.selection_requested.emit()

    def _clicked(self, row: qt.QTreeWidgetItem, column: int) -> None:
        """選択変更を伴わない再クリックでも、選択対象をMayaへ反映する。"""
        if self._changed_on_click or row.isDisabled():
            return
        group = self.group_for(row)
        if group is not None and not self._modifiers:
            # 配下を全て外した親も再クリックで選び直せる
            self._selected = self._branches({group})
            self._apply_selection()
        else:
            # 1件だけが表示されている状態の再クリックも新しい選択として扱う
            self._commit_search_selection()
        self.targets_changed.emit(None)
        if self.selected_controllers():
            self.selection_requested.emit()

    def selection(self) -> tuple[Group | str, ...]:
        """登録解除と階層の整理には、表示対象の直接選択だけを返す。"""
        return tuple(
            key if isinstance(key, Group) else self._rows[key].entry.name
            for key, direct in self._available_selection()
            if direct and not self._rows[key].isHidden()
        )

    def selected_controllers(self) -> tuple[str, ...]:
        """自動選択も含む有効なコントローラーの短名を選択順に返す。"""
        return tuple(
            self._rows[key].entry.name
            for key, _ in self._available_selection()
            if not isinstance(key, Group)
        )

    def record_maya_selection(self) -> None:
        """自分で反映した選択の再通知でグループを開かないようにする。"""
        self._maya_selection = tuple(
            key
            for key, _ in self._available_selection()
            if not isinstance(key, Group)
        )

    def invalidate_maya_selection(self) -> None:
        """登録外の項目だけが増減した場合も、次の同期でMayaの選択を読み直す。"""
        self._maya_selection = ()

    def has_groups(self) -> bool:
        """開閉の対象となるグループが1つ以上あるか返す。"""
        return any(
            isinstance(key, Group) and not row.isHidden()
            for key, row in self._rows.items()
        )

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

    def can_drop_into(self, item: qt.QTreeWidgetItem) -> bool:
        """空のグループを含め、グループだけを移動先の親として扱う。"""
        return self.group_for(item) is not None

    def _move_arguments(
        self, request: TreeReorderRequest
    ) -> tuple[tuple[Group | str, ...], Group | None]:
        """ドラッグ開始時の行を、表示名で逆引きせずに移動APIの引数に変換する。"""
        parent = None
        if request.parent is not None:
            parent = self.group_for(request.parent)
            if parent is None:
                raise ValueError("移動先のグループがありません")
        items: list[Group | str] = []
        for row in request.items:
            if not isinstance(row, _Row) or row.isDisabled() or row.isHidden():
                raise ValueError("移動できない項目が含まれています")
            entry = row.entry
            items.append(entry if isinstance(entry, Group) else entry.name)
        return tuple(items), parent

    def can_reorder(self, request: TreeReorderRequest) -> bool:
        """同名グループの処理を選べる位置も含め、移動で構成が変わるか返す。"""
        editor = self._editor
        if editor is None or editor.namespace != self._namespace:
            return False
        try:
            items, parent = self._move_arguments(request)
            preview = editor.preview_move(
                *items, parent=parent, index=request.index
            )
        except (ValueError, RuntimeError):
            return False
        return preview.would_change

    def apply_reorder(
        self,
        request: TreeReorderRequest,
        choose: Callable[[MovePreview], MoveConflict | None],
    ) -> MoveConflict | None:
        """同名の解決に成功したときだけ処理方法を返し、通常移動や中止時はNoneを返す。"""
        editor = self._editor
        if editor is None or editor.namespace != self._namespace:
            self.cancel_reorder()
            return None
        items, parent = self._move_arguments(request)
        index = request.index

        # Mayaの通知やスクリプトによる変更がまだ表示に届いていない場合は中止する
        rows = editor.tree_rows()
        if not self._matches_rows(rows):
            raise ValueError(
                "ドラッグ中に登録内容が変わったため移動を中止しました"
            )

        # モーダル画面を開く前に、再構築で無効になるQtの行から情報を取り出す
        choice: MoveConflict | None = None
        preview = editor.preview_move(*items, parent=parent, index=index)
        if preview.has_conflicts:
            namespace = editor.namespace
            view = self._query, self._target, self._show_controllers
            before = _row_state(rows)
            choice = choose(preview)
            if not qt.isValid(self):
                return None
            if choice is None:
                self.cancel_reorder()
                return None
            if (
                editor is not self._editor
                or namespace != self._namespace
                or namespace != editor.namespace
                or view != (self._query, self._target, self._show_controllers)
                or before != _row_state(editor.tree_rows())
            ):
                raise ValueError(
                    "確認中に登録内容が変わったため移動を中止しました"
                )

        top = None
        if parent is not None and not self._rows[parent].isExpanded():
            top = self.visualItemRect(self._rows[parent]).top()
        editor.move_items(
            *items, parent=parent, index=index, conflict=choice or "error"
        )
        self.sync(editor, edited=True, merged=choice == "merge")

        if top is not None and parent is not None:
            # 移動先の名前で新たに一致した子があっても、閉じた親へのドロップを優先する
            target = self._rows[parent]
            target.setExpanded(False)
            rect = self.visualItemRect(target)
            if not rect.isValid():
                return choice

            # 元の行が親より上から消えても、展開矢印をカーソルの近くに残す
            delta = rect.top() - top
            if (
                self.verticalScrollMode()
                == qt.QAbstractItemView.ScrollMode.ScrollPerItem
            ):
                delta = round(delta / max(1, rect.height()))
            scroll = self.verticalScrollBar()
            scroll.setValue(scroll.value() + delta)
        return choice

    def _matches_rows(self, rows: _Rows) -> bool:
        """表示中の所属・順序・登録と、改名や欠損を反映した最新の行を照合する。"""
        if len(rows) != len(self._layout):
            return False
        for (parent, entry), (owner, key) in zip(rows, self._layout):
            if parent is not owner or _key(entry) is not key:
                return False
            row = self._rows[key]
            if row.entry != entry or row.text(0) != entry.name:
                return False
        return True

    def _rebuild(self, rows: _Rows, namespace: str) -> None:
        """構成が変わったときだけ再配置し、残る行の選択と展開を復元する。"""
        switched = self._namespace != namespace
        view = self._view_state()
        current = self.currentItem()
        current_key = (
            _key(current.entry) if isinstance(current, _Row) else None
        )
        # 検索結果での開閉やスクロールを通常表示の記録に持ち込まない
        if switched:
            if self.is_searching:
                view = _ViewState()
            else:
                self._views[self._namespace] = view
                view = self._views.pop(namespace, _ViewState())
        self._namespace = namespace
        self._new_group = None
        self.clear()
        self._rows.clear()

        # 親から順に取り付けた後、子を持つグループの開閉を反映する
        root = self.invisibleRootItem()
        for parent, entry in rows:
            owner = root if parent is None else self._rows[parent]
            self._rows[_key(entry)] = _Row.create(owner, entry, self._icon)
        for key, row in self._rows.items():
            if isinstance(key, Group):
                row.setExpanded(key not in view.collapsed)
        # 親の解除で自動選択の根拠を失った行は外し、Ctrlで外した行は戻さない
        if switched:
            self._selected.clear()
        else:
            retained = self._branches(
                {key for key, direct in self._selected.items() if direct},
                include_filtered=True,
            )
            self._selected = {
                key: direct
                for key, direct in self._selected.items()
                if key in retained
            }
        if self.is_searching:
            self._filter_rows(restart=switched)
        else:
            self._update_controller_rows()
            self._apply_selection()
        if not switched and current_key in self._rows:
            # 現在行を閉じた親に移したとき、Qtの自動スクロールによる展開を防ぐ
            auto_scroll = self.hasAutoScroll()
            self.setAutoScroll(False)
            try:
                self.setCurrentItem(
                    self._rows[current_key],
                    0,
                    qt.QItemSelectionModel.SelectionFlag.NoUpdate,
                )
            finally:
                self.setAutoScroll(auto_scroll)
        if switched and not self.is_searching:
            self._restore_position(view)
        else:
            self.verticalScrollBar().setValue(view.scroll)

    def _apply_appearance(self, key: object, view: Appearance) -> None:
        """行の選択と編集中のグループを維持したまま形状と色だけを反映する。"""
        row = self._rows.get(key)
        if row is None or row.isDisabled():
            return
        blocked = self.blockSignals(True)
        try:
            row.update_appearance(view)
        finally:
            self.blockSignals(blocked)

    def matches_hierarchy(self, query: ControllerQuery) -> bool:
        """表示中の階層が、今回照合したリグとその編集結果に対応するか返す。"""
        return query.revision is self._revision

    def sync(
        self,
        editor: Editor,
        *,
        edited: bool = False,
        merged: bool = False,
        selection_only: bool = False,
        follow_selection: bool = True,
    ) -> None:
        """階層と選択を同期し、この更新で照合した登録を形状欄にも渡す。"""
        self._editor = editor
        query = editor.controller_query()
        blocked = self.blockSignals(True)
        try:
            # Pythonから直接登録やグループの編集を行った場合も構成を先に反映する
            if not selection_only or not self.matches_hierarchy(query):
                self._sync_rows(editor, query, edited=edited, merged=merged)
                self._revision = query.revision

            # 同じ選択の再通知ではグループや部分選択を維持する
            active = query.selected_keys()
            # 接続元として取得した選択は記録だけにとどめ、次の通常選択から追従する
            if follow_selection and active and active != self._maya_selection:
                matched = tuple(key for key in active if self._in_search(key))
                if matched:
                    self._select_controllers(matched)
            self._maya_selection = active
        finally:
            self.blockSignals(blocked)
        self.targets_changed.emit(query)

    def _sync_rows(
        self,
        editor: Editor,
        query: ControllerQuery,
        *,
        edited: bool,
        merged: bool,
    ) -> None:
        """所属・名前・欠損と色見本の監視を更新し、統合先へ選択を引き継ぐ。"""
        rows = query.tree_rows()
        layout = tuple((parent, _key(entry)) for parent, entry in rows)
        rebuilt = self._namespace != editor.namespace or layout != self._layout
        if rebuilt:
            # 登録や移動が成立したときだけ、変更前後の表示範囲で選択を確定する
            if edited:
                self._commit_search_selection()
            # 統合で選択中の親が消えた枝だけ、最上位に残った選択行を直接選択にする
            if merged:
                for parent, key in layout:
                    if key in self._selected and parent not in self._selected:
                        self._selected[key] = True
            self._layout = layout
            self._rebuild(rows, editor.namespace)
            if edited:
                self._commit_search_selection()
        else:
            changed = False
            for _, entry in rows:
                row = self._rows[_key(entry)]
                if row.entry != entry or row.text(0) != entry.name:
                    changed = True
                    row.update_entry(entry)
                    if row.isDisabled() and not self.is_searching:
                        self._selected.pop(_key(entry), None)
            if changed and self.is_searching:
                self._filter_rows(restart=False)

        self.appearance.sync(
            query,
            (entry for _, entry in rows if isinstance(entry, ControllerEntry)),
            rebuilt=rebuilt,
        )

    def _select_controllers(self, keys: tuple[object, ...]) -> None:
        """Mayaの選択を取り込み、行を表示する場合だけ選択先まで移動する。"""
        self._selected = dict.fromkeys(keys, True)
        self._apply_selection()
        if not self._show_controllers:
            return
        for key in keys:
            row = self._rows[key]
            self._reveal(row)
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
        """新規グループを選択し、改名時は既存の部分選択を保つ。"""
        row = self._rows[group]
        if self.single_group() is not group:
            if self.is_searching and row.isHidden():
                self._new_group = group
                self._refilter_groups()
            self._selected = self._branches({group})
            self._apply_selection()
            self.targets_changed.emit(None)
        self._reveal(row)
        self.setCurrentItem(
            row, 0, qt.QItemSelectionModel.SelectionFlag.NoUpdate
        )
        self.scrollToItem(row)
        self.setFocus()
        self.editItem(row, 0)

    def _end_group_edit(self) -> None:
        """初期名のまま確定したときやEscでも、新規行の一時表示を終える。"""
        if self._new_group is not None:
            self.group_renamed()

    def group_renamed(self) -> None:
        """グループ名を確定し、祖先名も含めて表示と選択を判定し直す。"""
        self._new_group = None
        if self.is_searching:
            self._commit_search_selection()
            self._refilter_groups()
            self._commit_search_selection()
            self.targets_changed.emit(None)

    def _refilter_groups(self) -> None:
        """名前入力に伴う表示変更をツリーからの選択操作として扱わない。"""
        blocked = self.blockSignals(True)
        try:
            self._filter_rows(restart=False)
        finally:
            self.blockSignals(blocked)

    def reset_scene(self) -> None:
        """前のシーンのグループ参照や選択状態を解放する。"""
        self.cancel_reorder()
        self.appearance.clear()
        self._editor = None
        self._revision = None
        self._namespace = ":"
        self._views.clear()
        self._matches.clear()
        self._new_group = None
        self._query = ""
        self._selected.clear()
        self._maya_selection = ()
        self._rows.clear()
        self._layout = ()
        blocked = self.blockSignals(True)
        try:
            self.clear()
            self._update_controller_rows()
        finally:
            self.blockSignals(blocked)
