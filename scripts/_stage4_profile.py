# coding: utf-8
"""第4段階の操作時間と、専用プロセスでの処理別計測。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from functools import wraps
import gc
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace
from typing import TypeVar
from unittest.mock import patch

__all__ = ["Recorder"]

_T = TypeVar("_T")


@dataclass
class _Reading:
    """1回の操作全体と、入れ子を含む各処理の累計をナノ秒で保持する。"""

    elapsed: int = 0
    times: Counter[str] = field(default_factory=Counter)
    calls: Counter[str] = field(default_factory=Counter)


def _summary(readings: list[_Reading], names: set[str]) -> dict[str, object]:
    """処理を呼ばなかった回は0で補い、各試行の時間と回数を対応させる。"""
    ms = [round(r.elapsed / 1e6, 3) for r in readings]
    result: dict[str, object] = {"ms": ms, "median_ms": median(ms)}
    if names:
        result["parts"] = {
            name: {
                "ms": [round(r.times[name] / 1e6, 3) for r in readings],
                "calls": [r.calls[name] for r in readings],
            }
            for name in sorted(names)
        }
    return result


class Recorder:
    """操作と直後のイベント処理を記録し、結果照合やUndoは区間から外す。"""

    def __init__(
        self,
        flush: Callable[[], None],
        samples: int,
        *,
        split_selection: bool = False,
        split_drag: bool = False,
        warmup: int = 2,
    ) -> None:
        """通常は先頭2回を除外し、warmup=0では初回の遅延も集計に含める。"""
        self._flush = flush
        self.samples = samples
        self.trials = range(warmup + samples)
        self._current: _Reading | None = None
        self._records: dict[str, list[_Reading]] = {}
        self._observed: set[str] = set()
        self._split_selection = split_selection
        if split_selection and split_drag:
            raise ValueError("選択とドラッグの内訳は別々に記録します")
        self._split_drag = split_drag
        self._phase = ""
        self._gc_start = 0
        if split_selection:
            self._observed.update(("select", "events"))
        if split_drag:
            self._observed.update(("gesture", "events"))

    def _observe_gc(self, phase: str, info: dict[str, int]) -> None:
        """自動回収の設定を保ち、操作に重なったPythonのGCだけを世代別に測る。"""
        reading = self._current
        if reading is None:
            return
        if phase == "start":
            self._gc_start = perf_counter_ns()
        else:
            elapsed = perf_counter_ns() - self._gc_start
            key = f"{self._phase}gc.{info['generation']}"
            self._observed.add(key)
            reading.times[key] += elapsed
            reading.calls[key] += 1

    def step(self, name: str, operation: Callable[[], _T]) -> _T:
        """イベント処理を終えた時点までを測り、失敗した試行は残さない。"""
        reading = _Reading()
        if self._split_selection:
            self._phase = "select."
            gc.callbacks.append(self._observe_gc)
        try:
            start = perf_counter_ns()
            self._current = reading
            value = operation()
            boundary = (
                perf_counter_ns()
                if self._split_selection or self._split_drag
                else None
            )
            if self._split_selection:
                self._phase = "events."
            self._flush()
            end = perf_counter_ns()
        finally:
            self._current = None
            if self._split_selection:
                gc.callbacks.remove(self._observe_gc)
            self._phase = ""

        # 集計用のオブジェクト生成時に起きたGCを操作へ含めない
        reading.elapsed = end - start
        if boundary is not None:
            action = "select" if self._split_selection else "gesture"
            reading.times[action] = boundary - start
            reading.times["events"] = end - boundary
            reading.calls[action] = reading.calls["events"] = 1
        self._records.setdefault(name, []).append(reading)
        return value

    def report(
        self, *, partial: bool = False, keep_first: bool = False
    ) -> dict[str, dict[str, object]]:
        """中断時以外は試行数を確認し、指定時は反復から除いた初回も残す。"""
        result = {}
        for name, records in self._records.items():
            first = name == "show" or name.startswith("first_")
            expected = 1 if first else len(self.trials)
            if not partial and len(records) != expected:
                raise ValueError(f"{name} の計測回数が不正です")
            result[name] = _summary(records[-self.samples :], self._observed)
            if keep_first and len(records) > self.samples:
                result[name]["first_ms"] = round(records[0].elapsed / 1e6, 3)
        self._records.clear()
        return result

    def _wrap(
        self, label: str, original: Callable[..., _T]
    ) -> Callable[..., _T]:
        """操作区間内の呼び出しだけを集計し、戻り値と例外はそのまま渡す。"""

        # 最適化で全試行0回になった処理も、未計測の処理と区別する
        if self._split_selection:
            self._observed.update(("select." + label, "events." + label))
        else:
            self._observed.add(label)

        @wraps(original)
        def measured(*args: object, **kwargs: object) -> _T:
            """内側の処理にかかった時間も含めて記録する。"""
            reading = self._current
            if reading is None:
                return original(*args, **kwargs)
            key = self._phase + label
            start = perf_counter_ns()
            try:
                return original(*args, **kwargs)
            finally:
                reading.times[key] += perf_counter_ns() - start
                reading.calls[key] += 1

        return measured

    @contextmanager
    def profile(
        self,
        *,
        editor: bool,
        tabs: bool = False,
        binding: bool = False,
        query: bool = False,
        drag: bool = False,
        replacement: bool = False,
    ) -> Iterator[None]:
        """専用プロセス内で計測し、例外時もすべての関数を元に戻す。"""
        from bd_util.maya.ui.attribute_row import MayaAttributeRow
        from bd_util.maya.ui.binding._plugs_store import PlugsStore

        if (binding or query or drag or replacement) and (
            not editor
            or self._split_selection
            or tabs
            or sum((binding, query, drag, replacement)) > 1
        ):
            raise ValueError(
                "代表変更、大量選択、ドラッグ、置換は個別に計測します"
            )
        with ExitStack() as stack:

            def watch(owner, *names: str, group: str | None = None) -> None:
                """実際の呼び出し元が参照する属性に計測を取り付ける。"""
                prefix = owner.__name__.rsplit(".", 1)[-1]
                for name in names:
                    label = group or f"{prefix}.{name}"
                    original = getattr(owner, name)
                    # 読み取り専用の属性や静的メソッドの呼び出し方を保つ
                    if isinstance(original, property):
                        reader = self._wrap(label, original.fget)
                        wrapped = original.getter(reader)
                    else:
                        wrapped = self._wrap(label, original)
                        if isinstance(vars(owner).get(name), staticmethod):
                            wrapped = staticmethod(wrapped)
                    stack.enter_context(patch.object(owner, name, wrapped))

            if replacement:
                _watch_replacement(watch, stack)
                events = self._wrap("events", self._flush)
                stack.enter_context(patch.object(self, "_flush", events))
                yield
                return

            if editor and self._split_selection:
                # 通常版の比較ではシェイプごとの呼び出しに計測負荷を加えない
                _watch_cube_selection(watch)
                yield
                return

            watch(MayaAttributeRow, "set_binding", "can_reuse_binding")
            # 4-9-3以降は再利用の判定と接続をまとめた入口も計測する
            if hasattr(MayaAttributeRow, "try_set_binding"):
                watch(MayaAttributeRow, "try_set_binding")
            # 4-9-1の計測対象には独立した下書きの破棄処理がない
            if hasattr(MayaAttributeRow, "discard_pending_input"):
                watch(MayaAttributeRow, "discard_pending_input")
            watch(PlugsStore, "_register_callbacks", "dispose")
            if self._split_selection:
                from bd_tools.bd_channel_box import controller, widget
                from bd_tools.bd_channel_box.table import ChannelTableView

                # ウィンドウ生成時に登録される選択通知とタイマーの両方を追う
                # 工程4-10-1までは名前を取得した後、実体と経路を解決していた
                watch(
                    controller,
                    (
                        "inspect_node_selection"
                        if hasattr(controller, "inspect_node_selection")
                        else "selected_node_names"
                    ),
                    "inspect_scalar_attributes",
                )
                for name in ("_node_object", "_selected_dag_path"):
                    if hasattr(controller.ChannelBoxController, name):
                        watch(controller.ChannelBoxController, name)
                watch(
                    controller.ChannelBoxController,
                    "_on_selection_changed",
                    "_refresh_pending",
                    "_dispose_rows",
                    "_watch_nodes",
                    "_create_rows",
                    "_read_row_structure",
                )
                watch(
                    widget.ChannelBoxWidget,
                    "_rebuild_rows",
                    "_sync_node_name_editor",
                )
                watch(widget.AttributeRowWidget, "set_row")
                watch(ChannelTableView, "set_rows", "paintEvent")
            if tabs:
                watch(PlugsStore, "refresh")
            if editor:
                from bd_tools.bd_ctrl_shp_editor import _shape_attributes
                from bd_tools.bd_ctrl_shp_editor.controller_tree import (
                    ControllerTree,
                )
                from bd_tools.bd_ctrl_shp_editor.editor import Editor
                from bd_util.maya.ctrl_shp import (
                    attribute_edit,
                    facade,
                    inspection,
                    mpx_command,
                )
                from bd_util.maya.ctrl_shp._value_edit import ValueEdit

                watch(ControllerTree, "_apply_selection")
                watch(Editor, "_registered", "shape_states", "preview_shape")
                if hasattr(Editor, "controller_query"):
                    from bd_tools.bd_ctrl_shp_editor.editor import (
                        ControllerQuery,
                    )

                    watch(ControllerTree, "_sync_rows")
                    watch(ControllerQuery, "shape_states", "preview_shape")
                    if hasattr(ControllerQuery, "preview_shapes"):
                        watch(ControllerQuery, "preview_shapes")
                    if hasattr(ControllerQuery, "shape_summaries"):
                        watch(ControllerQuery, "shape_summaries")
                watch(_shape_attributes, "_binding")
                watch(
                    _shape_attributes.ShapeAttributes,
                    "_bind_row",
                    "_create_row",
                )
                watch(inspection, "_inspect")
                # 4-9-6以降は属性編集専用の本体解決を形状表示の照会と区別する
                if hasattr(attribute_edit, "_resolve_shape"):
                    watch(attribute_edit, "_resolve_shape")
                elif hasattr(attribute_edit, "_resolve_cube"):
                    watch(attribute_edit, "_resolve_cube")
                watch(facade, "prepare_edits")
                watch(mpx_command, "apply_edits")
                watch(ValueEdit, "__init__", "_preview", "_write", "commit")
            if binding:
                _watch_binding(watch)
            if query:
                _watch_query(watch)
            if drag:
                _watch_drag(watch)
                self._observed.update(("gesture", "events"))
                stack.enter_context(patch.object(self, "_split_drag", True))
            if binding or query or drag:
                # 操作とイベント処理を合わせた区間でGCを記録する
                gc.callbacks.append(self._observe_gc)
                stack.callback(gc.callbacks.remove, self._observe_gc)
            if binding or query:
                events = self._wrap("events", self._flush)
                stack.enter_context(patch.object(self, "_flush", events))
            yield


def _watch_replacement(watch: Callable[..., None], stack: ExitStack) -> None:
    """本体の一括置換を、事前確認・設定と配線・履歴確定・表示更新に分ける。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor
    from bd_tools.bd_ctrl_shp_editor._shape_memory import ShapeMemory
    from bd_tools.bd_ctrl_shp_editor._tree_appearance import TreeAppearance
    from bd_util.maya import ctrl_shp
    from bd_util.maya.ctrl_shp import _build, facade, mpx_command, operation
    from bd_util.maya.node.modifier import ModifierManager
    from maya.api import OpenMaya as om

    # Editor、共通API、コマンド内の再確認は各呼び出し元で個別に記録する
    watch(Editor, "set_deformable")
    watch(ShapeMemory, "_prepare", "_remember", "_remap_sources")
    watch(ctrl_shp, "preview_deformable")
    watch(facade, "preview_deformable", "encode_settings")
    watch(facade, "apply_build")
    watch(mpx_command, "_decode_settings", "apply_build")
    watch(
        _build,
        "plan_build",
        "_capture",
        "delete_planned_shapes",
        "_create",
        "restore_child_order",
        "queue_shape_settings",
        "reconnect_shapes",
    )
    watch(operation, "disconnect_shapes")
    watch(ModifierManager, "do_it_dag", "do_it_dg")
    watch(CtrlShpEditorWindow, "_sync_targets", "_refresh_tree")
    watch(TreeAppearance, "flush")

    # Mayaの型を変更せず、置換処理の警告だけを実際に出力しながら測る
    api = SimpleNamespace(**vars(om))
    api.MGlobal = SimpleNamespace(
        __name__="MGlobal", displayWarning=om.MGlobal.displayWarning
    )
    stack.enter_context(patch.object(_build, "om", api))
    watch(api.MGlobal, "displayWarning")


