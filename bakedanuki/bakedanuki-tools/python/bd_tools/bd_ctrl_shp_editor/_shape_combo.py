# coding: utf-8
"""編集中の本体と、選択全体に適用できる形状を表示する。"""

from __future__ import annotations

from typing import cast

from bd_util.maya.ctrl_shp import (
    ShapeName,
    ShapePreview,
    ShapeSummary,
    definition_for_node_type,
    editable_shape_names,
    shape_definition,
)
from bd_util.ui import SearchableComboBox, qt

from .editor import ControllerQuery

__all__ = [
    "ShapeComboBox",
    "cube_deformable",
    "main_edit_error",
    "preview_reasons",
    "shape_label",
]

_CUBE = shape_definition("Cube")
_SHAPES: tuple[ShapeName | None, ...] = (None, *editable_shape_names())
_HELP = (
    "形状を選ぶとすぐに反映します。"
    "Noneを選ぶと本体とフォーカスを削除します。"
)


def cube_deformable(state: ShapeSummary) -> bool | None:
    """Cube用の属性欄を表示できる場合だけ、変形可能状態を返す。"""
    if len(state.main_shapes) == 1:
        node_type = state.main_shapes[0].node_type
        if node_type == _CUBE.node_type:
            return False
        if node_type == _CUBE.deformable_node_type:
            return True
    return None


def main_edit_error(states: tuple[ShapeSummary, ...]) -> str:
    """変形タブから版を切り替えられない本体があれば理由を返す。"""
    for state in states:
        if len(state.main_shapes) == 1 and cube_deformable(state) is None:
            node_type = state.main_shapes[0].node_type
            return (
                f"{state.controller_name}  "
                f"変形タブからの {node_type} の変更は未対応です。"
            )
    return ""


def shape_label(state: ShapeSummary, *, show_version: bool = True) -> str:
    """ツリーでは変形版を区別し、形状の選択欄では両版を同じ名前で示す。"""
    if len(state.main_shapes) > 1:
        return "本体が複数"
    if not state.main_shapes:
        return "None"
    node_type = state.main_shapes[0].node_type
    definition = definition_for_node_type(node_type)
    if definition is None:
        raise ValueError(f"未定義の形状です: {node_type}")
    if show_version and node_type == definition.deformable_node_type:
        return f"Deformable{definition.name}"
    return definition.name


def preview_reasons(label: str, preview: ShapePreview) -> list[str]:
    """操作候補ごとに中止理由と保護による除外理由を各1件まで示す。"""
    reasons: list[str] = []
    if errors := preview.errors:
        error = errors[0]
        reasons.append(f"{label}  {error.controller_name}  {error.reason}")
    if skipped := preview.skipped:
        first = skipped[0]
        reasons.append(
            f"{label}  {first.controller_name} を除外  {first.reason}"
        )
    return reasons


class ShapeComboBox(SearchableComboBox):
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
        """混在時と検索中を除き、削除以外の有効な隣の候補へ移動する。"""
        if (
            not self.hasFocus()
            and self.focusPolicy() != qt.Qt.FocusPolicy.WheelFocus
        ):
            e.ignore()
            return
        e.accept()
        current = self.currentIndex()
        delta = e.angleDelta().y()
        if current < 0 or not delta or self.search_edit.isVisible():
            return
        # 無効な候補を飛ばした先でも、先頭のNoneへは移動させない
        step = 1 if delta < 0 else -1
        index = current + step
        while 0 < index < self.count():
            if self.is_selectable(index):
                self.setCurrentIndex(index)
                self.activated.emit(index)
                return
            index += step

    def is_selectable(self, index: int) -> bool:
        """表示更新後も指定の候補を確定できるか確認する。"""
        return self.isEnabled() and bool(
            self.model().index(index, 0).flags() & qt.Qt.ItemFlag.ItemIsEnabled
        )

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
        labels = {shape_label(state, show_version=False) for state in states}
        if not labels:
            self.clear_selection()
            return
        label = labels.pop() if len(labels) == 1 else "Mixed"
        current = self.findText(label)
        self.setPlaceholderText(label if current < 0 else "")
        self.setCurrentIndex(current)

        # 混在時は、作成と削除の片方だけを実行できる場合がある
        previews = query.preview_shapes(*names)
        model = cast(qt.QStandardItemModel, self.model())
        enabled = False
        reasons: list[str] = []
        for index, shape in enumerate(_SHAPES):
            item = model.item(index)
            # 同じ形状の再指定は変更なし。枠だけの親では表示がNoneでも削除不可
            if index == current and shape is not None:
                item.setEnabled(True)
                continue
            preview = previews[shape]
            item.setEnabled(preview.can_apply)
            enabled |= preview.would_change
            reasons.extend(preview_reasons(str(shape), preview))
        self.setEnabled(enabled)
        self.setToolTip("\n".join(reasons) or _HELP)

    def shape_at(self, index: int) -> ShapeName | None:
        """確定した候補をEditorに渡す形状名へ変換する。"""
        if not 0 <= index < len(_SHAPES):
            raise ValueError("形状を選択してください")
        return _SHAPES[index]
