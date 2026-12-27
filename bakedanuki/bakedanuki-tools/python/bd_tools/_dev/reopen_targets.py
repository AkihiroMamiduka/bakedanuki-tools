# coding: utf-8
"""bd_toolsが開発reload時に再表示するツールの識別情報。"""

from __future__ import annotations

CHANNEL_BOX_REOPEN: tuple[str, str, str, str] = (
    "bd_tools",
    "bd_channel_box",
    "bd_tools.bd_channel_box.ui",
    "show",
)
CHANNEL_BOX_CONTROL_ID = "bdChannelBoxWindow"
CHILD_SET_REOPEN: tuple[str, str, str, str] = (
    "bd_tools",
    "bd_child_compensated_set",
    "bd_tools.bd_child_compensated_set.ui",
    "show",
)
CHILD_SET_CONTROL_ID = "bdChildCompensatedSetWindow"
ROTATION_SET_REOPEN: tuple[str, str, str, str] = (
    "bd_tools",
    "bd_rotation_preserving_pose",
    "bd_tools.bd_rotation_preserving_pose.ui",
    "show",
)
ROTATION_SET_CONTROL_ID = "bdRotationPreservingPoseWindow"
CTRL_SHP_EDITOR_REOPEN: tuple[str, str, str, str] = (
    "bd_tools",
    "bd_ctrl_shp_editor",
    "bd_tools.bd_ctrl_shp_editor.ui",
    "show",
)
CTRL_SHP_EDITOR_CONTROL_ID = "bdCtrlShpEditorWindow"
CTRL_SHP_ICON_EDITOR_REOPEN: tuple[str, str, str, str] = (
    "bd_tools",
    "bd_ctrl_shp_icon_editor",
    "bd_tools.bd_ctrl_shp_icon_editor.ui",
    "show",
)

# MayaがuiScriptをまだ実行していないdockも、control名から調べられるようにする
KNOWN_DOCK_TOOLS: tuple[tuple[tuple[str, str, str, str], str], ...] = (
    (CHANNEL_BOX_REOPEN, f"{CHANNEL_BOX_CONTROL_ID}WorkspaceControl"),
    (CHILD_SET_REOPEN, f"{CHILD_SET_CONTROL_ID}WorkspaceControl"),
    (ROTATION_SET_REOPEN, f"{ROTATION_SET_CONTROL_ID}WorkspaceControl"),
    (CTRL_SHP_EDITOR_REOPEN, f"{CTRL_SHP_EDITOR_CONTROL_ID}WorkspaceControl"),
)
