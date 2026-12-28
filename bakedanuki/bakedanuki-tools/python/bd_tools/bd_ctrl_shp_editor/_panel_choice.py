# coding: utf-8
"""変形とフォーカスの設定パネルで使う選択欄。"""

from __future__ import annotations

from bd_util.maya.ui import maya_standard_control_height
from bd_util.ui import apply_standard_control_style, qt

__all__ = ["PanelChoice"]


class PanelChoice(qt.QComboBox):
    """タブの共通メニューと未フォーカス時のホイール設定を使う。"""

    def __init__(self, name: str, parent: qt.QWidget) -> None:
        """属性の値欄と高さを揃え、右クリックはタブに渡す。"""
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.NoContextMenu)
        apply_standard_control_style(
            self, height=maya_standard_control_height(self)
        )

    def set_wheel_editing_without_focus(self, enabled: bool) -> None:
        """無効時はスクロールでフォーカスを移さない。"""
        policy = qt.Qt.FocusPolicy
        self.setFocusPolicy(
            policy.WheelFocus if enabled else policy.StrongFocus
        )

    def wheelEvent(self, e: qt.QtGui.QWheelEvent) -> None:
        """未フォーカス時のホイール編集が無効なら親へスクロールを渡す。"""
        if (
            self.hasFocus()
            or self.focusPolicy() == qt.Qt.FocusPolicy.WheelFocus
        ):
            super().wheelEvent(e)
        else:
            e.ignore()
