# coding: utf-8
"""本体とフォーカスの置換で一時的に使わなくなる設定を管理する。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import cast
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


def _for_target(
    settings: ctrl_shp.DeformationSettings | None,
    shape_type: ctrl_shp.ShapeName | None,
) -> ctrl_shp.DeformationSettings | None:
    """軸カラーは使用可能な入力だけを渡し、退避元の設定には手を加えない。"""
    if (
        settings
        and shape_type
        and ctrl_shp.shape_definition(shape_type).scale_only
    ):
        return settings.for_scale()
    return settings


@dataclass(frozen=True, slots=True)
class _DeletedMain:
    """None で消えた本体と、その時点で有効だったフォーカスを一組にする。"""

    original: om.MObjectHandle
    main: ctrl_shp.MainSettings
    dormant: ctrl_shp.DeformationSettings | None
    focus: _DeletedFocus | None
    values: ctrl_shp.MainValueMemory | None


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
    main: ctrl_shp.MainSettings | None = None
    focus: _DeletedFocus | None = None
    shape_type: ctrl_shp.ShapeName | None = None
    values: ctrl_shp.MainValueMemory | None = None
    switching: bool = False
    restore_full: bool = False


class ShapeMemory:
    """実行に成功した親だけ、シェイプの置換と削除に伴う退避情報を更新する。"""

    def __init__(self) -> None:
        """登録や名前空間をまたいで親の実体を追跡し、本体とフォーカスを分ける。"""
        self._inputs: dict[ctrl_shp.ShapeRole, ctrl_shp.DeformInputs] = {
            "main": ctrl_shp.DeformInputs(),
            "focus": ctrl_shp.DeformInputs(role="focus"),
        }
        self._deleted: dict[om.MObjectHandle, _DeletedMain] = {}
        self._deleted_focus: dict[om.MObjectHandle, _DeletedFocus] = {}
        self._values: dict[
            tuple[om.MObjectHandle, om.MObjectHandle],
            ctrl_shp.MainValueMemory,
        ] = {}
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
        self._values = {
            key: saved
            for key, saved in self._values.items()
            if key[0].isAlive() and key[1].isAlive()
        }

    def _prepare(
        self,
        node: om.MObject,
        change: ctrl_shp.ShapeChange,
        focus: bool,
        shape_type: ctrl_shp.ShapeName | None,
    ) -> _Pending:
        """今回の変更で失う情報だけを読み、既存の退避内容はまだ更新しない。"""
        parent = om.MObjectHandle(node)
        path = change.controller_path
        if change.action == "create":
            saved = self._deleted.get(parent)
            if saved is None:
                return _Pending(node, path)
            # None を挟んだ置換にも、直接置換と同じ優先順位を適用する
            main = saved.main
            values = saved.values
            # 軸カラーを削除した場合も、直前のScaleの編集や切断を優先する
            deformation = main.deformation or saved.dormant
            if main.deformation and saved.dormant:
                deformation = saved.dormant.with_scale_from(main.deformation)
            if deformation is not None:
                deformation = _remap(deformation)
            if shape_type is not None and main.shape_type != shape_type:
                current, values = (
                    values or ctrl_shp.MainValueMemory()
                ).transfer_values(main, shape_type=shape_type)
                main = replace(
                    main,
                    shape_type=shape_type,
                    values=tuple(current.items()),
                    deformation=(
                        _for_target(deformation, shape_type)
                        if main.deformable
                        else None
                    ),
                )
            elif main.deformable:
                main = replace(
                    main, deformation=_for_target(deformation, main.shape_type)
                )
            paired = saved.focus
            if (
                paired is not None
                and ctrl_shp.shape_summary(node).focus_bounding_boxes
            ):
                paired = None
            return _Pending(
                node,
                path,
                original=saved.original,
                deformation=deformation,
                main=main,
                focus=paired.remap() if paired else None,
                shape_type=main.shape_type,
                values=values,
            )

        state = ctrl_shp.shape_state(node)
        shape = state.focus_bounding_box if focus else state.main_shape
        if shape is None:
            raise ValueError(f"変更対象のシェイプがありません: {path}")
        original = om.MObjectHandle(shape.m_obj)
        deformable = state.focus_deformable if focus else state.deformable
        # 変形版で退避分があるのはScaleだけを持つ形状。現行のScaleと合成する
        deformation = self._dormant.get((parent, original))
        if deformation is not None:
            deformation = _remap(deformation)
        restore_full = bool(deformable and deformation is not None)
        if deformable:
            live = ctrl_shp.capture_deformation_settings(shape)
            deformation = (
                deformation.with_scale_from(live) if deformation else live
            )
        return _Pending(
            node,
            path,
            original,
            deformation,
            shape.name.rpartition(":")[2],
            shape_type=shape_type or state.shape_type if not focus else None,
            values=self._values.get((parent, original)) if not focus else None,
            switching=shape_type is not None
            and shape_type != state.shape_type,
            restore_full=restore_full,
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
            self._delete(targets, focus_only=True)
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
        replacements = self._remember(pending, "focus")
        if replacements:
            self._remap_sources(replacements)

    def _delete(
        self, targets: tuple[om.MObject, ...], *, focus_only: bool
    ) -> None:
        """全接続の切断前に、明示的な OFF と None の退避内容を分けて取得する。"""
        mains: dict[om.MObjectHandle, _DeletedMain] = {}
        boxes: dict[om.MObjectHandle, _DeletedFocus] = {}
        for node in targets:
            parent = om.MObjectHandle(node)
            state = ctrl_shp.shape_state(node)
            box = state.focus_bounding_box
            saved = None
            if box is not None:
                handle = om.MObjectHandle(box.m_obj)
                saved = _DeletedFocus(
                    handle,
                    ctrl_shp.capture_focus_settings(box),
                    self._dormant.get((parent, handle)),
                )
            if focus_only:
                if saved is not None:
                    boxes[parent] = saved
                continue
            main = state.main_shape
            if main is None:
                raise ValueError(f"本体がありません: {state.controller_path}")
            original = om.MObjectHandle(main.m_obj)
            mains[parent] = _DeletedMain(
                original,
                ctrl_shp.capture_main_settings(main),
                self._dormant.get((parent, original)),
                saved,
                self._values.get((parent, original)),
            )

        # Undo履歴からEditorを保持せず、実行直前に保護された親も変更しない
        owner = ref(self)
        before_mains = {key: self._deleted.get(key) for key in mains}
        before_boxes = {key: self._deleted_focus.get(key) for key in boxes}

        def update(forward: bool) -> None:
            """再作成と再削除を取り消した場合も、その時点の設定を使う。"""
            memory = owner()
            if memory is None:
                return
            for parent, main in mains.items():
                if forward:
                    if not main.original.isValid():
                        memory._deleted[parent] = main
                elif (previous := before_mains[parent]) is not None:
                    memory._deleted[parent] = previous
                else:
                    memory._deleted.pop(parent, None)
            for parent, deleted in boxes.items():
                if forward:
                    if not deleted.original.isValid():
                        memory._deleted_focus[parent] = deleted
                elif (old := before_boxes[parent]) is not None:
                    memory._deleted_focus[parent] = old
                else:
                    memory._deleted_focus.pop(parent, None)

        if focus_only:
            ctrl_shp.set_focus(*targets, enabled=False, on_deleted=update)
        else:
            ctrl_shp.set_shape(*targets, shape_type=None, on_deleted=update)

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
        changes = self._changes(nodes, preview)
        if not changes:
            return
        targets = tuple(node for node, _ in changes)
        if role is None and shape_type is None:
            self._delete(targets, focus_only=False)
            return

        # 事前確認を通過した本体名だけを形状ごとの設定に使用する
        target = cast(ctrl_shp.ShapeName | None, shape_type)
        pending = [
            self._prepare(node, change, role == "focus", target)
            for node, change in changes
        ]
        # 実体を渡す前後だけフルパスで対応付け、置換中の設定取得を重複させない
        transfer = {
            item.path: item.values or ctrl_shp.MainValueMemory()
            for item in pending
            if item.switching
        }
        self._build(pending, targets, shape_type, role, deformable, transfer)
        # 両役の実体が揃ってから退避中の配線や切断候補も追従させる
        replacements = self._remember(pending, role or "main", transfer)
        paired = [
            _Pending(
                item.parent,
                item.path,
                box.original if box.original.isAlive() else None,
                box.settings.deformation or box.dormant,
            )
            for item in pending
            if (box := item.focus) is not None
        ]
        if paired:
            replacements.update(self._remember(paired, "focus"))
        if replacements:
            self._remap_sources(replacements)

    @staticmethod
    def _build(
        pending: list[_Pending],
        targets: tuple[om.MObject, ...],
        shape_type: str | None,
        role: ctrl_shp.ShapeRole | None,
        deformable: bool | None,
        transfer: dict[str, ctrl_shp.MainValueMemory],
    ) -> None:
        """置換時は現行の静的な値を優先し、再作成時だけ削除時の値を渡す。"""
        mains: dict[str, ctrl_shp.MainSettings] = {}
        boxes: dict[str, ctrl_shp.FocusSettings] = {}
        retained: dict[om.MObjectHandle, ctrl_shp.DeformationSettings] = {}
        for item in pending:
            active = _for_target(item.deformation, item.shape_type)
            if item.main is not None:
                mains[item.path] = (
                    replace(item.main, deformation=active)
                    if deformable
                    else item.main
                )
            elif (
                (deformable is False or active != item.deformation)
                and item.original is not None
                and item.deformation is not None
                and item.deformation.connections
            ):
                # 置換成功後にこのEditorで保持する入力だけを照合に使う
                retained[item.original] = item.deformation
            if (
                item.main is None
                and active is not None
                and (deformable or (deformable is None and item.restore_full))
            ):
                if role == "focus":
                    boxes[item.path] = ctrl_shp.FocusSettings(
                        item.name, (), active
                    )
                else:
                    assert item.shape_type is not None
                    mains[item.path] = ctrl_shp.MainSettings(
                        item.name,
                        (),
                        active,
                        shape_type=item.shape_type,
                    )
        if role is None:
            paired = {
                item.path: item.focus
                for item in pending
                if item.focus is not None
            }
            ctrl_shp.set_shape(
                *targets,
                shape_type=shape_type,
                deformable=deformable,
                main_settings=mains,
                value_memory=transfer or None,
                retained_inputs=retained,
                focus_settings={
                    path: box.settings for path, box in paired.items()
                },
                originals={
                    item.path: item.original
                    for item in pending
                    if item.main is not None and item.original is not None
                },
                focus_originals={
                    path: box.original for path, box in paired.items()
                },
            )
        else:
            assert deformable is not None
            ctrl_shp.set_deformable(
                *targets,
                role=role,
                deformable=deformable,
                settings=boxes if role == "focus" else mains,
                retained_inputs=retained,
            )

    def _remember(
        self,
        pending: list[_Pending],
        role: ctrl_shp.ShapeRole,
        transfer: dict[str, ctrl_shp.MainValueMemory] | None = None,
    ) -> dict[om.MObjectHandle, om.MObjectHandle]:
        """置換後の実体ごとに設定を分け、Undoで戻った形状や版の記録も残す。"""
        restored: dict[str, ctrl_shp.DeformationSettings] = {}
        replacements: dict[om.MObjectHandle, om.MObjectHandle] = {}
        for item in pending:
            if item.original is not None and item.original.isValid():
                continue
            values = (
                transfer.get(item.path, item.values)
                if transfer
                else item.values
            )
            if (
                item.original is None
                and item.deformation is None
                and values is None
            ):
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
            if item.original is not None and item.original.isAlive():
                replacements[item.original] = handle

            if values is not None:
                self._values[om.MObjectHandle(item.parent), handle] = values
            if item.deformation is None:
                continue
            # 再作成では通常版と変形版が混在するため、結果を親ごとに調べる
            deformable = (
                state.focus_deformable if role == "focus" else state.deformable
            )
            active = _for_target(item.deformation, item.shape_type)
            if deformable and active is not None:
                restored[item.path] = active
            if not deformable or active != item.deformation:
                key = om.MObjectHandle(item.parent), handle
                self._dormant[key] = item.deformation

        # 復元できなかった入力の候補だけを残し、接続操作や履歴を増やさない
        if restored:
            self.inputs(role).remember_restored(*restored, settings=restored)
        return replacements

    def _remap_sources(
        self, replacements: dict[om.MObjectHandle, om.MObjectHandle]
    ) -> None:
        """別の親や役割に退避した入力元も、今回置換した実体だけを追跡する。"""
        for inputs in self._inputs.values():
            inputs.remap_sources(replacements)
        # 置換中にUndo履歴から消えた実体はハッシュが変わるため、元の辞書に書き戻さない
        self._dormant = {
            key: _remap(saved, replacements)
            for key, saved in self._dormant.items()
            if key[0].isAlive() and key[1].isAlive()
        }
        for parent, deleted in self._deleted.items():
            if deleted.original in replacements:
                continue
            main = deleted.main
            if main.deformation is not None:
                main = replace(
                    main, deformation=_remap(main.deformation, replacements)
                )
            self._deleted[parent] = replace(
                deleted,
                main=main,
                dormant=(
                    _remap(deleted.dormant, replacements)
                    if deleted.dormant
                    else None
                ),
                focus=(
                    deleted.focus.remap(replacements)
                    if deleted.focus
                    else None
                ),
            )
        for parent, focus in self._deleted_focus.items():
            # 同時に再作成した親の削除記録は、作成をUndoして再実行するために残す
            if focus.original not in replacements:
                self._deleted_focus[parent] = focus.remap(replacements)
