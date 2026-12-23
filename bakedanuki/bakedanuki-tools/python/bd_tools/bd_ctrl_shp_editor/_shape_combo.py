# coding: utf-8
"""編集中の本体と、選択全体に適用できる形状を表示する。"""

from __future__ import annotations

from typing import cast

from bd_util.maya.ctrl_shp import ShapeSummary, definition_for_node_type
from bd_util.ui import qt

from .editor import ControllerQuery

__all__ = ["ShapeComboBox", "shape_label"]

_SHAPES = (None, "Cube")
_HELP = "形状を選ぶとすぐに反映します。Noneを選ぶと本体を削除します。"


def shape_label(state: ShapeSummary) -> str:
    """未対応の本体も通常版と区別し、現在の種類を表示する。"""
    if len(state.main_shapes) > 1:
        return "本体が複数"
    if not state.main_shapes:
        return "None"
    node_type = state.main_shapes[0].node_type
    definition = definition_for_node_type(node_type)
    if definition is None:
        raise ValueError(f"未定義の形状です: {node_type}")
    if node_type == definition.deformable_node_type:
        return f"Deformable{definition.name}"
    return definition.name


class ShapeComboBox(qt.QComboBox):
    """形状を選ぶ欄。ホイールで削除される操作は常に受け付けない。"""

    def __init__(self, parent: qt.QWidget) -> None:
        """選択可能な形状だけを登録し、未選択の状態で開始する。"""
        super().__init__(parent)
        self.setAccessibleName("形状タイプ")
        for shape in _SHAPES:
            self.addItem(str(shape))
        self.set_wheel_editing_without_focus(False)
        self.clear_selection()

    def set_wheel_editing_without_focus(self, enabled: bool) -> None:
        """未フォーカス時の編集が無効ならホイールでフォーカスも移さない。"""
        self.setFocusPolicy(
            qt.Qt.FocusPolicy.WheelFocus
            if enabled
            else qt.Qt.FocusPolicy.StrongFocus
        )

    def wheelEvent(self, e: qt.QtGui.QWheelEvent) -> None:
        """NoneからCubeへの変更だけをQtの標準操作に渡す。"""
        if (
            not self.hasFocus()
            and self.focusPolicy() != qt.Qt.FocusPolicy.WheelFocus
        ):
            e.ignore()
            return
        # Mixedの次も先頭のNoneになるため、Cubeからの逆方向とともに防ぐ
        if self.currentIndex() != 0 or e.angleDelta().y() >= 0:
            e.accept()
            return
        super().wheelEvent(e)

    def clear_selection(self, reason: str = "") -> None:
        """編集対象がない場合や照会できない場合は空欄にする。"""
        self.setPlaceholderText("")
        self.setCurrentIndex(-1)
        self.setToolTip(reason)
        self.setEnabled(False)

    def sync(
        self,
        query: ControllerQuery,
        names: tuple[str, ...],
        states: tuple[ShapeSummary, ...],
    ) -> None:
        """属性欄と同じ照会結果から、混在表示と候補の操作可否を更新する。"""
        labels = {shape_label(state) for state in states}
        if not labels:
            self.clear_selection()
            return
        label = labels.pop() if len(labels) == 1 else "Mixed"
        current = self.findText(label)
        self.setPlaceholderText(label if current < 0 else "")
        self.setCurrentIndex(current)

        # 混在時は、作成と削除の片方だけを実行できる場合がある
        model = cast(qt.QStandardItemModel, self.model())
        enabled = False
        reasons: list[str] = []
        for index, shape in enumerate(_SHAPES):
            item = model.item(index)
            if index == current:
                item.setEnabled(True)
                continue
            preview = query.preview_shape(*names, shape_type=shape)
            item.setEnabled(preview.can_apply)
            enabled |= preview.would_change
            errors = preview.errors
            if errors:
                error = errors[0]
                reasons.append(
                    f"{shape}  {error.controller_name}  {error.reason}"
                )
            skipped = preview.skipped
            if skipped:
                first = skipped[0]
                reasons.append(
                    f"{shape}  {first.controller_name} を除外  {first.reason}"
                )
        self.setEnabled(enabled)
        self.setToolTip("\n".join(reasons) or _HELP)

    def shape_at(self, index: int) -> str | None:
        """確定した候補をEditorに渡す形状名へ変換する。"""
        if not 0 <= index < len(_SHAPES):
            raise ValueError("形状を選択してください")
        return _SHAPES[index]
