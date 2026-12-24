# coding: utf-8
"""既存の本体の変形可能状態と、次に選べる切り替え先を表示する。"""

from __future__ import annotations

from bd_util.maya.ctrl_shp import ShapeSummary
from bd_util.ui import qt

from ._shape_combo import cube_deformable, preview_reasons
from .editor import ControllerQuery

__all__ = ["DeformableCheck"]


class DeformableCheck(qt.QCheckBox):
    """混在は表示だけに使い、操作時は必ずONかOFFを指定する。"""

    def __init__(self, parent: qt.QWidget) -> None:
        """変更先が確定するまで操作を無効にする。"""
        super().__init__("変形可能にする", parent)
        self._target = True
        self.setEnabled(False)

    def nextCheckState(self) -> None:
        """マウスとキーボードのどちらでも、事前確認した側に切り替える。"""
        self.setCheckState(
            qt.Qt.CheckState.Checked
            if self._target
            else qt.Qt.CheckState.Unchecked
        )

    def sync(
        self,
        query: ControllerQuery,
        names: tuple[str, ...],
        states: tuple[ShapeSummary, ...],
    ) -> None:
        """変形タブの表示時だけ、既存の本体について置換の可否を調べる。"""
        versions = {cube_deformable(state) for state in states}
        versions.discard(None)
        mixed = len(versions) == 2
        self._target = False in versions
        state = qt.Qt.CheckState
        if mixed:
            self.setCheckState(state.PartiallyChecked)
        else:
            self.setTristate(False)
            self.setChecked(True in versions)

        # 混在時はONを優先し、通常版が全て保護されていればOFFを調べる
        preview = query.preview_deformable(*names, deformable=self._target)
        reasons = preview_reasons("ON" if self._target else "OFF", preview)
        if mixed and not preview.would_change and not preview.errors:
            self._target = False
            preview = query.preview_deformable(*names, deformable=False)
            reasons.extend(preview_reasons("OFF", preview))
        self.setEnabled(preview.would_change)
        if preview.would_change:
            label = "変形版" if self._target else "通常版"
            reasons.insert(0, f"選択中の既存の本体を{label}に切り替えます。")
        self.setToolTip("\n".join(reasons))
