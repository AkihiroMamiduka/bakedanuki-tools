# coding: utf-8
"""アイコン撮影ツールの公開APIと専用ビューの補完を確認する。"""

from typing import assert_type

from maya.api import OpenMaya as om

from bd_tools import bd_ctrl_shp_icon_editor
from bd_tools.bd_ctrl_shp_icon_editor import CtrlShpIconEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.maya.ui import ModelEditorWidget, NodePicker
from bd_util.ui import CollapsibleGroup, qt

window = bd_ctrl_shp_icon_editor.show()
assert_type(window, CtrlShpIconEditorWindow)
assert_type(window.viewport, ModelEditorWidget)
assert_type(window.source_picker, NodePicker)
assert_type(window.source_type_label, qt.QLabel)
assert_type(window.source, om.MObject | None)
assert_type(window.capture_settings(), ctrl_shp.IconCaptureSettings)
assert_type(window.preview.settings_group, CollapsibleGroup)
assert_type(window.preview.capture_group, CollapsibleGroup)
assert_type(window.preview.copy_button, qt.QPushButton)
assert_type(window.preview.paste_button, qt.QPushButton)
assert_type(window.preview.load_button, qt.QPushButton)
assert_type(window.preview.save_button, qt.QPushButton)
assert_type(window.preview.recapture_button, qt.QPushButton)
assert_type(window.preview.publish_button, qt.QPushButton)
assert_type(window.preview.current, tuple[qt.QLabel, ...])
assert_type(window.preview.sample, tuple[qt.QLabel, ...])
assert_type(window.preview.message, qt.QLabel)
assert_type(
    window.preview.refresh_icon(ctrl_shp.names.CUBE, qt.QImage()), None
)
assert_type(window.refresh_preview(), None)
assert_type(window.is_disposed, bool)
assert_type(bd_ctrl_shp_icon_editor.close(), None)
assert_type(bd_ctrl_shp_icon_editor.dispose(), None)
