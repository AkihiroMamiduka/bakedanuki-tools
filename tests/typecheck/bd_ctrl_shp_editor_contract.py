# coding: utf-8
"""シェイプエディターをPythonとUIから利用する際の公開型を固定する。"""

from typing import assert_type

from bd_tools import bd_ctrl_shp_editor
from bd_tools.bd_ctrl_shp_editor import (
    ControllerEntry,
    CtrlShpEditorWindow,
    Editor,
)

editor = bd_ctrl_shp_editor.Editor()
assert_type(editor, Editor)
assert_type(editor.namespace, str)
assert_type(editor.namespaces(), tuple[str, ...])
assert_type(editor.set_namespace("Rig"), None)
assert_type(editor.add_selection(), None)
assert_type(editor.refresh_names(), None)
assert_type(editor.add_controllers(["arm"]), None)
assert_type(editor.entries(), tuple[ControllerEntry, ...])
assert_type(editor.entries()[0].name, str)
assert_type(editor.entries()[0].exists, bool)
assert_type(editor.select_controllers(["arm"]), None)
assert_type(editor.selected_names(), tuple[str, ...])
assert_type(editor.remove_controllers(["arm"]), None)

assert_type(bd_ctrl_shp_editor.show(), CtrlShpEditorWindow)
assert_type(bd_ctrl_shp_editor.restore(), CtrlShpEditorWindow)
assert_type(bd_ctrl_shp_editor.show().editor, Editor)
assert_type(bd_ctrl_shp_editor.close(), None)
