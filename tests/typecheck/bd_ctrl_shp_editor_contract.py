# coding: utf-8
"""シェイプエディターをPythonとUIから利用する際の公開型を固定する。"""

from typing import assert_type

from bd_tools import bd_ctrl_shp_editor
from bd_tools.bd_ctrl_shp_editor import (
    ControllerEntry,
    CtrlShpEditorWindow,
    Editor,
    Group,
)

editor = bd_ctrl_shp_editor.Editor()
assert_type(editor, Editor)
assert_type(editor.namespace, str)
assert_type(editor.namespaces(), tuple[str, ...])
assert_type(editor.set_namespace("Rig"), None)
assert_type(editor.add_selection(), None)
assert_type(editor.refresh_names(), None)
group = editor.create_group("Arm")
assert_type(group, Group)
assert_type(group.name, str)
assert_type(group.rename("Arm"), None)
assert_type(editor.create_group(parent=group), Group)
assert_type(editor.add_selection(parent=group), None)
assert_type(editor.add_controllers("arm", "hand", parent=group), None)
assert_type(editor.children(parent=group), tuple[Group | ControllerEntry, ...])
assert_type(editor.entries(), tuple[ControllerEntry, ...])
assert_type(editor.entries()[0].name, str)
assert_type(editor.entries()[0].exists, bool)
assert_type(editor.entries()[0].key, object)
assert_type(editor.controller_names(group, "arm"), tuple[str, ...])
assert_type(editor.select_controllers(group, "arm"), None)
assert_type(editor.selected_names(), tuple[str, ...])
assert_type(editor.rename_group(group, "L"), None)
assert_type(editor.move_items("arm", parent=group, index=0), None)
assert_type(editor.group_items(group, "hand", name="Body"), Group)
assert_type(editor.ungroup(group), None)
assert_type(editor.remove_controllers("arm", "hand"), None)

assert_type(bd_ctrl_shp_editor.show(), CtrlShpEditorWindow)
assert_type(bd_ctrl_shp_editor.restore(), CtrlShpEditorWindow)
assert_type(bd_ctrl_shp_editor.show().editor, Editor)
assert_type(bd_ctrl_shp_editor.close(), None)
