# coding: utf-8
"""代表の本体またはフォーカスを監視し、属性行への明示的な入力を渡す。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Literal, cast

from maya import cmds
from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    MayaAttributeBinding,
    MayaAttributeEdit,
    MayaAttributeRow,
    MayaBoolPlugsBinding,
    MayaEditSession,
    MayaEnumPlugsBinding,
    MayaFloatPlugsBinding,
    MayaIntPlugsBinding,
    add_selection_highlighting_menu,
    maya_standard_control_height,
    resolve_bool_plug,
    resolve_enum_plug,
    resolve_float_plug,
    resolve_int_plug,
    shared_plugs_events,
    shared_scalar_plug_nodes,
)
from bd_util.ui import (
    ArithmeticOperator,
    AttributeRowSelection,
    BoolCheckBox,
    BoolComboBox,
    CollapsibleGroup,
    EnumComboBox,
    FieldSelectionTarget,
    FloatSliderSpinBox,
    FloatStepProfile,
    FloatStepSetting,
    FloatUnitKind,
    FloatValueStepSpinBox,
    IntSliderSpinBox,
    IntValueStepSpinBox,
    SectionGroup,
    UiStateManager,
    ValueDrag,
    ValueDragField,
    ValueDragMode,
    add_menu_section,
    qt,
    use_row_context_menu,
)

from ._color_controls import RGB_NAMES, ColorControls
from ._line_conditions import LINE_GROUPS, LineConditions
from ._shape_combo import editable_main

__all__ = ["ArithmeticEdit", "GroupReset", "ShapeAttributes", "ShapeGroup"]

_GROUP_TITLES = {
    "GuideLine": "Guide Line",
    "OffsetLine": "Offset Line",
    "DrawOverride": "Draw Override",
}
_DISABLED_REASONS = {
    "GuideLine": "Wide を ON にして、Wide Width を 0 より大きくしてください。",
    "OffsetLine": (
        "形状の基準中心がローカル原点と一致しています。"
        "Offset や Transform で中心を移動してください。"
    ),
    "Color": "色を編集するには、Display Type を Normal にしてください。",
}
_COLOR_MODES = ("インデックスカラー", "RGBカラー")
_DISPLAY_LABELS = {
    "overrideRGBColors": "カラーモード",
    "overrideDisplayType": "Display Type",
}
_RGBA = (*RGB_NAMES, "overrideColorA")
_OVERRIDE_SECTIONS: dict[str, tuple[str, ...]] = {
    "Color": ("overrideRGBColors", "overrideColor", *_RGBA),
    "Display": ("overrideDisplayType",),
}
_NUMERIC_EDITORS = (
    FloatValueStepSpinBox,
    FloatSliderSpinBox,
    IntValueStepSpinBox,
    IntSliderSpinBox,
)
_GROUP_SWITCHES = {"Fin": "fin", "Part": "part", "Wide": "wide"}
_VISIBILITY_DRIVERS = {
    "shape": "partType",
    "draw": "drawStyle",
    "color": "overrideRGBColors",
}
_PART_END_SIZES = ("partMainSize", "partSubSize")
_LINE_ONLY = ("rateTmp", "invertTmp", "drawWidth")
_MIN_EDITOR_WIDTH = 160
_MIN_VALUE_WIDTH = 90


@dataclass(frozen=True, slots=True)
class ArithmeticEdit:
    """値欄から受け取った演算と、表示単位の加減算量または単位のない倍率・除数。"""

    operator: ArithmeticOperator
    operand: int | float


@dataclass(frozen=True, slots=True)
class GroupReset:
    """形状ごとの所属属性を初期化するために、見出しのグループ名を渡す。"""

    name: str


def _row_layout(parent: qt.QWidget) -> qt.QVBoxLayout:
    """見出しの下と行間の余白を、固定見出しでも開閉見出しでも揃える。"""
    rows = qt.QVBoxLayout(parent)
    rows.setContentsMargins(0, 4, 0, 0)
    rows.setSpacing(2)
    return rows


def _fit_shape_row(row: MayaAttributeRow) -> None:
    """属性名を末尾まで表示し、狭いドックではStepやSliderの幅を保つ。"""
    label = row.name_label
    margins = label.contentsMargins()
    label.setMinimumWidth(
        label.fontMetrics().horizontalAdvance(label.text())
        + margins.left()
        + margins.right()
    )
    # 入力列の最大幅は共通部品に従い、最小幅を下回る場合だけ横スクロールする
    row.editor.setMinimumWidth(_MIN_EDITOR_WIDTH)
    if isinstance(row.editor, _NUMERIC_EDITORS):
        row.editor.spin_box.setMinimumWidth(_MIN_VALUE_WIDTH)
    if isinstance(row.editor, FloatValueStepSpinBox):
        # 固定幅用の末尾余白を値欄に割り当て、StepとSliderの左端を揃える
        fields = row.editor.layout()
        if isinstance(fields, qt.QHBoxLayout):
            fields.setStretch(fields.count() - 1, 0)
            fields.setStretchFactor(row.editor.spin_box, 1)
    layout = row.layout()
    if isinstance(layout, qt.QHBoxLayout):
        layout.setStretchFactor(label, 0)
        layout.setStretchFactor(row.editor, 1)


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
    if attr.attr_type == "byte":
        return MayaIntPlugsBinding(
            [resolve_int_plug(path, attr.attr_path)],
            track_input_state=True,
            parent=parent,
        )
    if attr.attr_type in ("float", "double", "doubleLinear", "doubleAngle"):
        return MayaFloatPlugsBinding(
            [resolve_float_plug(path, attr.attr_path)],
            track_input_state=True,
            parent=parent,
        )
    raise ValueError(f"未対応の属性型です。{attr.name} ({attr.attr_type})")


class ShapeGroup(CollapsibleGroup):
    """共通の一括開閉に、グループごとの操作を加える。"""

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
        self.header_widget = self._menu_target
        self.explain_folded: Callable[[], bool] | None = None

    def eventFilter(self, watched: qt.QObject, event: qt.QEvent) -> bool:
        """閉じた補助線は見出しにカーソルを置いたときだけ理由を読み直す。"""
        if (
            event.type() in (qt.QEvent.Type.Enter, qt.QEvent.Type.ToolTip)
            and self.explain_folded is not None
            and not self.is_expanded()
        ):
            self.explain_folded()
        return super().eventFilter(watched, event)

    def _siblings(self) -> list[CollapsibleGroup]:
        """一括開閉でも別の形状で使う非表示の区画は変更しない。"""
        return [box for box in super()._siblings() if not box.isHidden()]

    def create_context_menu(self) -> qt.QMenu:
        """展開とグループ固有の操作に続けてビューの設定を加える。"""
        menu = super().create_context_menu()
        self._extend_menu(menu)
        add_selection_highlighting_menu(menu)
        return menu


class _ShapeSection(SectionGroup):
    """開閉操作を持たず、区画の操作とビューの設定を表示する見出し。"""

    def __init__(
        self,
        name: str,
        parent: qt.QWidget,
        extend_menu: Callable[[qt.QMenu], None],
    ) -> None:
        """親グループと同じ高さで固定見出しを配置する。"""
        super().__init__(
            name, parent, header_height=maya_standard_control_height(parent)
        )
        self._extend_menu = extend_menu
        self.header_widget = self._menu_target

    def create_context_menu(self) -> qt.QMenu:
        """区画の初期化に続けてビューの設定を加える。"""
        menu = super().create_context_menu()
        self._extend_menu(menu)
        add_selection_highlighting_menu(menu)
        return menu


class ShapeAttributes(qt.QScrollArea):
    """指定タブの属性をチャンネルボックスの定義順で並べる。"""

    edit_requested = qt.Signal(object, object)

    def __init__(
        self,
        parent: qt.QWidget,
        category: Literal["shape", "draw", "color", "focus"],
        step_profile: FloatStepProfile,
        can_negate: Callable[[tuple[str, ...], tuple[str, ...]], bool],
        *,
        header: qt.QWidget | None = None,
        offset_header: qt.QWidget | None = None,
    ) -> None:
        """ページ先頭の欄は常に残し、Offset 内の操作欄は属性と一緒に開閉する。"""
        super().__init__(parent)
        self._category = category
        self._visibility_driver = _VISIBILITY_DRIVERS.get(category)
        self._can_negate = can_negate
        self.setFrameShape(qt.QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setSizePolicy(
            qt.QSizePolicy.Policy.Ignored, qt.QSizePolicy.Policy.Ignored
        )
        self._names: tuple[str, ...] = ()
        self._shape: om.MObjectHandle | None = None
        self._joint: om.MObjectHandle | None = None
        self._multiple_joints = False
        self._wheel_editing = False
        self.groups: dict[str, CollapsibleGroup] = {}
        self._all_groups: dict[str, ShapeGroup] = {}
        self.sections: dict[str, _ShapeSection] = {}
        self._active_tab = False
        self._disabled_groups: set[str] = set()
        self._lines = (
            LineConditions(self, self._sync_visible_rows)
            if category == "shape"
            else None
        )
        self._section_by_attr: dict[str, str] = {}
        self.rows: dict[str, MayaAttributeRow] = {}
        self._spare_rows: dict[str, MayaAttributeRow] = {}
        self.colors: ColorControls | None = None
        self._layouts: dict[str, qt.QVBoxLayout] = {}
        self._step_paths: dict[str, str] = {}
        self._active_names: set[str] = set()
        self._default_steps: dict[tuple[str, FloatUnitKind], float] = {}
        self._menu: qt.QMenu | None = None
        self._retyped: tuple[str, float | int] | None = None
        self.selection = AttributeRowSelection(self)
        self.selection.selection_changed.connect(self._close_menu)
        self.selection.field_drag_started.connect(self._discard_field_draft)
        self.value_drag = ValueDrag(self)
        self.selection.selection_changed.connect(self.value_drag.cancel)
        self._drag_rows_pending = False
        self._drag_wide_and_guide = False
        self.step_profile = step_profile
        self.step_profile.changed.connect(self._sync_steps)
        self.slider_edit = MayaEditSession(self, chunk_name="bdCtrlShpEditor")

        page = qt.QWidget()
        self.setWidget(page)
        page.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)

        # 形状一覧を属性グループの一括開閉や本体の有無による表示切替から分ける
        self._group_area: qt.QWidget | None = None
        if header is not None:
            layout = qt.QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            layout.addWidget(header)
            self._group_area = qt.QWidget(page)
            layout.addWidget(self._group_area, 1)
            layout.setAlignment(qt.Qt.AlignmentFlag.AlignTop)
            page = self._group_area

        self.page_layout = qt.QVBoxLayout(page)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        self.page_layout.setSpacing(6)
        # 固有の区画も開閉状態を保存できるよう、見出しだけを先に登録する
        self._shape_type = (
            ctrl_shp.FOCUS_DEFINITION.name
            if category == "focus"
            else ctrl_shp.names.CUBE
        )
        group_names = ctrl_shp.attribute_group_names(category)
        if category == "color":
            # 親がjointでないときも、後から開くJointの展開設定を復元できるようにする
            group_names = (*group_names, "Joint")
        for name in group_names:
            # 調整枠の表示はフォーカスタブ専用のチェックボックスで操作する
            if category == "focus" and name == "Display":
                continue
            box = ShapeGroup(
                _GROUP_TITLES.get(name, name),
                page,
                partial(self._extend_group_menu, name),
            )
            if name in LINE_GROUPS:
                box.explain_folded = partial(self._explain_line, name)
                box.header_widget.installEventFilter(box)
            box.toggle_action.toggled.connect(self._sync_visible_rows)
            self.page_layout.addWidget(box)
            self._all_groups[name] = box
            rows = _row_layout(box.content_widget)
            if name == "Offset" and offset_header is not None:
                # 遅延生成した属性行を先頭に挿入しても、取得欄と1行分の余白を保つ
                fields = qt.QVBoxLayout()
                fields.setSpacing(rows.spacing())
                rows.setSpacing(maya_standard_control_height(offset_header))
                rows.addWidget(offset_header)
                rows.addLayout(fields)
                rows = fields
            self._layouts[name] = rows
            if name == "DrawOverride":
                self._add_override_sections(box.content_widget, rows)
        # 既存のStep保存先は保ち、親パスの異なる同名属性からも参照する
        for group in ctrl_shp.attribute_groups(self._shape_type):
            if group.name not in self._all_groups:
                continue
            self._step_paths.update(
                (a.name, a.attr_path) for a in group.attributes
            )
        self._set_layout(self._shape_type)
        self.page_layout.addStretch(1)
        self._set_groups_visible(False)

    def _add_override_sections(
        self, parent: qt.QWidget, layout: qt.QVBoxLayout
    ) -> None:
        """開閉と監視は親にまとめ、上書きのチェック欄の下だけを区切る。"""
        layout.setSpacing(4)
        for title, names in _OVERRIDE_SECTIONS.items():
            section = _ShapeSection(
                title, parent, partial(self._extend_group_menu, title)
            )
            layout.addWidget(section)
            self.sections[title] = section
            self._section_by_attr.update(dict.fromkeys(names, title))
            self._layouts[title] = _row_layout(section.content_widget)

    def _layout_key(self, attr: ctrl_shp.AttributeDefinition) -> str:
        """属性定義の所属を保ったまま、行の配置先だけを区画別に分ける。"""
        return self._section_by_attr.get(attr.name, attr.group_name)

    def _set_groups_visible(self, visible: bool) -> None:
        """先頭に一覧がある場合は属性欄だけ、それ以外はスクロール領域ごと切り替える。"""
        target = self._group_area if self._group_area is not None else self
        target.setVisible(visible)

    def _set_layout(self, shape_type: str) -> None:
        """形状と親の組に合わせ、使わない行は監視と配置を外して保管する。"""
        groups = tuple(
            group
            for group in ctrl_shp.attribute_groups(shape_type)
            if group.name in self._all_groups
        )
        if self._joint is not None:
            groups = (*groups, ctrl_shp.joint_attribute_group())
        self.groups = {
            group.name: self._all_groups[group.name] for group in groups
        }
        for name, box in self._all_groups.items():
            box.setVisible(name in self.groups)

        attributes = {
            attr.name: attr for group in groups for attr in group.attributes
        }
        for name in self.rows.keys() - attributes.keys():
            row = self.rows[name]
            if not row.binding.is_disposed:
                row.discard_pending_input()
                row.binding.dispose()
            key = self._layout_key(self._attributes[name])
            self._layouts[key].removeWidget(row)
            row.hide()
            self._spare_rows[name] = self.rows.pop(name)

        self._shape_type = shape_type
        self._attributes = attributes
        # 描画方式だけは手前のTemplateにも影響する。表示順は定義のまま保つ
        self._binding_order = list(attributes.values())
        if self._category == "draw":
            style = attributes["drawStyle"]
            self._binding_order.remove(style)
            self._binding_order.insert(0, style)

    def register_settings(self, manager: UiStateManager) -> None:
        """本体とフォーカスの同名グループをタブごとに分けて登録する。"""
        for name, group in self._all_groups.items():
            manager.register_checkable_action(
                f"{self._category}_{name.lower()}_expanded",
                group.toggle_action,
            )

    @property
    def role(self) -> ctrl_shp.ShapeRole:
        """同名の属性を読み書きする際に、対象のシェイプの役割を返す。"""
        return "focus" if self._category == "focus" else "main"

    def edit_targets(
        self, attributes: tuple[str, ...]
    ) -> tuple[tuple[ctrl_shp.AttributeRole, tuple[str, ...]], ...]:
        """シェイプ用と親joint用に分け、描画タブの同名属性と区別する。"""
        if self._category != "color" or "drawStyle" not in attributes:
            return ((self.role, attributes),)
        body = tuple(n for n in attributes if n != "drawStyle")
        if body:
            return (("main", body), ("joint", ("drawStyle",)))
        return (("joint", ("drawStyle",)),)

    @property
    def controller_names(self) -> tuple[str, ...]:
        """表示中の行に対応する選択順の短名を返す。付け替え中は空にする。"""
        return self._names

    @property
    def representative(self) -> om.MObjectHandle | None:
        """行の生成状況にかかわらず、同期した代表のシェイプを識別する。"""
        return self._shape

    def set_wheel_editing_without_focus(self, enabled: bool) -> None:
        """既存の行と、次回選択時に初めて作る行に同じ設定を使う。"""
        self._wheel_editing = enabled
        for row in self.rows.values():
            row.set_wheel_editing_without_focus(enabled)

    def clear_selection(self) -> None:
        """入力先を先に無効にし、再利用する行から古いシェイプの監視を外す。"""
        self._names = ()
        self._active_tab = False
        if self._lines is not None:
            self._lines.clear()
        self._disabled_groups.clear()
        self.value_drag.set_rows({})
        self._drag_rows_pending = False
        self.slider_edit.finish()
        self._shape = None
        self._joint = None
        self._multiple_joints = False
        self._retyped = None
        self._close_menu()
        self._active_names.clear()
        self.selection.set_rows({})
        for row in self.rows.values():
            if not row.binding.is_disposed:
                row.binding.dispose()
        if "Joint" in self.groups:
            self._set_layout(self._shape_type)
        self._set_groups_visible(False)

    def sync(
        self,
        names: tuple[str, ...],
        states: tuple[ctrl_shp.ShapeSummary, ...],
        *,
        active: bool,
    ) -> None:
        """表示するタブだけ新規に接続し、非表示のフォーカスは監視を解除する。"""
        was_active = self._active_tab
        self._active_tab = active
        if not active:
            if was_active and self._lines is not None:
                self._lines.clear()
            if not self._names:
                return
        if not states or len(states) != len(names):
            self.clear_selection()
            return
        if self.role == "focus":
            if not active or any(
                len(state.focus_bounding_boxes) != 1 for state in states
            ):
                self.clear_selection()
                return
            shape = states[-1].focus_bounding_boxes[0]
            shape_type = ctrl_shp.FOCUS_DEFINITION.name
        else:
            definition = editable_main(states[-1])
            if definition is None:
                self.clear_selection()
                return
            shape = states[-1].main_shapes[0].m_obj
            shape_type = definition.name

        # 表示タブだけで親を判定し、シェイプを別のjointへ付け替えた場合も区別する
        parent = states[-1].controller
        joint = self._category == "color" and parent.apiType() == om.MFn.kJoint
        same_parent = (
            self._joint is not None
            and self._joint.isValid()
            and self._joint.object() == parent
            if joint
            else self._joint is None
        )
        # 同じ代表のまま対象が変わったときも、未確定入力は引き継がない
        same_shape = (
            same_parent
            and self._shape is not None
            and self._shape.isValid()
            and self._shape.object() == shape
        )
        if not active:
            self._close_menu()
            self.value_drag.cancel()
            self.slider_edit.finish()
            if not same_shape or names != self._names:
                self.clear_selection()
            return
        if not same_shape or names != self._names:
            self.value_drag.cancel()
            self._multiple_joints = joint and any(
                states[i].controller.apiType() == om.MFn.kJoint
                for i in range(len(states) - 1)
            )
        if same_shape:
            if names != self._names:
                self._names = ()
                self._retyped = None
                self.slider_edit.finish()
                self._close_menu()
                self.selection.clear()
                # 代表の監視はそのまま使い、入力可否の変更で確定する前に下書きを捨てる
                for row in self.rows.values():
                    row.discard_pending_input()
                self._names = names
                self._sync_inputs()
            if not was_active and self._category in ("shape", "color"):
                # 再訪時は判定だけを再開し、有効状態が同じなら既存の行を再利用する
                if (
                    self._disabled_sections(self._expanded())
                    != self._disabled_groups
                ):
                    self._sync_visible_rows()
            return

        # シェイプの入れ替えは同じ名前でも実体で区別し、共通の通知を共有する
        self._names = ()
        self._shape = om.MObjectHandle(shape)
        self._joint = om.MObjectHandle(parent) if joint else None
        self._retyped = None
        self._close_menu()
        self.selection.clear()
        if self._shape_type != shape_type or joint != ("Joint" in self.groups):
            self.slider_edit.finish()
            self._active_names.clear()
            self._set_layout(shape_type)
        path = om.MDagPath.getAPathTo(shape)
        self._sync_rows(names, new_path=cast(str, path.fullPathName()))
        self._set_groups_visible(True)

    def _hidden_names(self, driver: str) -> tuple[str, ...]:
        """接続済みの方式から、この後の行で表示を省くものを決める。"""
        value = self.rows[driver].binding.view_model.value.value
        if self._category == "color":
            return ("overrideColor",) if value else _RGBA
        # 形状ごとに項目数が異なるEnumは、代表の定義にある項目名で判定する
        item = dict(self._attributes[driver].enum_items).get(int(value))
        if self._category == "draw":
            return _LINE_ONLY if item == "Fill" else ()
        return () if item == "AtEnds" else _PART_END_SIZES

    def _expanded(self) -> set[str]:
        """現在の形状にある区画のうち、開いているものだけを返す。"""
        return {
            key for key, group in self.groups.items() if group.is_expanded()
        }

    def _sync_rows(
        self, names: tuple[str, ...], *, new_path: str | None = None
    ) -> None:
        """代表変更時は見える行を付け替え、開閉や方式変更時は不足分だけを接続する。"""
        shape = self._shape
        if shape is None or not shape.isValid():
            return
        # 接続が完了するまで、入力欄から届いた通知はシーンに書き戻さない
        self._names = ()
        expanded = self._expanded()
        count = len(self.rows)
        path = new_path
        # 同時に接続する行では、同じシェイプの監視もまとめる
        with (
            shared_scalar_plug_nodes(),
            shared_plugs_events(share_node_callbacks=True),
        ):
            hidden: set[str] = set()
            off_groups: set[str] = set()
            for attr in self._binding_order:
                # 各グループの先頭で読んだ代表のチェック状態を詳細行に適用する
                name = attr.name
                group = attr.group_name
                if group in off_groups:
                    hidden.add(name)

                # Drawを閉じていてもTemplateの表示判定には描画方式が必要
                for_template = name == "drawStyle" and "Template" in expanded
                row = self.rows.get(name)
                if name in hidden or (
                    group not in expanded and not for_template
                ):
                    if row is not None and not row.binding.is_disposed:
                        row.discard_pending_input()
                        row.binding.dispose()
                    continue
                if (
                    new_path is not None
                    or row is None
                    or row.binding.is_disposed
                ):
                    # 非表示中の改名や階層変更を反映したパスを一度だけ取得する
                    if path is None:
                        node = om.MFnDagNode(shape.object())
                        path = cast(str, node.fullPathName())
                    # 共有シェイプの最初の親と、選択中の代表は一致するとは限らない
                    target = path
                    if group == "Joint":
                        assert self._joint is not None
                        parent = om.MFnDagNode(self._joint.object())
                        target = cast(str, parent.fullPathName())
                    self._bind_row(target, attr)
                # 展開時は新しく接続した代表の方式で、後続の行の要否を決める
                if name == self._visibility_driver:
                    hidden.update(self._hidden_names(name))
                elif (
                    name == _GROUP_SWITCHES.get(group)
                    and not self.rows[name].binding.view_model.value.value
                ):
                    off_groups.add(group)

        if len(self.rows) != count:
            self._place_rows()
        self._names = names
        self._update_visible_rows(expanded, hidden)
        if path is not None:
            self._sync_steps()
            self._sync_inputs()

    def _place_rows(self) -> None:
        """初めて作った行を定義順に挿入し、範囲選択の順も揃える。"""
        positions = dict.fromkeys(self._layouts, 0)
        for name, attr in self._attributes.items():
            group = self._layout_key(attr)
            layout = self._layouts[group]
            # 辞書への参照を保ったまま、生成済みの行だけを定義順に並べ直す
            row = self.rows.pop(name, None)
            if row is not None:
                self.rows[name] = row
                if layout.indexOf(row) < 0:
                    layout.insertWidget(positions[group], row)
                positions[group] += 1

            # RGBから初めて開いた場合も、色見本は番号欄とRGB欄の間に置く
            if name == "overrideColor" and "overrideEnabled" in self.rows:
                if self.colors is None:
                    self.colors = ColorControls(
                        self.sections[group].content_widget
                    )
                    self.colors.color_chosen.connect(self._request_color)
                    # 各色ボタンの右クリックも色見本全体で受け取る
                    use_row_context_menu(self.colors)
                    self.colors.setContextMenuPolicy(
                        qt.Qt.ContextMenuPolicy.CustomContextMenu
                    )
                    self.colors.customContextMenuRequested.connect(
                        self._show_color_menu
                    )
                    layout.insertWidget(positions[group], self.colors)
                positions[group] += 1
        if self.colors is not None:
            width = max(
                row.name_label.minimumWidth() for row in self.rows.values()
            )
            for row in self.rows.values():
                row.name_label.setMinimumWidth(width)

    def _bind_row(self, path: str, attr: ctrl_shp.AttributeDefinition) -> None:
        """同じ入力形式なら行を残し、表示精度などが変わった行だけ作り直す。"""
        binding = _binding(path, attr, self)
        old = self.rows.get(attr.name)
        if old is None and attr.name in self._spare_rows:
            old = self._spare_rows.pop(attr.name)
            self.rows[attr.name] = old
            old.set_wheel_editing_without_focus(self._wheel_editing)
        previous = old.binding if old is not None else None
        try:
            if old is None or not old.try_set_binding(binding):
                self._create_row(path, attr, binding, old)
            binding.state_changed.connect(partial(self._sync_input, attr.name))
            # Qtの入力途中の値ではなく、外部変更も含む代表の確定値で判定する
            if (
                attr.name in _GROUP_SWITCHES.values()
                or attr.name == self._visibility_driver
            ):
                binding.view_model.value.changed.connect(
                    self._sync_visible_rows
                )
            elif attr.name == "overrideDisplayType":
                binding.view_model.value.changed.connect(
                    self._display_type_changed
                )
            elif attr.name == "overrideColor" or attr.name in RGB_NAMES:
                binding.view_model.value.changed.connect(self._sync_color)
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
        """表示タブの短縮名を優先し、指定のない属性はMayaの表示名を使う。"""
        layout = self._layouts[self._layout_key(attr)]
        mode = attr.name == "overrideRGBColors"
        label = _DISPLAY_LABELS.get(attr.name)
        if label is None:
            label = cmds.attributeName(f"{path}.{attr.attr_path}", nice=True)
        row = MayaAttributeRow(
            label,
            binding,
            layout.parentWidget(),
            bool_labels=_COLOR_MODES if mode else None,
            slider_range=(0.0, 1.0) if attr.name in RGB_NAMES else None,
            wheel_editing_without_focus=self._wheel_editing,
            edit_handler=partial(self._request_edit, attr.name),
        )
        _fit_shape_row(row)
        use_row_context_menu(row.editor)
        row.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(
            partial(self._show_row_menu, attr.name)
        )
        if isinstance(row.editor, FloatValueStepSpinBox):
            row.step_changed.connect(partial(self._apply_step, attr.name))
            spin = row.editor.spin_box
            # 共通部品が単位別に設定した初期値を、個人設定の復元前に控える
            unit = spin.view_model.presentation.unit_kind
            self._default_steps[self._step_key(attr.name, unit)] = (
                row.editor.singleStep()
            )
        if isinstance(row.editor, (FloatSliderSpinBox, IntSliderSpinBox)):
            # ドラッグやキーリピートの終了・中断を同じUndo区間へ結び付ける
            slider = row.editor.slider
            slider.editStarted.connect(self.slider_edit.begin)
            slider.editFinished.connect(self.slider_edit.finish)
            self.slider_edit.finished.connect(slider.finish_edit)
        if isinstance(row.editor, _NUMERIC_EDITORS):
            spin = row.editor.spin_box
            # 値欄だけで演算を受け付け、代表値への自動適用は行わない
            spin.setArithmeticRequestHandler(
                partial(self._request_arithmetic, attr.name)
            )
            # Mayaのバージョンごとに異なるfindChildの戻り値型をここで揃える
            line = cast(qt.QLineEdit | None, spin.findChild(qt.QLineEdit))
            if isinstance(line, qt.QLineEdit):
                line.textEdited.connect(partial(self._track_input, attr.name))
                spin.editingFinished.connect(
                    partial(self._finish_input, attr.name)
                )
        if isinstance(row.editor, (EnumComboBox, BoolComboBox)):
            # プルダウンは項目の再選択時にも代表の可否で入力欄を描き直す
            sync_input = partial(self._sync_input, attr.name)
            row.editor.currentIndexChanged.connect(sync_input)
            row.editor.activated.connect(sync_input)
        if old is not None:
            if (index := layout.indexOf(old)) >= 0:
                layout.insertWidget(index, row)
                layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.rows[attr.name] = row

    @qt.Slot()
    def _sync_color(self) -> None:
        """外部編集やUndoも含む確定値で選択枠と色見本を同期する。"""
        if not self._names or self.colors is None:
            return
        # 無効な区画でも、表示中の色見本を代表の実値に同期する
        index_row = self.rows.get("overrideColor")
        red_row = self.rows.get("overrideColorR")
        if index_row is not None and not index_row.binding.is_disposed:
            index = self.rows["overrideColor"].binding.view_model.value.value
            self.colors.index_palette.set_current_index(int(index))
        elif red_row is not None and not red_row.binding.is_disposed:
            self.colors.set_rgb(
                *(
                    float(self.rows[name].binding.view_model.value.value)
                    for name in RGB_NAMES
                )
            )

    def linked_settings(self, source: str) -> dict[str, bool] | None:
        """表示タイプでは上書きだけ、色では上書きとモードを連動させる。"""
        if self._category != "color":
            return None
        if source == "overrideDisplayType":
            return {"overrideEnabled": True}
        rgb = source in _RGBA
        if not rgb and source != "overrideColor":
            return None
        return {"overrideEnabled": True, "overrideRGBColors": rgb}

    def _request_color(
        self, values: dict[str, ctrl_shp.AttributeValue]
    ) -> None:
        """パレットとピッカーでは属性行の選択に関係なく一括適用する。"""
        if not self._names or "overrideRGBColors" not in self._active_names:
            return
        if values.keys() <= self._active_names:
            self.edit_requested.emit(tuple(values), values)

    @qt.Slot()
    def _sync_visible_rows(self) -> None:
        """開閉や代表の方式変更で新たに表示する行に最新の入力状態を反映する。"""
        if not self._names:
            return
        self._close_menu()
        try:
            self._sync_rows(self._names)
        except (ValueError, RuntimeError, TypeError) as error:
            # 展開時の接続に失敗した場合も、代表切り替え時と同じく監視を解除する
            self.clear_selection()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    @qt.Slot()
    def _display_type_changed(self) -> None:
        """非表示中やTemplateとReferenceの間では選択対象を組み直さない。"""
        if self._active_tab and self._names:
            if (
                self._disabled_sections(self._expanded())
                != self._disabled_groups
            ):
                self._sync_visible_rows()

    def _explain_line(self, group: ctrl_shp.LineGroup) -> bool:
        """見出しだけの状態でも、現在の代表で理由と初期化の可否を調べる。"""
        shape = self._shape
        if not self._names or shape is None or not shape.isValid():
            return False
        enabled = ctrl_shp.line_is_effective(
            self._shape_type, group, shape.object()
        )
        self._set_reason(group, enabled)
        return enabled

    def _set_reason(self, group: str, enabled: bool) -> None:
        """見出しは操作できるままにし、入力できない理由を表示する。"""
        box = (
            self.sections[group]
            if group in self.sections
            else self._all_groups[group]
        )
        message = "" if enabled else _DISABLED_REASONS[group]
        box.setToolTip(message)
        box.header_widget.setToolTip(message)

    def _disabled_sections(self, expanded: set[str]) -> set[str]:
        """開いた区画に必要な代表の条件だけを調べる。"""
        if self._lines is not None and self._shape is not None:
            if not self._active_tab:
                return self._disabled_groups
            disabled = self._lines.sync(
                self._shape, self._shape_type, expanded
            )
            # Wide と補助線の通知順は一定でない。中央に戻す間も操作元を維持する
            if self._drag_wide_and_guide and self.value_drag.is_active:
                disabled.discard("GuideLine")
            return disabled
        if "DrawOverride" in expanded:
            display = self.rows["overrideDisplayType"].binding
            if display.view_model.value.value != 0:
                return {"Color"}
        return set()

    def _update_visible_rows(
        self, expanded: set[str], hidden: set[str]
    ) -> None:
        """表示中の行のうち、有効な区画だけを選択とドラッグの対象にする。"""
        disabled = self._disabled_sections(expanded)
        # フォーカスを失った数値欄から古い入力が確定される前に対象を更新する
        active = {
            name: row.name_label
            for name, row in self.rows.items()
            if name not in hidden
            and self._attributes[name].group_name in expanded
            and (
                not disabled
                or self._layout_key(self._attributes[name]) not in disabled
            )
        }
        self._active_names = set(active)
        # 無効化でフォーカスが移る前に、対象外になった入力の下書きを破棄する
        if disabled - self._disabled_groups:
            for name, row in self.rows.items():
                if self._layout_key(self._attributes[name]) in disabled:
                    row.discard_pending_input()
        self._disabled_groups = disabled
        for group in LINE_GROUPS:
            if group in expanded:
                enabled = group not in disabled
                self.groups[group].content_widget.setEnabled(enabled)
                self._set_reason(group, enabled)
        if self.colors is not None and "DrawOverride" in expanded:
            enabled = "Color" not in disabled
            self.sections["Color"].content_widget.setEnabled(enabled)
            self._set_reason("Color", enabled)
            self.colors.set_rgb_mode("overrideColor" in hidden)
            self._sync_color()
        # 方式の仮反映で行が入れ替わっても、ドラッグと開始時の選択を保つ
        self._drag_rows_pending = self.value_drag.is_active
        if not self._drag_rows_pending:
            targets: dict[str, tuple[qt.QWidget, ValueDragField]] = {}
            fields: dict[str, tuple[FieldSelectionTarget, ...]] = {}
            for name, label in active.items():
                editor = self.rows[name].editor
                if isinstance(editor, _NUMERIC_EDITORS):
                    targets[name] = (label, editor.spin_box)
                    if isinstance(
                        editor, (FloatValueStepSpinBox, IntValueStepSpinBox)
                    ):
                        fields[name] = (editor.spin_box, editor.step_spin_box)
                    else:
                        fields[name] = (editor.spin_box,)
                elif isinstance(
                    editor, (BoolCheckBox, BoolComboBox, EnumComboBox)
                ):
                    targets[name] = (label, editor)
            self.selection.set_rows(
                active, fields=fields, field_names=self._field_names
            )
            # 後から取り付けた監視が名前欄の左押下の方向を先に判定する
            self.value_drag.set_rows(targets)
        if self._retyped is not None and self._retyped[0] not in active:
            self._retyped = None

        # 先頭のチェックと方式で決まる表示状態を、選択対象の更新後に反映する
        for name, row in self.rows.items():
            if self._attributes[name].group_name not in expanded:
                continue
            if row.isHidden() != (name in hidden):
                row.setVisible(name not in hidden)

    def _discard_field_draft(self, name: str) -> None:
        """縦選択の開始前に入力した値やStepを、新しい範囲に反映させない。"""
        self._retyped = None
        self.rows[name].discard_pending_input()

    def _field_names(self, source: str, column: int) -> tuple[str, ...]:
        """Stepは単位を問わず、値欄は入力中の演算に合う属性だけを強調する。"""
        if column == 1:
            return self._input_names(source)
        editor = self.rows[source].editor
        assert isinstance(editor, _NUMERIC_EDITORS)
        if editor.spin_box.cleanText().lstrip().startswith(("*=", "/=")):
            names = self.numeric_input_names(source)
        else:
            names = self._matching_names(source)
        return tuple(
            name for name in names if self.rows[name].binding.writable_count
        )

    def focusNextPrevChild(self, next: bool) -> bool:
        """Tabでは表示順に移動し、入力欄の無効化ではスクロール位置を保つ。"""
        # 置換で旧シェイプの行が順に無効になると、Qtは末尾まで次の欄を探す
        current = qt.QApplication.focusWidget()
        if current and not current.isEnabled() and self.isAncestorOf(current):
            self.setFocus(qt.Qt.FocusReason.OtherFocusReason)
            return True

        target = MayaAttributeRow.focus_adjacent(
            self.rows.values(), forward=next
        )
        if target is None:
            return super().focusNextPrevChild(next)
        self.ensureWidgetVisible(target)
        return True

    def begin_drag_rows(self, names: tuple[str, ...]) -> None:
        """Wide と Guide Line を同時に操作する間だけ区画の無効化を待つ。"""
        self._drag_wide_and_guide = "wide" in names and "guideLine" in names

    def can_commit_drag(self, names: tuple[str, ...]) -> bool:
        """操作元以外の編集対象も含め、外部から無効になった区画を確認する。"""
        disabled = self._disabled_groups
        if self._lines is not None and (
            "guideLine" in names or "offsetLine" in names
        ):
            # 通知をまとめるタイマーよりも先に解放された場合も実値で判定する
            disabled = self._disabled_sections(self._expanded())
            # Wide を同時に OFF にした結果だけは、両方を一括で確定する
            if (
                self._drag_wide_and_guide
                and not self.rows["wide"].binding.view_model.value.value
            ):
                disabled.discard("GuideLine")
            if disabled != self._disabled_groups:
                self._drag_rows_pending = True
        return not disabled or all(
            self._layout_key(self._attributes[name]) not in disabled
            for name in names
        )

    def finish_drag_rows(self) -> None:
        """仮反映中に入れ替わった行を、確定または復元した状態で登録し直す。"""
        deferred = self._drag_wide_and_guide
        self._drag_wide_and_guide = False
        if self._drag_rows_pending or deferred:
            self._sync_visible_rows()

    def _input_names(self, source: str) -> tuple[str, ...]:
        """未選択の行から始めた入力は、その行だけに適用する。"""
        selected = self.selection.selected_names()
        return selected if source in selected else (source,)

    def _matching_names(self, source: str) -> tuple[str, ...]:
        """操作元と型・単位・列挙定義の一致する入力先を返す。"""
        definition = self._attributes[source]
        return tuple(
            name
            for name in self._input_names(source)
            if self._attributes[name].attr_type == definition.attr_type
            and self._attributes[name].unit == definition.unit
            and self._attributes[name].enum_items == definition.enum_items
            # カラーモードは同じbool型の有効スイッチから独立して扱う
            and (name == "overrideRGBColors")
            == (source == "overrideRGBColors")
        )

    def numeric_input_names(self, source: str) -> tuple[str, ...]:
        """乗除算・倍率ドラッグ・正負反転で、単位を問わず有効な数値行を返す。"""
        if source not in self._active_names:
            return ()
        return tuple(
            name
            for name in self._input_names(source)
            if isinstance(self.rows[name].editor, _NUMERIC_EDITORS)
        )

    def drag_input_names(
        self, source: str, mode: ValueDragMode
    ) -> tuple[str, ...]:
        """数値の加減算は同じ型と単位、倍率は全数値、真偽・列挙は同じ型を選ぶ。"""
        if source not in self._active_names:
            return ()
        if mode == "multiply":
            return self.numeric_input_names(source)
        if mode == "step":
            # 行選択の順は変えず、ラダーの通知順だけ操作元を先頭にする
            return (
                source,
                *(
                    name
                    for name in self._matching_names(source)
                    if name != source
                ),
            )

        # 相対移動では列挙の項目定義や真偽値の表示形式が異なっても扱える
        return tuple(
            name
            for name in self._input_names(source)
            if self._attributes[name].attr_type == mode
        )

    def drag_increments(
        self, names: tuple[str, ...]
    ) -> dict[str, int | float]:
        """各値欄のホイール1段分を、開始時の表示単位から公開単位へ戻す。"""
        increments: dict[str, int | float] = {}
        for name in names:
            row = self.rows[name]
            editor = row.editor
            if not isinstance(editor, _NUMERIC_EDITORS):
                raise TypeError(f"数値属性を指定してください。{name}")
            step = editor.spin_box.singleStep()
            if isinstance(row.binding, MayaFloatPlugsBinding):
                step = row.binding.view_model.presentation.from_display(step)
            increments[name] = step
        return increments

    def refresh_values(self, names: tuple[str, ...]) -> None:
        """仮反映・確定・取消後の実値で代表の入力欄を更新する。"""
        if not self._names:
            return
        for name in names:
            row = self.rows.get(name)
            if row is not None and not row.binding.is_disposed:
                row.binding.refresh()

    def _request_edit(self, source: str, edit: MayaAttributeEdit) -> None:
        """絶対値やStepの入力を、操作元と互換性のある行へまとめて渡す。"""
        self._retyped = None
        if self._names and source in self._active_names:
            self.edit_requested.emit(self._matching_names(source), edit)

    def _request_arithmetic(
        self, source: str, operator: ArithmeticOperator, operand: int | float
    ) -> None:
        """確定した演算を、各シェイプの実値で計算するために一度だけ渡す。"""
        self._retyped = None
        if not self._names or source not in self._active_names:
            return
        names = (
            self._matching_names(source)
            if operator in ("+=", "-=")
            else self.numeric_input_names(source)
        )
        self.edit_requested.emit(names, ArithmeticEdit(operator, operand))

    def _track_input(self, name: str, text: str) -> None:
        """演算に合わせて強調範囲を更新し、同値の明示入力を確定まで記録する。"""
        self.selection.refresh_field_selection()
        self._retyped = None
        editor = self.rows[name].editor
        if isinstance(editor, _NUMERIC_EDITORS):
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
            row.editor, _NUMERIC_EDITORS
        ):
            return
        display = row.editor.spin_box.value()
        if pending[1] == display:
            value = (
                row.binding.view_model.presentation.from_display(display)
                if isinstance(row.binding, MayaFloatPlugsBinding)
                else display
            )
            self._request_edit(
                name, MayaAttributeEdit("value", value, display)
            )

    def _step_key(
        self, name: str, unit: FloatUnitKind
    ) -> tuple[str, FloatUnitKind]:
        """保存済みの属性パスを優先し、新しい属性は末端名と単位で区別する。"""
        return self._step_paths.get(name, name), unit

    def _step_keys(
        self, names: tuple[str, ...]
    ) -> set[tuple[str, FloatUnitKind]]:
        """選択行のうち、Step欄を持つ行の共通設定キーを取得する。"""
        keys: set[tuple[str, FloatUnitKind]] = set()
        for name in names:
            row = self.rows[name]
            if isinstance(row.editor, FloatValueStepSpinBox):
                unit = row.editor.spin_box.view_model.presentation.unit_kind
                keys.add(self._step_key(name, unit))
        return keys

    def _apply_step(self, source: str, value: float | None) -> None:
        """表示Stepを共有し、Noneなら選択行をそれぞれの既定値に戻す。"""
        if not self._names or source not in self._active_names:
            return
        keys = self._step_keys(self._input_names(source))
        entries = [
            entry
            for entry in self.step_profile.entries
            if (entry.key, entry.unit_kind) not in keys
        ]
        if value is not None:
            entries.extend(
                FloatStepSetting(path, unit, value)
                for path, unit in keys
                if value != self._default_steps[path, unit]
            )
        self.step_profile.replace_entries(entries)

    def _sync_steps(self) -> None:
        """復元やリセットの通知を新しい一括入力として扱わない。"""
        if not self._names:
            return
        for name, row in self.rows.items():
            editor = row.editor
            if row.binding.is_disposed or not isinstance(
                editor, FloatValueStepSpinBox
            ):
                continue
            unit = editor.spin_box.view_model.presentation.unit_kind
            key = self._step_key(name, unit)
            value = self.step_profile.single_step(*key)
            step = value if value is not None else self._default_steps[key]
            if editor.singleStep() != step:
                with qt.QtCore.QSignalBlocker(row):
                    editor.setSingleStep(step)

    def _close_menu(self) -> None:
        """選択変更前のメニューが新しい対象に作用しないようにする。"""
        if self.colors is not None:
            self.colors.close_picker()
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

    def _extend_group_menu(self, group: str, menu: qt.QMenu) -> None:
        """見出しの範囲だけを、非表示の属性も含めて初期化する。"""
        self._close_menu()
        self._menu = menu
        if group in self.sections:
            # 固定見出しでは上書きの有効状態や別の区画の値を維持する
            names = _OVERRIDE_SECTIONS[group]
            edit: GroupReset | Literal["reset"] = "reset"
        else:
            # 代表の属性名は表示更新に使い、初期化する属性は本体ごとに解決する
            names = tuple(
                name
                for name, attr in self._attributes.items()
                if attr.group_name == group
            )
            edit = GroupReset(group)

        def enabled() -> bool:
            """折りたたみ中の補助線も、メニューの表示時と操作時に確認する。"""
            if group == "GuideLine" or group == "OffsetLine":
                return self._explain_line(group)
            return group not in self._disabled_groups

        def reset() -> None:
            """メニュー表示中に無効になった設定を保持する。"""
            if enabled():
                self.edit_requested.emit(names, edit)

        add_menu_section(menu, "属性")
        self._add_action(
            menu,
            "初期値に戻す",
            reset,
            enabled=enabled(),
        )

    def create_row_menu(self, name: str) -> qt.QMenu:
        """右クリックした行を含む選択の操作とStep設定、ビューの設定を作る。"""
        self._close_menu()
        self.selection.select_for_menu(name)
        menu = qt.QMenu(self)
        if name not in self._active_names:
            return menu
        selected = self.selection.selected_names()
        self._menu = menu
        add_menu_section(menu, "属性")
        self._add_action(
            menu,
            "表示されている値に揃える",
            partial(self.edit_requested.emit, selected, "align"),
            enabled=len(self._names) > 1,
        )
        numeric = self.numeric_input_names(name)
        self._add_action(
            menu,
            "正負を反転する",
            partial(self.edit_requested.emit, numeric, "negate"),
            enabled=bool(numeric) and self._can_negate(self._names, numeric),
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
            partial(self._apply_step, name, None),
            enabled=any((e.key, e.unit_kind) in keys for e in saved),
        )
        self._add_action(
            steps,
            "初期値に戻す: 全ての属性",
            self.step_profile.clear,
            enabled=bool(saved),
        )
        add_selection_highlighting_menu(menu)
        return menu

    def _show_color_menu(self, position: qt.QPoint) -> None:
        """色見本では属性行の選択を保ち、ビューの操作だけを表示する。"""
        if (
            self.colors is None
            or "overrideRGBColors" not in self._active_names
        ):
            return
        self._close_menu()
        menu = qt.QMenu(self)
        self._menu = menu
        add_selection_highlighting_menu(menu)
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.colors.mapToGlobal(position))

    def _show_row_menu(self, name: str, position: qt.QPoint) -> None:
        """入力欄からの右クリックも属性名と同じメニューにまとめる。"""
        row = self.rows[name]
        menu = self.create_row_menu(name)
        menu.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(row.mapToGlobal(position))

    @qt.Slot()
    def _sync_inputs(self) -> None:
        """代表または対象の切り替え時だけ全行の一括入力可否を更新する。"""
        for name in self.rows:
            self._sync_input(name)

    def _sync_input(self, name: str, *_args: object) -> None:
        """代表がロック・接続中でも、他の選択先への入力を受け付ける。"""
        # 編集可否は操作時にEditorが全対象で検証する。状態帯は代表のまま保つ
        row = self.rows[name]
        binding = row.binding
        if binding.is_disposed:
            return
        editor = row.editor
        multiple = (
            self._multiple_joints
            if self._attributes[name].group_name == "Joint"
            else len(self._names) > 1
        ) and binding.target_states[0].is_available
        if isinstance(editor, (FloatSliderSpinBox, IntSliderSpinBox)):
            editor.slider.set_delegate_input_enabled(multiple)
        if binding.writable_count:
            return
        # 複数選択用に許可した入力を単独選択へ持ち越さない。Step欄は維持する
        if isinstance(editor, _NUMERIC_EDITORS):
            editor.spin_box.setEnabled(multiple)
        else:
            editor.setEnabled(multiple)
