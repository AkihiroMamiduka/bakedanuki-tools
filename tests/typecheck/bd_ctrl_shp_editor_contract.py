# coding: utf-8
"""シェイプエディターをPythonとUIから利用する際の公開型を固定する。"""

from typing import Literal, assert_type

from bd_tools import bd_ctrl_shp_editor
from bd_tools.bd_ctrl_shp_editor import (
    ControllerEntry,
    ControllerQuery,
    CtrlShpEditorWindow,
    Editor,
    EditorDeformInputs,
    Group,
    GroupMove,
    MoveConflict,
    MovePreview,
    SearchTarget,
)
from bd_util.maya import ctrl_shp
from bd_util.maya.ui import MayaAttributeRow, ToolMenuBar
from bd_util.ui import (
    AttributeRowSelection,
    CollapsibleGroup,
    FloatStepProfile,
    GroupBox,
    TreeWidget,
    UnfocusedWheelMenu,
    qt,
)

editor = bd_ctrl_shp_editor.Editor()
assert_type(editor, Editor)
assert_type(editor.namespace, str)
assert_type(editor.namespaces(), tuple[str, ...])
assert_type(editor.set_namespace("Rig"), None)
assert_type(editor.can_add_selection(), bool)
assert_type(editor.add_selection(), None)
assert_type(editor.refresh_names(), None)
group = editor.create_group("Arm")
assert_type(group, Group)
assert_type(group.name, str)
assert_type(group.long_name, str)
assert_type(group.rename("Arm"), None)
assert_type(editor.create_group(parent=group), Group)
assert_type(editor.add_selection(parent=group), None)
assert_type(editor.add_controllers("arm", "hand", parent=group), None)
assert_type(editor.children(parent=group), tuple[Group | ControllerEntry, ...])
assert_type(
    editor.tree_rows(),
    tuple[tuple[Group | None, Group | ControllerEntry], ...],
)
assert_type(editor.entries(), tuple[ControllerEntry, ...])
assert_type(editor.entries()[0].name, str)
assert_type(editor.entries()[0].exists, bool)
query = editor.controller_query()
assert_type(query, ControllerQuery)
assert_type(query.selected_keys(), tuple[object, ...])
assert_type(
    query.tree_rows(), tuple[tuple[Group | None, Group | ControllerEntry], ...]
)
assert_type(query.shape_states("arm"), tuple[ctrl_shp.ShapeState, ...])
assert_type(query.shape_summaries("arm"), tuple[ctrl_shp.ShapeSummary, ...])
assert_type(query.shape_summaries("arm")[0].focus_is_first, bool | None)
assert_type(
    query.deform_states("arm", role="focus"),
    tuple[ctrl_shp.DeformInputState, ...],
)
assert_type(query.preview_shape("arm", shape_type=None), ctrl_shp.ShapePreview)
assert_type(
    query.preview_shapes("arm", "hand"),
    dict[ctrl_shp.ShapeName | None, ctrl_shp.ShapePreview],
)
assert_type(
    query.preview_deformable("arm", deformable=True), ctrl_shp.ShapePreview
)
assert_type(query.preview_focus("arm", enabled=True), ctrl_shp.ShapePreview)
assert_type(query.preview_move_focus_first("arm"), ctrl_shp.ShapePreview)
assert_type(editor.entries()[0].key, object)
assert_type(editor.controller_names(group, "arm"), tuple[str, ...])
states = editor.shape_states("hand", group)
assert_type(states, tuple[ctrl_shp.ShapeState, ...])
assert_type(states[0].controller_name, str)
assert_type(states[0].shape_type, ctrl_shp.ShapeName | None)
assert_type(states[0].deformable, bool | None)
assert_type(states[0].has_focus_bounding_box, bool)
assert_type(states[0].focus_deformable, bool | None)
assert_type(states[0].focus_is_first, bool | None)
assert_type(
    editor.capture_settings(group, "arm"),
    dict[str, ctrl_shp.ControllerSettings],
)
main = editor.capture_settings("arm")["arm"].main
assert_type(main, ctrl_shp.MainSettings | None)
if main is not None:
    assert_type(main.shape_type, ctrl_shp.ShapeName)
