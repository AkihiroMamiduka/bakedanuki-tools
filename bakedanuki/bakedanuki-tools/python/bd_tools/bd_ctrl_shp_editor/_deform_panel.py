# coding: utf-8
"""本体とフォーカスで共用する、接続専用の変形編集パネル。"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Literal

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ctrl_shp.deformation import COMPONENTS
from bd_util.maya.ui import MayaCallbackRegistry, maya_standard_control_height
from bd_util.ui import GroupBox, apply_standard_control_style, qt

from ._deform_inputs import EditorDeformInputs
from ._deform_row import DeformRow

__all__ = ["DeformPanel"]

_TYPE_LABELS = ("Matrix", "Scale", "Quat", "Rotate")
_GROUPS = ("deformMatrix", "deformScale", "deformQuat", "deformRotate")
_MODES: tuple[Literal["compound", "components"], ...] = (
    "compound",
    "components",
)
_ERRORS = (RuntimeError, ValueError, TypeError)
_ReadStates = Callable[[], tuple[ctrl_shp.DeformInputState, ...]]


class _Choice(qt.QComboBox):
    """混在を未確定表示で示し、ホイール操作にはツールの実効設定を使う。"""

    def __init__(
        self, name: str, labels: tuple[str, ...], parent: qt.QWidget
    ) -> None:
        """末尾に混在用の項目を追加せず、実際に選べる値だけを並べる。"""
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setContextMenuPolicy(qt.Qt.ContextMenuPolicy.NoContextMenu)
        self.setPlaceholderText("混在")
        for text in labels:
            self.addItem(text)
        apply_standard_control_style(
            self, height=maya_standard_control_height(self)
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


class DeformPanel(qt.QWidget):
    """表示中の役割に対応する Editor の変形入力だけを照会・操作する。"""

    def __init__(
        self, parent: qt.QWidget, can_edit: Callable[[], bool]
    ) -> None:
        """タイプと方式の欄を用意し、接続行は表示対象に応じて作る。"""
        super().__init__(parent)
        self._can_edit = can_edit
        self._inputs: EditorDeformInputs | None = None
        self._names: tuple[str, ...] = ()
        self._input_names: tuple[str, ...] = ()
        self._group = ""
        self._callbacks = MayaCallbackRegistry(self)
        self._watching: list[int] = []
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._refresh)
        self.rows: dict[str, DeformRow] = {}
        # スクロールは配置先のタブに任せ、フォーカスの属性行と一緒に動かす
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        choices = qt.QGridLayout()
        choices.setColumnStretch(1, 1)
        layout.addLayout(choices)
        self.type_combo = _Choice("変形タイプ", _TYPE_LABELS, self)
        self.mode_combo = _Choice("接続方式", ("一括", "成分別"), self)
        self._mode_label = qt.QLabel("接続方式", self)
        choices.addWidget(qt.QLabel("変形タイプ", self), 0, 0)
        choices.addWidget(self.type_combo, 0, 1)
        choices.addWidget(self._mode_label, 1, 0)
        choices.addWidget(self.mode_combo, 1, 1)
        self._box = GroupBox("接続元", self)
        self._layout = qt.QVBoxLayout(self._box)
        self._layout.setContentsMargins(6, 12, 6, 6)
        self._layout.setSpacing(9)
        layout.addWidget(self._box)
        layout.addStretch(1)
        self.type_combo.activated.connect(self._set_type)
        self.mode_combo.activated.connect(self._set_mode)
        self.hide()

    @property
    def is_picking(self) -> bool:
        """次の Maya 選択を接続元として待つ間だけ編集対象を固定する。"""
        return any(row.node_picker.is_picking for row in self.rows.values())

    def set_wheel_editing_without_focus(self, enabled: bool) -> None:
        """タイプと方式のコンボボックスに設定を反映する。"""
        policy = qt.Qt.FocusPolicy
        for combo in (self.type_combo, self.mode_combo):
            combo.setFocusPolicy(
                policy.WheelFocus if enabled else policy.StrongFocus
            )

    def sync(
        self,
        inputs: EditorDeformInputs,
        names: tuple[str, ...],
        *,
        read_states: _ReadStates | None = None,
    ) -> None:
        """変形版の親と、今回の選択更新に限って共有できる変形設定を受け取る。"""
        if self._callbacks.is_disposed:
            return
        if names != self._names:
            for row in self.rows.values():
                row.node_picker.cancel_pick()
        self._names = names
        self._inputs = inputs
        self._refresh(read_states)

    def _refresh(self, read_states: _ReadStates | None = None) -> None:
        """編集や外部変更の通知では、親と配線をシーンから改めて取得する。"""
        self._timer.stop()
        if self._inputs is None:
            return
        try:
            # 共有した照会が失敗しても、変形パネル以外の編集欄は残す
            states = (
                read_states()
                if read_states is not None
                else self._inputs.states(*self._names)
            )
            if not states or len(states) != len(self._names):
                self.clear()
                return
            states = self._sync_type(states)
            destinations = self._sync_mode(states)
            self._sync_rows(destinations, states)
            self._watch(states)
            self.show()
        except _ERRORS as error:
            self.clear()
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")

    def _sync_type(
        self, states: tuple[ctrl_shp.DeformInputState, ...]
    ) -> tuple[ctrl_shp.DeformInputState, ...]:
        """タイプを変更できる本体の選択を表示し、Scaleだけ軸カラーも含める。"""
        kinds: set[int] = set()
        has_fixed = False
        for state in states:
            if state.scale_only:
                has_fixed = True
            else:
                kinds.add(state.settings.deform_type)
        fixed = not kinds
        if fixed:
            kinds.add(states[0].settings.deform_type)
        kind = kinds.pop() if len(kinds) == 1 else -1
        # 軸カラーだけのときは表示上の先頭が Scale になり、属性の番号とは異なる
        labels = ("Scale",) if fixed else _TYPE_LABELS
        combo = self.type_combo
        if combo.count() != len(labels):
            with qt.QtCore.QSignalBlocker(combo):
                combo.clear()
                for label in labels:
                    combo.addItem(label)
        combo.setCurrentIndex(0 if fixed else kind)
        self._group = _GROUPS[kind] if kind >= 0 else ""
        mixed = has_fixed and not fixed
        if fixed:
            tip = "軸カラーの変形タイプはScale固定です。"
        elif mixed:
            tip = "軸カラーはScale固定です。Scaleの接続だけ全ての本体に適用します。"
        elif kind < 0:
            tip = "変形タイプが異なります。タイプを選択して揃えます。"
        else:
            tip = ""
        self.type_combo.setToolTip(tip)

        # 接続状態、代表のプラグ、編集先のいずれも対応する本体だけで揃える
        if mixed and self._group != "deformScale":
            self._box.setTitle("接続元（軸カラーを除く）")
            self._input_names = tuple(
                name
                for name, state in zip(self._names, states, strict=True)
                if not state.scale_only
            )
            return tuple(state for state in states if not state.scale_only)
        self._box.setTitle("接続元")
        self._input_names = self._names
        return states

    def _sync_mode(
        self, states: tuple[ctrl_shp.DeformInputState, ...]
    ) -> tuple[str, ...]:
        """異なる接続方式を一方へ暗黙に揃えず、明示指定を待つ。"""
        children = COMPONENTS.get(self._group)
        self.mode_combo.setVisible(children is not None)
        self._mode_label.setVisible(children is not None)
        if not children:
            return (self._group,) if self._group else ()

        modes = {state.mode(self._group) for state in states}
        mixed = "mixed" in modes
        index = -1
        tip = ""
        if mixed:
            tip = "一括と成分別の両方に接続があります。方式を選ぶと反対側を退避して切断します。"
        elif len(modes) != 1:
            tip = "コントローラーごとに接続方式が異なります。方式を選択して揃えます。"
        else:
            index = 0 if "compound" in modes else 1
        self.mode_combo.setCurrentIndex(index)
        self.mode_combo.setToolTip(tip)
        names: tuple[str, ...] = ()
        if index >= 0:
            names = (self._group,) if index == 0 else children
        # 回転順序だけは一括と成分別から独立している
        if self._group == "deformRotate":
            names += ("deformRotateOrder",)
        return names

    def _sync_rows(
        self,
        destinations: tuple[str, ...],
        states: tuple[ctrl_shp.DeformInputState, ...],
    ) -> None:
        """同じ入力行は再利用し、見えなくなる入力の監視と取得待機を外す。"""
        for name in tuple(self.rows):
            if name not in destinations:
                row = self.rows.pop(name)
                self._layout.removeWidget(row)
                row.dispose()
        for index, name in enumerate(destinations):
            if name not in self.rows:
                component = name in COMPONENTS.get(self._group, ())
                label = name[-1] if component else ""
                if name == "deformRotateOrder":
                    label = "回転順序"
                elif name == "deformRotate":
                    label = "回転"
                row = DeformRow(name, label, self._box, component=component)
                row.source_requested.connect(partial(self._set_source, row))
                row.toggle_requested.connect(partial(self._toggle, row))
                row.copy_requested.connect(partial(self._copy_node, row))
                self._layout.insertWidget(index, row)
                self.rows[name] = row
            self.rows[name].sync(self._input_names, states)
        self._box.setVisible(bool(destinations))

    def _watch(self, states: tuple[ctrl_shp.DeformInputState, ...]) -> None:
        """表示中の変形版と単位変換、手動切断後の再接続候補だけを監視する。"""
        self._callbacks.remove_many(self._watching)
        self._watching.clear()
        conversions: set[om.MObjectHandle] = set()
        candidates: set[om.MObjectHandle] = set()
        for state in states:
            self._track(state.shape)
            for link in state.settings.connections:
                if (
                    link.destination in self.rows
                    and link.source_node.isValid()
                    and link.source_node.object().hasFn(om.MFn.kUnitConversion)
                ):
                    conversions.add(link.source_node)
            for name in self.rows:
                candidate = state.candidate(name)
                if candidate is not None and candidate.source_node.isValid():
                    candidates.add(candidate.source_node)

        # 切断後はシェイプに通知が来ない。代表以外での消失もボタンに反映する
        for handle in conversions | candidates:
            self._track(handle.object())
        for handle in candidates:
            callback = om.MNodeMessage.addNodePreRemovalCallback(
                handle.object(), self._schedule
            )
            self._watching.append(self._callbacks.register(callback))

    def _track(self, node: om.MObject) -> None:
        """値の再評価ではなく、型の設定や配線の変更を監視する。"""
        callback = om.MNodeMessage.addAttributeChangedCallback(
            node, self._changed
        )
        self._watching.append(self._callbacks.register(callback))

    def _changed(self, message: int, plug: om.MPlug, *_args: object) -> None:
        """外部の接続・切断とタイプ変更を Maya の操作後にまとめて反映する。"""
        flags = om.MNodeMessage
        if message & (
            flags.kConnectionMade
            | flags.kConnectionBroken
            | flags.kAttributeRemoved
            | flags.kAttributeRenamed
            | flags.kAttributeAdded
        ) or (
            message & flags.kAttributeSet
            and om.MFnAttribute(plug.attribute()).name == "deformType"
        ):
            self._schedule()

    def _schedule(self, *_args: object) -> None:
        """削除や接続操作が完了してから一度だけ再照会する。"""
        if not self._timer.isActive():
            self._timer.start(0)

    def _edit(self, operation: Callable[[EditorDeformInputs], None]) -> None:
        """入力の確定時にだけ変更し、失敗しても実在する配線の表示に戻す。"""
        if (
            self._inputs is None
            or not self._can_edit()
            or self._timer.isActive()
        ):
            self._refresh()
            return
        try:
            operation(self._inputs)
        except _ERRORS as error:
            om.MGlobal.displayWarning(f"[bdCtrlShpEditor] {error}")
        finally:
            self._refresh()

    def _set_type(self, index: int) -> None:
        """Scale 固定の再選択は編集せず、変更可能なときだけタイプを指定する。"""
        if self.type_combo.count() == 1:
            return
        self._edit(
            lambda inputs: inputs.set_type(*self._names, deform_type=index)
        )

    def _set_mode(self, index: int) -> None:
        """非アクティブな接続方式の退避と初回の自動変換を Editor に任せる。"""
        self._edit(
            lambda inputs: inputs.set_mode(
                *self._input_names, group=self._group, mode=_MODES[index]
            )
        )

    def _set_source(self, row: DeformRow) -> None:
        """属性が揃えば即時接続し、空欄の確定では退避候補も解除する。"""
        if row.needs_write:
            self._edit(
                lambda inputs: inputs.set_sources(
                    *self._input_names,
                    sources={row.destination: row.attribute_picker.source},
                )
            )

    def _toggle(self, row: DeformRow, connect: bool) -> None:
        """各親に元の配線があれば優先し、共通の指定は未接続の親にだけ使う。"""

        def toggle(inputs: EditorDeformInputs) -> None:
            """混在している場合も、変更が必要な側だけを操作する。"""
            name = row.destination
            if not connect:
                inputs.disconnect(*self._input_names, destination=name)
            elif row.can_restore:
                inputs.reconnect(*self._input_names, destination=name)
            elif (source := row.attribute_picker.source) is not None:
                inputs.connect(
                    *row.unconnected, destination=name, source=source
                )

        self._edit(toggle)

    def _copy_node(self, origin: DeformRow, all_components: bool) -> None:
        """属性と番号は各行に残し、該当成分のノード変更を1回の Undo にまとめる。"""
        node = origin.node_picker.node
        if node is None or not origin.component:
            return

        def copy(inputs: EditorDeformInputs) -> None:
            """未指定の成分へのコピーでは、切断候補や消失した指定も保護する。"""
            sources: dict[str, om.MPlug | None] = {}
            for row in self.rows.values():
                if not row.component or row is origin:
                    continue
                if not all_components and (
                    row.node_picker.node_name or row.needs_write
                ):
                    continue
                row.assign_node(node)
                if row.needs_write:
                    sources[row.destination] = row.attribute_picker.source
            if sources:
                inputs.set_sources(*self._input_names, sources=sources)

        self._edit(copy)

    def clear(self) -> None:
        """タブを離れるときに古い対象への表示更新と操作を止める。"""
        self._timer.stop()
        self._inputs = None
        self._names = ()
        self._input_names = ()
        self._callbacks.remove_many(self._watching)
        self._watching.clear()
        for row in self.rows.values():
            self._layout.removeWidget(row)
            row.dispose()
        self.rows.clear()
        self.hide()

    def dispose(self) -> None:
        """ウィンドウの終了時にすべての監視を解除する。"""
        self.clear()
        self._callbacks.dispose()