def _watch_cube_selection(watch: Callable[..., None]) -> None:
    """第4段階以降の選択更新を、処理のまとまりごとに測る。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, editor
    from bd_tools.bd_ctrl_shp_editor._shape_attributes import ShapeAttributes
    from bd_tools.bd_ctrl_shp_editor._shape_combo import ShapeComboBox
    from bd_tools.bd_ctrl_shp_editor.controller_tree import ControllerTree
    from bd_util.maya.ctrl_shp.operation import ShapeQuery

    watch(
        CtrlShpEditorWindow,
        "_maya_selected",
        "_scene_selection",
        "_refresh_tree",
        "_sync_targets",
    )
    watch(editor, "inspect_node_selection")
    watch(ControllerTree, "_apply_selection")
    watch(editor.ControllerQuery, "shape_summaries")
    watch(ShapeQuery, "__init__", "preview_shape")
    if hasattr(ShapeQuery, "preview_shapes"):
        watch(ShapeQuery, "preview_shapes")
    watch(ShapeComboBox, "sync")
    watch(ShapeAttributes, "sync", "_bind_row")


def _watch_drag(watch: Callable[..., None]) -> None:
    """編集対象と開始値の取得、操作量の表示とQtによる再描画を区別する。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util import ui
    from bd_util.maya.ctrl_shp import _value_edit, attribute_edit
    from bd_util.ui import _drag

    watch(
        CtrlShpEditorWindow,
        "_begin_value_drag",
        "_edit_controllers",
        "_flush_updates",
    )
    watch(attribute_edit, "_definition_error", "plug_error")
    watch(_value_edit, "read_value")
    watch(_drag.DragController, "_display")
    watch(_drag._Indicator, "display", "adjustSize", "move", "show")
    # ラダー導入前の比較対象でも、従来の操作量ラベルを計測できるようにする
    if hasattr(ui, "ValueLadder"):
        watch(ui.ValueLadder, "display", "move", "show")
    if hasattr(ui, "ValueDragInfo"):
        # 工程4-11との比較では当時の左右配置の処理を測る
        display = (
            "display_beside"
            if hasattr(ui.ValueDragInfo, "display_beside")
            else "display"
        )
        watch(ui.ValueDragInfo, display, "move", "show")


