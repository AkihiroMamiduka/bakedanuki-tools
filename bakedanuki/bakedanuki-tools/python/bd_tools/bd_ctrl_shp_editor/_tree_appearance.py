# coding: utf-8
"""ツリーの形状とDraw Overrideを同期し、削除の保護に関わる属性変更を通知する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Protocol, cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import MayaCallbackRegistry, color_index_rgb
from bd_util.ui import qt

from ._shape_combo import shape_label
from .editor import ControllerEntry, ControllerQuery

__all__ = ["Appearance", "TreeAppearance"]

_COLOR_ATTRIBUTES = frozenset(
    (
        "drawOverride",
        "overrideEnabled",
        "overrideRGBColors",
        "overrideColor",
        "overrideColorRGB",
        "overrideColorR",
        "overrideColorG",
        "overrideColorB",
    )
)


class _IconModes(Protocol):
    """Qtの複数のオーバーロードから画像と表示モードを受けるものだけを使う。"""

    def addPixmap(self, pixmap: qt.QPixmap, mode: qt.QIcon.Mode, /) -> None:
        """指定モードに使う画像を追加する。"""
        ...


@dataclass(frozen=True, slots=True)
class Appearance:
    """形状名と、シェイプまたは親の設定色を示す表示情報。"""

    label: str
    tooltip: str = ""
    rgb: tuple[float, float, float] | None = None
    filled: bool = False

    def decoration(self) -> qt.QIcon | qt.QPixmap:
        """色見本がない行も名前の左端を揃え、選択時も設定色を保つ。"""
        pixmap = qt.QPixmap(14, 14)
        pixmap.fill(qt.Qt.GlobalColor.transparent)
        if self.rgb is None:
            return pixmap
        color = qt.QColor.fromRgbF(
            *(max(0.0, min(1.0, value)) for value in self.rgb)
        )
        painter = qt.QPainter(pixmap)
        if self.filled:
            painter.fillRect(1, 1, 12, 12, color)
        else:
            painter.setPen(color)
            painter.drawRect(1, 1, 11, 11)
            painter.drawRect(2, 2, 9, 9)
        painter.end()
        icon = qt.QIcon(pixmap)
        modes = cast(_IconModes, icon)
        modes.addPixmap(pixmap, qt.QIcon.Mode.Selected)
        modes.addPixmap(pixmap, qt.QIcon.Mode.Active)
        return icon


def _appearance(
    label: str, parent: om.MObject, shape: om.MObject
) -> Appearance:
    """本体側が無効なときだけ直上の親を調べ、表示状態や透明度は含めない。"""
    node = om.MFnDependencyNode(shape)
    enabled = node.findPlug("overrideEnabled", False).asBool()
    if not enabled:
        node = om.MFnDependencyNode(parent)
        if not node.findPlug("overrideEnabled", False).asBool():
            return Appearance(label, "色指定なし")
    source = "シェイプ" if enabled else "親コントローラー"
    if node.findPlug("overrideRGBColors", False).asBool():
        color = node.findPlug("overrideColorRGB", False)
        r, g, b = (color.child(i).asFloat() for i in range(3))
        return Appearance(
            label,
            f"{source}　RGB ({r:.4g}, {g:.4g}, {b:.4g})",
            (r, g, b),
            enabled,
        )

    # 0は明示的な色指定なし。親の色へはフォールバックしない
    index = node.findPlug("overrideColor", False).asInt()
    tooltip = f"{source}　インデックス {index}"
    if not index:
        return Appearance(label, tooltip + "（色指定なし）")
    rgb = color_index_rgb(index)
    return Appearance(label, tooltip, rgb, enabled and rgb is not None)


@dataclass(slots=True)
class _Target:
    """改名やツリー内の移動で変わらない登録ごとに監視先を保持する。"""

    parent: om.MObjectHandle
    shape: om.MObjectHandle | None = None
    callbacks: tuple[int, ...] = ()
    view: Appearance = Appearance("")


class TreeAppearance(qt.QObject):
    """登録先の追加・削除と、既存の行への差分通知を分ける。"""

    protection_changed = qt.Signal()

    def __init__(
        self,
        owner: qt.QTreeWidget,
        apply: Callable[[object, Appearance], None],
    ) -> None:
        """属性通知の中ではMayaの値を読まず、操作完了後に対象行だけを更新する。"""
        super().__init__(owner)
        self._tree = owner
        self._apply = apply
        self._callbacks = MayaCallbackRegistry(self)
        self._targets: dict[object, _Target] = {}
        self._parents: dict[om.MObjectHandle, object] = {}
        self._shapes: set[object] = set()
        self._colors: set[object] = set()
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    @contextmanager
    def _batch_labels(self, count: int) -> Generator[None, None, None]:
        """複数の形状名を変える間だけ、行ごとの列幅の再計算を止める。"""
        if count < 2:
            yield
            return

        # ドック表示後に初期のヘッダーが無効になるため、更新ごとに取得する
        header = self._tree.header()
        mode = qt.QHeaderView.ResizeMode
        if header.sectionResizeMode(1) != mode.ResizeToContents:
            yield
            return
        header.setSectionResizeMode(1, mode.Fixed)
        try:
            yield
        finally:
            header.setSectionResizeMode(1, mode.ResizeToContents)

    def sync(
        self,
        query: ControllerQuery,
        entries: Iterable[ControllerEntry],
        *,
        rebuilt: bool,
    ) -> None:
        """現在の名前空間で有効な登録だけを監視し、新しいQt行に表示を戻す。"""
        current = {e.key: e.name for e in entries if e.exists}
        removed = [
            key
            for key, target in self._targets.items()
            if key not in current or not target.parent.isValid()
        ]
        if removed:
            self._remove(removed)
        # 以前からある行は選択やグループの変更だけでは再照会しない
        added = {
            name: key
            for key, name in current.items()
            if key not in self._targets
        }
        with self._batch_labels(len(current) if rebuilt else len(added)):
            if rebuilt:
                for key, target in self._targets.items():
                    self._apply(key, target.view)
            if added:
                for state in query.shape_summaries(*added):
                    key = added[state.controller_name.rpartition(":")[2]]
                    handle = om.MObjectHandle(state.controller)
                    self._parents[handle] = key
                    self._targets[key] = _Target(handle)
                    self._update_shape(key, state)
        self.flush()

    def _remove(self, keys: Iterable[object]) -> None:
        """登録解除・欠損・リグ切替で不要になった監視をまとめて解除する。"""
        callbacks: list[int] = []
        for key in keys:
            target = self._targets.pop(key)
            self._shapes.discard(key)
            self._colors.discard(key)
            callbacks.extend(target.callbacks)
        self._callbacks.remove_many(callbacks)
        self._parents = {t.parent: k for k, t in self._targets.items()}

    def clear(self) -> None:
        """以前のシーンの通知を次の登録に適用しない。"""
        self._timer.stop()
        self._remove(tuple(self._targets))

    def dispose(self) -> None:
        """ドックを閉じたときにも待機中の通知と監視を終了する。"""
        self.clear()
        self._callbacks.dispose()

    def child_changed(self, parent: om.MDagPath) -> None:
        """付け替えの前後を含め、本体やフォーカスが増減した登録を記録する。"""
        key = self._parents.get(om.MObjectHandle(parent.node()))
        if key is not None:
            self._shapes.add(key)
            if not self._timer.isActive():
                self._timer.start(0)

    def _update_shape(self, key: object, state: ctrl_shp.ShapeSummary) -> None:
        """親と本体の色を監視し、フォーカスでは追加属性の構成だけを調べる。"""
        target = self._targets[key]
        callbacks: list[int] = []
        target.shape = None
        label = shape_label(state)
        if len(state.main_shapes) == 1:
            shape = om.MObjectHandle(state.main_shapes[0].m_obj)
            target.shape = shape
            for handle in (target.parent, shape):
                node = handle.object()
                callbacks.append(
                    self._callbacks.register(
                        om.MNodeMessage.addAttributeChangedCallback(
                            node, self._attribute_changed, key
                        )
                    )
                )
                callbacks.append(
                    self._callbacks.register(
                        om.MNodeMessage.addNodeDirtyPlugCallback(
                            node, self._plug_dirty, key
                        )
                    )
                )
            target.view = _appearance(
                label, target.parent.object(), shape.object()
            )
        else:
            target.view = Appearance(label)

        # 形状タブからの一括削除に備え、色の更新に使うキーは渡さない
        if len(state.focus_bounding_boxes) == 1:
            callbacks.append(
                self._callbacks.register(
                    om.MNodeMessage.addAttributeChangedCallback(
                        state.focus_bounding_boxes[0], self._attribute_changed
                    )
                )
            )
        target.callbacks = tuple(callbacks)
        self._apply(key, target.view)

    def _attribute_changed(
        self,
        message: int,
        plug: om.MPlug,
        _other: om.MPlug,
        key: object = None,
    ) -> None:
        """追加属性の構成変更と色の再取得を分け、読取り通知を無視する。"""
        node = om.MNodeMessage
        if message & (
            node.kAttributeAdded
            | node.kAttributeRemoved
            | node.kAttributeRenamed
        ):
            # 削除中のプラグを参照せず、構成が確定した後の再判定を依頼する
            self.protection_changed.emit()
            return
        if key is not None and message & (
            node.kAttributeSet | node.kConnectionMade | node.kConnectionBroken
        ):
            self._queue_color(key, plug)

    def _plug_dirty(
        self, _node: om.MObject, plug: om.MPlug, key: object
    ) -> None:
        """接続元から伝わった色の変更を検出する。"""
        self._queue_color(key, plug)

    def _queue_color(self, key: object, plug: om.MPlug) -> None:
        """子成分と複合親から届く通知を登録ごとにまとめる。"""
        # 色の監視対象はdrawOverrideとその配下に限り、単独属性では名前を取得しない
        if (
            (not plug.isChild and not plug.isCompound)
            or key in self._colors
            or key in self._shapes
            or key not in self._targets
        ):
            return
        if plug.partialName(useLongNames=True) in _COLOR_ATTRIBUTES:
            self._colors.add(key)
            if not self._timer.isActive():
                self._timer.start(0)

    def flush(self) -> None:
        """同じ登録で本体が変われば古い色通知を捨て、新しい本体から読む。"""
        self._timer.stop()
        shapes, self._shapes = self._shapes, set()
        colors, self._colors = self._colors - shapes, set()
        # 複数の本体を置換してもレジストリの全件走査は一度にまとめる
        if shapes:
            self._callbacks.remove_many(
                [cid for key in shapes for cid in self._targets[key].callbacks]
            )
            with self._batch_labels(len(shapes)):
                for key in shapes:
                    parent = self._targets[key].parent
                    if parent.isValid():
                        self._update_shape(
                            key, ctrl_shp.shape_summary(parent.object())
                        )
        for key in colors:
            target = self._targets[key]
            shape = target.shape
            if (
                target.parent.isValid()
                and shape is not None
                and shape.isValid()
            ):
                view = _appearance(
                    target.view.label, target.parent.object(), shape.object()
                )
                if view != target.view:
                    target.view = view
                    self._apply(key, view)