assert_type(
    query.preview_shape("arm", shape_type="Cube", deformable=True),
    ctrl_shp.ShapePreview,
)
assert_type(
    editor.preview_shape(group, shape_type="Cube", deformable=False),
    ctrl_shp.ShapePreview,
)
assert_type(
    editor.set_shape(group, shape_type=ctrl_shp.names.CUBE, deformable=True),
    None,
)
assert_type(
    editor.preview_deformable("arm", group, role="focus", deformable=True),
    ctrl_shp.ShapePreview,
)
assert_type(editor.set_deformable(group, deformable=False, role="main"), None)
assert_type(
    editor.preview_focus("arm", group, enabled=False), ctrl_shp.ShapePreview
)
assert_type(editor.set_focus(group, "arm", enabled=True), None)
assert_type(
    editor.preview_move_focus_first("arm", group), ctrl_shp.ShapePreview
)
assert_type(editor.move_focus_first(group, "arm"), None)
assert_type(
    editor.fit_focus("arm", group, mode="contain"),
    ctrl_shp.AttributeEditResult,
)
assert_type(editor.copy_deformation_to_focus(group, "arm"), None)
inputs = editor.deform_inputs(role="focus")
assert_type(inputs, EditorDeformInputs)
assert_type(inputs.states(group, "arm"), tuple[ctrl_shp.DeformInputState, ...])
assert_type(
    inputs.set_sources(
        group, sources={"deformScaleX": "driver.scaleX", "deformScaleY": None}
    ),
    None,
)
assert_type(
    inputs.mode("arm", group="deformScale"),
    Literal["compound", "components", "mixed"] | None,
)
assert_type(
    inputs.candidate("arm", destination="deformScaleY"),
    ctrl_shp.DeformConnection | None,
)
assert_type(inputs.set_type(group, "arm", deform_type=1), None)
assert_type(
    inputs.set_mode(group, group="deformScale", mode="components"), None
)
assert_type(
    inputs.connect("arm", destination="deformScaleY", source="driver.scaleY"),
    None,
)
assert_type(inputs.disconnect(group, destination="deformScaleY"), None)
assert_type(inputs.reconnect("arm", destination="deformScaleY"), None)
assert_type(inputs.reset(group), None)
assert_type(
    inputs.restore(group, settings={"arm": ctrl_shp.DeformationSettings(1)}),
    None,
)
shape_preview = editor.preview_shape("hand", group, shape_type="Cube")
assert_type(shape_preview, ctrl_shp.ShapePreview)
assert_type(shape_preview.can_apply, bool)
assert_type(shape_preview.would_change, bool)
assert_type(shape_preview.changes, tuple[ctrl_shp.ShapeChange, ...])
assert_type(shape_preview.errors, tuple[ctrl_shp.ShapeChange, ...])
assert_type(shape_preview.changes[0].controller_name, str)
assert_type(
    shape_preview.changes[0].action,
    Literal["create", "replace", "delete", "unchanged", "reorder"],
)
assert_type(shape_preview.changes[0].reason, str | None)
assert_type(editor.set_shape("hand", group, shape_type="Cube"), None)
values = editor.get_values("hand", group, names=("geoScaleX", "axis1"))
assert_type(values, dict[str, dict[str, ctrl_shp.AttributeValue]])
assert_type(values["hand"]["axis1"], bool | int | float)
attributes = editor.attribute_editability(group, "arm", names="size")
assert_type(attributes, tuple[ctrl_shp.AttributeTarget, ...])
assert_type(attributes[0].editable, bool)
assert_type(attributes[0].reason, str | None)
edit = editor.set_values(
    group, "arm", values={"geoScaleX": 1.5, "drawStyle": 0, "fin": True}
)
assert_type(edit, ctrl_shp.AttributeEditResult)
assert_type(edit.changed, tuple[ctrl_shp.AttributeTarget, ...])
assert_type(edit.unchanged, tuple[ctrl_shp.AttributeTarget, ...])
assert_type(edit.skipped[0].controller_name, str)
assert_type(
    editor.add_values(group, values={"size": -0.1}),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.multiply_values(
        "arm", group, values={"size": 1.5, "geoScaleX": -2}
    ),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.divide_values(group, values={"overrideColor": 6, "size": 1.5}),
    ctrl_shp.AttributeEditResult,
)
assert_type(editor.can_negate_values(group, names="geoOffsetX"), bool)
linked = {"overrideEnabled": True, "overrideRGBColors": True}
for operation in (
    editor.set_values,
    editor.add_values,
    editor.multiply_values,
    editor.divide_values,
):
    assert_type(
        operation(group, values={"overrideColorA": 0.5}, linked_values=linked),
        ctrl_shp.AttributeEditResult,
    )
