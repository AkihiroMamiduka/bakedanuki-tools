# coding: utf-8
"""登録名とグループを解決し、本体またはフォーカスの変形入力を編集する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from typing import Literal, cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp

from ._hierarchy import Group

__all__ = ["EditorDeformInputs"]


class EditorDeformInputs:
    """現在のリグの登録を対象に、役割ごとに接続方式と再接続候補を保持する。

    `Editor.deform_inputs()` から取得する。変更操作には登録名やグループを
    可変長引数で渡す。対象は呼び出すたびに解決し、重複、欠損、指定した
    役割の変形版がない親を除く。未登録の名前や別のリグの項目は拒否する。
    """

    def __init__(
        self,
        resolve: Callable[[tuple[str | Group, ...]], Iterator[om.MObject]],
        inputs: ctrl_shp.DeformInputs,
    ) -> None:
        """登録の解決方法と、Editorが役割ごとに保持する変形入力を受け取る。"""
        self._resolve = resolve
        self._inputs = inputs

    def _single(self, controller: object) -> om.MObject | None:
        """単独照会ではグループの先頭を暗黙に選ばず、登録名だけを受け付ける。"""
        if not isinstance(controller, str):
            raise TypeError("コントローラーの登録名を指定してください。")
        return next(self._resolve((controller,)), None)

    def states(
        self, *items: str | Group
    ) -> tuple[ctrl_shp.DeformInputState, ...]:
        """変形版の配線・方式・再接続候補を登録の選択順にまとめて取得する。"""
        return self._inputs.states(*self._resolve(items))

    def set_sources(
        self, *items: str | Group, sources: Mapping[str, str | om.MPlug | None]
    ) -> None:
        """指定した入力だけをまとめて変更する。`None` は候補も含めた解除。"""
        self._inputs.set_sources(*self._resolve(items), sources=sources)

    def mode(
        self, controller: str, *, group: str
    ) -> Literal["compound", "components", "mixed"] | None:
        """登録名から一括、成分別、混在の別を取得する。対象なしは `None`。"""
        node = self._single(controller)
        if node is None:
            return None
        return self._inputs.mode(node, group=group)

    def candidate(
        self, controller: str, *, destination: str
    ) -> ctrl_shp.DeformConnection | None:
        """手動切断などで残した候補を返す。直接接続中や対象なしは `None`。"""
        node = self._single(controller)
        if node is None:
            return None
        return self._inputs.candidate(node, destination=destination)

    def set_type(self, *items: str | Group, deform_type: int) -> None:
        """配線を維持し、Matrix、Scale、Quat、Rotate の順に 0～3 で指定する。"""
        self._inputs.set_type(*self._resolve(items), deform_type=deform_type)

    def set_mode(
        self,
        *items: str | Group,
        group: str,
        mode: Literal["compound", "components"],
    ) -> None:
        """複合入力を一括または成分別に切り替え、反対側の配線を退避する。

        `group` は `deformScale`、`deformQuat`、`deformRotate` のいずれか。
        初めて使う方式だけ自動変換し、使用済みなら以前の接続状態に戻す。
        """
        self._inputs.set_mode(*self._resolve(items), group=group, mode=mode)

    def connect(
        self,
        *items: str | Group,
        destination: str,
        source: str | om.MPlug,
    ) -> None:
        """指定した変形入力を共通の接続元へつなぐ。

        `source` は Maya 上の接続元のプラグか属性名付きのノード名。
        `destination` が `deformRotateOrder` の場合はノード名だけでもよい。
        """
        self._inputs.connect(
            *self._resolve(items), destination=destination, source=source
        )

    def disconnect(self, *items: str | Group, destination: str) -> None:
        """指定した変形入力を切断して初期化し、親ごとに再接続候補を残す。"""
        self._inputs.disconnect(*self._resolve(items), destination=destination)

    def reconnect(self, *items: str | Group, destination: str) -> None:
        """手動切断した入力に各親の候補を再接続し、既存接続は維持する。"""
        self._inputs.reconnect(*self._resolve(items), destination=destination)

    def reset(
        self, *items: str | Group, destination: str | None = None
    ) -> None:
        """指定入力の接続、手入力値、候補を初期化する。省略時は全変形入力。"""
        self._inputs.reset(*self._resolve(items), destination=destination)

    def restore(
        self,
        *items: str | Group,
        settings: Mapping[str, ctrl_shp.DeformationSettings],
    ) -> None:
        """登録短名に対応する変形タイプと全タイプの接続を復元する。

        `settings` のキーはネームスペースを除いた登録名。指定した対象のうち
        設定のある親だけを変更する。未接続の入力は初期値に戻す。
        """
        nodes = tuple(self._resolve(items))
        # 登録短名を現在の親のフルパスに変換し、他のリグや未指定の親を除く
        records: dict[str, ctrl_shp.DeformationSettings] = {}
        for node in nodes:
            parent = om.MFnDagNode(node)
            name = cast(str, parent.absoluteName()).rpartition(":")[2]
            if name in settings:
                records[cast(str, parent.fullPathName())] = settings[name]
        self._inputs.restore(*nodes, settings=records)
