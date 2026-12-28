# coding: utf-8
"""表示中の代表に限り、補助線の編集条件が変わったときだけ行を更新する。"""

from __future__ import annotations

from collections.abc import Callable

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import MayaCallbackRegistry
from bd_util.ui import qt

__all__ = ["LINE_GROUPS", "LineConditions"]

LINE_GROUPS: tuple[ctrl_shp.LineGroup, ...] = ("GuideLine", "OffsetLine")


class LineConditions:
    """別のグループにある入力欄を開かず、代表の静的な属性変更をまとめて受け取る。"""

    def __init__(self, owner: qt.QWidget, changed: Callable[[], None]) -> None:
        """監視と遅延実行を形状パネルの寿命に結び付ける。"""
        self._changed = changed
        self._callbacks = MayaCallbackRegistry(owner)
        self._timer = qt.QTimer(owner)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._refresh)
        self._shape: om.MObjectHandle | None = None
        self._shape_type = ""
        self._inputs: dict[ctrl_shp.LineGroup, tuple[str, ...]] = {}
        self._pending: set[ctrl_shp.LineGroup] = set()
        self._disabled: set[ctrl_shp.LineGroup] = set()

    def clear(self) -> None:
        """閉じたタブや以前の対象に対する再判定を取り消す。"""
        self._timer.stop()
        self._pending.clear()
        self._callbacks.remove_many(self._callbacks.callback_ids)
        self._shape = None
        self._inputs.clear()
        self._disabled.clear()

    def sync(
        self, shape: om.MObjectHandle, shape_type: str, expanded: set[str]
    ) -> set[str]:
        """代表変更・再展開時に必要な判定を行い、無効な補助線を返す。"""
        if shape is not self._shape:
            self.clear()
            self._shape = shape
            self._shape_type = shape_type

        # 畳んだ条件だけを外す。もう一方が開いていれば同じ監視を維持する
        for group in LINE_GROUPS:
            if group not in expanded:
                self._inputs.pop(group, None)
                self._pending.discard(group)
                self._disabled.discard(group)
            elif group not in self._inputs:
                fields = ctrl_shp.line_condition_attributes(shape_type, group)
                if fields:
                    self._inputs[group] = fields
                    self._pending.add(group)

        if self._inputs and not self._callbacks.callback_ids:
            self._callbacks.register(
                om.MNodeMessage.addAttributeChangedCallback(
                    shape.object(), self._attribute_changed
                )
            )
        elif not self._inputs and self._callbacks.callback_ids:
            self._callbacks.remove_many(self._callbacks.callback_ids)
        self._evaluate()
        return set(self._disabled)

    def _attribute_changed(
        self, message: int, plug: om.MPlug, *_args: object
    ) -> None:
        """接続を持たない静的な形状属性の書き込みだけをまとめる。"""
        if not message & om.MNodeMessage.kAttributeSet:
            return
        # geoOffset などを一括設定すると子の代わりに親だけが通知される
        name = plug.partialName(useLongNames=True)
        for group, fields in self._inputs.items():
            if name in fields or (
                plug.isCompound
                and not plug.isArray
                and any(
                    plug.child(i).partialName(useLongNames=True) in fields
                    for i in range(plug.numChildren())
                )
            ):
                self._pending.add(group)
        if self._pending and not self._timer.isActive():
            self._timer.start(0)

    def _evaluate(self) -> bool:
        """変更された条件に限り、編集可否が切り替わったかを返す。"""
        shape = self._shape
        if not self._pending or shape is None or not shape.isValid():
            return False
        previous = self._disabled.copy()
        for group in self._pending:
            if ctrl_shp.line_is_effective(
                self._shape_type, group, shape.object()
            ):
                self._disabled.discard(group)
            else:
                self._disabled.add(group)
        self._pending.clear()
        return previous != self._disabled

    def _refresh(self) -> None:
        """ドラッグ中も有効状態が同じ間は選択や編集欄を作り直さない。"""
        if self._evaluate():
            self._changed()
