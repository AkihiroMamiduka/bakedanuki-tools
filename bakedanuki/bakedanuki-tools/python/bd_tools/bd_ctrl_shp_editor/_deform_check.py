# coding: utf-8
"""シェイプの有無や変形可能状態と、次に選べる切り替え先を表示する。"""

from __future__ import annotations

from collections.abc import Callable

from maya.api import OpenMaya as om

from bd_util.maya.ctrl_shp import (
    FOCUS_DEFINITION,
    ShapePreview,
    ShapeRole,
    ShapeSummary,
)
from bd_util.ui import qt

from ._shape_combo import cube_deformable, main_edit_error, preview_reasons
from .editor import ControllerQuery

__all__ = ["DeformableCheck", "TargetCheck"]


class TargetCheck(qt.QCheckBox):
    """混在は表示だけに使い、操作時は必ずONかOFFを指定する。"""

    def __init__(self, label: str, parent: qt.QWidget) -> None:
        """変更先が確定するまで操作を無効にする。"""
        super().__init__(label, parent)
        self._target = True
        self.setEnabled(False)

    def nextCheckState(self) -> None:
        """マウスとキーボードのどちらでも、事前確認した側に切り替える。"""
        self.setCheckState(
            qt.Qt.CheckState.Checked
            if self._target
            else qt.Qt.CheckState.Unchecked
        )

    def display(self, values: set[bool], *, target: bool) -> None:
        """表示と、次の操作で実際に指定する値を分ける。"""
        self._target = target
        state = qt.Qt.CheckState
        if len(values) == 2:
            self.setCheckState(state.PartiallyChecked)
        else:
            self.setTristate(False)
            self.setChecked(True in values)

    def sync_target(
        self,
        values: set[bool],
        inspect: Callable[[bool], ShapePreview],
        on: str,
        off: str,
    ) -> None:
        """混在時はONを優先し、通常版が全て保護されていればOFFを調べる。"""
        target = False in values
        preview = inspect(target)
        reasons = preview_reasons("ON" if target else "OFF", preview)
        if (
            len(values) == 2
            and not preview.would_change
            and not preview.errors
        ):
            target = False
            preview = inspect(False)
            reasons.extend(preview_reasons("OFF", preview))
        self.display(values, target=target)
        self.setEnabled(preview.would_change)
        if preview.would_change:
            reasons.insert(0, on if target else off)
        self.setToolTip("\n".join(reasons))


class DeformableCheck(TargetCheck):
    """指定した役割だけの通常版と変形版を切り替える。"""

    def __init__(
        self, parent: qt.QWidget, *, role: ShapeRole = "main"
    ) -> None:
        """本体とフォーカスの変更先を作成時に固定する。"""
        super().__init__("変形可能にする", parent)
        self._role: ShapeRole = role

    def sync(
        self,
        query: ControllerQuery,
        names: tuple[str, ...],
        states: tuple[ShapeSummary, ...],
    ) -> tuple[str, ...]:
        """指定した役割をすべて変形版に特定できる場合だけ接続対象を返す。"""
        versions: dict[str, bool] = {}
        for name, state in zip(names, states, strict=True):
            if self._role == "focus":
                if len(state.focus_bounding_boxes) != 1:
                    continue
                node = om.MFnDependencyNode(state.focus_bounding_boxes[0])
                versions[name] = (
                    node.typeName == FOCUS_DEFINITION.deformable_node_type
                )
            elif (version := cube_deformable(state)) is not None:
                versions[name] = version

        # 代表以外に画面未対応の本体があっても、まとめて置換しない
        if self._role == "main" and (reason := main_edit_error(states)):
            self.display(set(versions.values()), target=False)
            self.setEnabled(False)
            self.setToolTip(reason)
            return ()

        label = "フォーカス" if self._role == "focus" else "本体"
        self.sync_target(
            set(versions.values()),
            lambda target: query.preview_deformable(
                *names, deformable=target, role=self._role
            ),
            f"選択中の既存の{label}を変形版に切り替えます。",
            f"選択中の既存の{label}を通常版に切り替えます。",
        )
        return tuple(versions) if all(versions.values()) else ()
