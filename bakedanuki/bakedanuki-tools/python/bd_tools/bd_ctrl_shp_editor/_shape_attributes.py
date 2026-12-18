# coding: utf-8
"""形状タブで代表の本体を監視し、明示的な入力をウィンドウへ渡す。"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import cast

from maya import cmds
from maya.api import OpenMaya as om

from bd_util import node_types
from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    MayaAttributeBinding,
    MayaAttributeEdit,
    MayaAttributeRow,
    MayaBoolPlugsBinding,
    MayaEnumPlugsBinding,
    MayaFloatPlugsBinding,
    maya_standard_control_height,
    resolve_bool_plug,
    resolve_enum_plug,
    resolve_float_plug,
    shared_plugs_events,
    shared_scalar_plug_nodes,
)
from bd_util.ui import (
    AttributeRowSelection,
    CollapsibleGroup,
    EnumComboBox,
    FloatStepProfile,
    FloatStepSetting,
    FloatUnitKind,
    FloatValueStepSpinBox,
    UiStateManager,
    add_menu_section,
    qt,
    use_row_context_menu,
)

__all__ = ["ShapeAttributes"]

_DEFAULT_STEP = 1.0


def _binding(
    path: str, attr: ctrl_shp.AttributeDefinition, parent: qt.QWidget
) -> MayaAttributeBinding:
    """表示用には代表の一属性だけを解決し、ロックと入力接続も取得する。"""
    if attr.attr_type == "enum":
        return MayaEnumPlugsBinding(
            [resolve_enum_plug(path, attr.attr_path)],
            track_input_state=True,
            parent=parent,
        )
    if attr.attr_type == "bool":
        return MayaBoolPlugsBinding(
            [resolve_bool_plug(path, attr.attr_path)],
            track_input_state=True,
            parent=parent,
        )
    if attr.attr_type == "doubleLinear":
        return MayaFloatPlugsBinding(
            [resolve_float_plug(path, attr.attr_path)],
            track_input_state=True,
            parent=parent,
        )
    raise ValueError(f"未対応の属性型です。{attr.name} ({attr.attr_type})")


class _ShapeGroup(CollapsibleGroup):
    """共通の一括開閉に、このグループだけの属性初期化を加える。"""

    def __init__(
        self,
        name: str,
        parent: qt.QWidget,
        extend_menu: Callable[[qt.QMenu], None],
    ) -> None:
        """見出しのメニューを開く時点で編集対象を決める。"""
        super().__init__(
            name, parent, header_height=maya_standard_control_height(parent)
        )
        self._extend_menu = extend_menu

    def create_context_menu(self) -> qt.QMenu:
        """親クラスの展開メニューを残し、末尾に初期化を追加する。"""
        menu = super().create_context_menu()
        self._extend_menu(menu)
        return menu


class ShapeAttributes(qt.QScrollArea):
    """形状タイプの下に、チャンネルボックスの定義順で属性を並べる。"""

    edit_requested = qt.Signal(object, object)

    def __init__(self, parent: qt.QWidget) -> None:
        """表示対象がなくてもグループの開閉状態と行ごとのStepを保持する。"""
        super().__init__(parent)
        self.setFrameShape(qt.QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setSizePolicy(
            qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Ignored
        )
        self._names: tuple[str, ...] = ()
        self._main: om.MObjectHandle | None = None
        self._wheel_editing = False
        self.groups: dict[str, CollapsibleGroup] = {}
        self.rows: dict[str, MayaAttributeRow] = {}
        self._layouts: dict[str, qt.QVBoxLayout] = {}
        self._attributes: dict[str, ctrl_shp.AttributeDefinition] = {}
        self._menu: qt.QMenu | None = None
        self._retyped: tuple[str, float] | None = None
        self.selection = AttributeRowSelection(self)
        self.selection.selection_changed.connect(self._close_menu)
        self.step_profile = FloatStepProfile(self)
        self.step_profile.changed.connect(self._sync_steps)

        # 一括開閉の範囲をこのタブに限定し、属性が少ないときは上に詰める
        page = qt.QWidget()
        self.setWidget(page)
        page.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        layout = qt.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for group in ctrl_shp.attribute_groups("Cube"):
            if group.name not in ("Axis", "Offset"):
                continue
            box = _ShapeGroup(
                group.name, page, partial(self._add_group_reset, group.name)
            )
            box.toggle_action.toggled.connect(self._sync_visible_rows)
            layout.addWidget(box)
            self.groups[group.name] = box
            rows = qt.QVBoxLayout(box.content_widget)
            rows.setContentsMargins(0, 4, 0, 0)
            rows.setSpacing(2)
            self._layouts[group.name] = rows
            self._attributes.update((a.name, a) for a in group.attributes)
        layout.addStretch(1)
        self.hide()

    def register_settings(self, manager: UiStateManager) -> None:
        """本体の有無にかかわらず、展開状態とStepをツール専用設定に登録する。"""
        for name, group in self.groups.items():
            manager.register_checkable_action(
                f"shape_{name.lower()}_expanded", group.toggle_action
            )
        manager.register_float_step_profile(
            "attribute_steps", self.step_profile
        )

    @property
    def controller_names(self) -> tuple[str, ...]:
        """表示中の行に対応する選択順の短名を返す。付け替え中は空にする。"""
        return self._names

    def set_wheel_editing_without_focus(self, enabled: bool) -> None:
        """既存の行と、次回選択時に初めて作る行に同じ設定を使う。"""
        self._wheel_editing = enabled
        for row in self.rows.values():
            row.set_wheel_editing_without_focus(enabled)

    def clear_selection(self) -> None:
        """入力先を先に無効にし、再利用する行から古い本体の監視を外す。"""
        self._names = ()
        self._main = None
        self._retyped = None
        self._close_menu()
        self.selection.set_rows({})
        for row in self.rows.values():
            if not row.binding.is_disposed:
                row.binding.dispose()
        self.hide()

    def sync(
        self,
        names: tuple[str, ...],
        states: tuple[ctrl_shp.ShapeState, ...],
    ) -> None:
        """末尾のコントローラーに一意な通常版Cubeがあるときだけ表示する。"""
        if not states or len(states) != len(names):
            self.clear_selection()
            return
        shapes = states[-1].main_shapes
        if len(shapes) != 1 or not isinstance(
            shapes[0], node_types.BdCtrlShpCube
        ):
            self.clear_selection()
            return

        # 同じ本体のまま対象が変わったときも、未確定入力は引き継がない
        cube = shapes[0]
        if (
            self._main is not None
            and self._main.isValid()
            and self._main.object() == cube.m_obj
        ):
            if names != self._names:
                self._names = ()
                self._retyped = None
                self._close_menu()
                self.selection.clear()
                for row in self.rows.values():
                    row.set_binding(row.binding)
                self._names = names
                self._sync_inputs()
            return

        # 本体の入れ替えは同じ名前でも実体で区別し、共通の通知を共有する
        self._names = ()
        self._main = None
        self._retyped = None
        self._close_menu()
        self.selection.clear()
        path = cube.full_path
        with shared_scalar_plug_nodes(), shared_plugs_events():
            for attr in self._attributes.values():
                self._bind_row(path, attr)
        self._main = om.MObjectHandle(cube.m_obj)
        self._names = names
        self._sync_visible_rows()
        self._sync_steps()
        self._sync_inputs()
        self.show()

    def _bind_row(self, path: str, attr: ctrl_shp.AttributeDefinition) -> None:
        """同じ入力形式なら行を残し、表示精度などが変わった行だけ作り直す。"""
        binding = _binding(path, attr, self)
        old = self.rows.get(attr.name)
        previous = old.binding if old is not None else None
        try:
            if old is not None and old.can_reuse_binding(binding):
                old.set_binding(binding)
            else:
                self._create_row(path, attr, binding, old)
            binding.state_changed.connect(self._sync_inputs)
        except Exception:
            binding.dispose()
            raise
        if previous is not None and not previous.is_disposed:
            previous.dispose()

    def _create_row(
        self,
        path: str,
        attr: ctrl_shp.AttributeDefinition,
        binding: MayaAttributeBinding,
        old: MayaAttributeRow | None,
    ) -> None:
        """表示名はMayaから取得し、編集対象にはロングネームを渡す。"""
        layout = self._layouts[attr.group_name]
        label = cmds.attributeName(f"{path}.{attr.name}", nice=True)
        row = MayaAttributeRow(
            label,
            binding,
            self.groups[attr.group_name].content_widget,
            wheel_editing_without_focus=self._wheel_editing,
            edit_handler=partial(self._request_edit, attr.name),
        )
        use_row_context_menu(row.editor)
        row.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(
            partial(self._show_row_menu, attr.name)
        )
        if isinstance(row.editor, FloatValueStepSpinBox):
            row.step_changed.connect(partial(self._apply_step, attr.name))
            spin = row.editor.spin_box
            line = spin.findChild(qt.QLineEdit)
            if isinstance(line, qt.QLineEdit):
                line.textEdited.connect(partial(self._track_input, attr.name))
                spin.editingFinished.connect(
                    partial(self._finish_input, attr.name)
                )
        if isinstance(row.editor, EnumComboBox):
            # enumは項目の再選択時にも代表の可否で入力欄を描き直す
            row.editor.currentIndexChanged.connect(self._sync_inputs)
            row.editor.activated.connect(self._sync_inputs)
        if old is None:
            layout.addWidget(row)
        else:
            layout.insertWidget(layout.indexOf(old), row)
            layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.rows[attr.name] = row

    @qt.Slot()
    def _sync_visible_rows(self) -> None:
        """折りたたんだ区画の行を選択と範囲選択の起点から外す。"""
        self._close_menu()
        self.selection.set_rows(
            {
                name: row.name_label
                for name, row in self.rows.items()
                if self._names
                and self.groups[
                    self._attributes[name].group_name
                ].is_expanded()
            }
        )

    def _input_names(self, source: str) -> tuple[str, ...]:
        """未選択の行から始めた入力は、その行だけに適用する。"""
        selected = self.selection.selected_names()
        return selected if source in selected else (source,)

    def _request_edit(self, source: str, edit: MayaAttributeEdit) -> None:
        """操作元と型・単位・列挙定義の一致する行に一度の編集を要求する。"""
        self._retyped = None
        definition = self._attributes[source]
        names = tuple(
            name
            for name in self._input_names(source)
            if self._attributes[name].attr_type == definition.attr_type
            and self._attributes[name].enum_items == definition.enum_items
        )
        self.edit_requested.emit(names, edit)

    def _track_input(self, name: str, text: str) -> None:
        """表示中と同じ値を明示的に入力した場合だけ、確定まで記録する。"""
        self._retyped = None
        editor = self.rows[name].editor
        if isinstance(editor, FloatValueStepSpinBox):
            spin = editor.spin_box
            if (
                spin.hasAcceptableInput()
                and spin.valueFromText(text) == spin.value()
            ):
                self._retyped = (name, spin.value())

    def _finish_input(self, name: str) -> None:
        """同値の再入力でvalueChangedが出ない場合も他の編集対象へ適用する。"""
        pending = self._retyped
        if pending is None or pending[0] != name:
            return
        self._retyped = None
        row = self.rows[name]
        if row.binding.is_disposed or not isinstance(
            row.binding, MayaFloatPlugsBinding
        ):
            return
        if not isinstance(row.editor, FloatValueStepSpinBox):
            return
        display = row.editor.spin_box.value()
        if pending[1] == display:
            value = row.binding.view_model.presentation.from_display(display)
            self._request_edit(
                name, MayaAttributeEdit("value", value, display)
            )

    def _step_keys(
        self, names: tuple[str, ...]
    ) -> set[tuple[str, FloatUnitKind]]:
        """Step欄を持つ行の正式な属性パスと単位種別を取得する。"""
        keys: set[tuple[str, FloatUnitKind]] = set()
        for name in names:
            row = self.rows[name]
            if isinstance(row.editor, FloatValueStepSpinBox):
                unit = row.editor.spin_box.view_model.presentation.unit_kind
                keys.add((self._attributes[name].attr_path, unit))
        return keys

    def _apply_step(self, source: str, value: float) -> None:
        """選択中の数値行へ同じ表示Stepを設定し、既定値なら保存を解除する。"""
        if not self._names:
            return
        keys = self._step_keys(self._input_names(source))
        entries = [
            entry
            for entry in self.step_profile.entries
            if (entry.key, entry.unit_kind) not in keys
        ]
        if value != _DEFAULT_STEP:
            entries.extend(
                FloatStepSetting(path, unit, value) for path, unit in keys
            )
        self.step_profile.replace_entries(entries)

    def _sync_steps(self) -> None:
        """復元やリセットの通知を新しい一括入力として扱わない。"""
        if not self._names:
            return
        for name, row in self.rows.items():
            editor = row.editor
            if not isinstance(editor, FloatValueStepSpinBox):
                continue
            unit = editor.spin_box.view_model.presentation.unit_kind
            value = self.step_profile.single_step(
                self._attributes[name].attr_path, unit
            )
            step = value if value is not None else _DEFAULT_STEP
            if editor.singleStep() != step:
                with qt.QtCore.QSignalBlocker(row):
                    editor.setSingleStep(step)

    def _close_menu(self) -> None:
        """選択変更前のメニューが新しい対象に作用しないようにする。"""
        menu, self._menu = self._menu, None
        if menu is not None and qt.isValid(menu):
            menu.close()

    def _add_action(
        self,
        menu: qt.QMenu,
        label: str,
        callback: Callable[[], object],
        *,
        enabled: bool = True,
    ) -> None:
        """メニューを開いたときの対象が有効な間だけ操作を受け付ける。"""
        owner = self._menu
        action = qt.QAction(label, menu)
        action.setEnabled(enabled and bool(self._names))

        def trigger() -> None:
            """古いメニューや、選択が既に変わった行への通知を無視する。"""
            if self._menu is owner and self._names:
                callback()

        action.triggered.connect(trigger)
        cast(Callable[[qt.QAction], None], getattr(menu, "addAction"))(action)

    def _add_group_reset(self, group: str, menu: qt.QMenu) -> None:
        """属性行の選択にかかわらず、指定グループだけを一括初期化する。"""
        self._close_menu()
        self._menu = menu
        names = tuple(
            name
            for name, attr in self._attributes.items()
            if attr.group_name == group
        )
        add_menu_section(menu, "属性")
        self._add_action(
            menu,
            "初期値に戻す",
            partial(self.edit_requested.emit, names, "reset"),
        )

    def create_row_menu(self, name: str) -> qt.QMenu:
        """右クリックした行を含む選択に対する属性操作とStep設定を作る。"""
        self._close_menu()
        self.selection.select_for_menu(name)
        selected = self.selection.selected_names()
        menu = qt.QMenu(self)
        self._menu = menu
        add_menu_section(menu, "属性")
        self._add_action(
            menu,
            "表示されている値に揃える",
            partial(self.edit_requested.emit, selected, "align"),
            enabled=len(self._names) > 1,
        )
        self._add_action(
            menu,
            "初期値に戻す",
            partial(self.edit_requested.emit, selected, "reset"),
        )

        # シーン上の値と、ツール固有の刻み幅の初期化を分ける
        menu.addSeparator()
        steps = qt.QMenu("Step設定", menu)
        menu.addMenu(steps)
        keys = self._step_keys(selected)
        saved = self.step_profile.entries
        self._add_action(
            steps,
            "初期値に戻す: 選択属性",
            partial(self._apply_step, name, _DEFAULT_STEP),
            enabled=any((e.key, e.unit_kind) in keys for e in saved),
        )
        self._add_action(
            steps,
            "初期値に戻す: 全ての属性",
            self.step_profile.clear,
            enabled=bool(saved),
        )
        return menu

    def _show_row_menu(self, name: str, position: qt.QPoint) -> None:
        """入力欄からの右クリックも属性名と同じメニューにまとめる。"""
        row = self.rows[name]
        menu = self.create_row_menu(name)
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(row.mapToGlobal(position))

    @qt.Slot()
    def _sync_inputs(self) -> None:
        """代表がロック・接続中でも、他の選択先への入力を受け付ける。"""
        if len(self._names) < 2:
            return
        # 編集可否は操作時にEditorが全対象で検証する。状態帯は代表のまま保つ
        for row in self.rows.values():
            binding = row.binding
            if binding.is_disposed or binding.writable_count:
                continue
            if not binding.target_states[0].is_available:
                continue
            editor = row.editor
            if isinstance(editor, FloatValueStepSpinBox):
                editor.spin_box.setEnabled(True)
            else:
                editor.setEnabled(True)