def _watch_query(watch: Callable[..., None]) -> None:
    """大量選択の取り込み、親の解決、本体の照会、候補の判定を分けて測る。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, editor
    from bd_tools.bd_ctrl_shp_editor import _shape_attributes, _shape_combo
    from bd_tools.bd_ctrl_shp_editor.controller_tree import ControllerTree
    from bd_util.maya.ctrl_shp import inspection, operation
    from bd_util.maya.node.nodes import _ExistingNodeAccessor
    from maya import cmds

    # Mayaの選択を登録と照合し、ツリーと編集欄を同期する
    watch(cmds, "select")
    watch(CtrlShpEditorWindow, "_refresh_tree", "_sync_targets")
    selection = (
        "inspect_node_selection"
        if hasattr(editor, "inspect_node_selection")
        else "selected_node_names"
    )
    watch(editor, selection, "_transform")
    watch(ControllerTree, "_select_controllers", "selected_controllers")

    # ジェネレーターは生成だけを測らず、列挙する側と各要素の処理を追う
    watch(operation.ShapeQuery, "__init__")
    watch(inspection, "_controller_path")
    watch(inspection.Nodes, "__init__")
    watch(_ExistingNodeAccessor, "__call__")
    watch(_shape_combo.ShapeComboBox, "sync")
    watch(_shape_combo, "shape_label")
    # 工程6-7の候補間で共有する追加属性の照会を親ごとに数える
    if hasattr(operation, "user_attributes"):
        watch(operation, "user_attributes")
    # 工程5で作成・置換と削除の判定を分離した前後の版を計測する
    if hasattr(operation, "_delete_change"):
        watch(operation, "_build_change", "_delete_change")
    else:
        watch(operation, "_change", "_delete_error")
    watch(_shape_attributes.ShapeAttributes, "sync", "_sync_rows")


def _watch_binding(watch: Callable[..., None]) -> None:
    """代表を替える際に通る属性の解決、監視、表示の処理を追う。"""
    from bd_tools.bd_ctrl_shp_editor import _shape_attributes as shape
    from bd_util import ui
    from bd_util.maya.ui import attribute_row, callback
    from bd_util.maya.ui.binding import (
        _plugs_events,
        _plugs_store,
        _scalar_plug_nodes,
        bool_plug_resolver,
        enum_plug_resolver,
        float_plug_resolver,
        int_plug_resolver,
        plugs_binding,
    )
    from bd_util.ui.binding._view_source import ViewSourceConnections
    from maya import cmds

    # 同じ役割の処理は入力形式をまたいで合計し、内側の照会は別に残す
    watch(cmds, "select")
    watch(shape.ShapeAttributes, "sync", "_sync_rows")
    watch(
        shape,
        "resolve_float_plug",
        "resolve_int_plug",
        "resolve_enum_plug",
        "resolve_bool_plug",
        group="resolve_plug",
    )
    watch(_scalar_plug_nodes._ScalarPlugNodes, "resolve")
    # 工程4-10-3以前の比較対象には、名前検索だけを分けた関数がない
    if hasattr(_scalar_plug_nodes._ScalarPlugNodes, "_resolve_by_name"):
        watch(_scalar_plug_nodes._ScalarPlugNodes, "_resolve_by_name")
    for resolver in (
        bool_plug_resolver,
        enum_plug_resolver,
        float_plug_resolver,
        int_plug_resolver,
    ):
        watch(resolver, "find_attribute_plug", group="find_attribute_plug")
    for cls in (
        shape.MayaFloatPlugsBinding,
        shape.MayaIntPlugsBinding,
        shape.MayaEnumPlugsBinding,
        shape.MayaBoolPlugsBinding,
    ):
        watch(cls, "__init__", group="Binding.__init__")
        watch(cls, "dispose", group="Binding.dispose")
    for model in (
        ui.FloatViewModel,
        ui.IntViewModel,
        ui.EnumViewModel,
        ui.BoolViewModel,
    ):
        watch(model, "__init__", group="ViewModel.__init__")
        watch(model, "attach_store", group="ViewModel.attach_store")
    for value in (plugs_binding.FloatPlugValue, plugs_binding.IntPlugValue):
        watch(value, "presentation", group="numeric.presentation")
        watch(value, "hard_limits", group="numeric.hard_limits")
    watch(plugs_binding.EnumPlugValue, "read_definition")
    watch(
        _plugs_store.PlugTarget,
        "is_available",
        "name",
        "state",
        "_unconnected_write_reason",
    )
    watch(_plugs_store, "_inspect_plug_input")
    watch(
        _plugs_store.PlugsStore,
        "__init__",
        "is_writable",
        "read",
        "_prepare_initial_snapshot",
        "_read_initial_values",
        "_read_state",
        "_sync_input_callbacks",
    )

    # Store単位の監視と、同じ代表の行が共有するイベントを区別する
    watch(_plugs_events._EventsPool, "_add_event", "subscribe", "release")
    watch(callback.MayaCallbackRegistry, "__init__", "register", "dispose")
    watch(callback, "_add_maya_exiting_callback", "_remove_callback")
    watch(_plugs_store.FloatEditUndo, "__init__", "dispose")
    watch(ViewSourceConnections, "connect", "clear")
    watch(
        attribute_row.MayaAttributeRow, "_connect_state", "_sync_input_state"
    )
    for editor in (
        ui.FloatValueStepSpinBox,
        ui.IntValueStepSpinBox,
        ui.BoolCheckBox,
        ui.EnumComboBox,
    ):
        watch(editor, "set_source", group="editor.set_source")

    # 入力値と編集可否の反映を、Qtの描画イベントと区別する
    for field in (
        ui.FloatSpinBox,
        ui.IntSpinBox,
        ui.EnumComboBox,
        ui.BoolCheckBox,
    ):
        render = "_update_checked" if field is ui.BoolCheckBox else "_render"
        watch(field, render, group="field.render")
        watch(field, "_update_enabled", group="field.enabled")
        watch(field, "paintEvent", group="field.paintEvent")
    watch(
        shape.ShapeAttributes,
        "_hidden_names",
        "_update_visible_rows",
        "_sync_steps",
        "_sync_inputs",
        "_sync_input",
    )
    watch(ui.AttributeNameLabel, "paintEvent")
    watch(attribute_row._InputStateIndicator, "paintEvent")