assert_type(
    editor.begin_value_drag_edit(
        group, names="overrideColorA", linked_values=linked
    ),
    ctrl_shp.ValueDragEdit,
)
assert_type(
    editor.begin_scale_edit(
        group, names="overrideColorA", linked_values=linked
    ),
    ctrl_shp.ValueScaleEdit,
)
drag_edit = editor.begin_value_drag_edit(group, names=("geoScaleX", "size"))
assert_type(drag_edit, ctrl_shp.ValueDragEdit)
assert_type(
    drag_edit.preview_steps(2, increments={"geoScaleX": 0.1, "size": 0.5}),
    None,
)
assert_type(drag_edit.preview_deltas({"geoScaleX": 0.1, "size": 0.5}), None)
assert_type(drag_edit.cancel(), None)
bool_edit = editor.begin_value_drag_edit("arm", names="fin")
assert_type(bool_edit.preview_bool(None), None)
assert_type(bool_edit.commit(), ctrl_shp.AttributeEditResult)
scale_edit = editor.begin_scale_edit(group, names=("geoScaleX", "size"))
assert_type(scale_edit, ctrl_shp.ValueScaleEdit)
assert_type(scale_edit.preview(1.25), float)
assert_type(scale_edit.cancel(), None)
assert_type(
    editor.negate_values(group, names=("geoOffsetX", "geoRotateY")),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.reset_values(group, names="size", groups=("Axis", "Draw")),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.get_values("arm", group, role="focus"),
    dict[str, dict[str, ctrl_shp.AttributeValue]],
)
assert_type(
    editor.attribute_editability(group, role="focus", names="showShape"),
    tuple[ctrl_shp.AttributeTarget, ...],
)
for operation in (
    editor.set_values,
    editor.add_values,
    editor.multiply_values,
    editor.divide_values,
):
    assert_type(
        operation(group, values={"offset1P": 0.5}, role="focus"),
        ctrl_shp.AttributeEditResult,
    )
assert_type(
    editor.can_negate_values(group, names="offset1P", role="focus"), bool
)
assert_type(
    editor.negate_values(group, names="offset1P", role="focus"),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.reset_values(group, groups="Offset", role="focus"),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.begin_value_drag_edit(group, names="axis1", role="focus"),
    ctrl_shp.ValueDragEdit,
)
assert_type(
    editor.begin_scale_edit(group, names="offset1P", role="focus"),
    ctrl_shp.ValueScaleEdit,
)
assert_type(
    editor.get_values(group, role="joint"),
    dict[str, dict[str, ctrl_shp.AttributeValue]],
)
assert_type(
    editor.attribute_editability(group, names="drawStyle", role="joint"),
    tuple[ctrl_shp.AttributeTarget, ...],
)
assert_type(
    editor.set_values(group, values={"drawStyle": 2}, role="joint"),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.reset_values(group, groups="Joint", role="joint"),
    ctrl_shp.AttributeEditResult,
)
assert_type(
    editor.begin_value_drag_edit(group, names="drawStyle", role="joint"),
    ctrl_shp.ValueDragEdit,
)
assert_type(editor.search_controllers("hand"), tuple[str, ...])
targets: tuple[SearchTarget, ...] = ("all", "controller", "group")
for target in targets:
    assert_type(
        editor.search_controllers(
            "arm hand", target=target, parent=group, include_missing=True
        ),
        tuple[str, ...],
    )
