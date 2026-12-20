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
    ) -> None:
        """ツールごとに試行を分け、初回表示以外は先頭2回を除外する。"""
        self._flush = flush
        self.samples = samples
        self.trials = range(2 + samples)
        self._current: _Reading | None = None
        self._records: dict[str, list[_Reading]] = {}
        self._observed: set[str] = set()
        self._split_selection = split_selection
        self._phase = ""
        self._gc_start = 0
        if split_selection:
            self._observed.update(("select", "events"))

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
            boundary = perf_counter_ns() if self._split_selection else None
            if boundary is not None:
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
            reading.times.update(
                select=boundary - start, events=end - boundary
            )
            reading.calls.update(select=1, events=1)
        self._records.setdefault(name, []).append(reading)
        return value

    def report(self) -> dict[str, dict[str, object]]:
        """区間ごとの試行数を確認し、初回表示と反復操作を集計する。"""
        result = {}
        for name, records in self._records.items():
            first = name == "show" or name.startswith("first_")
            expected = 1 if first else len(self.trials)
            if len(records) != expected:
                raise ValueError(f"{name} の計測回数が不正です")
            result[name] = _summary(records[-self.samples :], self._observed)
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
    def profile(self, *, editor: bool, tabs: bool = False) -> Iterator[None]:
        """専用プロセス内で計測し、例外時もすべての関数を元に戻す。"""
        from bd_util.maya.ui.attribute_row import MayaAttributeRow
        from bd_util.maya.ui.binding._plugs_store import PlugsStore

        with ExitStack() as stack:

            def watch(owner, *names: str) -> None:
                """実際の呼び出し元が参照する属性に計測を取り付ける。"""
                prefix = owner.__name__.rsplit(".", 1)[-1]
                for name in names:
                    label = f"{prefix}.{name}"
                    wrapped = self._wrap(label, getattr(owner, name))
                    # ノード解決の静的メソッドにはインスタンスを渡さない
                    if isinstance(vars(owner).get(name), staticmethod):
                        wrapped = staticmethod(wrapped)
                    stack.enter_context(patch.object(owner, name, wrapped))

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
                watch(_shape_attributes, "_binding")
                watch(
                    _shape_attributes.ShapeAttributes,
                    "_bind_row",
                    "_create_row",
                )
                watch(inspection, "_inspect")
                # 4-9-6以降は属性編集専用の本体解決を形状表示の照会と区別する
                if hasattr(attribute_edit, "_resolve_cube"):
                    watch(attribute_edit, "_resolve_cube")
                watch(facade, "prepare_edits")
                watch(mpx_command, "apply_edits")
                watch(ValueEdit, "__init__", "_preview", "_write", "commit")
            yield
