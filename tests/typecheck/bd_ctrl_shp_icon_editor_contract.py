# coding: utf-8
"""アイコン撮影ツールの公開APIと専用ビューの補完を確認する。"""

from typing import assert_type

from bd_tools import bd_ctrl_shp_icon_editor
from bd_tools.bd_ctrl_shp_icon_editor import CtrlShpIconEditorWindow
from bd_util.maya.ui import ModelEditorWidget

window = bd_ctrl_shp_icon_editor.show()
assert_type(window, CtrlShpIconEditorWindow)
assert_type(window.viewport, ModelEditorWidget)
assert_type(window.is_disposed, bool)
assert_type(bd_ctrl_shp_icon_editor.close(), None)
assert_type(bd_ctrl_shp_icon_editor.dispose(), None)