assert_type(editor.search_groups("arm", parent=group), tuple[Group, ...])
assert_type(editor.select_controllers(group, "arm"), None)
assert_type(editor.select_with_paths(group, "arm"), tuple[str, ...])
assert_type(editor.selected_names(), tuple[str, ...])
assert_type(editor.rename_group(group, "L"), None)
assert_type(editor.move_items("arm", parent=group, index=0), None)
preview = editor.preview_move(group, "hand", parent=None, index=0)
assert_type(preview, MovePreview)
assert_type(preview.has_conflicts, bool)
assert_type(preview.would_change, bool)
assert_type(preview.renames, tuple[GroupMove, ...])
assert_type(preview.merges, tuple[GroupMove, ...])
assert_type(preview.renames[0].source, str)
assert_type(preview.merges[0].destination, str)
policies: tuple[MoveConflict, ...] = ("error", "rename", "merge")
for policy in policies:
    assert_type(editor.move_items(group, "hand", conflict=policy), None)
assert_type(editor.group_items(group, "hand", name="Body"), Group)
assert_type(editor.ungroup(group), None)
assert_type(editor.remove_controllers("arm", "hand"), None)
assert_type(editor.empty_groups(), tuple[Group, ...])
assert_type(editor.remove_empty_groups(), None)

window = bd_ctrl_shp_editor.show()
assert_type(window.menu_bar, ToolMenuBar)
assert_type(window, CtrlShpEditorWindow)
assert_type(window.refresh_icon(ctrl_shp.names.CUBE, qt.QImage()), None)
assert_type(window.wheel_menu, UnfocusedWheelMenu)
assert_type(window.filter_group, GroupBox)
assert_type(window.search_target_combo, qt.QComboBox)
assert_type(window.search_edit, qt.QLineEdit)
assert_type(window.show_controllers_check, qt.QCheckBox)
assert_type(window.deformable_check.checkState(), qt.Qt.CheckState)
assert_type(window.selected_controllers(), tuple[str, ...])
assert_type(window.shape_attributes.groups["Axis"], CollapsibleGroup)
assert_type(window.shape_attributes.rows["offset1P"], MayaAttributeRow)
assert_type(window.shape_attributes.selection, AttributeRowSelection)
assert_type(window.shape_attributes.step_profile, FloatStepProfile)
assert_type(window.shape_attributes.create_row_menu("offset1P"), qt.QMenu)
assert_type(window.focus_tab.attributes.role, ctrl_shp.ShapeRole)
assert_type(window.focus_tab.attributes.rows["offset1P"], MayaAttributeRow)
assert_type(window.focus_tab.attributes.step_profile, FloatStepProfile)
fit_combo: qt.QComboBox = window.focus_tab.fit_combo
assert_type(window.focus_tab.fit_button, qt.QPushButton)
tree: TreeWidget = window.controller_tree
assert_type(window.controller_tree.can_select_all(), bool)
assert_type(window.controller_tree.selectAll(), None)
assert_type(window.context_menu(), qt.QMenu)
assert_type(bd_ctrl_shp_editor.restore(), CtrlShpEditorWindow)
assert_type(window.editor, Editor)
assert_type(
    window.editor.shape_states(*window.selected_controllers()),
    tuple[ctrl_shp.ShapeState, ...],
)
assert_type(
    window.editor.get_values(*window.selected_controllers()),
    dict[str, dict[str, ctrl_shp.AttributeValue]],
)
assert_type(bd_ctrl_shp_editor.close(), None)
