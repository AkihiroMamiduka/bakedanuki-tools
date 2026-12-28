# coding: utf-8
"""ツリーの形状とDraw Overrideを同期し、削除の保護に関わる属性変更を通知する。"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Protocol, cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import MayaCallbackRegistry, color_index_rgb
from bd_util.ui import qt

from ._shape_combo import shape_label
from .editor import ControllerEntry, ControllerQuery

__all__ = ["Appearance", "TreeAppearance", "DECORATION_SIZE"]

_ICON_SIZE = 16
_SWATCH_SIZE = 14
_SWATCH_LEFT = _ICON_SIZE + 2
DECORATION_SIZE = qt.QSize(_SWATCH_LEFT + _SWATCH_SIZE, _ICON_SIZE)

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


def _icon(pixmap: qt.QPixmap) -> qt.QIcon:
    """選択時も形状と色見本にスタイルの着色を加えない。"""
    icon = qt.QIcon(pixmap)
    modes = cast(_IconModes, icon)
    modes.addPixmap(pixmap, qt.QIcon.Mode.Selected)
    modes.addPixmap(pixmap, qt.QIcon.Mode.Active)
    return icon


def _blank() -> qt.QPixmap:
    """形状や色のない行でも同じ幅を確保する。"""
    pixmap = qt.QPixmap(DECORATION_SIZE)
    pixmap.fill(qt.Qt.GlobalColor.transparent)
    return pixmap


def _base_icon(image: qt.QImage) -> qt.QIcon:
    """両版に共通する形状画像を縮小し、右側を色見本のために空ける。"""
    scaled = qt.QPixmap.fromImage(image).scaled(
        _ICON_SIZE,
        _ICON_SIZE,
        qt.Qt.AspectRatioMode.KeepAspectRatio,
        qt.Qt.TransformationMode.SmoothTransformation,
    )
    pixmap = _blank()
    painter = qt.QPainter(pixmap)
    painter.drawPixmap(0, 0, scaled)
    painter.end()
    return _icon(pixmap)


@dataclass(frozen=True, slots=True)
class Appearance:
    """版を含む形状と、シェイプまたは親の設定色を示す表示情報。"""

    label: str
    icon: qt.QIcon | None = None
    tooltip: str = ""
    rgb: tuple[float, float, float] | None = None
    filled: bool = False

    def decoration(self) -> qt.QIcon | qt.QPixmap:
        """色指定のある行だけ、共用する形状画像の右に色見本を描き足す。"""
        if self.icon is None:
            return _blank()
        if self.rgb is None:
            return self.icon
        pixmap = self.icon.pixmap(DECORATION_SIZE)
        color = qt.QColor.fromRgbF(
            *(max(0.0, min(1.0, value)) for value in self.rgb)
        )
        painter = qt.QPainter(pixmap)
        painter.translate(_SWATCH_LEFT, (_ICON_SIZE - _SWATCH_SIZE) // 2)
        if self.filled:
            painter.fillRect(1, 1, 12, 12, color)
        else:
            painter.setPen(color)
            painter.drawRect(1, 1, 11, 11)
            painter.drawRect(2, 2, 9, 9)
        painter.end()
        return _icon(pixmap)


def _appearance(
    label: str, icon: qt.QIcon, parent: om.MObject, shape: om.MObject
) -> Appearance:
    """本体側が無効なときだけ直上の親を調べ、表示状態や透明度は含めない。"""
    node = om.MFnDependencyNode(shape)
    enabled = node.findPlug("overrideEnabled", False).asBool()
    if not enabled:
        node = om.MFnDependencyNode(parent)
        if not node.findPlug("overrideEnabled", False).asBool():
            return Appearance(label, icon, "色指定なし")
    source = "シェイプ" if enabled else "親コントローラー"
    if node.findPlug("overrideRGBColors", False).asBool():
        color = node.findPlug("overrideColorRGB", False)
        r, g, b = (color.child(i).asFloat() for i in range(3))
        return Appearance(
            label,
            icon,
            f"{source}　RGB ({r:.4g}, {g:.4g}, {b:.4g})",
            (r, g, b),
            enabled,
        )

    # 0は明示的な色指定なし。親の色へはフォールバックしない
    index = node.findPlug("overrideColor", False).asInt()
    tooltip = f"{source}　インデックス {index}"
    if not index:
        return Appearance(label, icon, tooltip + "（色指定なし）")
    rgb = color_index_rgb(index)
    return Appearance(label, icon, tooltip, rgb, enabled and rgb is not None)


@dataclass(slots=True)
class _Target:
    """改名やツリー内の移動で変わらない登録ごとに監視先を保持する。"""

    parent: om.MObjectHandle
    shape: om.MObjectHandle | None = None
    node_type: str | None = None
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
        self._icons: dict[str, qt.QIcon] = {}
        self._apply = apply
        self._callbacks = MayaCallbackRegistry(self)
        self._targets: dict[object, _Target] = {}
        self._parents: dict[om.MObjectHandle, object] = {}
        self._shapes: set[object] = set()
        self._colors: set[object] = set()
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    def _shape_icon(self, node_type: str) -> qt.QIcon:
        """縮小は形状ごとに一度だけ行い、変形版は右下に印を重ねる。"""
        if node_type in self._icons:
            return self._icons[node_type]
        definition = ctrl_shp.definition_for_node_type(node_type)
        if definition is None:
            raise ValueError(f"未定義の形状です: {node_type}")

        if node_type == definition.deformable_node_type:
            base = self._shape_icon(definition.node_type)
            pixmap = base.pixmap(DECORATION_SIZE)
            painter = qt.QPainter(pixmap)
            painter.setRenderHint(qt.QPainter.RenderHint.Antialiasing)
            painter.setPen(qt.QColor("#173536"))
            painter.setBrush(qt.QColor("#4ce6cd"))
            painter.drawEllipse(10, 10, 5, 5)
            painter.end()
            self._icons[node_type] = _icon(pixmap)
        else:
            image = qt.QImage(str(definition.icon_path))
            self._icons[node_type] = _base_icon(image)
        return self._icons[node_type]

    def refresh_icon(self, name: ctrl_shp.ShapeName, image: qt.QImage) -> None:
        """再撮影した形状の両版だけを更新し、行ごとの色と説明を維持する。"""
        # 後から追加する行でも、変形版の印は新しい通常版に重ねる
        definition = ctrl_shp.shape_definition(name)
        self._icons[definition.node_type] = _base_icon(image)
        self._icons.pop(definition.deformable_node_type, None)

        # 非表示の行を含めて登録時の型で照合し、シーンを再照会しない
        types = (definition.node_type, definition.deformable_node_type)
        for key, target in self._targets.items():
            node_type = target.node_type
            if node_type is None or node_type not in types:
                continue
            target.view = replace(
                target.view, icon=self._shape_icon(node_type)
            )
            self._apply(key, target.view)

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
        target.node_type = None
        label = shape_label(state)
        if len(state.main_shapes) == 1:
            main = state.main_shapes[0]
            shape = om.MObjectHandle(main.m_obj)
            target.shape = shape
            target.node_type = main.node_type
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
                label,
                self._shape_icon(main.node_type),
                target.parent.object(),
                shape.object(),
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
                assert target.view.icon is not None
                view = _appearance(
                    target.view.label,
                    target.view.icon,
                    target.parent.object(),
                    shape.object(),
                )
                if view != target.view:
                    target.view = view
                    self._apply(key, view)
