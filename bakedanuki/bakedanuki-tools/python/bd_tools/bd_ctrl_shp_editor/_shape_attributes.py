# coding: utf-8
"""形状タブで代表の本体を監視し、明示的な入力をウィンドウへ渡す。"""

from __future__ import annotations

from functools import partial

from maya import cmds
from maya.api import OpenMaya as om

from bd_util import node_types
from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    MayaAttributeBinding,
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
    CollapsibleGroup,
    EnumComboBox,
    FloatValueStepSpinBox,
    qt,
)

__all__ = ["ShapeAttributes"]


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


class ShapeAttributes(qt.QScrollArea):
    """形状タイプの下に、チャンネルボックスの定義順で属性を並べる。"""

    edit_requested = qt.Signal(str, object)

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
        self._attributes: list[ctrl_shp.AttributeDefinition] = []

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
            box = CollapsibleGroup(
                group.name,
                page,
                header_height=maya_standard_control_height(self),
            )
            layout.addWidget(box)
            self.groups[group.name] = box
            rows = qt.QVBoxLayout(box.content_widget)
            rows.setContentsMargins(0, 4, 0, 0)
            rows.setSpacing(2)
            self._layouts[group.name] = rows
            self._attributes.extend(group.attributes)
        layout.addStretch(1)
        self.hide()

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
                for row in self.rows.values():
                    row.set_binding(row.binding)
                self._names = names
                self._sync_inputs()
            return

        # 本体の入れ替えは同じ名前でも実体で区別し、共通の通知を共有する
        self._names = ()
        self._main = None
        path = cube.full_path
        with shared_scalar_plug_nodes(), shared_plugs_events():
            for attr in self._attributes:
                self._bind_row(path, attr)
        self._main = om.MObjectHandle(cube.m_obj)
        self._names = names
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
            single_step=(
                old.editor.singleStep()
                if old is not None
                and isinstance(old.editor, FloatValueStepSpinBox)
                else None
            ),
            wheel_editing_without_focus=self._wheel_editing,
            edit_handler=partial(self.edit_requested.emit, attr.name),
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
