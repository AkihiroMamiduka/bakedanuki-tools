# coding: utf-8
"""変形入力1つの接続元指定と、選択全体の実際の接続状態を表示する。"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.attr.connection import candidate_name
from bd_util.maya.ui import (
    AttributePicker,
    NodePicker,
    add_selection_highlighting_menu,
    maya_standard_control_height,
)
from bd_util.ui import StatusIndicator, qt

__all__ = ["DeformRow"]

_CONNECTED = "#00A496"
_DISCONNECTED = "#D65C5C"
_MIXED = "#D99A47"


def _add_actions(menu: qt.QMenu, actions: list[qt.QAction]) -> None:
    """Maya 2027の型定義で未解決のaddActionsの引数を明示する。"""
    add_actions = cast(
        Callable[[list[qt.QAction]], None], getattr(menu, "addActions")
    )
    add_actions(actions)


class DeformRow(qt.QWidget):
    """代表の指定と全件の接続状態を分け、ユーザーの確定操作だけを通知する。"""

    source_requested = qt.Signal()
    toggle_requested = qt.Signal(bool)
    copy_requested = qt.Signal(bool)

    def __init__(
        self,
        destination: str,
        label: str,
        parent: qt.QWidget,
        *,
        component: bool,
    ) -> None:
        """ノード名の下に接続状態、属性、必要な場合の番号、切り替えボタンを並べる。"""
        super().__init__(parent)
        self.destination = destination
        self.component = component
        self._draft = False
        self._mixed = False
        self._has_assignment = False
        self._target: om.MObjectHandle | None = None
        self.unconnected: tuple[str, ...] = ()
        self.can_restore = False
        self.node_picker = NodePicker(self, allow_pick_next=True)
        self.attribute_picker = AttributePicker(self)
        self.attribute_picker.combo_box.setContextMenuPolicy(
            qt.Qt.ContextMenuPolicy.NoContextMenu
        )
        self.indicator = StatusIndicator(self, color=_DISCONNECTED)
        self.button = qt.QPushButton("接続", self)
        self.button.setFixedHeight(maya_standard_control_height(self.button))
        self.button.setFixedWidth(
            self.button.fontMetrics().horizontalAdvance("切断") + 26
        )
        self._menu = qt.QMenu(self)
        self._connect = qt.QAction("接続", self._menu)
        disconnect = qt.QAction("切断", self._menu)
        _add_actions(self._menu, [self._connect, disconnect])
        self._connect.triggered.connect(
            lambda: self.toggle_requested.emit(True)
        )
        disconnect.triggered.connect(lambda: self.toggle_requested.emit(False))
        self.button.clicked.connect(self._toggle)

        # 属性欄の左端をノード名に揃える
        status = qt.QHBoxLayout()
        status.setSpacing(4)
        margin = max(
            0, self.node_picker.button.width() - self.indicator.width()
        )
        status.addSpacing(margin // 2)
        status.addWidget(self.indicator)
        status.addSpacing(margin - margin // 2)
        status.addWidget(self.attribute_picker, 1)
        status.addWidget(self.button)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.setAccessibleName(destination)
        if label:
            layout.addWidget(qt.QLabel(label, self))
        layout.addWidget(self.node_picker)
        layout.addLayout(status)
        self.node_picker.committed.connect(self._commit_node)
        self.attribute_picker.committed.connect(self._commit_attribute)
        line = self.node_picker.line_edit
        line.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.CustomContextMenu)
        line.customContextMenuRequested.connect(self._node_menu)

    def _node_menu(self, point: qt.QPoint) -> None:
        """文字編集と成分別のコピー操作を残して、末尾にビューの設定を加える。"""
        line = self.node_picker.line_edit
        menu = line.createStandardContextMenu()
        if self.component:
            self._add_copy_actions(menu)
        add_selection_highlighting_menu(menu)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(line.mapToGlobal(point))

    def _add_copy_actions(self, menu: qt.QMenu) -> None:
        """成分別のときだけ、このノードを他成分へ渡す操作を加える。"""
        menu.addSeparator()
        for all_components, text in (
            (False, "未指定の成分にもこのノードを指定"),
            (True, "全ての成分にこのノードを指定"),
        ):
            action = qt.QAction(text, menu)
            action.setEnabled(self.node_picker.node is not None)
            action.triggered.connect(self._copy_action(all_components))
            _add_actions(menu, [action])

    def _copy_action(self, all_components: bool) -> Callable[[], None]:
        """選んだ方の範囲を固定してメニューから通知する。"""
        return lambda: self.copy_requested.emit(all_components)

    def _toggle(self) -> None:
        """混在時にはメニューに任せ、通常時だけボタンから直接操作する。"""
        if not self._mixed:
            self.toggle_requested.emit(bool(self.unconnected))

    def _commit_node(self) -> None:
        """ノードを明示指定したときだけ、対応する同名属性で接続し直す。"""
        self.attribute_picker.set_node(self.node_picker.node)
        self._commit_attribute()

    def _commit_attribute(self) -> None:
        """未完成のノード指定を、手動切断後の再接続候補と区別する。"""
        attr = self.attribute_picker
        if attr.unavailable_path:
            return
        self._draft = attr.source is None and bool(self.node_picker.node_name)
        self.source_requested.emit()

    def assign_node(self, node: om.MObject) -> None:
        """成分へのコピーではノードだけを変え、各成分の属性をそのまま使う。"""
        self.node_picker.set_node(node)
        self.attribute_picker.set_node(node)
        self._draft = self.attribute_picker.source is None

    @property
    def needs_write(self) -> bool:
        """ノードだけの初回指定では、既存の手入力値を初期化しない。"""
        return self._has_assignment or self.attribute_picker.source is not None

    def sync(
        self,
        names: tuple[str, ...],
        states: tuple[ctrl_shp.DeformInputState, ...],
    ) -> None:
        """各シェイプの直接接続だけを数え、最後のシェイプの指定を表示する。"""
        name = self.destination
        active = tuple(
            next(
                (
                    c
                    for c in state.settings.connections
                    if c.destination == name
                ),
                None,
            )
            for state in states
        )
        self.unconnected = tuple(
            key
            for key, link in zip(names, active, strict=True)
            if link is None
        )
        candidates = tuple(state.candidate(name) for state in states)
        self.can_restore = any(
            c is not None and c.source_plug() is not None for c in candidates
        )
        self._has_assignment = any(active) or any(candidates)
        self._display_source(states[-1].shape, active[-1] or candidates[-1])
        self._display_status(len(states) - len(self.unconnected), len(states))

    def _display_source(
        self, shape: om.MObject, link: ctrl_shp.DeformConnection | None
    ) -> None:
        """表示の同期では未確定の入力を接続せず、単位変換手前の指定を表示する。"""
        attr = self.attribute_picker
        picker = self.node_picker
        target = om.MObjectHandle(shape)
        if self._target is None or target != self._target:
            self._target = target
            self._draft = False
            attr.set_node(None)
            attr.set_destination(
                om.MFnDependencyNode(shape).findPlug(self.destination, False)
            )
        elif self._draft and link is None:
            return
        self._draft = False
        if link is None:
            if not picker.is_picking:
                picker.set_node(None)
            attr.set_node(None)
            return
        source = link.source_plug()
        if source is None:
            picker.set_missing(
                link.source_name,
                f"{link.source_name}.{link.source_path} の接続元が見つかりません。",
            )
            attr.set_node(None)
            return

        # 既存の直接接続は属性欄が読み取る。手動切断後は候補の番号も明示する
        if not picker.is_picking and not picker.line_edit.isModified():
            picker.set_node(source.node())
        attr.set_node(source.node())
        if attr.unavailable_path:
            return
        name = candidate_name(source)
        if any(item.name == name for item in attr.candidates):
            attr.set_attribute(
                name, index=source.logicalIndex() if source.isElement else 0
            )
        else:
            attr.set_attribute(None)

    def _display_status(self, count: int, total: int) -> None:
        """全件接続、一部接続、全件未接続の3状態で色と操作を切り替える。"""
        mixed = 0 < count < total
        self._mixed = mixed
        if mixed:
            color, text = _MIXED, "接続と未接続が混在しています"
        elif count:
            color, text = _CONNECTED, "接続中"
        else:
            color, text = _DISCONNECTED, "未接続"
        tip = f"{self.destination}  {text}（{count} / {total}）"
        self.indicator.set_color(color)
        self.indicator.setToolTip(tip)
        self.indicator.setAccessibleName(tip)
        can_connect = (
            self.can_restore or self.attribute_picker.source is not None
        )
        self._connect.setEnabled(can_connect)
        # Qt の型定義にはメニューを外す場合の None が含まれていない
        set_menu = cast(Callable[[qt.QMenu | None], None], self.button.setMenu)
        set_menu(self._menu if mixed else None)
        self.button.setText("混在" if mixed else "切断" if count else "接続")
        self.button.setEnabled(bool(count) or can_connect)
        self.button.setToolTip(
            f"{tip}\n接続または切断を選択します。" if mixed else tip
        )

    def dispose(self) -> None:
        """待機と監視を解除してから非表示にし、フォーカス移動で確定させない。"""
        self.node_picker.dispose()
        self.attribute_picker.dispose()
        self._menu.close()
        self.hide()
        self.deleteLater()
