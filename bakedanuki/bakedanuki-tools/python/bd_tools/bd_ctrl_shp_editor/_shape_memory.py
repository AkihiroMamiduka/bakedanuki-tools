# coding: utf-8
"""本体とフォーカスの置換で一時的に使わなくなる設定を管理する。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from weakref import ref

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp

__all__ = ["ShapeMemory"]


def _remap(
    settings: ctrl_shp.DeformationSettings,
    replacements: dict[om.MObjectHandle, om.MObjectHandle] | None = None,
) -> ctrl_shp.DeformationSettings:
    """今回の置換またはUndoで接続元の実体が変わった設定だけ作り直す。"""
    links = tuple(
        link.remap_source(replacements) for link in settings.connections
    )
    if links == settings.connections:
        return settings
    return replace(settings, connections=links)


@dataclass(frozen=True, slots=True)
class _DeletedCube:
    """通常版として再作成する値と、後から変形を有効にするときの設定。"""

    cube: ctrl_shp.CubeSettings
    dormant: ctrl_shp.DeformationSettings | None


@dataclass(frozen=True, slots=True)
class _DeletedFocus:
    """フォーカスの削除時の実体と設定。通常版では退避中の変形も残す。"""

    original: om.MObjectHandle
    settings: ctrl_shp.FocusSettings
    dormant: ctrl_shp.DeformationSettings | None

    def remap(
        self,
        replacements: dict[om.MObjectHandle, om.MObjectHandle] | None = None,
    ) -> _DeletedFocus:
        """削除中に変わった接続元を変形版と通常版の両方で追跡する。"""
        if self.settings.deformation is not None:
            deformation = _remap(self.settings.deformation, replacements)
            return replace(
                self, settings=replace(self.settings, deformation=deformation)
            )
        if self.dormant is not None:
            return replace(self, dormant=_remap(self.dormant, replacements))
        return self


@dataclass(frozen=True, slots=True)
class _Pending:
    """実行直前に保護された親を、処理後も元のシェイプの実体で判定する。"""

    parent: om.MObject
    path: str
    original: om.MObjectHandle | None = None
    deformation: ctrl_shp.DeformationSettings | None = None
    name: str = ""
    cube: ctrl_shp.CubeSettings | None = None


class ShapeMemory:
    """実行に成功した親だけ、シェイプの置換と削除に伴う退避情報を更新する。"""

    def __init__(self) -> None:
        """登録や名前空間をまたいで親の実体を追跡し、本体とフォーカスを分ける。"""
        self._inputs: dict[ctrl_shp.ShapeRole, ctrl_shp.DeformInputs] = {
            "main": ctrl_shp.DeformInputs(),
            "focus": ctrl_shp.DeformInputs(role="focus"),
        }
        self._deleted: dict[om.MObjectHandle, _DeletedCube] = {}
        self._deleted_focus: dict[om.MObjectHandle, _DeletedFocus] = {}
        self._dormant: dict[
            tuple[om.MObjectHandle, om.MObjectHandle],
            ctrl_shp.DeformationSettings,
        ] = {}

    def inputs(self, role: ctrl_shp.ShapeRole) -> ctrl_shp.DeformInputs:
        """操作する役割ごとに、未使用の方式や手動切断後の候補を共有する。"""
        if role not in self._inputs:
            raise ValueError(f"未定義の役割です: {role!r}")
        return self._inputs[role]

    def _prune(self) -> None:
        """Undoで戻せる実体を残し、履歴からも消えた退避情報を解放する。"""
        self._deleted = {
            key: saved for key, saved in self._deleted.items() if key.isAlive()
        }
        self._deleted_focus = {
            key: saved
            for key, saved in self._deleted_focus.items()
            if key.isAlive()
        }
        self._dormant = {
            key: saved
            for key, saved in self._dormant.items()
            if key[0].isAlive() and key[1].isAlive()
        }

    def _prepare(
        self,
        node: om.MObject,
        change: ctrl_shp.ShapeChange,
        focus: bool,
    ) -> _Pending:
        """今回の変更で失う情報だけを読み、既存の退避内容はまだ更新しない。"""
        parent = om.MObjectHandle(node)
        path = change.controller_path
        if change.action == "create":
            saved = self._deleted.get(parent)
            if saved is None:
                return _Pending(node, path)
            return _Pending(
                node,
                path,
                deformation=_remap(saved.dormant) if saved.dormant else None,
                cube=saved.cube,
            )

        state = ctrl_shp.shape_state(node)
        shape = state.focus_bounding_box if focus else state.main_shape
        if shape is None:
            raise ValueError(f"変更対象のシェイプがありません: {path}")
        original = om.MObjectHandle(shape.m_obj)
        deformable = state.focus_deformable if focus else state.deformable
        if deformable:
            deformation = ctrl_shp.capture_deformation_settings(shape)
        else:
            deformation = self._dormant.get((parent, original))
            if deformation is not None:
                deformation = _remap(deformation)
        cube = (
            ctrl_shp.capture_cube_settings(shape)
            if change.action == "delete"
            else None
        )
        return _Pending(
            node,
            path,
            original,
            deformation,
            shape.name.rpartition(":")[2],
            cube,
        )

    def _changes(
        self,
        nodes: tuple[om.MObject, ...],
        preview: ctrl_shp.ShapePreview,
    ) -> tuple[tuple[om.MObject, ctrl_shp.ShapeChange], ...]:
        """全件を事前確認し、保護する親を設定の取得と実行の両方から除外する。"""
        self._prune()
        preview.warn_skipped()
        preview.raise_for_errors()
        return tuple(
            (node, change)
            for node, change in zip(nodes, preview.changes, strict=True)
            if not change.skipped and change.action != "unchanged"
        )

    def apply_focus(
        self,
        nodes: tuple[om.MObject, ...],
        preview: ctrl_shp.ShapePreview,
        enabled: bool,
    ) -> None:
        """初回は既定のフォーカスを作成し、再作成時だけ各親の設定を戻す。"""
        changes = self._changes(nodes, preview)
        if not changes:
            return
        targets = tuple(node for node, _ in changes)
        if not enabled:
            self._delete_focus(targets)
            return

        # 退避中の改名や親子付けを考慮し、今回の親のフルパスで設定を渡す
        settings: dict[str, ctrl_shp.FocusSettings] = {}
        originals: dict[str, om.MObjectHandle] = {}
        pending: list[_Pending] = []
        for node, change in changes:
            deleted = self._deleted_focus.get(om.MObjectHandle(node))
            if deleted is None:
                continue
            saved = deleted.remap()
            path = change.controller_path
            settings[path] = saved.settings
            if saved.original.isAlive():
                originals[path] = saved.original
            pending.append(
                _Pending(
                    node,
                    path,
                    originals.get(path),
                    saved.settings.deformation or saved.dormant,
                )
            )
        ctrl_shp.set_focus(
            *targets, enabled=True, settings=settings, originals=originals
        )
        self._remember(pending, "focus")

    def _delete_focus(self, targets: tuple[om.MObject, ...]) -> None:
        """全件の切断前に設定を取得し、退避内容を削除と同じ履歴で更新する。"""
        before: dict[om.MObjectHandle, _DeletedFocus | None] = {}
        after: dict[om.MObjectHandle, _DeletedFocus] = {}
        for node in targets:
            shape = ctrl_shp.focus_bounding_box(node)
            if shape is None:
                continue
            parent = om.MObjectHandle(node)
            original = om.MObjectHandle(shape.m_obj)
            before[parent] = self._deleted_focus.get(parent)
            after[parent] = _DeletedFocus(
                original,
                ctrl_shp.capture_focus_settings(shape),
                self._dormant.get((parent, original)),
            )

        # Undo履歴からEditorを保持せず、実行直前に保護された親も変更しない
        owner = ref(self)

        def update(forward: bool) -> None:
            """再作成と再削除を取り消した場合も、その時点の設定を使う。"""
            memory = owner()
            if memory is None:
                return
            for parent, deleted in after.items():
                if forward:
                    if not deleted.original.isValid():
                        memory._deleted_focus[parent] = deleted
                elif (old := before[parent]) is not None:
                    memory._deleted_focus[parent] = old
                else:
                    memory._deleted_focus.pop(parent, None)

        ctrl_shp.set_focus(*targets, enabled=False, on_deleted=update)

    def apply(
        self,
        nodes: tuple[om.MObject, ...],
        preview: ctrl_shp.ShapePreview,
        deformable: bool | None,
        *,
        role: ctrl_shp.ShapeRole | None = None,
        shape_type: str | None = None,
    ) -> None:
        """作成も許す形状指定と、既存の役割だけの変更を分ける。"""
        pending = [
            self._prepare(node, change, role == "focus")
            for node, change in self._changes(nodes, preview)
        ]
        if not pending:
            return
        targets = tuple(item.parent for item in pending)
        if role is None and shape_type is None:
            ctrl_shp.set_shape(*targets, shape_type=None)
            for item in pending:
                if (
                    item.original is not None
                    and not item.original.isValid()
                    and item.cube is not None
                ):
                    self._deleted[om.MObjectHandle(item.parent)] = (
                        _DeletedCube(item.cube, item.deformation)
                    )
            return

        self._build(pending, targets, shape_type, role, deformable)
        self._remember(pending, role or "main")

    @staticmethod
    def _build(
        pending: list[_Pending],
        targets: tuple[om.MObject, ...],
        shape_type: str | None,
        role: ctrl_shp.ShapeRole | None,
        deformable: bool | None,
    ) -> None:
        """置換時は現行の静的な値を優先し、再作成時だけ削除時の値を渡す。"""
        cubes: dict[str, ctrl_shp.CubeSettings] = {}
        boxes: dict[str, ctrl_shp.FocusSettings] = {}
        for item in pending:
            if item.cube is not None:
                cubes[item.path] = (
                    replace(item.cube, deformation=item.deformation)
                    if deformable
                    else item.cube
                )
            elif deformable and item.deformation is not None:
                if role == "focus":
                    boxes[item.path] = ctrl_shp.FocusSettings(
                        item.name, (), item.deformation
                    )
                else:
                    cubes[item.path] = ctrl_shp.CubeSettings(
                        item.name, (), item.deformation
                    )
        if role is None:
            ctrl_shp.set_shape(
                *targets,
                shape_type=shape_type,
                deformable=deformable,
                cube_settings=cubes,
            )
        else:
            assert deformable is not None
            ctrl_shp.set_deformable(
                *targets,
                role=role,
                deformable=deformable,
                settings=boxes if role == "focus" else cubes,
            )

    def _remember(
        self,
        pending: list[_Pending],
        role: ctrl_shp.ShapeRole,
    ) -> None:
        """通常版の実体ごとに設定を分け、Undoで戻った古い版にも対応する。"""
        restored: dict[str, ctrl_shp.DeformationSettings] = {}
        replacements: dict[om.MObjectHandle, om.MObjectHandle] = {}
        for item in pending:
            if item.original is not None and item.original.isValid():
                continue
            if item.original is None and item.deformation is None:
                continue
            state = ctrl_shp.shape_state(item.parent)
            shape = (
                state.focus_bounding_box
                if role == "focus"
                else state.main_shape
            )
            if shape is None:
                continue
            handle = om.MObjectHandle(shape.m_obj)
            if item.original is not None:
                replacements[item.original] = handle

            if item.deformation is None:
                continue
            # 再作成では通常版と変形版が混在するため、結果を親ごとに調べる
            deformable = (
                state.focus_deformable if role == "focus" else state.deformable
            )
            if deformable:
                restored[item.path] = item.deformation
            else:
                key = om.MObjectHandle(item.parent), handle
                self._dormant[key] = item.deformation

        # 復元できなかった入力の候補だけを残し、接続操作や履歴を増やさない
        if restored:
            self.inputs(role).remember_restored(*restored, settings=restored)
        if replacements:
            self._remap_sources(replacements)

    def _remap_sources(
        self, replacements: dict[om.MObjectHandle, om.MObjectHandle]
    ) -> None:
        """別の親や役割に退避した入力元も、今回置換した実体だけを追跡する。"""
        for inputs in self._inputs.values():
            inputs.remap_sources(replacements)
        for key, saved in self._dormant.items():
            self._dormant[key] = _remap(saved, replacements)
        for parent, deleted in self._deleted.items():
            if deleted.dormant is not None:
                self._deleted[parent] = _DeletedCube(
                    deleted.cube, _remap(deleted.dormant, replacements)
                )
        for parent, focus in self._deleted_focus.items():
            # 同時に再作成した親の削除記録は、作成をUndoして再実行するために残す
            if focus.original not in replacements:
                self._deleted_focus[parent] = focus.remap(replacements)
