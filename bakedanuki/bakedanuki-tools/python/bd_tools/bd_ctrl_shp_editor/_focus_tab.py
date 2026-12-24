# coding: utf-8
"""フォーカス範囲の有無、先頭配置、枠と変形を本体から独立して編集する。"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import MayaCallbackRegistry, maya_standard_control_height
from bd_util.ui import CollapsibleGroup, FloatStepProfile, qt

from ._deform_check import DeformableCheck, TargetCheck
from ._deform_panel import DeformPanel
from ._shape_attributes import ShapeAttributes
from ._shape_combo import cube_deformable, preview_reasons
from .editor import ControllerQuery, Editor

__all__ = ["FocusTab"]


class FocusTab(qt.QWidget):
    """表示中だけ対象を保持し、存在しないフォーカスには書き込まない。"""

    def __init__(
        self,
        parent: qt.QWidget,
        can_edit: Callable[[], bool],
        can_negate: Callable[[tuple[str, ...], tuple[str, ...]], bool],
        refresh: Callable[[], None],
        schedule: Callable[[], None],
    ) -> None:
        """有効化の操作を上端に固定し、範囲と変形を一つの領域でスクロールする。"""
        super().__init__(parent)
        self._can_edit = can_edit
        self._refresh = refresh
        self._schedule = schedule
        self._editor: Editor | None = None
        self.names: tuple[str, ...] = ()
        self._callbacks = MayaCallbackRegistry(self)
        self._watching: list[int] = []
        self._boxes: tuple[om.MObjectHandle, ...] = ()
        self.check = TargetCheck("バウンディングボックスを指定する", self)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setAlignment(qt.Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.check)

        self.attributes = ShapeAttributes(
            self, "focus", FloatStepProfile(self), can_negate
        )
        layout.addWidget(self.attributes, 1)
        page = self.attributes.widget()
        rows = self.attributes.page_layout
        self._order = qt.QWidget(page)
        order_layout = qt.QHBoxLayout(self._order)
        order_layout.setContentsMargins(0, 0, 0, 0)
        order_layout.addWidget(
            qt.QLabel("先頭にないフォーカスがあります", self._order), 1
        )
        self.order_button = qt.QPushButton("先頭に移動", self._order)
        self.order_button.setFixedHeight(
            maya_standard_control_height(self.order_button)
        )
        order_layout.addWidget(self.order_button)
        rows.insertWidget(0, self._order)
        self.show_check = TargetCheck("調整用の枠を表示する", page)
        rows.insertWidget(1, self.show_check)

        # 変形グループもAxis・Offsetと同じ一括開閉の対象にする
        self.deform_group = CollapsibleGroup("変形", page)
        rows.insertWidget(rows.count() - 1, self.deform_group)
        content = self.deform_group.content_widget
        deform = qt.QVBoxLayout(content)
        deform.setContentsMargins(0, 0, 0, 0)
        self.deformable_check = DeformableCheck(content, role="focus")
        self.deform_panel = DeformPanel(content, can_edit)
        deform.addWidget(self.deformable_check)
        deform.addWidget(self.deform_panel)
        self.deform_group.toggle_action.toggled.connect(self._expand)
        self.check.clicked.connect(self._enable)
        self.order_button.clicked.connect(self._move)
        self.deformable_check.clicked.connect(self._deform)
        self.show_check.clicked.connect(self._show_frame)

    def sync(
        self,
        editor: Editor,
        query: ControllerQuery,
        names: tuple[str, ...],
        states: tuple[ctrl_shp.ShapeSummary, ...],
    ) -> None:
        """本体のある親だけを対象に、フォーカスの有無と各版の混在を区別する。"""
        pairs = [
            (name, state)
            for name, state in zip(names, states, strict=True)
            if cube_deformable(state) is not None
        ]
        if not pairs:
            self.clear()
            return
        self._editor = editor
        self.names = tuple(name for name, _ in pairs)
        states = tuple(state for _, state in pairs)
        present = {bool(state.focus_bounding_boxes) for state in states}
        self.check.sync_target(
            present,
            lambda target: query.preview_focus(*self.names, enabled=target),
            "フォーカスのない本体に追加します。",
            "本体を残し、フォーカスを削除します。",
        )
        self._watch(states)
        if any(len(state.focus_bounding_boxes) != 1 for state in states):
            self._hide_details()
            return

        # 既存シーンの順序は、状態を表示するだけで変更しない
        misplaced = any(state.focus_is_first is False for state in states)
        self._order.setVisible(misplaced)
        if misplaced:
            order = query.preview_move_focus_first(*self.names)
            self.order_button.setEnabled(order.would_change)
            self.order_button.setToolTip(
                "\n".join(preview_reasons("移動", order))
            )
        self._sync_frame(states)
        self.attributes.sync(self.names, states, active=True)
        if self.deform_group.is_expanded():
            targets = self.deformable_check.sync(query, self.names, states)
            if targets:
                self.deform_panel.sync(
                    editor.deform_inputs(role="focus"), targets
                )
                return
        self.deform_panel.clear()

    def _sync_frame(self, states: tuple[ctrl_shp.ShapeSummary, ...]) -> None:
        """ロックや接続で変更できない枠も含めて表示し、変更可能な側へ揃える。"""
        targets = ctrl_shp.attribute_editability(
            *(s.controller for s in states), names=("showShape",), role="focus"
        )
        values: set[bool] = set()
        editable: set[bool] = set()
        for handle, target in zip(self._boxes, targets, strict=True):
            node = om.MFnDependencyNode(handle.object())
            value = node.findPlug("showShape", False).asBool()
            values.add(value)
            if target.editable:
                editable.add(value)
        self.show_check.display(values, target=False in editable)
        self.show_check.setEnabled(bool(editable))
        self.show_check.setToolTip(
            "枠を隠してもFキーで使用する範囲は変わりません。"
            if editable
            else targets[0].reason or ""
        )

    def _watch(self, states: tuple[ctrl_shp.ShapeSummary, ...]) -> None:
        """選択中のフォーカスの追加属性、調整枠の表示とDAG順だけを監視する。"""
        boxes = tuple(
            om.MObjectHandle(box)
            for state in states
            for box in state.focus_bounding_boxes
        )
        if boxes == self._boxes:
            return
        self._unwatch()
        self._boxes = boxes
        if not boxes:
            return
        register = cast(
            Callable[[Callable[..., None]], int],
            getattr(om.MDagMessage, "addChildReorderedCallback"),
        )
        self._watching.append(
            self._callbacks.register(register(self._reordered))
        )
        for handle in boxes:
            callback = om.MNodeMessage.addAttributeChangedCallback(
                handle.object(), self._changed
            )
            self._watching.append(self._callbacks.register(callback))

    def _unwatch(self) -> None:
        """以前のシーンや編集対象の通知が次の表示に届かないようにする。"""
        self._callbacks.remove_many(self._watching)
        self._watching.clear()
        self._boxes = ()

    def _reordered(self, *_args: object) -> None:
        """別の子を移動して先頭が変わった場合も、操作後に再確認する。"""
        self._schedule()

    def _changed(self, message: int, plug: om.MPlug, *_args: object) -> None:
        """削除可否と枠の表示に関わる変化だけを操作後にまとめて反映する。"""
        flags = om.MNodeMessage
        if message & (
            flags.kAttributeAdded
            | flags.kAttributeRemoved
            | flags.kAttributeRenamed
        ) or (
            message
            & (
                flags.kAttributeSet
                | flags.kAttributeLocked
                | flags.kAttributeUnlocked
                | flags.kConnectionMade
                | flags.kConnectionBroken
            )
            and om.MFnAttribute(plug.attribute()).name == "showShape"
        ):
            self._schedule()

    def _expand(self, expanded: bool) -> None:
        """折りたたみ中は接続元の取得を中止し、再展開時にシーンを読み直す。"""
        if not expanded:
            self.deform_panel.clear()
        elif self._editor is not None:
            self._refresh()

    def _edit(self, operation: Callable[[Editor], None]) -> None:
        """通知待ちの旧表示からの操作を防ぎ、保護や失敗時も実際の状態を示す。"""
        if self._editor is None:
            return
        try:
            if self._can_edit():
                operation(self._editor)
        except (ValueError, RuntimeError, TypeError) as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        finally:
            self._refresh()

    def _enable(self, checked: bool) -> None:
        """範囲の作成・削除と復元は同じEditorの一時情報を使う。"""
        self._edit(
            lambda editor: editor.set_focus(*self.names, enabled=checked)
        )

    def _move(self) -> None:
        """先頭にないフォーカスだけをまとめて移動する。"""
        self._edit(lambda editor: editor.move_focus_first(*self.names))

    def _deform(self, checked: bool) -> None:
        """既存のフォーカスだけを指定された版へ切り替える。"""
        self._edit(
            lambda editor: editor.set_deformable(
                *self.names, deformable=checked, role="focus"
            )
        )

    def _show_frame(self, checked: bool) -> None:
        """標準のvisibilityを変えずに調整用の枠だけを切り替える。"""

        def apply(editor: Editor) -> None:
            """編集できなかった親と理由を警告する。"""
            result = editor.set_values(
                *self.names, values={"showShape": checked}, role="focus"
            )
            for item in result.skipped:
                om.MGlobal.displayWarning(
                    f"[bdCtrlShpEditor] {item.controller_name}.showShape  {item.reason}"
                )

        self._edit(apply)

    def _hide_details(self) -> None:
        """OFFや混在時には属性と接続の両方を非表示にし、監視も外す。"""
        self.attributes.clear_selection()
        self.deform_panel.clear()

    def clear(self, reason: str = "") -> None:
        """タブを離れたときや照会失敗時に編集先を破棄する。"""
        self._editor = None
        self.names = ()
        self._unwatch()
        self.check.setEnabled(False)
        self.check.setToolTip(reason)
        self.check.display(set(), target=True)
        self._hide_details()

    def dispose(self) -> None:
        """ウィンドウの破棄に合わせてMayaの監視を終了する。"""
        self.clear()
        self.deform_panel.dispose()
        self._callbacks.dispose()
