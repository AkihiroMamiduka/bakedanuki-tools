# coding: utf-8
"""リグごとにコントローラーを整理し、シェイプを編集するウィンドウ。"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from enum import Enum
from functools import partial
from typing import Literal, cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    MayaAttributeEdit,
    MayaCallbackRegistry,
    MayaDockableWindow,
    MayaFloatPlugsBinding,
    MayaIntPlugsBinding,
    MayaUiStateTracker,
    ToolMenuBar,
    add_selection_highlighting_menu,
    create_ui_state_manager,
    create_unfocused_wheel_settings,
    maya_standard_control_height,
    register_open_tool,
    unregister_open_tool,
)
from bd_util.ui import (
    STANDARD_ATTRIBUTE_EDITOR_WIDTH,
    FloatStepProfile,
    GroupBox,
    HorizontalSeparator,
    TreeReorderRequest,
    UnfocusedWheelMenu,
    ValueDragMode,
    add_menu_section,
    apply_standard_control_style,
    confirm_items_near,
    qt,
)

from .._dev.reopen_targets import CTRL_SHP_EDITOR_REOPEN
from .._shared.ctrl_shp_icons import icon_updates
from ._deform_check import DeformableCheck
from ._deform_panel import DeformPanel
from ._focus_tab import FocusTab
from ._hierarchy import MoveConflict, MovePreview
from ._preferences import (
    PREFERENCES_SETTINGS_PATH,
    read_preference,
    save_preference,
)
from ._search import SearchTarget
from ._shape_attributes import ArithmeticEdit, GroupReset, ShapeAttributes
from ._shape_combo import ShapeComboBox, ShapeIcons, editable_main
from .controller_tree import ControllerTree
from .editor import ControllerQuery, Editor, Group
from .move_dialog import choose_move_conflict, save_move_conflict

__all__ = ["CtrlShpEditorWindow"]

INITIAL_WIDTH = 640
INITIAL_HEIGHT = 480
# 最長の検索対象名と矢印領域のほかに確保する余白（論理px）
_SEARCH_TARGET_EXTRA_WIDTH = 4
_SEARCH_TARGETS: tuple[tuple[SearchTarget, str], ...] = (
    ("all", "全て"),
    ("controller", "コントローラー"),
    ("group", "グループ"),
)


class _TreeCommand(Enum):
    """表示順とキー割り当てを右クリックメニューとツリーで共有する。"""

    REGISTER = "コントローラー", "登録", "Ctrl+R"
    UNREGISTER = "コントローラー", "解除", "Ctrl+Shift+R"
    GROUP = "グループ", "作成", "Ctrl+G"
    UNGROUP = "グループ", "解除", "Ctrl+Shift+G"
    RENAME = "グループ", "名前の変更", "F2"
    CREATE_CHILD = "空グループ", "子に作成", "Ctrl+Alt+G"
    REMOVE_EMPTY = "空グループ", "全ての空グループを削除", ""
    SELECT_ALL = "選択", "全て選択する", "Ctrl+A"
    EXPAND = "展開", "全て展開", "Ctrl+E"
    COLLAPSE = "展開", "全て折りたたむ", "Ctrl+Shift+E"

    def __init__(self, section: str, label: str, shortcut: str) -> None:
        """Qtのキー表現に揃え、修飾キーも含めて一致を判定できるようにする。"""
        self.section = section
        self.label = label
        self.shortcut = qt.QKeySequence(shortcut)


_TREE_SHORTCUTS = {
    command.shortcut: command
    for command in _TreeCommand
    if not command.shortcut.isEmpty()
}


class _NamespaceCombo(qt.QComboBox):
    """候補を開く直前に空のネームスペースの追加・削除も反映する。"""

    opening = qt.Signal()

    def showPopup(self) -> None:
        """最新の候補を表示する。"""
        self.opening.emit()
        super().showPopup()


@dataclass(frozen=True, slots=True)
class _StepLadder:
    """同じ表示単位の対象行に、操作元の単位換算と代表の開始値を使う。"""

    source: MayaFloatPlugsBinding | MayaIntPlugsBinding
    initial: int | float

    def public_deltas(
        self, names: tuple[str, ...], deltas: tuple[int | float, ...]
    ) -> dict[str, int | float]:
        """各行の表示上の累積増減量を、シェイプの公開単位に戻す。"""
        pairs = zip(names, deltas, strict=True)
        if isinstance(self.source, MayaFloatPlugsBinding):
            unit = self.source.view_model.presentation
            return {name: unit.from_display(delta) for name, delta in pairs}
        return dict(pairs)

    def applied_delta(self) -> int | float:
        """範囲制限やロックを反映した代表の実値から表示する増減量を求める。"""
        delta = self.source.view_model.value.value - self.initial
        if isinstance(self.source, MayaFloatPlugsBinding):
            return self.source.view_model.presentation.to_display(delta)
        return delta


_DragAmount = int | float | bool | None | tuple[int | float, ...]


@contextmanager
def _combined_edit(
    panel: ShapeAttributes, mixed: bool
) -> Generator[None, None, None]:
    """本体と親jointの両方を編集する操作だけを一度のUndoにまとめる。"""
    if not mixed:
        yield
        return
    session = panel.slider_edit
    session.begin()
    try:
        with session.write():
            yield
    finally:
        session.finish()


@dataclass(frozen=True, slots=True)
class _ValueDragEdit:
    """ドラッグ中の表示更新と確定に使う対象を押下時に固定する。"""

    panel: ShapeAttributes
    controllers: tuple[str, ...]
    attributes: tuple[str, ...]
    refresh_names: tuple[str, ...]
    edits: tuple[ctrl_shp.ValueDragEdit | ctrl_shp.ValueScaleEdit, ...]
    increments: dict[str, int | float] | None
    step_ladder: _StepLadder | None

    def preview(self, value: _DragAmount) -> None:
        """共通部品の通知を、押下時に固定したシェイプと属性へ仮反映する。"""
        for edit in self.edits:
            if isinstance(edit, ctrl_shp.ValueScaleEdit):
                assert isinstance(value, float)
                edit.preview(value)
            elif isinstance(value, tuple):
                assert self.step_ladder is not None
                edit.preview_deltas(
                    self.step_ladder.public_deltas(self.attributes, value)
                )
            elif value is None or isinstance(value, bool):
                edit.preview_bool(value)
            else:
                assert isinstance(value, int)
                edit.preview_steps(value, increments=self.increments)


def _show_icon_editor() -> None:
    """開発メニューから起動するときにだけアイコン撮影ツールを読み込む。"""
    from .. import bd_ctrl_shp_icon_editor

    try:
        bd_ctrl_shp_icon_editor.show()
    except (RuntimeError, ValueError) as error:
        om.MGlobal.displayWarning(f"[bdCtrlShpIconEditor] {error}")


class CtrlShpEditorWindow(MayaDockableWindow):
    """現在のリグのコントローラーを登録・選択し、形状を変更する。"""

    def __init__(self, parent: qt.QWidget | None = None) -> None:
        """編集状態、操作部品、Maya通知をまとめて更新するタイマーを用意する。"""
        super().__init__(parent)
        self.setWindowTitle("bdCtrlShpEditor")
        self.resize(INITIAL_WIDTH, INITIAL_HEIGHT)
        self.editor = Editor()
        self._namespaces: tuple[str, ...] = ()
        self._tree_pending = False
        self._selection_pending = False
        self._picked_selection = False
        self._shape_pending = False
        self._last_selection: tuple[str, ...] | None = None
        self._category_source: tuple[str, tuple[str, ...], int] | None = None
        self._reopen_token = object()

        # リグをまたいで使う操作設定はウィンドウ上部にまとめる
        self.menu_bar = ToolMenuBar(self)
        self.settings_menu = qt.QMenu("設定", self.menu_bar)
        self.menu_bar.addMenu(self.settings_menu)
        self.wheel_menu = UnfocusedWheelMenu(
            self.settings_menu,
            create_unfocused_wheel_settings(
                PREFERENCES_SETTINGS_PATH, parent=self
            ),
        )

        self.menu_bar.add_development_action(
            "bdCtrlShpIconEditor", _show_icon_editor
        )

        # リグの切替はフィルターの外に置き、単行の入力欄は共通の高さに揃える
        self.namespace_combo = _NamespaceCombo(self)
        left = qt.QWidget(self)
        self.filter_group = GroupBox("フィルター", left)
        self.search_target_combo = qt.QComboBox(self.filter_group)
        self.search_edit = qt.QLineEdit(self.filter_group)
        self.tabs = qt.QTabWidget(self)
        self.tabs.setFixedWidth(STANDARD_ATTRIBUTE_EDITOR_WIDTH)
        # 未選択で設定パネルを隠してもリストの幅を変えない
        policy = self.tabs.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.tabs.setSizePolicy(policy)
        shape_tab = qt.QWidget()
        draw_tab = qt.QWidget()
        color_tab = qt.QWidget()
        deform_tab = qt.QWidget()
        self.tabs.addTab(shape_tab, "形状")
        self.tabs.addTab(draw_tab, "描画")
        display_index = self.tabs.addTab(color_tab, "表示")
        self.tabs.setTabToolTip(display_index, "描画オーバーライド")
        self._deform_index = self.tabs.addTab(deform_tab, "変形")
        self._return_tab = 0
        self.shape_combo = ShapeComboBox(shape_tab)
        self.shape_icons = ShapeIcons(shape_tab)
        self.deformable_check = DeformableCheck(deform_tab)
        self.deform_panel = DeformPanel(
            deform_tab, partial(self._can_edit_inputs, self._deform_index)
        )
        self.focus_tab = FocusTab(
            self.tabs,
            lambda: self._can_edit_inputs(self._focus_index),
            partial(self._can_negate, role="focus"),
            self._sync_shape,
            self._schedule_shape,
        )
        self._focus_index = self.tabs.addTab(self.focus_tab, "フォーカス")
        # 本体の3タブでStepを共有し、同名のフォーカス属性は分ける
        steps = FloatStepProfile(self)
        self.shape_attributes = ShapeAttributes(
            shape_tab,
            "shape",
            steps,
            self._can_negate,
            header=self.shape_icons,
        )
        self.draw_attributes = ShapeAttributes(
            draw_tab, "draw", steps, self._can_negate
        )
        self.color_attributes = ShapeAttributes(
            color_tab, "color", steps, self._can_negate
        )
        self._body_panels = (
            self.shape_attributes,
            self.draw_attributes,
            self.color_attributes,
        )
        self._panels = (*self._body_panels, self.focus_tab.attributes)
        self._slider_warning = ""
        self._value_drag: _ValueDragEdit | None = None
        controls = (
            self.namespace_combo,
            self.search_target_combo,
            self.search_edit,
            self.shape_combo,
        )
        height = max(maya_standard_control_height(w) for w in controls)
        for control in controls:
            apply_standard_control_style(control, height=height)
        self.show_controllers_check = qt.QCheckBox(
            "コントローラーをリストに表示する", self.filter_group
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
        self.controller_tree = ControllerTree(left)
        self.controller_tree.set_show_controllers(show)
        namespace_row = qt.QHBoxLayout()
        namespace_row.addWidget(qt.QLabel("ネームスペース", self))
        namespace_row.addWidget(self.namespace_combo, 1)
        filters = qt.QVBoxLayout(self.filter_group)
        filters.setContentsMargins(6, 4, 6, 4)
        filters.setSpacing(4)
        filters.addLayout(self._search_row())
        filters.addWidget(self.show_controllers_check)
        left_layout = qt.QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(5)
        left_layout.addWidget(self.filter_group)
        left_layout.addWidget(self.controller_tree, 1)

        # 形状タイプだけを上部に固定し、一覧と属性は同じ領域でスクロールする
        shape_row = qt.QHBoxLayout()
        shape_row.addWidget(qt.QLabel("形状タイプ", shape_tab))
        shape_row.addWidget(self.shape_combo, 1)
        shape_layout = qt.QVBoxLayout(shape_tab)
        shape_layout.setContentsMargins(6, 6, 6, 6)
        shape_layout.addLayout(shape_row)
        shape_layout.addWidget(self.shape_attributes, 1)
        shape_layout.setAlignment(qt.Qt.AlignmentFlag.AlignTop)
        for tab, panel in (
            (draw_tab, self.draw_attributes),
            (color_tab, self.color_attributes),
        ):
            tab_layout = qt.QVBoxLayout(tab)
            tab_layout.setContentsMargins(6, 6, 6, 6)
            tab_layout.addWidget(panel)
        deform_layout = qt.QVBoxLayout(deform_tab)
        deform_layout.setContentsMargins(6, 6, 6, 6)
        deform_layout.addWidget(self.deformable_check)
        deform_layout.addWidget(HorizontalSeparator(deform_tab))
        scroll = qt.QScrollArea(deform_tab)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(qt.QFrame.Shape.NoFrame)
        scroll.setSizePolicy(
            qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Ignored
        )
        scroll.setWidget(self.deform_panel)
        deform_layout.addWidget(scroll, 1)

        # 左側の最小幅はフィルターとツリーに任せ、残りの幅を全て使う
        content = qt.QHBoxLayout()
        content.addWidget(left, 1)
        content.addWidget(self.tabs)
        layout = qt.QVBoxLayout(self)
        layout.setMenuBar(self.menu_bar)
        layout.setSpacing(5)
        layout.addLayout(namespace_row)
        layout.addLayout(content, 1)

        # Qtからの明示操作とMayaからの表示更新を分ける
        self.wheel_menu.enabled_changed.connect(self._apply_wheel_editing)
        self._apply_wheel_editing(self.wheel_menu.settings.enabled)
        for panel in self._panels:
            panel.edit_requested.connect(
                partial(self._apply_attributes, panel)
            )
            panel.slider_edit.finished.connect(self._clear_slider_warning)
            drag = panel.value_drag
            drag.started.connect(partial(self._begin_value_drag, panel))
            drag.steps_changed.connect(self._preview_value_drag)
            drag.deltas_changed.connect(self._preview_value_drag)
            drag.bool_changed.connect(self._preview_value_drag)
            drag.factor_changed.connect(self._preview_value_drag)
            drag.finished.connect(partial(self._end_value_drag, panel, True))
            drag.cancelled.connect(partial(self._end_value_drag, panel, False))
        self.tabs.currentChanged.connect(self._sync_shape)
        # 独自のメニューを持たない操作欄と余白の右クリックだけを受け取る
        self.tabs.setContextMenuPolicy(
            qt.Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.tabs.customContextMenuRequested.connect(self._show_view_menu)
        self.shape_combo.activated.connect(self._apply_shape)
        self.shape_combo.choices_synced.connect(self.shape_icons.sync)
        self.shape_icons.activated.connect(self._apply_shape)
        self.deformable_check.clicked.connect(self._apply_deformable)
        self.namespace_combo.opening.connect(self.refresh)
        self.namespace_combo.currentIndexChanged.connect(
            self._switch_namespace
        )
        self.search_edit.textChanged.connect(self._filter_tree)
        self.search_target_combo.currentIndexChanged.connect(
            self._target_changed
        )
        self.show_controllers_check.toggled.connect(
            self._controller_visibility_changed
        )
        self.controller_tree.selection_requested.connect(self._select)
        self.controller_tree.targets_changed.connect(self._sync_targets)
        self.controller_tree.appearance.protection_changed.connect(
            self._schedule_shape
        )
        self.controller_tree.reorder_requested.connect(self._reorder)
        self.controller_tree.itemChanged.connect(self._name_changed)
        self.controller_tree.customContextMenuRequested.connect(
            self._show_context_menu
        )
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._flush_updates)
        self.dock_closed.connect(self._shutdown)
        self.dock_about_to_dispose.connect(self._shutdown)
        self._callbacks = MayaCallbackRegistry(self)
        icon_updates.changed.connect(self.refresh_icon)
        try:
            self._watch_scene()
            self.refresh()
            # コントローラーの登録とは独立して、属性編集の個人設定を復元する
            self.ui_state = create_ui_state_manager(PREFERENCES_SETTINGS_PATH)
            for panel in self._panels:
                panel.register_settings(self.ui_state)
            self.ui_state.register_float_step_profile("attribute_steps", steps)
            self.ui_state.register_float_step_profile(
                "focus_steps", self.focus_tab.attributes.step_profile
            )
            self.ui_state.register_combo_box(
                "focus_fit_mode", self.focus_tab.fit_combo
            )
            self.ui_state.register_checkable_action(
                "shape_icons_expanded", self.shape_icons.toggle_action
            )
            self.ui_state.register_checkable_action(
                "shape_icons_by_category", self.shape_icons.category_action
            )
            self.ui_state.register_checkable_action(
                "focus_deform_expanded",
                self.focus_tab.deform_group.toggle_action,
            )
            self.ui_state_tracker = MayaUiStateTracker.for_dockable(
                self.ui_state, self
            )
            # retain=Falseのため、通常の閉じ操作でも保存直後に監視を解除する
            self.dock_closed.connect(self.ui_state_tracker.dispose)
        except Exception:
            self._shutdown()
            raise

    def refresh_icon(self, name: ctrl_shp.ShapeName, image: qt.QImage) -> None:
        """シーンの再照会や選択の同期を行わず、指定形状の表示だけを差し替える。"""
        if self.is_disposed:
            return
        self.shape_icons.refresh_icon(name, image)
        self.controller_tree.appearance.refresh_icon(name, image)

    def _apply_wheel_editing(self, enabled: bool) -> None:
        """形状タイプと未表示のタブを含む全パネルに実効値を渡す。"""
        self.shape_combo.set_wheel_editing_without_focus(enabled)
        self.deform_panel.set_wheel_editing_without_focus(enabled)
        self.focus_tab.fit_combo.set_wheel_editing_without_focus(enabled)
        self.focus_tab.deform_panel.set_wheel_editing_without_focus(enabled)
        for panel in self._panels:
            panel.set_wheel_editing_without_focus(enabled)

    def _search_row(self) -> qt.QHBoxLayout:
        """前回の検索対象を復元し、ツリー幅に合わせて入力欄を伸縮させる。"""
        combo = self.search_target_combo
        combo.setAccessibleName("検索対象")
        saved = read_preference("search_target", "all")
        for target, label in _SEARCH_TARGETS:
            combo.addItem(label, target)
            if saved == target:
                combo.setCurrentIndex(combo.count() - 1)
        # 使用中のスタイルから矢印と枠の幅を取得し、最長の候補が収まる幅にする
        combo.ensurePolished()
        option = qt.QtWidgets.QStyleOptionComboBox()
        combo.initStyleOption(option)
        style = qt.QtWidgets.QStyle
        field = combo.style().subControlRect(
            style.ComplexControl.CC_ComboBox,
            option,
            style.SubControl.SC_ComboBoxEditField,
            combo,
        )
        text_width = max(
            combo.fontMetrics().horizontalAdvance(label)
            for _, label in _SEARCH_TARGETS
        )
        frame_width = combo.width() - field.width()
        combo.setFixedWidth(
            text_width + frame_width + _SEARCH_TARGET_EXTRA_WIDTH
        )
        self.search_edit.setAccessibleName("コントローラーとグループの検索")
        self.search_edit.setPlaceholderText("検索 (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setToolTip(
            "空白で区切ったすべての語を含む名前を検索します。Escで解除します"
        )
        layout = qt.QHBoxLayout()
        layout.setSpacing(4)
        layout.addWidget(combo)
        layout.addWidget(self.search_edit, 1)

        # このウィンドウの操作中だけ検索キーを受け取り、Maya全体には登録しない
        for widget in (
            self,
            self.namespace_combo,
            combo,
            self.search_edit,
            self.show_controllers_check,
            self.controller_tree,
            self.tabs,
            self.shape_combo,
            self.deformable_check,
            self.focus_tab.check,
            self.focus_tab.show_check,
            self.focus_tab.fit_combo,
            self.focus_tab.fit_button,
            self.focus_tab.order_button,
            self.focus_tab.deformable_check,
        ):
            widget.installEventFilter(self)
        return layout

    def eventFilter(self, watched: qt.QObject, event: qt.QEvent) -> bool:
        """ツリーの操作キーと、ウィンドウ共通の検索キーを処理する。"""
        if isinstance(event, qt.QtGui.QKeyEvent) and event.type() in (
            qt.QEvent.Type.ShortcutOverride,
            qt.QEvent.Type.KeyPress,
        ):
            if watched is self.controller_tree:
                command = _TREE_SHORTCUTS.get(
                    qt.QKeySequence(event.keyCombination())
                )
                if command is not None:
                    return self._tree_shortcut(event, command)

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

    def _tree_shortcut(
        self, event: qt.QtGui.QKeyEvent, command: _TreeCommand
    ) -> bool:
        """ツリーにフォーカスがある間だけ、押下ごとに1回実行する。"""
        tree = self.controller_tree
        if (
            not tree.hasFocus()
            or tree.state() == qt.QAbstractItemView.State.EditingState
        ):
            # インライン編集欄が使わなかったキーでツリーを操作しない
            event.ignore()
            return True

        # 無効な操作もMayaの同名キーやQt標準の全選択に渡さない
        event.accept()
        if event.type() != qt.QEvent.Type.KeyPress or event.isAutoRepeat():
            return True
        callback = self._tree_callback(command, tree.selection())
        if callback is not None:
            callback()
        return True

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
            self._flush_updates()
        target = _SEARCH_TARGETS[self.search_target_combo.currentIndex()][0]
        self.controller_tree.set_search(self.search_edit.text(), target)
        self._sync_shape()

    def _controller_visibility_changed(self, show: bool) -> None:
        """直前のMaya選択を反映してから、リストでの表示だけを切り替える。"""
        if self._selection_pending:
            self._flush_updates()
        self.controller_tree.set_show_controllers(show)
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
        """選択や登録先の変更、シェイプの親子関係、シーンの切替を監視する。"""
        self._callbacks.register(
            om.MEventMessage.addEventCallback(
                "SelectionChanged", self._maya_selected
            )
        )
        for event in ("Undo", "Redo"):
            self._callbacks.register(
                om.MEventMessage.addEventCallback(event, self._history_changed)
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
        # ノード生成を伴わない付け替えやインスタンスの増減も受け取る
        for name in ("addChildAddedCallback", "addChildRemovedCallback"):
            register = cast(
                Callable[[Callable[..., None]], int],
                getattr(om.MDagMessage, name),
            )
            self._callbacks.register(register(self._child_changed))
        for message in (
            om.MSceneMessage.kBeforeSave,
            om.MSceneMessage.kBeforeExport,
        ):
            self._callbacks.register(
                om.MSceneMessage.addCallback(message, self._cancel_value_drag)
            )
        for message in (
            om.MSceneMessage.kAfterNew,
            om.MSceneMessage.kAfterOpen,
        ):
            self._callbacks.register(
                om.MSceneMessage.addCallback(message, self._scene_changed)
            )

    def _child_changed(
        self, child: om.MDagPath, parent: om.MDagPath, *_args: object
    ) -> None:
        """管理対象の子が増減したら、操作完了後に形状だけを再照会する。"""
        if self.is_disposed:
            return
        # 作成途中の名前や親パスは未確定のため、ここでは型だけを判定する
        node = child.node()
        if not node.hasFn(om.MFn.kShape):
            return
        node_type = om.MFnDependencyNode(node).typeName
        definition = ctrl_shp.definition_for_node_type(
            node_type, include_focus=True
        )
        if definition is not None:
            self.controller_tree.appearance.child_changed(parent)
            self._schedule_shape()
        elif self.tabs.currentIndex() == self._focus_index:
            # 管理外のシェイプの増減でも先頭位置が変わることがある
            self._schedule_shape()

    def _schedule_shape(self) -> None:
        """シェイプや追加属性の構成変更をまとめ、削除可否を再確認する。"""
        if self.is_disposed:
            return
        self._shape_pending = True
        if not self._timer.isActive():
            self._timer.start(0)

    def _maya_selected(self, *_args: object) -> None:
        """同じ操作中の選択通知をまとめ、確定した選択との照合を予約する。"""
        if self.is_disposed:
            return
        self._picked_selection = (
            self.deform_panel.is_picking
            or self.focus_tab.deform_panel.is_picking
        )
        if self._picked_selection:
            # 取得側のタイマーが確定するまで編集対象の同期を保留する
            self._selection_pending = False
            return
        self._selection_pending = True
        if not self._timer.isActive():
            self._timer.start(0)

    @staticmethod
    def _scene_selection() -> tuple[str, ...]:
        """登録外の追加も区別できるよう、Mayaの選択全体を順序付きで取得する。"""
        return tuple(om.MGlobal.getActiveSelectionList().getSelectionStrings())

    def _scene_changed(self, *_args: object) -> None:
        """新しいシーンには以前の登録を持ち込まない。"""
        self._selection_pending = False
        self._picked_selection = False
        self.deform_panel.clear()
        self.focus_tab.clear()
        self._last_selection = None
        for panel in self._body_panels:
            panel.clear_selection()
        self.editor = Editor()
        self.controller_tree.reset_scene()
        self.search_edit.clear()
        self._schedule()

    def _renamed(self, *_args: object) -> None:
        """同じ操作中に削除されても改名後の名前を表示できるようにする。"""
        self.editor.refresh_names()
        self._schedule()

    def _history_changed(self, *_args: object) -> None:
        """Undo／Redo後は同じ形状でも、その形状を含むカテゴリへ戻す。"""
        self._category_source = None
        self._schedule()

    def _schedule(self, *_args: object) -> None:
        """改名やUndoなどの構成変更では、選択だけの更新より全体更新を優先する。"""
        if self.is_disposed:
            return
        self._tree_pending = True
        if not self._timer.isActive():
            self._timer.start(0)

    def _flush_updates(self) -> None:
        """同じ操作で届いた通知をまとめ、必要な範囲だけを更新する。"""
        if self._tree_pending:
            self.refresh()
        elif self._selection_pending:
            self._refresh_tree(selection_only=True)
        elif self._shape_pending:
            self._sync_shape()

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
        self._refresh_tree(edited=edited, selection_only=False)

    def _refresh_tree(
        self, *, selection_only: bool, edited: bool = False
    ) -> None:
        """手動更新や構成変更では全行を照合し、選択通知だけなら対象を絞る。"""
        if self.is_disposed:
            return
        self._timer.stop()
        self._tree_pending = False
        self._update_namespaces()
        # Undoやツリー操作に伴う同じ選択の再通知で表示位置や部分選択を変えない
        if self._selection_pending or self._last_selection is None:
            self._selection_pending = False
            selection = self._scene_selection()
            if selection != self._last_selection:
                self._last_selection = selection
                self.controller_tree.invalidate_maya_selection()
        self.controller_tree.sync(
            self.editor,
            edited=edited,
            selection_only=selection_only,
            follow_selection=not self._picked_selection,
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

    def _sync_shape(self) -> None:
        """タブ変更や本体の更新時は登録を取り直して表示を同期する。"""
        self._sync_targets(None)

    def _sync_tabs(self, has_body: bool) -> None:
        """代表に編集できる本体がない間だけ形状タブに移り、復帰先を保つ。"""
        tabs = self.tabs
        if tabs.isTabVisible(self._deform_index) == has_body:
            return
        # 自動切替で再照会せず、呼び出し元の同期で復帰先の行だけを接続する
        with qt.QtCore.QSignalBlocker(tabs):
            if not has_body:
                self._return_tab = tabs.currentIndex()
                tabs.setCurrentIndex(0)
            for index in range(1, tabs.count()):
                tabs.setTabVisible(index, has_body)
            if has_body:
                tabs.setCurrentIndex(self._return_tab)

    def _sync_targets(self, query: ControllerQuery | None) -> None:
        """ツリーと同じ登録を使い、照会失敗時に古い表示を残さない。"""
        if self.is_disposed:
            return
        self._shape_pending = False
        self.controller_tree.appearance.flush()
        # コンボ確定直後の再照会で自分の変更通知を消化し、全体更新は残す
        if not self._tree_pending and not self._selection_pending:
            self._timer.stop()
        try:
            names = self.selected_controllers()
            # 本体のない親も作成対象に含め、未選択でも後続の同期で監視を解除する
            self.tabs.setVisible(bool(names))
            if query is None:
                query = self.editor.controller_query()
                # クリック中のQt行を破棄せず、Pythonからの階層編集も操作後に反映する
                if not self.controller_tree.matches_hierarchy(query):
                    self._schedule()
            states = query.shape_summaries(*names)
            self.shape_combo.sync(query, names, states)
            # 表示更新だけでは利用者が開いた別のカテゴリを閉じない
            current = self.shape_combo.currentIndex()
            source = (self.editor.namespace, names, current)
            if source != self._category_source:
                self.shape_icons.follow_shape(current)
                self._category_source = source
            self._sync_tabs(
                bool(states)
                and len(names) == len(states)
                and editable_main(states[-1]) is not None
            )
        except (ValueError, RuntimeError, TypeError) as error:
            self._category_source = None
            self.shape_combo.clear_selection(str(error))
            self._sync_tabs(False)
            self.deformable_check.setEnabled(False)
            self.deform_panel.clear()
            self.focus_tab.clear(str(error))
            for panel in self._body_panels:
                panel.clear_selection()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            return
        for index, panel in enumerate(self._body_panels):
            try:
                panel.sync(
                    names, states, active=index == self.tabs.currentIndex()
                )
            except (ValueError, RuntimeError, TypeError) as error:
                panel.clear_selection()
                om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

        # 置換のための配線確認は、現在のタブで扱う役割だけに限定する
        if self.tabs.currentIndex() == self._deform_index:
            try:
                targets = self.deformable_check.sync(query, names, states)
                if targets:
                    self.deform_panel.sync(
                        self.editor.deform_inputs(),
                        targets,
                        read_states=partial(query.deform_states, *targets),
                    )
                else:
                    self.deform_panel.clear()
            except (ValueError, RuntimeError, TypeError) as error:
                self.deform_panel.clear()
                self.deformable_check.setEnabled(False)
                self.deformable_check.setToolTip(str(error))
                om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        else:
            self.deformable_check.setEnabled(False)
            self.deform_panel.clear()

        if self.tabs.currentIndex() == self._focus_index:
            try:
                self.focus_tab.sync(self.editor, query, names, states)
            except (ValueError, RuntimeError, TypeError) as error:
                self.focus_tab.clear(str(error))
                om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        elif self.focus_tab.names:
            self.focus_tab.clear()

    def _can_edit_inputs(self, index: int) -> bool:
        """選択やシェイプの差し替え待ちに、別の対象へ書き込ませない。"""
        return not (
            self.is_disposed
            or self._selection_pending
            or self._tree_pending
            or self._shape_pending
            or self.tabs.currentIndex() != index
        )

    def _clear_slider_warning(self) -> None:
        """同じ除外理由も次のドラッグでは改めて通知する。"""
        self._slider_warning = ""

    def _can_negate(
        self,
        names: tuple[str, ...],
        attributes: tuple[str, ...],
        *,
        role: ctrl_shp.ShapeRole = "main",
    ) -> bool:
        """メニューを開くときだけ、代表以外を含めて反転可否を調べる。"""
        try:
            return self.editor.can_negate_values(
                *names, names=attributes, role=role
            )
        except (ValueError, RuntimeError, TypeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
            return False

    def _edit_controllers(
        self, panel: ShapeAttributes, attributes: tuple[str, ...]
    ) -> tuple[str, ...]:
        """入力確定直前の選択変更やシェイプの差し替えを反映し、古い入力を除く。"""
        names = panel.controller_names
        if (
            self.is_disposed
            or not names
            or not attributes
            or panel.parentWidget() is not self.tabs.currentWidget()
        ):
            return ()
        # 未展開グループでも、行の有無に依存せずシェイプの差し替えを検出する
        shape = panel.representative
        if self._timer.isActive():
            self._flush_updates()
        targets = (
            self.focus_tab.names
            if panel.role == "focus"
            else self.selected_controllers()
        )
        if (
            shape is None
            or not shape.isValid()
            or shape is not panel.representative
            or names != targets
        ):
            return ()
        return names

    def _warn_skipped(
        self,
        skipped: tuple[ctrl_shp.AttributeTarget, ...],
        *,
        slider: bool = False,
    ) -> None:
        """形状固有の属性がない場合を除き、編集できない理由をまとめて通知する。"""
        if not skipped:
            return
        details = "\n".join(
            f"{item.controller_name}.{item.name}  {item.reason}"
            for item in skipped
            if item.applies
        )
        if not details:
            return
        if not slider or details != self._slider_warning:
            om.MGlobal.displayWarning(
                f"[bdCtrlShpEditor] 編集対象から除外しました。\n{details}"
            )
            if slider:
                self._slider_warning = details

    def _begin_value_drag(
        self, panel: ShapeAttributes, source: str, mode: ValueDragMode
    ) -> None:
        """対象と開始値を固定し、数値操作の刻み幅または倍率の範囲を決める。"""
        drag = panel.value_drag
        attributes = panel.drag_input_names(source, mode)
        names = self._edit_controllers(panel, attributes)
        if not names or not drag.is_active:
            drag.cancel()
            return
        try:
            panel.slider_edit.finish()
            increments = None
            step_ladder = None
            # Joint側から列挙をドラッグした場合も、表示タイプにだけ上書きを連動する
            linked = panel.linked_settings(
                "overrideDisplayType"
                if "overrideDisplayType" in attributes
                else source
            )
            edits: tuple[ctrl_shp.ValueDragEdit | ctrl_shp.ValueScaleEdit, ...]
            if mode == "multiply":
                edit = self.editor.begin_scale_edit(
                    *names,
                    names=attributes,
                    linked_values=linked,
                    role=panel.role,
                )
                # 倍率の範囲は全対象で共有し、感度の切り替えは操作元だけで決める
                drag.set_factor_range(
                    minimum=edit.minimum, maximum=edit.maximum
                )
                panel.rows[source].begin_multiplier_ladder(drag)
                edits = (edit,)
            else:
                if mode == "step":
                    row = panel.rows[source]
                    if row.begin_step_ladder(
                        drag, *(panel.rows[name] for name in attributes[1:])
                    ):
                        binding = row.binding
                        assert isinstance(
                            binding,
                            (MayaFloatPlugsBinding, MayaIntPlugsBinding),
                        )
                        step_ladder = _StepLadder(
                            binding, binding.view_model.value.value
                        )
                    else:
                        increments = panel.drag_increments(attributes)
                edits = tuple(
                    self.editor.begin_value_drag_edit(
                        *names,
                        names=fields,
                        linked_values=linked if role != "joint" else None,
                        role=role,
                    )
                    for role, fields in panel.edit_targets(attributes)
                )
            self._warn_skipped(
                tuple(s for item in edits for s in item.skipped)
            )
            if not any(item.has_targets for item in edits):
                drag.cancel()
                return
            # ラダーの増減量は操作行だけに対応し、表示は連動する設定も更新する
            refresh_names = (*attributes, *linked) if linked else attributes
            panel.begin_drag_rows(attributes)
            self._value_drag = _ValueDragEdit(
                panel,
                names,
                attributes,
                refresh_names,
                edits,
                increments,
                step_ladder,
            )
        except (ValueError, RuntimeError, TypeError, ArithmeticError) as error:
            drag.cancel()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    def _preview_value_drag(self, value: _DragAmount) -> None:
        """移動量を各開始値に適用し、代表の値と関連行の表示を更新する。"""
        active = self._value_drag
        if active is None:
            return
        try:
            active.preview(value)
            active.panel.refresh_values(active.refresh_names)
            if active.step_ladder is not None and self._value_drag is active:
                active.panel.value_drag.set_applied_delta(
                    active.step_ladder.applied_delta()
                )
        except (ValueError, RuntimeError, TypeError, ArithmeticError) as error:
            active.panel.value_drag.cancel()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    def _cancel_value_drag(self, *_args: object) -> None:
        """未確定の値が保存や書き出しに入らないよう、開始値に戻す。"""
        if self._value_drag is not None:
            self._value_drag.panel.value_drag.cancel()

    def _end_value_drag(self, panel: ShapeAttributes, commit: bool) -> None:
        """同じ対象での解放だけを確定し、Escや選択変更時は仮反映を戻す。"""
        active = self._value_drag
        if active is None or active.panel is not panel:
            return
        self._value_drag = None
        try:
            try:
                if (
                    commit
                    and active.controllers
                    == self._edit_controllers(panel, active.attributes)
                    and panel.can_commit_drag(active.attributes)
                ):
                    # 親の値が外部で変わっていたら、本体だけを確定する前に取り消す
                    if len(active.edits) > 1:
                        for edit in active.edits:
                            edit.validate()
                    with _combined_edit(panel, len(active.edits) > 1):
                        for edit in active.edits:
                            edit.commit()
            finally:
                # 確定済みなら取消は何もしない。失敗時も復元後の実値を表示する
                for edit in active.edits:
                    edit.cancel()
                panel.refresh_values(active.refresh_names)
        except (ValueError, RuntimeError, TypeError, ArithmeticError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        finally:
            panel.finish_drag_rows()

    def _apply_attribute_action(
        self,
        panel: ShapeAttributes,
        names: tuple[str, ...],
        attributes: tuple[str, ...],
        action: GroupReset | Literal["reset", "align", "negate"],
    ) -> None:
        """属性メニューの操作を選択された行ごとの編集先に適用する。"""
        targets = panel.edit_targets(attributes)
        skipped: list[ctrl_shp.AttributeTarget] = []
        with _combined_edit(panel, len(targets) > 1):
            for role, fields in targets:
                if isinstance(action, GroupReset):
                    result = self.editor.reset_values(
                        *names, groups=action.name, role=role
                    )
                elif action == "negate":
                    # 反転の対象は本体かフォーカスの数値属性に限る
                    result = self.editor.negate_values(
                        *names, names=fields, role=panel.role
                    )
                elif action == "reset":
                    result = self.editor.reset_values(
                        *names, names=fields, role=role
                    )
                else:
                    # 表示桁数で丸めずに、各役割の代表の実値を揃える
                    current = self.editor.get_values(
                        names[-1], names=fields, role=role
                    )
                    values = current.get(names[-1])
                    if not values:
                        continue
                    result = self.editor.set_values(
                        *names, values=values, role=role
                    )
                skipped.extend(result.skipped)
        self._warn_skipped(tuple(skipped))
        panel.refresh_values(attributes)

    def _apply_attributes(
        self,
        panel: ShapeAttributes,
        attributes: tuple[str, ...],
        edit: (
            MayaAttributeEdit
            | ArithmeticEdit
            | GroupReset
            | Literal["align", "reset", "negate"]
            | dict[str, ctrl_shp.AttributeValue]
        ),
    ) -> None:
        """対象の本体、フォーカス、親jointをEditorで検証し、一度のUndoで変更する。"""
        names = self._edit_controllers(panel, attributes)
        if not names:
            return
        panel.value_drag.cancel()
        session = panel.slider_edit
        if not isinstance(edit, MayaAttributeEdit) or edit.kind != "slider":
            session.finish()
        try:
            if isinstance(edit, (GroupReset, str)):
                self._apply_attribute_action(panel, names, attributes, edit)
                return
            # 色・表示タイプの入力に連動する。初期化や値を揃える操作は対象を広げない
            linked = panel.linked_settings(attributes[0])
            if isinstance(edit, dict):
                result = self.editor.set_values(
                    *names, values=edit, linked_values=linked, role=panel.role
                )
            elif isinstance(edit, ArithmeticEdit):
                operand = edit.operand
                if edit.operator == "*=":
                    calculate = self.editor.multiply_values
                elif edit.operator == "/=":
                    calculate = self.editor.divide_values
                else:
                    # 加減算の対象は同じ型・単位なので表示単位から一度だけ戻す
                    calculate = self.editor.add_values
                    binding = panel.rows[attributes[0]].binding
                    if isinstance(binding, MayaFloatPlugsBinding):
                        operand = binding.view_model.presentation.from_display(
                            operand
                        )
                    if edit.operator == "-=":
                        operand = -operand
                result = calculate(
                    *names,
                    values=dict.fromkeys(attributes, operand),
                    linked_values=linked,
                    role=panel.role,
                )
            else:
                if isinstance(edit.value, str):
                    raise TypeError("文字列は形状属性に指定できません")
                values = dict.fromkeys(attributes, edit.value)
                # 押下だけで履歴を作らず、連続する書き込みを1回のUndoにまとめる
                with session.write() if session.is_editing else nullcontext():
                    if edit.relative:
                        result = self.editor.add_values(
                            *names,
                            values=values,
                            linked_values=linked,
                            role=panel.role,
                        )
                    else:
                        # 値欄の直接入力は同じ型・列挙定義の行だけに届く
                        ((role, _),) = panel.edit_targets(attributes)
                        result = self.editor.set_values(
                            *names,
                            values=values,
                            linked_values=linked,
                            role=role,
                        )
            self._warn_skipped(result.skipped, slider=session.is_editing)
            panel.refresh_values(
                (*attributes, *linked) if linked else attributes
            )
        except (ValueError, RuntimeError, TypeError, ArithmeticError) as error:
            session.finish()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    def _apply_shape(self, index: int) -> None:
        """利用者の確定時だけ選択分を編集し、失敗した場合も実際の形状を示す。"""
        if self.is_disposed:
            return
        # 直前の選択変更や外部からの本体の差し替えを、操作可否の判定前に反映する
        self._flush_updates()
        if not self.shape_combo.is_selectable(index):
            self._sync_shape()
            return
        try:
            self.editor.set_shape(
                *self.selected_controllers(),
                shape_type=self.shape_combo.shape_at(index),
            )
        except (ValueError, RuntimeError, TypeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        finally:
            # 同じ形状を選び直した場合も確定結果に追従する
            self._category_source = None
            self._sync_shape()

    def _apply_deformable(self, checked: bool) -> None:
        """本体だけを即時置換し、保護で一部を残した場合も実際の状態に戻す。"""
        if self.is_disposed:
            return
        if self._timer.isActive():
            self._flush_updates()
        if not self.deformable_check.isEnabled():
            return
        try:
            self.editor.set_deformable(
                *self.selected_controllers(), deformable=checked
            )
        except (ValueError, RuntimeError, TypeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        finally:
            self._sync_shape()

    def _select(self) -> None:
        """明示的に外した行を含めず、有効なコントローラーだけを同期する。"""
        try:
            requested = self.editor.select_with_paths(
                *self.selected_controllers()
            )
            # 他の選択コールバックが選び直した場合は、実際の選択を次の同期で読む
            selection = self._scene_selection()
            if selection != requested:
                # 操作前と同じ選択に戻された場合もツリーには反映し直す
                self.controller_tree.invalidate_maya_selection()
                self._maya_selected()
                return
            self.controller_tree.record_maya_selection()
            self._last_selection = selection
            # 自分で反映した選択の再通知だけを消化し、同時に届いた構成変更は残す
            self._selection_pending = False
            if not self._tree_pending and not self._shape_pending:
                self._timer.stop()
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

    def _create_child(self) -> None:
        """単独選択中のグループに空の子を追加して編集を始める。"""
        parent = self.controller_tree.single_group()
        if parent is not None and not self.controller_tree.is_searching:
            group = self.editor.create_group(parent=parent)
            self.refresh()
            self.controller_tree.edit_group(group)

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
        """単独で選択したグループの名前を編集する。"""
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

    def _tree_callback(
        self, command: _TreeCommand, selected: tuple[Group | str, ...]
    ) -> Callable[[], None] | None:
        """指定した操作の実行条件だけを判定し、利用できないときは無効にする。"""
        tree = self.controller_tree
        editable = not tree.is_searching
        single_group = len(selected) == 1 and isinstance(selected[0], Group)
        match command:
            case _TreeCommand.REGISTER:
                return self._add if self.editor.can_add_selection() else None
            case _TreeCommand.UNREGISTER:
                if selected and all(isinstance(i, str) for i in selected):
                    return self._remove
            case _TreeCommand.GROUP:
                return self._group if editable or selected else None
            case _TreeCommand.UNGROUP:
                if editable and any(isinstance(i, Group) for i in selected):
                    return self._ungroup
            case _TreeCommand.RENAME:
                return self._rename if single_group else None
            case _TreeCommand.CREATE_CHILD:
                if editable and single_group:
                    return self._create_child
            case _TreeCommand.REMOVE_EMPTY:
                if editable and self.editor.empty_groups():
                    return self._remove_empty_groups
            case _TreeCommand.SELECT_ALL:
                return tree.selectAll if tree.can_select_all() else None
            case _TreeCommand.EXPAND:
                return tree.expandAll if tree.has_groups() else None
            case _TreeCommand.COLLAPSE:
                return tree.collapseAll if tree.has_groups() else None
        return None

    def _show_view_menu(self, position: qt.QPoint) -> None:
        """タブの選択や入力値に触れず、表示中のビューの設定を開く。"""
        menu = qt.QMenu(self.tabs)
        add_selection_highlighting_menu(menu)
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.tabs.mapToGlobal(position))

    def context_menu(self) -> qt.QMenu:
        """ツリーの操作とショートカットを並べ、末尾にビューの設定を加える。"""
        tree = self.controller_tree
        menu = qt.QMenu(tree)
        add_action = cast(
            Callable[[str], qt.QAction], getattr(menu, "addAction")
        )
        section = ""
        selected = tree.selection()
        for command in _TreeCommand:
            if (
                command is _TreeCommand.CREATE_CHILD
                and tree.single_group() is None
            ):
                continue
            if section != command.section:
                section = command.section
                add_menu_section(menu, section)
            action = add_action(command.label)
            if not command.shortcut.isEmpty():
                action.setShortcutContext(qt.Qt.ShortcutContext.WidgetShortcut)
                action.setShortcut(command.shortcut)
                action.setShortcutVisibleInContextMenu(True)
                action.setAutoRepeat(False)
            callback = self._tree_callback(command, selected)
            action.setEnabled(callback is not None)
            if callback is not None:
                action.triggered.connect(callback)
        add_selection_highlighting_menu(menu)
        return menu

    def _show_context_menu(self, position: qt.QPoint) -> None:
        """ツリーの右クリック位置でメニューを開き、閉じたら破棄する。"""
        menu = self.context_menu()
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.controller_tree.viewport().mapToGlobal(position))

    def _shutdown(self) -> None:
        """設定の購読、保留中の表示更新とMayaの監視を終了する。"""
        if self.is_disposed:
            return
        icon_updates.changed.disconnect(self.refresh_icon)
        self.wheel_menu.dispose()
        self.controller_tree.cancel_reorder()
        self._timer.stop()
        self.controller_tree.appearance.dispose()
        self.deform_panel.dispose()
        self.focus_tab.dispose()
        for panel in self._body_panels:
            panel.clear_selection()
        self._callbacks.dispose()
        owner, tool_id, _, _ = CTRL_SHP_EDITOR_REOPEN
        unregister_open_tool(owner, tool_id, token=self._reopen_token)

    def closeEvent(self, event: qt.QCloseEvent) -> None:
        """Qt側から閉じた場合もドックと同じ順で保存と監視の解除を行う。"""
        if not self.is_disposed:
            self.dock_closed.emit()
        super().closeEvent(event)
