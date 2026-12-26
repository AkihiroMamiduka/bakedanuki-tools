# coding: utf-8
"""編集中の本体と、選択全体に適用できる形状を表示する。"""

from __future__ import annotations

from typing import cast

from bd_util.maya.ctrl_shp import (
    ShapeDefinition,
    ShapeName,
    ShapePreview,
    ShapeSummary,
    definition_for_node_type,
    editable_shape_names,
    shape_definition,
)
from bd_util.maya.ui import maya_standard_control_height
from bd_util.ui import CollapsibleGroup, SearchableComboBox, qt

from .editor import ControllerQuery

__all__ = [
    "ShapeComboBox",
    "ShapeIcons",
    "editable_main",
    "main_deformable",
    "preview_reasons",
    "shape_label",
]

_SHAPES: tuple[ShapeName | None, ...] = (None, *editable_shape_names())
_HELP = (
    "形状を選ぶとすぐに反映します。"
    "Noneを選ぶと本体とフォーカスを削除します。"
)


def editable_main(state: ShapeSummary) -> ShapeDefinition | None:
    """形状選択に対応する本体が1つだけある場合に両版共通の定義を返す。"""
    if len(state.main_shapes) != 1:
        return None
    definition = definition_for_node_type(state.main_shapes[0].node_type)
    if definition is None or definition.name not in _SHAPES:
        return None
    return definition


def main_deformable(state: ShapeSummary) -> bool | None:
    """編集対象の本体は変形版なら真、通常版なら偽、対象外ならNoneを返す。"""
    definition = editable_main(state)
    if definition is None:
        return None
    return state.main_shapes[0].node_type == definition.deformable_node_type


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

    choices_synced = qt.Signal(int, object)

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
        self.choices_synced.emit(-1, set())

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
        checked: dict[int, bool] = {}
        selectable: set[int] = set()
        for index, shape in enumerate(_SHAPES):
            item = model.item(index)
            # 同じ形状の再指定は変更なし。枠だけの親では表示がNoneでも削除不可
            if index == current and shape is not None:
                item.setEnabled(True)
                selectable.add(index)
                continue
            preview = previews[shape]
            # 選択に含まれない形状は同じ事前確認を共有するため、走査も一度でよい
            key = id(preview)
            if key not in checked:
                checked[key] = preview.can_apply
                enabled |= preview.would_change
                # どの置換候補でも同じになる保護理由はまとめて表示する
                label = "削除" if shape is None else "作成・置換"
                reasons.extend(preview_reasons(label, preview))
            item.setEnabled(checked[key])
            if checked[key]:
                selectable.add(index)
        self.setEnabled(enabled)
        self.setToolTip("\n".join(dict.fromkeys(reasons)) or _HELP)
        # 検索中や確定直前の表示は使わず、シーンから読み直した結果だけを渡す
        self.choices_synced.emit(current, selectable if enabled else set())

    def shape_at(self, index: int) -> ShapeName | None:
        """確定した候補をEditorに渡す形状名へ変換する。"""
        if not 0 <= index < len(_SHAPES):
            raise ValueError("形状を選択してください")
        return _SHAPES[index]


class ShapeIcons(CollapsibleGroup):
    """形状タイプと同じ順で、削除を除く候補をアイコンから選ぶ。"""

    activated = qt.Signal(int)

    def __init__(self, parent: qt.QWidget) -> None:
        """両版で共有する画像を配置し、ボタン番号を形状タイプの行に揃える。"""
        super().__init__(
            "形状一覧",
            parent,
            header_height=maya_standard_control_height(parent),
        )
        self.buttons: dict[ShapeName, qt.QToolButton] = {}
        self._group = qt.QtWidgets.QButtonGroup(self)
        # 混在や本体なしでは、どのボタンにもチェックを付けない
        self._group.setExclusive(False)
        self._group.idClicked.connect(self.activated.emit)
        grid = qt.QGridLayout(self.content_widget)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setSpacing(2)
        self.content_widget.setStyleSheet(
            "QToolButton { background: palette(button); padding: 0;"
            " border: 1px solid transparent; border-radius: 3px; }"
            "QToolButton:enabled:hover { border-color: palette(light); }"
            "QToolButton:checked { background: rgba(64, 150, 210, 70);"
            " border-color: #69b9eb; }"
            "QToolButton:pressed { background: palette(highlight); }"
        )
        for index, shape in enumerate(_SHAPES):
            if shape is None:
                continue
            button = qt.QToolButton(self.content_widget)
            button.setIcon(qt.QIcon(str(shape_definition(shape).icon_path)))
            button.setIconSize(qt.QSize(32, 32))
            button.setFixedHeight(36)
            button.setSizePolicy(
                qt.QSizePolicy.Policy.Expanding, qt.QSizePolicy.Policy.Fixed
            )
            button.setFocusPolicy(qt.Qt.FocusPolicy.ClickFocus)
            button.setCheckable(True)
            button.setEnabled(False)
            button.setToolTip(shape)
            button.setAccessibleName(shape)
            row, column = divmod(len(self.buttons), 8)
            grid.addWidget(button, row, column)
            self._group.addButton(button, index)
            self.buttons[shape] = button

    def sync(self, current: int, selectable: set[int]) -> None:
        """本体の照会や事前確認を繰り返さず、実際の選択と変更可否を示す。"""
        for index, button in enumerate(self.buttons.values(), start=1):
            button.setChecked(index == current)
            button.setEnabled(index in selectable)
