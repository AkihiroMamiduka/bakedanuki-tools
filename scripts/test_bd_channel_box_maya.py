# coding: utf-8
"""独立したMaya本体でbdChannelBoxの表示と終了を検証する。"""

from __future__ import annotations

import argparse
import base64
import faulthandler
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from bd_tools.bd_channel_box.ui import ChannelBoxWindow
    from bd_tools.bd_channel_box.widget import (
        AttributeRowWidget,
        AttributeStateRowWidget,
    )
    from bd_util.ui import qt

_OUTPUT_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_OUTPUT"
_PHASE_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_PHASE"
_PREPARE_RESTART_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_PREPARE_RESTART"
_NAME_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_NAME_ONLY"
_HELP_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_HELP_ONLY"
_INACTIVE_TAB_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_INACTIVE_TAB_ONLY"
_PLAYBACK_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_PLAYBACK_ONLY"
_CONNECTIONS_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_CONNECTIONS_ONLY"
_CUSTOM_FILTERS_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_CUSTOM_FILTERS_ONLY"
_ORDER_DRAG_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_ORDER_DRAG_ONLY"
_STANDARD_OPTIONS_ONLY_VARIABLE = (
    "BAKEDANUKI_TOOLS_UI_QA_STANDARD_OPTIONS_ONLY"
)
_DIALOGS_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_DIALOGS_ONLY"
_EXPORTS_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_EXPORTS_ONLY"
_FILE_OPERATIONS_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_FILE_OPERATIONS_ONLY"
_CHILD_SET_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_CHILD_SET_ONLY"
_POSE_SET_ONLY_VARIABLE = "BAKEDANUKI_TOOLS_UI_QA_POSE_SET_ONLY"
_PERSISTED_STEP = 0.5
_STARTUP_IDLE_COMMAND = (
    "import __main__; "
    "__main__._bd_tools_bd_channel_box_qa_session.begin_when_idle()"
)


def _write_json(path: Path, value: object) -> None:
    """検証結果をUTF-8のJSONへ保存する。"""
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
    )


@contextmanager
def _capture_tool_warnings() -> Iterator[list[str]]:
    """スクリプトエディタに届くbdChannelBoxの警告を採取する。"""
    from maya.api import OpenMaya as om

    warnings: list[str] = []

    def record(text: str, message_type: int, _data: object) -> None:
        """ツール名付きのMaya警告だけを記録する。"""
        if (
            message_type == om.MCommandMessage.kWarning
            and "[bdChannelBox]" in text
        ):
            warnings.append(text)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        yield warnings
    finally:
        om.MMessage.removeCallback(callback)


class _MayaSmokeSession:
    """Qt event loopを進めながら独立sceneでUI lifecycleを確認する。"""

    def __init__(self, output: Path) -> None:
        """結果保存先と各段階で保持するWindowを初期化する。"""
        self.output = output
        self._phase = os.environ.get(_PHASE_VARIABLE, "initial")
        sys.excepthook = self._record_slot_error
        self._trace_file = (output / f"python-stacks-{self._phase}.log").open(
            "w", encoding="utf-8"
        )
        # 起動と反復計測の通常所要時間を超えて停止した場合だけstackを採取する
        faulthandler.dump_traceback_later(
            120, repeat=True, file=self._trace_file
        )
        self.window: ChannelBoxWindow | None = None
        self.nodes: list[str] = []
        self.baseline_callbacks: dict[str, int] = {}
        self._reload_open_callbacks: dict[str, int] = {}
        self.steps: list[str] = []
        self.screenshots: list[str] = []
        self.measurements: dict[str, float | int] = {}
        self.diagnostics: list[dict[str, object]] = []
        self._reference_saved_tracking: bool | None = None
        self._reference_saved_selection: tuple[str, ...] = ()
        self._reference_network = ""
        self._reference_joint = ""
        self._reference_native_box = ""
        self._reference_case_index = 0
        self._value_layout: tuple[int, int, int, int] | None = None
        self._order_drag_scroll_paths: tuple[str, ...] = ()
        self._started_at = time.perf_counter()
        self._startup_idle_checks = 0
        self._stage_index = 0
        self._stages = (
            self._setup_scene,
            self._show,
            self._inspect,
            self._inspect_node_name_enter,
            self._inspect_operation_feedback,
            self._inspect_last_selected_representative,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_native_reference_after_idle,
            self._inspect_wheel_setting,
            self._inspect_attribute_search,
            self._inspect_native_wheel_controls,
            self._float_dock,
            self._inspect_floating,
            self._redock,
            self._inspect_redocked,
            self._reset_dock_layout,
            self._inspect_refresh_without_menu_action,
            self._edit_step,
            self._undo_step_value,
            self._edit_bool,
            self._undo_bool,
            self._inspect_enum_popup,
            self._select_enum_item,
            self._undo_enum,
            self._align_enum,
            self._undo_enum_alignment,
            self._edit_float,
            self._undo_float,
            self._drag_float,
            self._undo_drag,
            self._align_bool,
            self._undo_alignment,
            self._show_state_mode,
            self._edit_display_state,
            self._edit_lock_state,
            self._inspect_mixed_states,
            self._return_to_values,
            self._inspect_filters,
            self._inspect_attribute_order,
            self._inspect_multi_attribute_selection,
            self._inspect_multi_value_controls,
            self._inspect_multi_state_controls,
            self._inspect_clipboard_value_transfer,
            self._inspect_state_sweep,
            self._inspect_lock_sweep,
            self._close,
            self._reopen,
            self._change_selection,
            self._close_for_reload,
            self._reopen_for_reload,
            self._reload,
            self._show_after_reload,
            self._capture_after_reload,
            self._benchmark,
            self._inspect_input_colors,
            self._inspect_connected_values,
            self._inspect_connected_drag,
            self._inspect_thousand_node_states,
            self._finish,
        )
        if os.environ.get(_CHILD_SET_ONLY_VARIABLE) == "1":
            self._stages = (
                (self._inspect_child_set_restart, self._finish)
                if self._phase == "restart"
                else (
                    self._setup_scene,
                    self._inspect_child_set_tabs,
                    self._inspect_child_set_docking,
                    self._finish,
                )
            )
        elif os.environ.get(_POSE_SET_ONLY_VARIABLE) == "1":
            self._stages = (
                (self._inspect_pose_set_restart, self._finish)
                if self._phase == "restart"
                else (
                    self._setup_scene,
                    self._inspect_pose_set_docking,
                    self._finish,
                )
            )
        elif self._phase == "restart":
            self._stages = (
                self._inspect_restart,
                self._setup_scene,
                self._edit_after_restart,
                self._finish,
            )
        elif os.environ.get(_HELP_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._prepare_help_browser,
                self._show,
                self._prepare_help_capture,
                self._wait_for_help_click,
                self._finish,
            )
        elif os.environ.get(_CONNECTIONS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_connected_values,
                self._inspect_connected_drag,
                self._finish,
            )
        elif os.environ.get(_INACTIVE_TAB_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._inspect_inactive_tab,
                self._finish,
            )
        elif os.environ.get(_PLAYBACK_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._inspect_playback,
                self._finish,
            )
        elif os.environ.get(_NAME_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect,
                self._inspect_node_name_enter,
                self._inspect_operation_feedback,
                self._finish,
            )
        elif os.environ.get(_ORDER_DRAG_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_custom_filter_order_drag,
                self._inspect_order_drag_auto_scroll,
                self._finish,
            )
        elif os.environ.get(_STANDARD_OPTIONS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_standard_attribute_options,
                self._finish,
            )
        elif os.environ.get(_FILE_OPERATIONS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_custom_filter_file_operations,
                self._finish,
            )
        elif os.environ.get(_EXPORTS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_custom_filters,
                self._inspect_custom_filter_export,
                self._finish,
            )
        elif os.environ.get(_DIALOGS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_custom_filters,
                self._inspect_custom_filter_modal_placement,
                self._inspect_custom_filter_overwrite_placement,
                self._inspect_custom_filter_file_operations,
                self._finish,
            )
        elif os.environ.get(_CUSTOM_FILTERS_ONLY_VARIABLE) == "1":
            self._stages = (
                self._setup_scene,
                self._show,
                self._inspect_custom_filters,
                self._inspect_custom_filter_manager_placement,
                self._inspect_custom_filter_manager_operations,
                self._inspect_custom_filter_hotbox,
                self._inspect_custom_filter_sweep,
                self._inspect_custom_filter_type_editor,
                self._inspect_custom_filter_modal_placement,
                self._inspect_custom_filter_overwrite_placement,
                self._inspect_custom_filter_context_menus,
                self._inspect_custom_filter_export,
                self._inspect_custom_filter_presets,
                self._inspect_reference_only_custom_filter_setup,
                self._inspect_thousand_node_states,
                self._inspect_value_filter_preferences,
                self._inspect_common_header,
                self._finish,
            )

    def _record_slot_error(
        self,
        error_type: type[BaseException],
        error: BaseException,
        trace: TracebackType | None,
    ) -> None:
        """Qt signal経由で呼出し元へ戻らない例外も検証資料へ記録する。"""
        with (self.output / "python-slot-errors.log").open(
            "a", encoding="utf-8"
        ) as stream:
            if self._stage_index:
                stream.write(
                    f"stage: {self._stages[self._stage_index - 1].__name__}\n"
                )
            stream.write(
                "".join(traceback.format_exception(error_type, error, trace))
            )

    def begin_when_idle(self) -> None:
        """Mayaの起動時deferred処理がなくなってから検証を開始する。"""
        from maya import cmds

        from bd_util.ui import qt

        self._startup_idle_checks += 1
        # 実行中の自身もqueue一覧へ残るため、他の起動処理だけを待つ
        pending = [
            command
            for command in (cmds.evalDeferred(list=True) or [])
            if command != _STARTUP_IDLE_COMMAND
        ]
        _write_json(
            self.output / "progress.json",
            {"running": "waiting_for_startup_idle", "pending": pending},
        )
        if pending:
            if (
                self._startup_idle_checks >= 64
                or time.perf_counter() - self._started_at >= 60
            ):
                self._record_state("startup_idle_timeout")
                self._complete(
                    False,
                    "Mayaの起動時deferred処理が終了しませんでした: "
                    f"{pending}",
                )
                return
            self.defer_until_idle()
            return
        self._record_state("startup_idle_complete")
        qt.QTimer.singleShot(0, self.advance)

    @staticmethod
    def defer_until_idle() -> None:
        """起動時の他のidle処理を優先して、検証開始判定を末尾へ予約する。"""
        from maya import cmds

        cmds.evalDeferred(_STARTUP_IDLE_COMMAND, lowestPriority=True)

    def advance(self) -> None:
        """現在の段階を実行し、次の段階をQt event loopへ予約する。"""
        from bd_util.ui import qt

        try:
            stage = self._stages[self._stage_index]
            self._stage_index += 1
            _write_json(
                self.output / "progress.json",
                {"running": stage.__name__, "completed": self.steps},
            )
            self._record_state(f"before:{stage.__name__}")
            stage()
            self._record_state(f"after:{stage.__name__}")
        except Exception:
            self._complete(False, traceback.format_exc())
            return
        if self._stage_index < len(self._stages):
            qt.QTimer.singleShot(250, self.advance)

    def _setup_scene(self) -> None:
        """検証専用sceneを用意し、値が異なる2ノードを選択する。"""
        from maya import cmds

        # 新規process専用の設定ディレクトリか確認してからsceneを作る
        expected = (self.output / "prefs").resolve()
        actual = Path(os.environ["MAYA_APP_DIR"]).resolve()
        if actual != expected or cmds.about(batch=True):
            raise RuntimeError("独立した対話用Maya processで実行してください")
        cmds.file(new=True, force=True)
        # 新規profileの初期設定に依存せず、専用sceneのUndoだけを有効化する
        cmds.undoInfo(state=True, infinity=True)
        if not cmds.undoInfo(query=True, state=True):
            raise RuntimeError("検証sceneのUndoを有効にできません")
        for index in range(2):
            node = cmds.createNode("transform", name=f"bdChannelBoxQA{index}")
            cmds.addAttr(
                node,
                longName="weight",
                attributeType="double",
                minValue=0.0,
                maxValue=1.0,
                keyable=True,
            )
            cmds.setAttr(f"{node}.weight", 0.25 + index * 0.5)
            cmds.addAttr(
                node,
                longName="enabled",
                attributeType="bool",
                keyable=True,
            )
            cmds.setAttr(f"{node}.enabled", bool(index))
            cmds.addAttr(
                node,
                longName="mode",
                attributeType="enum",
                enumName="Negative=-2:Off=0:Preview=5:Final=10",
                keyable=True,
            )
            cmds.setAttr(f"{node}.mode", 5 if index == 0 else -2)
            cmds.addAttr(
                node,
                longName="modeCopy",
                attributeType="enum",
                enumName="Negative=-2:Off=0:Preview=5:Final=10",
                keyable=True,
            )
            cmds.setAttr(f"{node}.modeCopy", 0 if index == 0 else 10)
            cmds.addAttr(
                node,
                longName="hiddenWeight",
                niceName="Previously Hidden Attribute With A Long Name",
                attributeType="double",
            )
            cmds.setAttr(f"{node}.hiddenWeight", 0.2 + index * 0.4)
            self.nodes.append(node)
        # 既存工程がQA0を表示基準にするため、末尾にQA0を置く
        cmds.select(list(reversed(self.nodes)), replace=True)
        self.steps.append("create_isolated_scene")

    def _show(self) -> None:
        """Maya標準UIの選択処理が完了してから入力Windowを表示する。"""
        from bd_tools import bd_channel_box

        self.baseline_callbacks = self._callback_counts()
        self.window = bd_channel_box.show()
        self.steps.append("show_multiple_selection")

    def _prepare_help_browser(self) -> None:
        """実ブラウザーへの依頼を記録し、明示操作以外の起動も検出する。"""
        import webbrowser

        self._help_browser_calls: list[dict[str, object]] = []
        self._original_browser_open = webbrowser.open

        def record_open(
            url: str, new: int = 0, autoraise: bool = True
        ) -> bool:
            """元の起動処理へ渡したURLと結果を検証資料へ残す。"""
            result = self._original_browser_open(
                url, new=new, autoraise=autoraise
            )
            record: dict[str, object] = {
                "url": url,
                "new": new,
                "result": result,
            }
            self._help_browser_calls.append(record)
            _write_json(self.output / "browser-open.json", record)
            return result

        webbrowser.open = record_open

    def _prepare_help_capture(self) -> None:
        """公開原稿用の3モードを撮影し、実メニュー操作を待つ。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools import bd_channel_box, help as tool_help

        window = self._require_window()
        cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME,
            edit=True,
            floating=True,
            resizeWidth=460,
            resizeHeight=660,
        )
        self._flush_gui()
        for index, filename in (
            (0, "help-main.png"),
            (1, "help-display-lock.png"),
            (2, "help-custom-filter.png"),
        ):
            window.widget.mode_combo.setCurrentIndex(index)
            self._flush_gui()
            self._capture(filename)
        window.widget.mode_combo.setCurrentIndex(0)
        self._flush_gui()
        if self._help_browser_calls:
            raise AssertionError(
                "表示やモード切替だけでブラウザーが起動しました"
            )
        if [action.text() for action in window.widget.help_menu.actions()] != [
            "オンラインヘルプ"
        ]:
            raise AssertionError("オンラインヘルプのメニューが不正です")
        self._help_scene_before = self._help_scene_state()
        title = f"bdChannelBox Help QA - Maya {cmds.about(version=True)}"
        window.window().setWindowTitle(title)
        window.window().raise_()
        qt.QApplication.processEvents()
        _write_json(
            self.output / "help-ready.json",
            {
                "title": title,
                "expected_url": tool_help.get_url("bd_channel_box"),
                "instruction": "ヘルプ > オンラインヘルプを選択してください",
            },
        )
        self.steps.append("capture_help_modes_without_browser_launch")

    def _help_scene_state(self) -> dict[str, object]:
        """ヘルプ操作で変更しないscene・選択・Undoの状態を取得する。"""
        from maya import cmds

        return {
            "selection": cmds.ls(selection=True, long=True),
            "modified": cmds.file(query=True, modified=True),
            "undo_name": cmds.undoInfo(query=True, undoName=True),
            "redo_name": cmds.undoInfo(query=True, redoName=True),
            "values": [cmds.getAttr(f"{name}.weight") for name in self.nodes],
        }

    def _wait_for_help_click(self) -> None:
        """実メニューからのブラウザー起動を待ち、URLと副作用を確認する。"""
        import webbrowser

        from bd_tools import help as tool_help

        if not self._help_browser_calls:
            self._stage_index -= 1
            return
        webbrowser.open = self._original_browser_open
        expected = {
            "url": tool_help.get_url("bd_channel_box"),
            "new": 2,
            "result": True,
        }
        if self._help_browser_calls != [expected]:
            raise AssertionError(self._help_browser_calls)
        if self._help_scene_state() != self._help_scene_before:
            raise AssertionError("ヘルプ操作でscene・選択・Undoが変わりました")
        self.steps.append("open_help_from_maya_menu_with_real_browser")

    def _inspect(self) -> None:
        """実Windowの描画と対応Viewの存在を確認して画像を保存する。"""
        from bd_util.ui import (
            BoolCheckBox,
            EnumComboBox,
            FloatSliderSpinBox,
            FloatValueStepSpinBox,
            qt,
        )

        window = self._require_window()
        if not window.isVisible():
            raise AssertionError("bdChannelBoxが表示されていません")
        if window.windowTitle() != "bdChannelBox":
            raise AssertionError(
                f"Windowタイトルが不正です: {window.windowTitle()}"
            )
        if not window.findChildren(BoolCheckBox):
            raise AssertionError("boolのCheckBoxが見つかりません")
        if not window.findChildren(FloatSliderSpinBox):
            raise AssertionError("min/max属性のSlider Viewが見つかりません")
        if not window.findChildren(EnumComboBox):
            raise AssertionError("enumのComboBoxが見つかりません")
        if window.widget.scroll_area.horizontalScrollBar().maximum():
            raise AssertionError("入力欄が縮小後のWindow幅に収まりません")
        self._capture("01-multiple-selection.png")

        # 通常行とSlider行で、20文字の値が編集欄の内側へ収まることを確認する
        sample = "1234.123456789123456"
        for path in ("translate.translateX", "weight"):
            view = self._row(path).editor
            if not isinstance(
                view, (FloatValueStepSpinBox, FloatSliderSpinBox)
            ):
                raise AssertionError(f"数値欄がありません: {path}")
            line_edit = view.spin_box.findChild(qt.QLineEdit)
            if not isinstance(line_edit, qt.QLineEdit):
                raise AssertionError(f"値の編集欄がありません: {path}")
            margins = line_edit.textMargins()
            required_width = (
                line_edit.fontMetrics().horizontalAdvance(sample)
                + margins.left()
                + margins.right()
                + 4
            )
            if required_width > line_edit.contentsRect().width():
                raise AssertionError(f"20文字の値が欄内に収まりません: {path}")
            if path == "translate.translateX":
                # 未確定文字列の描画だけを採取し、sceneへ書き戻さず元へ戻す
                original_text = line_edit.text()
                try:
                    line_edit.setText(sample)
                    self._capture("38-value-field-width.png")
                finally:
                    line_edit.setText(original_text)
        self.steps.append("inspect_rendered_views")

    def _inspect_node_name_enter(self) -> None:
        """実Mayaの名前欄でEnterが改名を確定し、入力欄に留まることを確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        editor = widget.node_name_edit
        if editor is None:
            raise AssertionError("基準ノードの名前入力欄がありません")
        original = self.nodes[0]
        requested = "bdChannelBoxNameEnterQA"
        if "palette(window)" not in editor.styleSheet():
            raise AssertionError("閲覧中の名前欄が背景に溶け込んでいません")
        idle_height = editor.height()
        editor.setFocus()
        self._flush_gui()
        if editor.styleSheet():
            raise AssertionError(
                "名前欄へフォーカスしても入力外観になりません"
            )
        if editor.height() != idle_height:
            raise AssertionError("名前欄のフォーカスで高さが変わりました")
        self._capture("02-node-name-focused.png")
        editor.setText(requested)
        editor.textEdited.emit(requested)
        for event_type in (
            qt.QEvent.Type.ShortcutOverride,
            qt.QEvent.Type.KeyPress,
            qt.QEvent.Type.KeyRelease,
        ):
            event = qt.QtGui.QKeyEvent(
                event_type,
                qt.Qt.Key.Key_Return,
                qt.Qt.KeyboardModifier.NoModifier,
            )
            event.setAccepted(False)
            qt.QApplication.sendEvent(editor, event)
            if not event.isAccepted():
                raise AssertionError("名前欄がEnterを受理しませんでした")
        self._flush_gui()
        try:
            if (
                not cmds.objExists(f"|{requested}")
                or editor.text() != requested
            ):
                raise AssertionError(
                    "名前欄でのEnter確定が実名へ反映されません"
                )
            if qt.QApplication.focusWidget() is not editor:
                raise AssertionError(
                    "Enter確定後に名前欄からフォーカスが移りました"
                )
        finally:
            if cmds.objExists(f"|{requested}"):
                cmds.rename(requested, original)
                self._flush_gui()
        widget.mode_combo.setFocus()
        self._flush_gui()
        if "palette(window)" not in editor.styleSheet():
            raise AssertionError(
                "フォーカスを外しても名前欄が閲覧外観に戻りません"
            )
        if editor.height() != idle_height:
            raise AssertionError("名前欄のフォーカス移動で高さが変わりました")
        self.steps.append("inspect_node_name_enter")

    def _inspect_operation_feedback(self) -> None:
        """改名競合と操作警告が属性一覧の高さを変えないことを確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        editor = widget.node_name_edit
        if editor is None:
            raise AssertionError("基準ノードの名前入力欄がありません")
        notice = editor.findChild(qt.QAction, "nodeNameConflictAction")
        if notice is None or notice.isVisible():
            raise AssertionError("名前欄の競合表示の初期状態が不正です")

        representative, secondary = self.nodes
        external_name = "bdChannelBoxExternalRenameQA"
        editor.setFocus()
        self._flush_gui()
        viewport_height = widget.table_view.viewport().height()
        editor.setText("bdChannelBoxDraftNameQA")
        editor.textEdited.emit(editor.text())
        cmds.rename(representative, external_name)
        try:
            self._flush_gui()
            if not notice.isVisible() or "Escape" not in editor.toolTip():
                raise AssertionError(
                    "外部改名との競合が名前欄に表示されません"
                )
            if widget.table_view.viewport().height() != viewport_height:
                raise AssertionError(
                    "名前の競合で属性一覧の高さが変わりました"
                )
            self._capture("02-node-name-conflict.png")
            self._key(editor, qt.Qt.Key.Key_Escape)
            self._flush_gui()
            if notice.isVisible() or editor.text() != external_name:
                raise AssertionError("競合の取消が名前欄に反映されません")
        finally:
            cmds.rename(external_name, representative)
            widget.mode_combo.setFocus()
            self._flush_gui()

        weight = self._row("weight").row.attribute
        keys = ((weight.path, weight.kind),)
        previous_values = tuple(
            cmds.getAttr(f"{node}.weight") for node in self.nodes
        )
        secondary_plug = f"{secondary}.weight"
        try:
            with _capture_tool_warnings() as warnings:
                widget.table_view.numeric_input_requested.emit(keys, 0.5)
                self._flush_gui()
                self._assert_values("weight", (0.5, 0.5))
                if warnings:
                    raise AssertionError(
                        f"正常な値変更で警告が出ました: {warnings}"
                    )

                cmds.setAttr(secondary_plug, lock=True)
                widget.table_view.numeric_input_requested.emit(keys, 0.75)
                self._flush_gui()
                self._assert_values("weight", (0.75, 0.5))
                if len(warnings) != 1 or secondary_plug not in warnings[0]:
                    raise AssertionError(
                        f"一括操作の除外警告が不正です: {warnings}"
                    )

                widget.table_view.numeric_input_requested.emit(keys, 2.0)
                self._flush_gui()
                self._assert_values("weight", (0.75, 0.5))
                if (
                    len(warnings) != 2
                    or "変更できませんでした" not in warnings[1]
                ):
                    raise AssertionError(f"失敗時の警告が不正です: {warnings}")
                if widget.table_view.viewport().height() != viewport_height:
                    raise AssertionError(
                        "操作警告で属性一覧の高さが変わりました"
                    )
        finally:
            cmds.setAttr(secondary_plug, lock=False)
            for node, value in zip(self.nodes, previous_values, strict=True):
                cmds.setAttr(f"{node}.weight", value)
            self._flush_gui()
        self.steps.append("inspect_warning_history_and_node_name_conflict")

    def _assert_representative_selection(
        self, selected: tuple[str, ...], expected_weight: float
    ) -> None:
        """選択順と末尾の見出し・値表示が一致することを確認する。"""
        from maya import cmds

        from bd_util.ui import FloatSliderSpinBox, FloatValueStepSpinBox

        widget = self._require_window().widget
        expected_paths = tuple(
            cmds.ls(node, long=True)[0] for node in selected
        )
        if widget.controller.node_names != expected_paths:
            raise AssertionError(
                f"選択順が異なります: {widget.controller.node_names}"
            )
        if widget.controller.representative_node_name != expected_paths[-1]:
            raise AssertionError("末尾ノードが表示基準になっていません")
        name_edit = widget.node_name_edit
        if name_edit is None or name_edit.text() != selected[-1]:
            raise AssertionError(
                "名前欄が末尾ノードではありません: "
                f"{name_edit.text() if name_edit is not None else None}"
            )
        editor = self._row("weight").editor
        if not isinstance(editor, (FloatSliderSpinBox, FloatValueStepSpinBox)):
            raise AssertionError("weightの数値欄がありません")
        if abs(editor.spin_box.value() - expected_weight) > 1e-6:
            raise AssertionError(
                f"weightの表示値が異なります: {editor.spin_box.value()}"
            )

    def _inspect_last_selected_representative(self) -> None:
        """両選択順を検証し、標準Channel Boxとの比較を次のidleへ送る。"""
        from maya import cmds, mel

        native_box = mel.eval("$bdChannelBoxQANativeName = $gChannelBoxName")
        if not native_box or not cmds.channelBox(native_box, exists=True):
            raise AssertionError("Maya標準Channel Boxを取得できません")

        self._reference_native_box = native_box
        self._reference_saved_tracking = bool(
            cmds.selectPref(query=True, trackSelectionOrder=True)
        )
        self._reference_saved_selection = tuple(
            cmds.ls(selection=True, long=True) or ()
        )
        try:
            network = cmds.createNode("network", name="bdChannelBoxMixedQA")
            self._reference_network = network
            cmds.addAttr(
                network,
                longName="weight",
                attributeType="double",
                keyable=True,
            )
            cmds.setAttr(f"{network}.weight", 0.9)
            joint = cmds.createNode("joint", name="bdChannelBoxJointQA")
            self._reference_joint = joint
            cmds.addAttr(
                joint,
                longName="weight",
                attributeType="double",
                keyable=True,
            )
            cmds.setAttr(f"{joint}.weight", 0.9)
            for tracking in (False, True):
                cmds.selectPref(trackSelectionOrder=tracking)
                for selected, expected_weight in (
                    (tuple(self.nodes), 0.75),
                    (tuple(reversed(self.nodes)), 0.25),
                ):
                    cmds.select(selected, replace=True)
                    self._flush_gui()
                    self._assert_representative_selection(
                        selected, expected_weight
                    )
                    if not tracking and selected == tuple(self.nodes):
                        self._capture("41-last-selected-reference.png")
            self._select_reference_case(0)
        except Exception:
            self._cleanup_reference_probe()
            raise

    def _select_reference_case(self, index: int) -> None:
        """追跡設定と異種ノードの順を指定して次のidle検証へ進める。"""
        from maya import cmds

        from bd_util.maya.node.inspection import selected_node_names

        tracking = index >= 4
        kind = index % 4
        cmds.selectPref(trackSelectionOrder=tracking)
        if kind == 0:
            selected = (self.nodes[0], self._reference_network)
        elif kind == 1:
            selected = (self.nodes[0], self._reference_joint)
        elif kind == 2:
            selected = (self._reference_joint, self.nodes[0])
        else:
            selected = (self.nodes[0], self._reference_joint)
        cmds.select(selected, replace=True)
        if kind == 3:
            # 選択済みtransformを再追加した後の実際の選択リストを読む
            cmds.select(self.nodes[0], add=True)
        self._flush_gui()
        active = selected_node_names()
        expected_paths = tuple(
            cmds.ls(name, long=True)[0] for name in selected
        )
        if kind != 3 and active != expected_paths:
            raise AssertionError(f"Mayaの選択順が異なります: {active}")
        names = tuple(name.rsplit("|", 1)[-1] for name in active)
        expected_weight = 0.25 if names[-1] == self.nodes[0] else 0.9
        self._assert_representative_selection(names, expected_weight)
        self._reference_case_index = index
        native_items = (
            cmds.channelBox(
                self._reference_native_box, query=True, mainObjectList=True
            )
            or ()
        )
        native_paths = tuple(
            cmds.ls(item, long=True)[0] for item in native_items
        )
        self.diagnostics.append(
            {
                "stage": "native_reference_selected",
                "case": index,
                "tracking": tracking,
                "active_selection": active,
                "native_objects": native_paths,
                "native_show_transforms": bool(
                    cmds.channelBox(
                        self._reference_native_box,
                        query=True,
                        showTransforms=True,
                    )
                ),
                "native_visible": bool(
                    cmds.channelBox(
                        self._reference_native_box, query=True, visible=True
                    )
                ),
                "native_obscured": bool(
                    cmds.channelBox(
                        self._reference_native_box,
                        query=True,
                        isObscured=True,
                    )
                ),
            }
        )

    def _inspect_native_reference_after_idle(self) -> None:
        """idle後の標準表示を記録し、次の異種選択へ進める。"""
        from maya import cmds

        from bd_util.maya.node.inspection import selected_node_names

        index = self._reference_case_index
        try:
            native_box = self._reference_native_box
            items = (
                cmds.channelBox(native_box, query=True, mainObjectList=True)
                or ()
            )
            native_paths = tuple(cmds.ls(item, long=True)[0] for item in items)
            active = selected_node_names()
            self.diagnostics.append(
                {
                    "stage": "native_reference_after_idle",
                    "case": index,
                    "tracking": index >= 4,
                    "active_selection": active,
                    "native_objects": native_paths,
                    "native_visible": bool(
                        cmds.channelBox(native_box, query=True, visible=True)
                    ),
                    "native_obscured": bool(
                        cmds.channelBox(
                            native_box, query=True, isObscured=True
                        )
                    ),
                }
            )
            # 照会順は公開仕様で保証されないため、表示名は保存画像で確認する
            self._capture_maya(f"42-native-reference-{index}.png")
            if index % 4 != 0 and active[-1] not in native_paths:
                raise AssertionError(
                    f"標準Channel Boxの対象に末尾がありません: {native_paths}"
                )
            if index == 7:
                self.steps.append(
                    "last_selected_reference_and_native_snapshots"
                )
                self._cleanup_reference_probe()
            else:
                self._select_reference_case(index + 1)
        except Exception:
            self._cleanup_reference_probe()
            raise

    def _cleanup_reference_probe(self) -> None:
        """選択追跡設定と元の選択を復元し、一時ノードを削除する。"""
        from maya import cmds

        saved_tracking = self._reference_saved_tracking
        if saved_tracking is None:
            return
        self._reference_saved_tracking = None
        cmds.selectPref(trackSelectionOrder=saved_tracking)
        if self._reference_saved_selection:
            cmds.select(self._reference_saved_selection, replace=True)
        else:
            cmds.select(clear=True)
        for node in (self._reference_network, self._reference_joint):
            if node and cmds.objExists(node):
                cmds.delete(node)
        self._flush_gui()

    def _inspect_wheel_setting(self) -> None:
        """設定メニューを表示し、OFFでは未フォーカスのホイール入力を止める。"""
        from maya import cmds

        from bd_util.ui import EnumComboBox, FloatValueStepSpinBox, qt

        widget = self._require_window().widget
        wheel = widget.wheel_menu
        inherit = wheel.override_actions[None]
        if wheel.common_action.isChecked() or not inherit.isChecked():
            raise AssertionError("ホイール編集設定の初期値がOFFではありません")
        actions = widget.settings_menu.actions()
        if (
            wheel.common_action not in actions
            or wheel.override_menu.menuAction() not in actions
        ):
            raise AssertionError("設定メニューにホイール編集項目がありません")

        # 実メニューのチェック表示を独立したpopup画像として保存する
        menu_position = widget.menu_bar.mapToGlobal(
            qt.QPoint(0, widget.menu_bar.height())
        )
        widget.settings_menu.popup(menu_position)
        self._flush_gui()
        menu_path = self.output / "30-wheel-settings-menu.png"
        if not widget.settings_menu.grab().save(str(menu_path)):
            raise RuntimeError("設定メニュー画像を保存できません")
        self.screenshots.append(str(menu_path))
        widget.settings_menu.close()

        # 初期OFFの値欄・Step欄・enum欄へ未フォーカスのwheelを送る
        view = self._row("translate.translateX").editor
        enum_view = self._row("mode").editor
        if not isinstance(view, FloatValueStepSpinBox):
            raise AssertionError("translateXに値とStepのViewがありません")
        if not isinstance(enum_view, EnumComboBox):
            raise AssertionError("modeにenumのViewがありません")
        widget.mode_combo.setFocus()
        self._flush_gui()
        if (
            not view.spin_box.wheel_requires_focus()
            or not view.step_spin_box.wheel_requires_focus()
            or not enum_view.wheel_requires_focus()
        ):
            raise AssertionError(
                "ホイール編集設定のOFFが属性入力欄へ反映されません"
            )
        value_before = tuple(
            cmds.getAttr(f"{node}.translateX") for node in self.nodes
        )
        enum_before = tuple(
            cmds.getAttr(f"{node}.mode") for node in self.nodes
        )
        step_before = view.singleStep()
        cmds.flushUndo()
        self._wheel(view.spin_box)
        self._wheel(view.step_spin_box)
        self._wheel(enum_view)
        self._flush_gui()
        self._assert_values("translateX", value_before)
        self._assert_values("mode", enum_before)
        if view.singleStep() != step_before:
            raise AssertionError(
                "OFF中の未フォーカスwheelでStepが変わりました"
            )
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("OFF中の未フォーカスwheelでUndoが増えました")
        self._capture("31-wheel-setting-off.png")
        self.steps.append("wheel_setting_menu_and_unfocused_input")

    def _inspect_native_wheel_controls(self) -> None:
        """値欄のネイティブ入力で設定切替・フォーカス・スクロールを確認する。"""
        from maya import cmds

        from bd_util.ui import (
            EnumComboBox,
            FloatSliderSpinBox,
            FloatValueStepSpinBox,
            qt,
        )

        widget = self._require_window().widget
        action = widget.wheel_menu.common_action
        for path, attribute in (
            ("translate.translateX", "translateX"),
            ("weight", "weight"),
        ):
            # OFF→ON→OFFを同じ値欄へ反映し、Undoでsceneを元に戻す
            for enabled, focused in (
                (False, False),
                (False, True),
                (True, False),
                (False, False),
            ):
                action.setChecked(enabled)
                view = self._row(path).editor
                if not isinstance(
                    view, (FloatValueStepSpinBox, FloatSliderSpinBox)
                ):
                    raise AssertionError(f"数値欄がありません: {path}")
                spin = view.spin_box
                widget.mode_combo.setFocus()
                if focused:
                    spin.setFocus()
                self._flush_gui()
                if spin.hasFocus() != focused:
                    raise AssertionError(f"検証前のフォーカスが不正: {path}")
                before = tuple(
                    cmds.getAttr(f"{node}.{attribute}") for node in self.nodes
                )
                cmds.flushUndo()
                self._wheel(spin)
                self._flush_gui()
                if enabled or focused:
                    self._assert_values(
                        attribute,
                        tuple(value + spin.singleStep() for value in before),
                    )
                    cmds.undo()
                    self._flush_gui()
                else:
                    if spin.hasFocus():
                        raise AssertionError(
                            f"OFF中のwheelがフォーカスを取得しました: {path}"
                        )
                    if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                        raise AssertionError(
                            f"OFF中にUndoが増えました: {path}"
                        )
                self._assert_values(attribute, before)

        # enum欄もOFF→ON→OFFで、フォーカス中またはONの場合だけ変更する
        for enabled, focused in (
            (False, False),
            (False, True),
            (True, False),
            (False, False),
        ):
            action.setChecked(enabled)
            enum_view = self._row("mode").editor
            if not isinstance(enum_view, EnumComboBox):
                raise AssertionError("modeにenumのViewがありません")
            widget.mode_combo.setFocus()
            if focused:
                enum_view.setFocus()
            self._flush_gui()
            if enum_view.hasFocus() != focused:
                raise AssertionError("enum検証前のフォーカスが不正です")
            before = tuple(cmds.getAttr(f"{node}.mode") for node in self.nodes)
            cmds.flushUndo()
            self._wheel(enum_view)
            self._flush_gui()
            if enabled or focused:
                self._assert_values("mode", (0, 0))
                cmds.undo()
                self._flush_gui()
            else:
                if enum_view.hasFocus():
                    raise AssertionError(
                        "OFF中のwheelがenum欄のフォーカスを取得しました"
                    )
                if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                    raise AssertionError("OFF中のenum wheelでUndoが増えました")
            self._assert_values("mode", before)

        # 行数に対して表示域を狭め、値欄から親の一覧へwheelが届くことを確認する
        table = widget.table_view
        previous_maximum = table.maximumHeight()
        try:
            table.setMaximumHeight(140)
            self._flush_gui()
            for path in ("translate.translateX", "weight", "mode"):
                row = self._row(path)
                view = row.editor
                if isinstance(view, FloatValueStepSpinBox):
                    fields = (view.spin_box, view.step_spin_box)
                elif isinstance(view, FloatSliderSpinBox):
                    fields = (view.spin_box,)
                elif isinstance(view, EnumComboBox):
                    fields = (view,)
                else:
                    raise AssertionError(f"ホイール入力欄がありません: {path}")
                model = table.model()
                if model is None:
                    raise AssertionError("一覧のmodelがありません")
                index = model.index(widget.row_widgets.index(row), 0)
                for field in fields:
                    table.scrollTo(
                        index,
                        qt.QtWidgets.QAbstractItemView.ScrollHint.PositionAtTop,
                    )
                    widget.mode_combo.setFocus()
                    self._flush_gui()
                    scrollbar = table.verticalScrollBar()
                    scroll_before = scrollbar.value()
                    value_before = (
                        field.currentIndex()
                        if isinstance(field, EnumComboBox)
                        else field.value()
                    )
                    if scroll_before <= scrollbar.minimum():
                        raise AssertionError(
                            "検証用のスクロール余地がありません"
                        )
                    self._wheel(field)
                    self._flush_gui()
                    value_after = (
                        field.currentIndex()
                        if isinstance(field, EnumComboBox)
                        else field.value()
                    )
                    if value_after != value_before or field.hasFocus():
                        raise AssertionError(
                            "OFF中のスクロールが値欄を操作しました"
                        )
                    if scrollbar.value() >= scroll_before:
                        raise AssertionError("値欄のwheelが一覧へ伝わりません")
        finally:
            table.setMaximumHeight(previous_maximum)
            table.verticalScrollBar().setValue(0)
            self._flush_gui()
        # 初期の継承と区別できるよう、個別OFFを明示してから再表示を試す
        widget.wheel_menu.override_actions[False].trigger()
        self.steps.append("native_wheel_value_focus_toggle_and_parent_scroll")

    def _inspect_attribute_search(self) -> None:
        """検索欄の3表示方針と、既存行だけを絞る検索結果を確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        actions = widget.search_visibility_actions
        if widget.search_visibility != "all_only":
            raise AssertionError("検索欄の初期表示方針が不正です")
        if widget.search_edit.isVisible():
            raise AssertionError("全て以外で検索欄が表示されています")

        # 3項目を実際のMenuで表示し、文字切れと初期チェックを保存する
        menu_position = widget.menu_bar.mapToGlobal(
            qt.QPoint(0, widget.menu_bar.height())
        )
        widget.search_visibility_menu.popup(menu_position)
        self._flush_gui()
        menu_path = self.output / "36-search-visibility-menu.png"
        if not widget.search_visibility_menu.grab().save(str(menu_path)):
            raise RuntimeError("検索欄表示メニュー画像を保存できません")
        self.screenshots.append(str(menu_path))
        widget.search_visibility_menu.close()

        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("all")
        )
        self._flush_gui()
        if not widget.search_edit.isVisible():
            raise AssertionError("全てで検索欄が表示されません")
        rows = widget.row_widgets
        translate_x = next(
            row.key
            for row in widget.table_view.rows
            if row.key[0] == "translate.translateX"
        )
        translate_y = next(
            row.key
            for row in widget.table_view.rows
            if row.key[0] == "translate.translateY"
        )
        widget.table_view.select_keys((translate_x, translate_y))
        cmds.flushUndo()

        # 正式path検索はBindingを作り直さず、見えない選択だけを解除する
        widget.search_edit.setText("TRANSLATE.TRANSLATEX")
        self._flush_gui()
        visible = tuple(
            row.key[0]
            for index, row in enumerate(widget.table_view.rows)
            if not widget.table_view.isRowHidden(index)
        )
        if visible != ("translate.translateX",):
            raise AssertionError(f"検索結果が不正です: {visible}")
        if widget.row_widgets != rows:
            raise AssertionError("検索で属性行またはBindingが再生成されました")
        if widget.table_view.selected_keys() != (translate_x,):
            raise AssertionError("検索で隠れた属性が選択へ残りました")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("属性検索でUndoが増えました")
        self._capture("37-attribute-search.png")

        # 非表示中は文字列を維持しながら、見えない検索条件を無効にする
        actions["never"].setChecked(True)
        self._flush_gui()
        if widget.search_edit.isVisible() or any(
            widget.table_view.isRowHidden(index)
            for index in range(len(widget.table_view.rows))
        ):
            raise AssertionError("非表示中も検索条件が適用されています")
        if widget.search_edit.text() != "TRANSLATE.TRANSLATEX":
            raise AssertionError("非表示への切替で検索文字列が失われました")

        actions["always"].setChecked(True)
        self._flush_gui()
        if not widget.search_edit.isVisible():
            raise AssertionError("常に表示で検索欄が表示されません")
        if sum(action.isChecked() for action in actions.values()) != 1:
            raise AssertionError("検索欄の表示方針が排他的ではありません")

        # 後続工程へ初期条件を戻し、検索文字列自体は保存対象にしない
        actions["all_only"].setChecked(True)
        widget.search_edit.clear()
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("visible")
        )
        self._flush_gui()
        self.steps.append("attribute_search_and_visibility_modes")

    def _float_dock(self) -> None:
        """初回の右ドックを確認し、Maya標準のfloatingへ切り替える。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        name = bd_channel_box.WORKSPACE_CONTROL_NAME
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError("workspaceControlが作成されていません")
        if (
            cmds.workspaceControl(name, query=True, label=True)
            != "bdChannelBox"
        ):
            raise AssertionError("workspaceControlのタイトルが不正です")
        if cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("初回表示がドッキングされていません")
        if bd_channel_box.show() is not self._require_window():
            raise AssertionError("showでWindowが重複生成されました")
        self._capture_maya("05-docked.png")
        cmds.workspaceControl(name, edit=True, floating=True)

    def _inspect_floating(self) -> None:
        """floating後も同じ入力と監視が生存し、内容を表示できることを確認する。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        if not cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME, query=True, floating=True
        ):
            raise AssertionError("floatingへ切り替わりません")
        window = self._require_window()
        if window.widget.controller.is_disposed or not window.isVisible():
            raise AssertionError("floatingへの移動で入力が終了しました")
        self._capture("06-floating-content.png")
        self.steps.append("dock_to_floating_preserves_content")

    def _redock(self) -> None:
        """floatingからMaya右側の既存パネルとタブ化する。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME,
            edit=True,
            dockToMainWindow=("right", True),
        )

    def _inspect_redocked(self) -> None:
        """再ドッキング後も同じWindowで入力を継続できることを確認する。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        if cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME, query=True, floating=True
        ):
            raise AssertionError("Mayaへ再ドッキングできません")
        if bd_channel_box.show() is not self._require_window():
            raise AssertionError("再ドッキングでWindowが重複しました")
        self.steps.append("redock_to_maya_tab")

    def _inspect_inactive_tab(self) -> None:
        """背面タブの監視解除と、前面へ戻った直後の表示を検証する。"""
        from unittest.mock import patch

        from maya import cmds

        from bd_tools import bd_channel_box
        from bd_util.maya.ui.binding._plugs_store import PlugsStore
        from bd_util.ui import qt

        name = bd_channel_box.WORKSPACE_CONTROL_NAME
        sibling = "bdChannelBoxInactiveTabQAWorkspaceControl"
        first, second = self.nodes
        driver = cmds.createNode(
            "network", name="bdChannelBoxInactiveTabDriver", skipSelect=True
        )
        cmds.addAttr(driver, longName="output", attributeType="double")
        for node in self.nodes:
            cmds.connectAttr(f"{driver}.output", f"{node}.translateY")
        cmds.setKeyframe(second, attribute="translateZ", time=1, value=0.0)
        cmds.setKeyframe(second, attribute="translateZ", time=24, value=4.0)
        cmds.currentTime(1)
        cmds.select(first, replace=True)

        counts: Counter[str] = Counter()
        check_locks = PlugsStore._check_input_node_locks

        def count(event: str) -> None:
            """画面とBindingが処理した回数を残す。"""
            counts[event] += 1

        def count_lock_checks(store: PlugsStore) -> None:
            """接続元のロック確認を計測してから実行する。"""
            count("lock_checks")
            check_locks(store)

        def wait_for_lock_timer() -> None:
            """500 msの監視周期を越えてから、保留中のQt処理を進める。"""
            loop = qt.QtCore.QEventLoop()
            qt.QTimer.singleShot(1100, loop.quit)
            loop.exec()
            self._flush_gui()

        def activate(control: str) -> None:
            """同じドック内のタブをMayaの操作で切り替える。"""
            cmds.workspaceControl(control, edit=True, restore=True)
            self._flush_gui()
            expected = control == name
            active = bool(cmds.workspaceControl(name, q=True, r=True))
            if active != expected or window.widget.isVisible() != expected:
                raise AssertionError(
                    f"選択したタブが表示されません: {control}"
                )
            if controller.is_scene_monitoring != expected:
                raise AssertionError(
                    f"監視状態がタブ選択と一致しません: {control}"
                )

        try:
            # 前面では実際に接続元を監視していることを対照に使う
            self._flush_gui()
            baseline = self._callback_counts()
            with patch.object(
                PlugsStore, "_check_input_node_locks", count_lock_checks
            ):
                self.window = window = bd_channel_box.show()
                controller = window.widget.controller
                controller.rows_changed.connect(lambda: count("rows"))
                controller.selection_invalidated.connect(
                    lambda: count("selection")
                )
                controller.time_changed.connect(lambda _editing: count("time"))
                controller.history_changed.connect(lambda: count("history"))
                cmds.workspaceControl(
                    sibling, label="Tab QA", uiScript="columnLayout;"
                )
                cmds.workspaceControl(
                    sibling, edit=True, tabToControl=(name, -1)
                )
                activate(name)
                wait_for_lock_timer()
                active_callbacks = self._callback_counts()
                if (
                    not counts["lock_checks"]
                    or active_callbacks[first] <= baseline[first]
                ):
                    raise AssertionError(
                        "前面タブで接続属性の監視が始まりません"
                    )
                self.measurements["active_tab_lock_checks"] = counts[
                    "lock_checks"
                ]

                # 背面では各操作を別々に処理しても行更新とロック確認が発生しない
                activate(sibling)
                hidden_callbacks = self._callback_counts()
                if hidden_callbacks[first] > baseline[first]:
                    raise AssertionError(
                        f"背面タブにノード監視が残りました: {hidden_callbacks}"
                    )
                counts.clear()
                cmds.select(second, replace=True)
                self._flush_gui()
                cmds.currentTime(24)
                cmds.setAttr(f"{second}.weight", 0.625)
                cmds.addAttr(
                    second,
                    longName="tabCatchup",
                    attributeType="double",
                    keyable=True,
                )
                self._flush_gui()
                cmds.undo()
                self._flush_gui()
                cmds.redo()
                wait_for_lock_timer()
                if counts:
                    raise AssertionError(
                        f"背面タブで監視が動きました: {counts}"
                    )
                self.measurements["inactive_tab_lock_checks"] = counts[
                    "lock_checks"
                ]
                self.measurements["inactive_tab_row_updates"] = counts["rows"]
                self.steps.append("inactive_tab_releases_scene_monitoring")

                # 同じWindowに最新の選択・値・属性構成を一度で反映する
                expected_selection = tuple(cmds.ls(selection=True, long=True))
                activate(name)
                if (
                    counts["rows"] != 1
                    or controller.node_names != expected_selection
                    or self._row("weight").row.binding.value != 0.625
                    or self._row("translate.translateZ").row.binding.value
                    != 4.0
                ):
                    raise AssertionError(
                        f"前面へ戻ったときの同期結果が不正です: {counts}"
                    )
                self._row("tabCatchup")
                self.measurements["reactivated_tab_row_updates"] = counts[
                    "rows"
                ]
                self.steps.append(
                    "reactivated_tab_refreshes_latest_scene_once"
                )

                # 繰り返し切り替えても行更新とノード監視を重複させない
                resumed_callbacks = self._callback_counts()
                for _ in range(2):
                    activate(sibling)
                    counts.clear()
                    activate(name)
                    if (
                        counts["rows"] != 1
                        or self._callback_counts() != resumed_callbacks
                    ):
                        raise AssertionError(
                            "タブ切替の繰返しで更新または監視が重複しました"
                        )
                cmds.workspaceControl(name, edit=True, floating=True)
                self._flush_gui()
                if (
                    not window.widget.isVisible()
                    or not controller.is_scene_monitoring
                ):
                    raise AssertionError(
                        "フローティング表示の監視が再開しません"
                    )
                cmds.workspaceControl(
                    name, edit=True, tabToControl=(sibling, -1)
                )
                activate(sibling)
                bd_channel_box.close()
                self._flush_gui()
                if not controller.is_disposed or qt.isValid(window):
                    raise AssertionError(
                        "背面で閉じたWindowまたは入力が残っています"
                    )
                self.steps.append(
                    "floating_and_inactive_close_release_monitoring"
                )
        finally:
            if cmds.workspaceControl(sibling, query=True, exists=True):
                cmds.deleteUI(sibling, control=True)

    def _inspect_playback(self) -> None:
        """実再生中の監視休止と、停止・タブ切替時の最新値を確認する。"""
        from unittest.mock import patch

        from maya import cmds
        from maya.api import OpenMaya as om

        from bd_tools import bd_channel_box
        from bd_util.maya.ui.binding._plugs_store import PlugsStore
        from bd_util.ui import FloatSliderSpinBox, qt

        name = bd_channel_box.WORKSPACE_CONTROL_NAME
        sibling = "bdChannelBoxPlaybackQAWorkspaceControl"
        first, second = self.nodes
        first_frame, last_frame = 1, 36
        cmds.currentUnit(time="film")
        cmds.playbackOptions(
            minTime=first_frame,
            maxTime=last_frame,
            loop="once",
            by=1,
            playbackSpeed=1,
        )
        for node, initial, final in (
            (first, 0.0, 1.0),
            (second, 0.25, 0.75),
        ):
            for frame, value in ((first_frame, initial), (last_frame, final)):
                cmds.setKeyframe(
                    node, attribute="weight", time=frame, value=value
                )
        cmds.currentTime(first_frame)
        cmds.select(first, replace=True)

        self.window = window = bd_channel_box.show()
        controller = window.widget.controller
        counts: Counter[str] = Counter()
        during_playback: Counter[str] = Counter()
        frames: set[float] = set()
        suspension: set[bool] = set()
        read_state = PlugsStore._read_state

        def count(event: str) -> None:
            """監視の通知回数を数え、再生中の通知を別に記録する。"""
            counts[event] += 1
            # 再生開始時の名前欄Bindingの解放は毎フレームの監視に含めない
            if om.MConditionMessage.getConditionState("playingBack") and (
                event != "selection" or frames
            ):
                during_playback[event] += 1

        def record_frame(maya_time: om.MTime, _data: object) -> None:
            """Mayaが再生したフレームと、フレーム処理時の監視状態を残す。"""
            if om.MConditionMessage.getConditionState("playingBack"):
                frames.add(maya_time.value)
                suspension.add(controller.is_playback_suspended)
                if controller.is_scene_monitoring:
                    during_playback["scene_monitoring"] += 1

        def count_plug_read(store: PlugsStore) -> bool:
            """実際にBindingが値と状態を読み直した回数を記録する。"""
            count("plug_reads")
            return read_state(store)

        def weight_editor() -> FloatSliderSpinBox:
            """weightの表示を検証するための入力欄を返す。"""
            editor = self._row("weight").editor
            if not isinstance(editor, FloatSliderSpinBox):
                raise AssertionError("weightのスライダーがありません")
            return editor

        def activate(control: str) -> None:
            """指定されたMayaのドックタブを前面に出す。"""
            cmds.workspaceControl(control, edit=True, restore=True)
            self._flush_gui()
            if window.widget.isVisible() != (control == name):
                raise AssertionError(f"ドックの表示状態が不正です: {control}")

        def play_to_end() -> float:
            """Qtの処理を進めながら再生し、フレームと処理件数を確認する。"""
            editor = weight_editor() if window.widget.isVisible() else None
            before = editor.spin_box.value() if editor is not None else None
            loop = qt.QtCore.QEventLoop()
            probe_timer = qt.QTimer(loop)
            deadline_timer = qt.QTimer(loop)
            deadline_timer.setSingleShot(True)
            qt_ticks = 0

            def inspect_tick() -> None:
                """Qtが再生中も進み、表示済みの値を保持することを確認する。"""
                nonlocal qt_ticks
                if not om.MConditionMessage.getConditionState("playingBack"):
                    if frames:
                        loop.quit()
                    return
                qt_ticks += 1
                if editor is not None and (
                    not qt.isValid(editor) or editor.spin_box.value() != before
                ):
                    during_playback["value_display_changes"] += 1

            probe_timer.timeout.connect(inspect_tick)
            deadline_timer.timeout.connect(loop.quit)
            counts.clear()
            during_playback.clear()
            frames.clear()
            suspension.clear()
            started = time.perf_counter()
            with patch.object(PlugsStore, "_read_state", count_plug_read):
                try:
                    cmds.play(forward=True, wait=False)
                    probe_timer.start(50)
                    deadline_timer.start(10000)
                    loop.exec()
                finally:
                    probe_timer.stop()
                    deadline_timer.stop()
            elapsed = time.perf_counter() - started
            still_playing = om.MConditionMessage.getConditionState(
                "playingBack"
            )
            if still_playing:
                cmds.play(state=False)
            self._flush_gui()
            if (
                still_playing
                or cmds.currentTime(query=True) != last_frame
                or len(frames) < 2
                or qt_ticks == 0
            ):
                raise AssertionError(
                    f"Mayaの再生が完了しません: {sorted(frames)}"
                )
            if during_playback:
                raise AssertionError(
                    f"再生中に監視が動きました: {during_playback}"
                )
            return elapsed

        controller.rows_changed.connect(lambda: count("rows"))
        controller.time_changed.connect(lambda _editing: count("time"))
        controller.selection_invalidated.connect(lambda: count("selection"))
        callback = om.MDGMessage.addTimeChangeCallback(record_frame)
        try:
            cmds.workspaceControl(
                sibling, label="Playback QA", uiScript="columnLayout;"
            )
            cmds.workspaceControl(sibling, edit=True, tabToControl=(name, -1))
            activate(name)
            if (
                not controller.is_scene_monitoring
                or weight_editor().spin_box.value() != 0.0
            ):
                raise AssertionError("再生前の値と監視状態が不正です")

            # 表示中は監視を休止し、停止したフレームを一度だけ同期する
            visible_elapsed = play_to_end()
            if (
                suspension != {True}
                or not controller.is_scene_monitoring
                or controller.is_playback_suspended
                or counts["rows"] != 1
                or counts["selection"] != 1
                or weight_editor().spin_box.value() != 1.0
            ):
                raise AssertionError(
                    f"前面タブでの再生・停止後の同期が不正です: {counts}"
                )
            self.measurements["visible_playback_observed_frames"] = len(frames)
            self.measurements["visible_playback_elapsed_seconds"] = (
                visible_elapsed
            )
            self.measurements["visible_playback_plug_reads"] = during_playback[
                "plug_reads"
            ]
            self.measurements["visible_playback_stop_row_updates"] = counts[
                "rows"
            ]
            self.steps.append(
                "visible_playback_pauses_and_refreshes_once_on_stop"
            )

            cmds.currentTime(first_frame)
            self._flush_gui()
            if not counts["time"] or weight_editor().spin_box.value() != 0.0:
                raise AssertionError(
                    "停止中のタイムライン変更が反映されません"
                )
            self.steps.append("manual_time_change_after_playback_refreshes")

            # 背面タブは停止後も休止し、前面に戻る時点の選択と値を反映する
            activate(sibling)
            cmds.select(second, replace=True)
            self._flush_gui()
            hidden_elapsed = play_to_end()
            if controller.is_scene_monitoring or counts:
                raise AssertionError(
                    f"背面タブで再生停止後に更新が起きました: {counts}"
                )
            self.measurements["hidden_playback_observed_frames"] = len(frames)
            self.measurements["hidden_playback_elapsed_seconds"] = (
                hidden_elapsed
            )
            activate(name)
            if (
                not controller.is_scene_monitoring
                or controller.is_playback_suspended
                or counts["rows"] != 1
                or controller.node_names != (f"|{second}",)
                or weight_editor().spin_box.value() != 0.75
            ):
                raise AssertionError(
                    f"前面へ戻った時点の内容が不正です: {counts}"
                )
            self.steps.append("hidden_playback_defers_refresh_until_shown")
        finally:
            om.MMessage.removeCallback(callback)
            if cmds.workspaceControl(sibling, query=True, exists=True):
                cmds.deleteUI(sibling, control=True)

    def _reset_dock_layout(self) -> None:
        """配置resetが旧入力を破棄し、新しい右ドックへ戻すことを確認する。"""
        from maya import cmds
        from bd_tools import bd_channel_box
        from bd_util.ui import FloatSliderSpinBox, qt

        old_window = self._require_window()
        old_controller = old_window.widget.controller
        self.window = bd_channel_box.reset_layout()
        self._flush_gui()
        if not old_controller.is_disposed or qt.isValid(old_window):
            raise AssertionError(
                "配置reset後に旧Windowまたは入力が残っています"
            )
        if cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME, query=True, floating=True
        ):
            raise AssertionError("配置reset後に右ドックへ戻りません")
        wheel = self._require_window().widget.wheel_menu
        if wheel.settings.override is not False:
            raise AssertionError(
                "配置resetでホイール編集設定が初期化されました"
            )
        self._assert_values("weight", (0.25, 0.75))
        slider_view = self._row("weight").editor
        if not isinstance(slider_view, FloatSliderSpinBox):
            raise AssertionError("weight行にSlider付きViewがありません")
        if not slider_view.spin_box.wheel_requires_focus():
            raise AssertionError(
                "配置reset後のSlider値欄へホイール編集設定が反映されません"
            )
        self._require_window().widget.mode_combo.setFocus()
        self._wheel(slider_view.spin_box)
        self._flush_gui()
        self._assert_values("weight", (0.25, 0.75))
        self.steps.append("reset_layout_recreates_right_dock")

    def _inspect_refresh_without_menu_action(self) -> None:
        """右クリックに更新操作がなく、直接更新も値とUndoを保つことを確認する。"""
        from maya import cmds

        row = self._row("weight")
        cmds.flushUndo()
        self._open_context_menu(row.name_label)
        if not row.context_menu.isVisible():
            raise AssertionError("属性名からメニューを開けません")
        if any(
            action.text() == "表示を更新"
            for action in row.context_menu.actions()
        ):
            raise AssertionError("属性行のメニューに更新操作が残っています")
        row.context_menu.close()
        self._require_window().widget.refresh()
        self._flush_gui()
        if self._row("weight") is row:
            raise AssertionError("直接更新で表示が再構築されません")
        self._assert_values("weight", (0.25, 0.75))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("直接更新でUndo履歴が増えました")
        self.steps.append("no_context_refresh_and_direct_refresh_reads_values")

    def _edit_step(self) -> None:
        """右クリックのStep設定と、正本を変えない実入力・保存を確認する。"""
        from maya import cmds

        from bd_util.ui import FloatValueStepSpinBox, qt

        row = self._row("translate.translateX")
        view = row.editor
        if not isinstance(view, FloatValueStepSpinBox):
            raise AssertionError("translateXに値とstepのViewがありません")
        self._open_context_menu(row.name_label)
        widget = self._require_window().widget
        if (
            widget.step_settings_menu.menuAction()
            not in row.context_menu.actions()
        ):
            raise AssertionError("属性行の右クリックにStep設定がありません")
        if tuple(
            action.text() for action in widget.step_settings_menu.actions()
        ) != (
            "初期値に戻す: 選択属性",
            "初期値に戻す: 全ての属性",
        ):
            raise AssertionError("Step設定のリセット順または表記が不正です")
        row.context_menu.close()
        cmds.flushUndo()
        self._key(view.step_spin_box, qt.Qt.Key.Key_Down)
        if view.singleStep() != 0.1:
            raise AssertionError("stepの桁変更が反映されません")
        if (
            widget.step_profile.single_step("translate.translateX", "distance")
            != 0.1
        ):
            raise AssertionError("stepの変更がprofileへ反映されません")
        self._assert_values("translateX", (0, 0))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("step変更でUndo履歴が増えました")
        self._key(view.spin_box, qt.Qt.Key.Key_Up)
        self._assert_values("translateX", (0.1, 0.1))
        self.steps.append("step_field_changes_only_increment")

    def _undo_step_value(self) -> None:
        """値だけをUndoし、再構築後もユーザーのstepを保持する。"""
        from maya import cmds

        from bd_util.ui import FloatValueStepSpinBox

        cmds.undo()
        self._flush_gui()
        self._assert_values("translateX", (0, 0))
        view = self._row("translate.translateX").editor
        if (
            not isinstance(view, FloatValueStepSpinBox)
            or view.singleStep() != 0.1
        ):
            raise AssertionError("Undoでstep設定が失われました")
        self.steps.append("undo_value_preserves_step")

    def _edit_bool(self) -> None:
        """CheckBoxのSpace操作で複数ノードを同じ値へ変更する。"""
        from maya import cmds

        from bd_util.ui import BoolCheckBox, qt

        row = self._row("enabled")
        if (
            not isinstance(row.editor, BoolCheckBox)
            or row.row.binding.is_mixed
        ):
            raise AssertionError("bool行が基準ノードだけを表示していません")
        cmds.flushUndo()
        self._key(row.editor, qt.Qt.Key.Key_Space)
        self._assert_values("enabled", (True, True))
        self.steps.append("checkbox_key_edit_multiple_nodes")

    def _undo_bool(self) -> None:
        """boolの一括変更が1回のUndoで戻ることを確認する。"""
        from maya import cmds

        cmds.undo()
        self._assert_values("enabled", (False, True))
        self.steps.append("undo_bool_once")

    def _inspect_enum_popup(self) -> None:
        """混在したenumの代表値を表示し、選択肢を開いた状態を描画する。"""
        from maya import cmds

        from bd_util.ui import EnumComboBox

        view = self._row("mode").editor
        if (
            not isinstance(view, EnumComboBox)
            or view.currentText() != "Preview"
        ):
            raise AssertionError("enumの代表項目が表示されません")
        self._assert_values("mode", (5, -2))
        cmds.flushUndo()
        view.showPopup()
        self._flush_gui()
        if not view.view().isVisible():
            raise AssertionError("enumの選択肢を開けません")
        popup_path = self.output / "08-enum-popup.png"
        if not view.view().window().grab().save(str(popup_path)):
            raise RuntimeError("enumの選択肢画像を保存できません")
        self.screenshots.append(str(popup_path))
        self.steps.append("enum_popup_preserves_mixed_values")

    def _select_enum_item(self) -> None:
        """開いた選択肢をマウスで選び、飛び番の実値を一括適用する。"""
        from bd_util.ui import EnumComboBox, qt

        view = self._row("mode").editor
        if not isinstance(view, EnumComboBox):
            raise AssertionError("enumのComboBoxがありません")
        popup = view.view()
        index = view.model().index(3, 0)
        position = popup.visualRect(index).center()
        for event_type in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(popup.viewport(), event_type, position)
        self._flush_gui()
        self._assert_values("mode", (10, 10))
        if view.currentText() != "Final":
            raise AssertionError("選択したenum項目が表示されません")
        self._capture("09-enum-selected.png")
        self.steps.append("enum_popup_mouse_selection_applies_sparse_value")

    def _undo_enum(self) -> None:
        """enumの一括選択を一回のUndoで各ノードの元値へ戻す。"""
        from maya import cmds

        cmds.undo()
        self._flush_gui()
        self._assert_values("mode", (5, -2))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("enum入力が一回のUndoにまとまりません")
        self.steps.append("undo_enum_restores_mixed_values")

    def _align_enum(self) -> None:
        """属性メニューから、enumの代表項目へ明示的に揃える。"""
        from bd_util.ui import qt

        row = self._row("mode")
        self._open_context_menu(row.name_label)
        row.context_menu.setActiveAction(
            row.context_menu.align_menu.menuAction()
        )
        self._key(row.context_menu, qt.Qt.Key.Key_Right)
        if not row.context_menu.align_menu.isVisible():
            raise AssertionError("揃えるサブメニューを開けません")
        row.context_menu.align_menu.setActiveAction(
            row.context_menu.align_action
        )
        self._key(row.context_menu.align_menu, qt.Qt.Key.Key_Return)
        self._flush_gui()
        self._assert_values("mode", (5, 5))
        self.steps.append("enum_context_alignment")

    def _undo_enum_alignment(self) -> None:
        """enumの揃える操作をUndoし、後続の検証へ元値を引き継ぐ。"""
        from maya import cmds

        cmds.undo()
        self._flush_gui()
        self._assert_values("mode", (5, -2))
        self.steps.append("undo_enum_alignment")

    def _edit_float(self) -> None:
        """SpinBoxへ文字を入力して複数ノードの数値を確定する。"""
        from maya import cmds

        from bd_util.ui import FloatSliderSpinBox, qt

        row = self._row("weight")
        if not isinstance(row.editor, FloatSliderSpinBox):
            raise AssertionError("weight行にSlider付きViewがありません")
        cmds.flushUndo()
        editor = row.editor.spin_box
        self._key(
            editor,
            qt.Qt.Key.Key_A,
            modifiers=qt.Qt.KeyboardModifier.ControlModifier,
        )
        # 直接入力欄へフォーカスが移った後も、実際の入力先へ続けて打鍵する
        for character in "0.6":
            focused = qt.QApplication.focusWidget()
            if focused is None:
                raise AssertionError("数値の入力先がありません")
            self._key(focused, ord(character), text=character)
        focused = qt.QApplication.focusWidget()
        if focused is None:
            raise AssertionError("数値の確定先がありません")
        self._key(focused, qt.Qt.Key.Key_Return)
        self._assert_values("weight", (0.6, 0.6))
        self.steps.append("spinbox_keyboard_edit_multiple_nodes")

    def _undo_float(self) -> None:
        """数値の一括入力が1回のUndoで戻ることを確認する。"""
        from maya import cmds

        cmds.undo()
        self._assert_values("weight", (0.25, 0.75))
        self.steps.append("undo_float_once")

    def _drag_float(self) -> None:
        """Sliderのハンドルをマウスイベントで連続移動する。"""
        from maya import cmds

        from bd_util.ui import FloatSliderSpinBox, qt

        row = self._row("weight")
        if not isinstance(row.editor, FloatSliderSpinBox):
            raise AssertionError("weight行にSlider付きViewがありません")
        slider = row.editor.slider
        self._require_window().widget.scroll_area.ensureWidgetVisible(slider)
        option = qt.QtWidgets.QStyleOptionSlider()
        slider.initStyleOption(option)
        style = slider.style()
        if style is None:
            raise AssertionError("Sliderの描画styleを取得できません")
        handle = style.subControlRect(
            qt.QtWidgets.QStyle.ComplexControl.CC_Slider,
            option,
            qt.QtWidgets.QStyle.SubControl.SC_SliderHandle,
            slider,
        )
        start = handle.center()
        cmds.flushUndo()
        self._mouse(slider, qt.QEvent.Type.MouseButtonPress, start)
        for distance in (10, 20, 40):
            self._mouse(
                slider,
                qt.QEvent.Type.MouseMove,
                start + qt.QPoint(distance, 0),
            )
        self._mouse(
            slider, qt.QEvent.Type.MouseButtonRelease, start + qt.QPoint(40, 0)
        )
        values = tuple(cmds.getAttr(f"{node}.weight") for node in self.nodes)
        if abs(values[0] - values[1]) > 1e-8 or abs(values[0] - 0.25) < 1e-8:
            raise AssertionError(
                f"Slider操作が両ノードへ反映されていません: {values}"
            )
        self.steps.append("slider_mouse_drag_multiple_nodes")

    def _undo_drag(self) -> None:
        """Sliderの連続操作全体が1回のUndoで戻ることを確認する。"""
        from maya import cmds

        cmds.undo()
        self._assert_values("weight", (0.25, 0.75))
        self.steps.append("undo_slider_drag_once")

    def _align_bool(self) -> None:
        """属性名の右クリックメニューから、代表値と同じboolへ揃える。"""
        from maya import cmds

        from bd_util.ui import qt

        row = self._row("enabled")
        if not row.context_menu.align_action.isEnabled():
            raise AssertionError("混在値を揃える操作が無効になっています")
        cmds.flushUndo()
        self._open_context_menu(row.name_label)
        if not row.context_menu.isVisible():
            raise AssertionError("混在行のメニューを開けません")
        image_path = self.output / "04-attribute-menu.png"
        if not row.context_menu.grab().save(str(image_path)):
            raise RuntimeError("属性行のメニュー画像を保存できません")
        self.screenshots.append(str(image_path))
        row.context_menu.setActiveAction(
            row.context_menu.align_menu.menuAction()
        )
        self._key(row.context_menu, qt.Qt.Key.Key_Right)
        if not row.context_menu.align_menu.isVisible():
            raise AssertionError("揃えるサブメニューを開けません")
        row.context_menu.align_menu.setActiveAction(
            row.context_menu.align_action
        )
        self._key(row.context_menu.align_menu, qt.Qt.Key.Key_Return)
        self._assert_values("enabled", (False, False))
        self.steps.append("align_representative_bool_value")

    def _undo_alignment(self) -> None:
        """代表値へ揃える操作が1回のUndoで戻ることを確認する。"""
        from maya import cmds

        cmds.undo()
        self._assert_values("enabled", (False, True))
        self.steps.append("undo_alignment_once")

    def _show_state_mode(self) -> None:
        """表示モードを実UIで切り替え、無書込みと必要時のスクロールを確認する。"""
        from maya import cmds

        window = self._require_window()
        widget = window.widget
        self._flush_gui()
        row = self._row("enabled")
        self._value_layout = self._row_layout(row)
        if widget.scroll_area.verticalScrollBar().isVisible():
            raise AssertionError(
                "値行が収まる高さでも縦スクロールバーが残ります"
            )
        self.measurements["value_mode_rows"] = len(widget.row_widgets)
        if any(
            item.row.attribute.path == "hiddenWeight"
            for item in widget.row_widgets
        ):
            raise AssertionError("値モードにHide属性が表示されています")
        self._capture("10-values-before-mode-switch.png")
        before = self._attribute_states("enabled")
        cmds.flushUndo()
        self._select_combo_item(widget.mode_combo, 1)
        state_row = self._state_row("enabled")
        self._assert_state_layout(state_row)
        if not widget.scroll_area.verticalScrollBar().isVisible():
            raise AssertionError(
                "全属性の設定表示で縦スクロールバーが出ません"
            )
        self._state_row("hiddenWeight")
        self.measurements["state_mode_rows"] = len(widget.row_widgets)
        if (
            self.measurements["state_mode_rows"]
            <= self.measurements["value_mode_rows"]
        ):
            raise AssertionError("状態モードで非表示属性の行が増えません")
        if self._attribute_states("enabled") != before:
            raise AssertionError("モード切替で属性の状態が変わりました")
        self._assert_values("hiddenWeight", (0.2, 0.6))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("モード切替でUndo履歴が増えました")
        self._capture("11-state-mode-hidden-attributes.png")
        self.steps.append("mode_switch_preserves_scene_and_scrolls_as_needed")

    def _edit_display_state(self) -> None:
        """非表示属性を3状態へ切り替え、行の維持とUndo/Redoを確認する。"""
        from maya import cmds

        initial = ((False, False, False),) * len(self.nodes)
        for mode, expected in (
            ("channel_box", (False, True, False)),
            ("keyable", (True, False, False)),
        ):
            cmds.flushUndo()
            row = self._state_row("hiddenWeight")
            self._select_radio_button(row.display_buttons[mode])
            if self._attribute_states("hiddenWeight") != (expected,) * 2:
                raise AssertionError(f"非表示属性を{mode}へ変更できません")
            self._assert_values("hiddenWeight", (0.2, 0.6))
            cmds.undo()
            self._flush_gui()
            self._state_row("hiddenWeight")
            if self._attribute_states("hiddenWeight") != initial:
                raise AssertionError("表示状態をUndoで復元できません")
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError("表示状態変更が1回のUndoになりません")
            cmds.redo()
            self._flush_gui()
            if self._attribute_states("hiddenWeight") != (expected,) * 2:
                raise AssertionError("表示状態をRedoで再適用できません")
            cmds.undo()
            self._flush_gui()

        # 表示されていた属性を隠しても設定行は維持する
        cmds.flushUndo()
        row = self._state_row("enabled")
        self._select_radio_button(row.display_buttons["hidden"])
        self._state_row("enabled")
        if self._attribute_states("enabled") != initial:
            raise AssertionError("Hideの設定または状態行の維持に失敗しました")
        cmds.undo()
        self._flush_gui()
        if self._attribute_states("enabled") != ((True, False, False),) * 2:
            raise AssertionError("Hide操作前の状態へ戻りません")
        self.steps.append("hidden_attribute_display_states_undo_redo")

    def _edit_lock_state(self) -> None:
        """ロックと解除を実入力で行い、表示状態と値を維持する。"""
        from maya import cmds

        from bd_util.ui import qt

        cmds.flushUndo()
        self._key(
            self._state_row("enabled").lock_check_box, qt.Qt.Key.Key_Space
        )
        self._flush_gui()
        if self._attribute_states("enabled") != ((True, False, True),) * 2:
            raise AssertionError("複数対象をロックできません")
        self._capture("12-state-mode-locked.png")
        cmds.undo()
        self._flush_gui()
        if self._attribute_states("enabled") != ((True, False, False),) * 2:
            raise AssertionError("ロック操作をUndoで戻せません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("ロック変更が1回のUndoになりません")
        cmds.redo()
        self._flush_gui()
        self._key(
            self._state_row("enabled").lock_check_box, qt.Qt.Key.Key_Space
        )
        self._flush_gui()
        if self._attribute_states("enabled") != ((True, False, False),) * 2:
            raise AssertionError("ロック中の属性を解除できません")
        self._assert_values("enabled", (False, True))
        self.steps.append("lock_unlock_preserves_visibility_and_values")

    def _inspect_mixed_states(self) -> None:
        """外部変更を基準表示へ混ぜず、明示操作だけで全対象の状態を揃える。"""
        from maya import cmds

        from bd_util.ui import qt

        cmds.setAttr(
            f"{self.nodes[1]}.enabled", keyable=False, channelBox=True
        )
        cmds.setAttr(f"{self.nodes[1]}.enabled", lock=True)
        self._flush_gui()
        row = self._state_row("enabled")
        if row.lock_check_box.isTristate() or row.lock_check_box.isChecked():
            raise AssertionError("基準ノードのlockが二状態で表示されません")
        if not row.display_buttons["keyable"].isChecked():
            raise AssertionError("基準ノードの表示状態が選択されていません")
        if (
            row.name_label.text().startswith("• ")
            or len(row.row.state_binding.state.targets) != 1
        ):
            raise AssertionError("基準以外の状態を表示用に集計しています")
        initial = self._attribute_states("enabled")
        self._capture("13-state-mode-reference.png")
        cmds.flushUndo()
        self._key(row.display_buttons["keyable"], qt.Qt.Key.Key_Space)
        self._flush_gui()
        if self._attribute_states("enabled") != (
            (True, False, False),
            (True, False, True),
        ):
            raise AssertionError("表示状態の変更がロックを維持しません")
        self._key(
            self._state_row("enabled").lock_check_box, qt.Qt.Key.Key_Space
        )
        self._flush_gui()
        if self._attribute_states("enabled") != ((True, False, True),) * 2:
            raise AssertionError("混在ロックを明示入力で揃えられません")
        cmds.undo()
        self._flush_gui()
        cmds.undo()
        self._flush_gui()
        if self._attribute_states("enabled") != initial:
            raise AssertionError("各状態のUndoで元の混在へ戻りません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("表示とロックが独立したUndoになりません")

        # 後続の値モード確認へ最初の表示状態を引き継ぐ
        cmds.setAttr(f"{self.nodes[1]}.enabled", lock=False)
        cmds.setAttr(
            f"{self.nodes[1]}.enabled", keyable=True, channelBox=False
        )
        self._flush_gui()
        self.steps.append("reference_visibility_and_binary_lock_align_all")

    def _return_to_values(self) -> None:
        """値モードへ戻し、列位置・値・刻み幅の維持を確認する。"""
        from maya import cmds

        from bd_util.ui import FloatValueStepSpinBox

        widget = self._require_window().widget
        cmds.flushUndo()
        self._select_combo_item(widget.mode_combo, 0)
        if self._row_layout(self._row("enabled")) != self._value_layout:
            raise AssertionError(
                "値モードへ戻した際に横幅か列位置が変わりました"
            )
        if any(
            item.row.attribute.path == "hiddenWeight"
            for item in widget.row_widgets
        ):
            raise AssertionError(
                "値モードへ戻してもHide属性の行が残っています"
            )
        view = self._row("translate.translateX").editor
        if (
            not isinstance(view, FloatValueStepSpinBox)
            or view.singleStep() != 0.1
        ):
            raise AssertionError("モード切替でstep設定が失われました")
        self._assert_values("enabled", (False, True))
        self._assert_values("weight", (0.25, 0.75))
        self._assert_values("mode", (5, -2))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("値モードへの切替でUndo履歴が増えました")
        self._capture("14-values-after-mode-switch.png")
        self.steps.append("return_to_values_preserves_width_step_and_scene")

    def _inspect_custom_filters(self) -> None:
        """共有JSONの管理・設定画面と、実ノードでの表示・編集を確認する。"""
        from maya import cmds

        from bd_tools.bd_channel_box.custom_filters import (
            CustomFilterSelection,
            normalize_filter_path,
        )
        from bd_tools.bd_channel_box.widget import CustomFilterManagerDialog
        from bd_util.ui import FloatValueStepSpinBox, qt

        widget = self._require_window().widget
        registry = widget.custom_filter_registry
        combo = widget.filter_combo
        if registry.entries or combo.count() != 5:
            raise AssertionError(
                "独立profileのフィルター登録が空ではありません"
            )

        # 共有ファイル2件を隔離した出力先へ作り、個人設定に登録する
        first_path = self.output / "Rig.json"
        second_path = self.output / "Controls.json"
        _write_json(
            first_path,
            {
                "schema_version": 1,
                "name": "Rig",
                "node_types": {
                    "transform": [
                        "hiddenWeight",
                        "weight",
                        "translate.translateX",
                    ]
                },
            },
        )
        _write_json(
            second_path,
            {
                "schema_version": 1,
                "name": "Controls",
                "node_types": {"transform": ["mode", "enabled"]},
            },
        )
        paths = (
            normalize_filter_path(first_path),
            normalize_filter_path(second_path),
        )
        if registry.add_paths((first_path, second_path)) != paths:
            raise AssertionError("共有JSONを2件登録できません")
        registry.save()
        self._flush_gui()
        if tuple(entry.path for entry in registry.entries) != paths:
            raise AssertionError("共有JSONの登録順が保持されません")
        if tuple(combo.itemText(index) for index in range(5, 7)) != (
            "Custom: Rig",
            "Custom: Controls",
        ):
            raise AssertionError(
                "Attribute Filterの末尾に登録順で追加されません"
            )
        self.steps.append("register_two_custom_filter_files")

        # 設定メニューから管理画面を表示し、一覧と読込状態を撮影する
        widget.manage_custom_filters_action.trigger()
        self._flush_gui()
        dialog = widget.custom_filter_dialog
        if (
            not isinstance(dialog, CustomFilterManagerDialog)
            or not dialog.isVisible()
        ):
            raise AssertionError("カスタムフィルター管理画面が表示されません")
        tree = dialog.tree_widget
        items = tuple(tree.topLevelItem(index) for index in range(2))
        if tree.topLevelItemCount() != 2 or any(
            item is None for item in items
        ):
            raise AssertionError("管理画面の登録件数が不正です")
        if tuple(item.text(0) for item in items if item is not None) != (
            "Rig",
            "Controls",
        ):
            raise AssertionError("管理画面の登録順が不正です")
        if (
            tree.columnCount() != 3
            or tuple(item.text(1) for item in items if item is not None)
            != paths
            or any(item.text(2) != "済" for item in items if item is not None)
            or not dialog.storage_error_label.isHidden()
        ):
            raise AssertionError("管理画面のパス・読込状態の列表示が不正です")

        # 名前と状態の内容幅を保ち、Windowの拡縮をパス列だけに配分する
        original_size = dialog.size()
        widths: list[tuple[int, int, int, int]] = []
        try:
            for width in (520, 900):
                dialog.resize(width, original_size.height())
                self._flush_gui()
                columns = tuple(
                    tree.columnWidth(column) for column in range(3)
                )
                viewport_width = tree.viewport().width()
                if (
                    abs(sum(columns) - viewport_width) > 1
                    or tree.horizontalScrollBar().maximum() != 0
                    or tree.topLevelItem(0).toolTip(1) != paths[0]
                ):
                    raise AssertionError(
                        "管理一覧が右端まで広がらないかパス全文が失われました"
                    )
                # 実際の描画設定から、末尾を残す左側省略を確認する
                path_index = tree.model().index(0, 1)
                option = qt.QtWidgets.QStyleOptionViewItem()
                delegate = cast(
                    qt.QStyledItemDelegate, tree.itemDelegateForColumn(1)
                )
                delegate.initStyleOption(option, path_index)
                option.rect = tree.visualRect(path_index)
                text_rect = tree.style().subElementRect(
                    qt.QtWidgets.QStyle.SubElement.SE_ItemViewItemText,
                    option,
                    tree,
                )
                metrics = cast(
                    qt.QtGui.QFontMetrics, getattr(option, "fontMetrics")
                )
                mode = cast(
                    qt.Qt.TextElideMode, getattr(option, "textElideMode")
                )
                visible_path = metrics.elidedText(
                    paths[0], mode, text_rect.width()
                )
                if mode != qt.Qt.TextElideMode.ElideLeft or (
                    visible_path != paths[0]
                    and (
                        not visible_path.startswith("…")
                        or not paths[0].endswith(visible_path[1:])
                        or not visible_path.endswith(Path(paths[0]).name)
                    )
                ):
                    raise AssertionError("パスの左側省略で末尾が残りません")
                self.diagnostics.append(
                    {"manager_visible_path": visible_path, "width": width}
                )
                widths.append((viewport_width, *columns))
                image_path = self.output / f"43-manager-columns-{width}.png"
                if not dialog.grab().save(str(image_path)):
                    raise RuntimeError(
                        "列幅を変更した管理画面を撮影できません"
                    )
                self.screenshots.append(str(image_path))
            narrow, wide = widths
            if (
                narrow[1] != wide[1]
                or narrow[3] != wide[3]
                or wide[2] <= narrow[2]
                or abs((wide[2] - narrow[2]) - (wide[0] - narrow[0])) > 1
            ):
                raise AssertionError(
                    "Windowの拡縮にパス列だけが追従していません"
                )
            self.diagnostics.append(
                {"custom_filter_manager_column_widths": widths}
            )
        finally:
            dialog.resize(original_size)
            self._flush_gui()
        self.steps.append("custom_filter_manager_columns_fill_resized_window")

        # 管理画面の指定アイコンを実際のMayaリソースで確認する
        resources: dict[str, bool] = {}
        for icon_name in ("ghostingVisible.png", "ghostingHidden.png"):
            available = not qt.QIcon(f":/{icon_name}").pixmap(16, 16).isNull()
            resources[icon_name] = available
            if not available:
                raise AssertionError(
                    f"管理一覧の目アイコンを取得できません: {icon_name}"
                )
        toolbar = (
            (dialog.new_button, "fileNew.png"),
            (dialog.add_button, "UVTBAdd.png"),
            (dialog.duplicate_button, "polyCopyUV.png"),
            (dialog.rename_button, "fileTextureEdit.png"),
            (dialog.remove_button, "RS_delete.png"),
            (dialog.move_up_button, "nodeGrapherArrowUp.png"),
            (dialog.move_down_button, "nodeGrapherArrowDown.png"),
        )
        global_toolbar = (
            (dialog.save_button, "fileSave.png"),
            (dialog.discard_button, "redo_s.png"),
            (dialog.reload_all_button, "UVTkRotateCW.png"),
        )
        for button, icon_name in toolbar + global_toolbar:
            available = not qt.QIcon(f":/{icon_name}").pixmap(16, 16).isNull()
            resources[icon_name] = available
            if (
                not available
                or button.size() != qt.QSize(20, 20)
                or button.iconSize() != qt.QSize(16, 16)
                or button.icon().pixmap(16, 16).isNull()
                or button.text()
                or not button.toolTip()
            ):
                raise AssertionError(
                    f"管理画面のアイコン表示が不正です: {icon_name}"
                )
        if (
            any(
                left.x() >= right.x() or left.y() != right.y()
                for (left, _), (right, _) in zip(toolbar, toolbar[1:])
            )
            or dialog.new_button.mapToGlobal(qt.QPoint()).y()
            >= tree.mapToGlobal(qt.QPoint()).y()
        ):
            raise AssertionError(
                "管理画面のアイコンの上部配置・並び順が不正です"
            )
        self.diagnostics.append(
            {"custom_filter_manager_icon_resources": resources}
        )
        image_path = self.output / "43-custom-filter-manager.png"
        if not dialog.grab().save(str(image_path)):
            raise RuntimeError("カスタムフィルター管理画面を撮影できません")
        self.screenshots.append(str(image_path))
        self.steps.append("inspect_custom_filter_manager_dialog")

        # 上下移動と目の一括操作を画面から行い、ComboBoxへ即時反映させる
        tree.setCurrentItem(
            tree.topLevelItem(1),
            0,
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        dialog.move_up_button.click()
        self._flush_gui()
        if tuple(entry.path for entry in registry.entries) != paths[::-1]:
            raise AssertionError("管理画面の上移動が登録順へ反映されません")
        if tuple(combo.itemText(index) for index in range(5, 7)) != (
            "Custom: Controls",
            "Custom: Rig",
        ):
            raise AssertionError("上移動がAttribute Filterへ反映されません")
        dialog.move_down_button.click()
        self._flush_gui()
        if tuple(entry.path for entry in registry.entries) != paths:
            raise AssertionError("管理画面の下移動が登録順へ反映されません")
        tree.setCurrentItem(
            tree.topLevelItem(0),
            0,
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        first_item = tree.topLevelItem(0)
        if first_item is None:
            raise AssertionError("管理画面の先頭登録がありません")
        tree.topLevelItem(1).setSelected(True)
        eye_position = tree.visualItemRect(first_item).center()
        eye_position.setX(tree.visualItemRect(first_item).left() + 12)
        for kind in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(tree.viewport(), kind, eye_position)
        self._flush_gui()
        if (
            registry.entries[0].enabled
            or registry.entries[1].enabled
            or combo.count() != 5
            or tree.topLevelItem(0) is not first_item
            or len(tree.selectedItems()) != 2
            or tree.currentItem() is not first_item
        ):
            raise AssertionError(
                "目のクリックで選択全件をOFFにできないか、選択・現在行が変わりました"
            )
        help_event = qt.QtGui.QHelpEvent(
            qt.QEvent.Type.ToolTip,
            eye_position,
            tree.viewport().mapToGlobal(eye_position),
        )
        qt.QApplication.sendEvent(tree.viewport(), help_event)
        tooltip = qt.QtWidgets.QToolTip.text()
        if (
            "OFF" not in tooltip
            or "選択中の2件をON" not in tooltip
            or "Space" in tooltip
        ):
            raise AssertionError("目のtooltipの状態・一括操作案内が不正です")
        qt.QtWidgets.QToolTip.hideText()
        dialog.save_button.click()
        dialog.reload_all_button.click()
        self._flush_gui()
        if (
            tuple(entry.path for entry in registry.entries) != paths
            or registry.entries[0].enabled
            or registry.entries[1].enabled
            or combo.count() != 5
            or tree.currentItem() is not tree.topLevelItem(0)
            or len(tree.selectedItems()) != 2
        ):
            raise AssertionError(
                "全て再読込で登録順・ON/OFF・選択が変わりました"
            )
        self.steps.append("reload_all_custom_filter_registrations")
        restored_item = tree.topLevelItem(0)
        if restored_item is None:
            raise AssertionError("OFFにした登録を再選択できません")
        self._key(tree, qt.Qt.Key.Key_Space)
        self._flush_gui()
        if (
            any(entry.enabled for entry in registry.entries)
            or combo.count() != 5
        ):
            raise AssertionError("Spaceで登録の表示状態が変更されました")
        tree.setCurrentItem(
            restored_item,
            0,
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        tree.topLevelItem(1).setSelected(True)
        for kind in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(tree.viewport(), kind, eye_position)
        self._flush_gui()
        if (
            not registry.entries[0].enabled
            or not registry.entries[1].enabled
            or combo.count() != 7
            or len(tree.selectedItems()) != 2
            or tree.currentItem() is not restored_item
        ):
            raise AssertionError(
                "目のクリックで選択全件をONに戻せないか、選択が失われました"
            )

        # 選択外の目は単独で切り替え、現在行と選択は変えない
        tree.topLevelItem(1).setSelected(False)
        outside_rect = tree.visualItemRect(tree.topLevelItem(1))
        outside_eye = qt.QPoint(
            outside_rect.left() + 12, outside_rect.center().y()
        )
        for expected in (False, True):
            for kind in (
                qt.QEvent.Type.MouseButtonPress,
                qt.QEvent.Type.MouseButtonRelease,
            ):
                self._mouse(tree.viewport(), kind, outside_eye)
            self._flush_gui()
            if (
                not registry.entries[0].enabled
                or registry.entries[1].enabled != expected
                or tree.selectedItems() != [restored_item]
                or tree.currentItem() is not restored_item
            ):
                raise AssertionError("選択外の目が対象1件だけを切り替えません")
            if not expected:
                image_path = self.output / "43c-custom-filter-eye-toggle.png"
                if not dialog.grab().save(str(image_path)):
                    raise RuntimeError("ONとOFFの目アイコンを撮影できません")
                self.screenshots.append(str(image_path))
        self.steps.append("custom_filter_manager_eye_aligns_selection")
        dialog.close()
        self._flush_gui()
        self.steps.append("move_and_toggle_custom_filter_registrations")

        # 非表示属性もJSONの指定順で値編集行へ出し、表示フラグを変えない
        selection: object = combo.itemData(5)
        if not isinstance(selection, CustomFilterSelection):
            raise AssertionError("カスタム項目の識別子が見つかりません")
        if selection.path != paths[0]:
            raise AssertionError("登録順とComboBoxの選択対象が異なります")
        self._select_combo_item(combo, 5)
        expected_rows = ("hiddenWeight", "weight", "translate.translateX")
        if (
            tuple(row.row.attribute.path for row in widget.row_widgets)
            != expected_rows
        ):
            raise AssertionError("カスタム属性がJSONの順に表示されません")
        if widget.filter_fallback_label.isVisible():
            raise AssertionError(
                "定義済みノード型で代替条件の案内が表示されます"
            )
        self._capture("44-custom-filter-hidden-rows.png")
        cmds.flushUndo()
        view = self._row("hiddenWeight").editor
        if not isinstance(view, FloatValueStepSpinBox):
            raise AssertionError("非表示属性の値入力欄がありません")
        view.spin_box.setValue(0.5)
        self._flush_gui()
        self._assert_values("hiddenWeight", (0.5, 0.5))
        for node in self.nodes:
            plug = f"{node}.hiddenWeight"
            if cmds.getAttr(plug, keyable=True) or cmds.getAttr(
                plug, channelBox=True
            ):
                raise AssertionError("値入力で属性の表示フラグが変わりました")
        cmds.undo()
        self._flush_gui()
        self._assert_values("hiddenWeight", (0.2, 0.6))
        self.steps.append("edit_hidden_attribute_in_json_order")

        # JSONで未定義のjointでは型の継承をせず既定のvisibleへ戻す
        other = cmds.createNode("joint", name="bdChannelBoxCustomFallback")
        cmds.addAttr(
            other, longName="weight", attributeType="double", keyable=True
        )
        cmds.addAttr(other, longName="hiddenWeight", attributeType="double")
        for name in ("multiHiddenA", "multiHiddenB"):
            cmds.addAttr(other, longName=name, attributeType="double")
        cmds.select(other, replace=True)
        self._flush_gui()
        fallback_rows = {row.row.attribute.path for row in widget.row_widgets}
        if "weight" not in fallback_rows or "hiddenWeight" in fallback_rows:
            raise AssertionError(
                "未定義ノード型のvisibleフォールバックが不正です"
            )
        if widget.controller.attribute_filter != selection:
            raise AssertionError(
                "ノード変更でカスタムフィルター選択が失われました"
            )
        fallback_label = widget.filter_fallback_label
        if not fallback_label.isVisible() or not all(
            word in fallback_label.text()
            for word in ("joint", "keyable + channelbox")
        ):
            raise AssertionError(
                "未定義ノード型の代替条件が画面に示されません"
            )
        self._capture("45-custom-filter-undefined-joint.png")
        self.steps.append("undefined_node_type_uses_visible_fallback")

        # 設定モードで非表示属性をJSONへ登録し、通常表示へ反映する
        cmds.flushUndo()
        self._select_combo_item(widget.mode_combo, 2)
        panel = widget.setup_panel
        panel.set_target(paths[0])
        self._flush_gui()
        if combo.count() != 5 or not panel.isVisible():
            raise AssertionError("設定モードの表示条件と画面が不正です")
        candidates = (
            button
            for button in panel.findChildren(qt.QRadioButton)
            if button.toolTip().splitlines()[0] == "hiddenWeight"
            and button.text() == "含める"
        )
        include = next(candidates, None)
        if include is None:
            raise AssertionError("非表示属性の所属ボタンがありません")
        include.click()
        panel.candidate_scroll.ensureWidgetVisible(include)
        self._flush_gui()
        self._capture("46-custom-filter-setup.png")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("設定モードの選択がUndo履歴を変更しました")

        # ページを切り替えて各一覧へ領域を配分し、編集内容を保持する
        tool_box = panel.tool_box
        if tool_box.count() != 2:
            raise AssertionError("表示順と候補の2ページがありません")
        tool_box.setCurrentWidget(panel.order_page)
        self._flush_gui()
        if (
            not panel.order_list.isVisible()
            or panel.candidate_scroll.isVisible()
        ):
            raise AssertionError("表示順ページへの切替が反映されません")
        self._capture("59-custom-filter-toolbox-order.png")
        tool_box.setCurrentWidget(panel.candidate_page)
        self._flush_gui()
        if (
            not panel.candidate_scroll.isVisible()
            or panel.order_list.isVisible()
        ):
            raise AssertionError("属性候補ページへの切替が反映されません")
        panel.search_edit.setText("hiddenWeight")
        self._flush_gui()
        self._custom_filter_radio("hiddenWeight", False).click()
        self._flush_gui()
        if panel.draft is None or panel.draft.paths("joint"):
            raise AssertionError("候補の除外が作業中の定義へ反映されません")
        self._custom_filter_radio("hiddenWeight", True).click()
        self._flush_gui()
        if panel.draft is None or panel.draft.paths("joint") != (
            "hiddenWeight",
        ):
            raise AssertionError("候補の追加が作業中の定義へ反映されません")
        self._capture("47-custom-filter-batch.png")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("候補の一括操作がUndo履歴を変更しました")
        self.steps.append("switch_toolbox_and_edit_custom_filter_setup")

        # 属性名の縦ドラッグと選択行へのラジオ一括適用を実画面で確かめる
        panel.search_edit.setText("multiHidden")
        self._flush_gui()
        label_a = next(
            (
                label
                for label in panel.findChildren(qt.QLabel)
                if label.toolTip() == "multiHiddenA"
            ),
            None,
        )
        label_b = next(
            (
                label
                for label in panel.findChildren(qt.QLabel)
                if label.toolTip() == "multiHiddenB"
            ),
            None,
        )
        if label_a is None or label_b is None:
            raise AssertionError("複数選択用の属性名が見つかりません")
        panel.candidate_scroll.ensureWidgetVisible(label_a)
        self._flush_gui()
        start = label_a.rect().center()
        end = label_a.mapFromGlobal(
            label_b.mapToGlobal(label_b.rect().center())
        )
        self._mouse(label_a, qt.QEvent.Type.MouseButtonPress, start)
        self._mouse(label_a, qt.QEvent.Type.MouseMove, end)
        self._mouse(label_a, qt.QEvent.Type.MouseButtonRelease, end)
        self._flush_gui()
        if panel.selected_candidate_paths() != (
            "multiHiddenA",
            "multiHiddenB",
        ):
            raise AssertionError("属性名のドラッグで範囲を選択できません")
        include_many = next(
            (
                button
                for button in panel.findChildren(qt.QRadioButton)
                if button.toolTip().splitlines()[0] == "multiHiddenA"
                and button.text() == "含める"
            ),
            None,
        )
        exclude_many = next(
            (
                button
                for button in panel.findChildren(qt.QRadioButton)
                if button.toolTip().splitlines()[0] == "multiHiddenA"
                and button.text() == "含めない"
            ),
            None,
        )
        if include_many is None or exclude_many is None:
            raise AssertionError("複数選択用の所属ボタンが見つかりません")
        include_many.click()
        self._flush_gui()
        if panel.draft is None or panel.draft.paths("joint") != (
            "hiddenWeight",
            "multiHiddenA",
            "multiHiddenB",
        ):
            raise AssertionError("選択した属性を一度で追加できません")
        self._capture("48-custom-filter-selection.png")
        exclude_many.click()
        self._flush_gui()
        if panel.draft is None or panel.draft.paths("joint") != (
            "hiddenWeight",
        ):
            raise AssertionError("選択した属性を一度で除外できません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数選択と所属変更がUndo履歴を変更しました")
        self.steps.append("select_and_toggle_custom_filter_candidates")

        # 上段の複数選択を一段移動し、選択全件の除外まで確認する
        self._custom_filter_radio("multiHiddenA", True).click()
        panel.tool_box.setCurrentWidget(panel.order_page)
        self._flush_gui()
        order = panel.order_list
        if panel.draft is None or panel.draft.paths("joint") != (
            "hiddenWeight",
            "multiHiddenA",
            "multiHiddenB",
        ):
            raise AssertionError("表示順一覧に検証用の属性が揃いません")
        item = order.item(1)
        order.scrollToItem(item)
        order.setFocus()
        self._flush_gui()
        position = order.visualItemRect(item).center()
        for event_type in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(order.viewport(), event_type, position)
        # 範囲の拡張はキー入力を使い、OS側の修飾キー状態へ依存させない
        for event_type in (qt.QEvent.Type.KeyPress, qt.QEvent.Type.KeyRelease):
            qt.QApplication.sendEvent(
                order,
                qt.QtGui.QKeyEvent(
                    event_type,
                    qt.Qt.Key.Key_Down,
                    qt.Qt.KeyboardModifier.ShiftModifier,
                ),
            )
        self._flush_gui()
        if tuple(item.text() for item in order.selectedItems()) != (
            "multiHiddenA",
            "multiHiddenB",
        ):
            raise AssertionError(
                "表示順一覧の複数選択が反映されません: "
                f"{tuple(item.text() for item in order.selectedItems())}"
            )
        panel.up_button.click()
        self._flush_gui()
        if panel.draft.paths("joint") != (
            "multiHiddenA",
            "multiHiddenB",
            "hiddenWeight",
        ):
            raise AssertionError("選択した属性をまとめて上へ移動できません")
        self._capture("49-custom-filter-order-selection.png")
        panel.down_button.click()
        self._flush_gui()
        if panel.draft.paths("joint") != (
            "hiddenWeight",
            "multiHiddenA",
            "multiHiddenB",
        ):
            raise AssertionError("選択した属性をまとめて下へ戻せません")
        panel.remove_button.click()
        self._flush_gui()
        if panel.draft.paths("joint") != ("hiddenWeight",):
            raise AssertionError("選択した属性をまとめて除外できません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("表示順と除外がUndo履歴を変更しました")
        self.steps.append("move_and_remove_selected_custom_filter_order")

        panel.save_button.click()
        self._flush_gui()
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("JSON保存がUndo履歴を変更しました")
        self._select_combo_item(widget.mode_combo, 0)
        self._select_combo_item(combo, 5)
        if "hiddenWeight" not in (
            row.row.attribute.path for row in widget.row_widgets
        ):
            raise AssertionError("保存したjoint型の属性が表示されません")
        self.steps.append("author_custom_filter_for_joint")

    def _inspect_custom_filter_manager_placement(self) -> None:
        """両入口の位置・複数モニターの端・過大サイズの補正を本体で確認する。"""
        from bd_tools._shared.window_position import (
            centered_position_within_screen,
        )
        from bd_util.ui import qt

        widget = self._require_window().widget
        widget.manage_custom_filters_action.trigger()
        self._flush_gui()
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("配置検証用の管理画面がありません")
        saved_cursor = qt.QPoint(qt.QCursor.pos())
        saved_size = manager.size()
        saved_mode = widget.controller.mode
        tree = manager.tree_widget
        selected = tuple(tree.selectedItems())
        current = tree.currentItem()
        enabled = tuple(
            entry.enabled for entry in widget.custom_filter_registry.entries
        )

        def verify(anchor: qt.QPoint, entry: str) -> None:
            """起点の画面内へ外枠まで収まり、同じ画面が再利用されることを確認する。"""
            screen = qt.QtGui.QGuiApplication.screenAt(anchor)
            if screen is None:
                raise AssertionError("操作位置のモニターがありません")
            available = screen.availableGeometry()
            frame = manager.frameGeometry()
            expected = centered_position_within_screen(
                anchor, frame.size(), available
            )
            if (
                widget.custom_filter_dialog is not manager
                or not manager.isVisible()
                or not available.contains(frame)
                or (frame.topLeft() - expected).manhattanLength() > 1
                or tuple(tree.selectedItems()) != selected
                or tree.currentItem() is not current
                or tuple(
                    item.enabled
                    for item in widget.custom_filter_registry.entries
                )
                != enabled
            ):
                raise AssertionError(
                    f"管理画面の配置・再利用・選択保持が不正です: {entry}, {frame}, {available}"
                )
            self.diagnostics.append(
                {
                    "manager_placement_entry": entry,
                    "anchor": (anchor.x(), anchor.y()),
                    "frame": (
                        frame.x(),
                        frame.y(),
                        frame.width(),
                        frame.height(),
                    ),
                    "available": (
                        available.x(),
                        available.y(),
                        available.width(),
                        available.height(),
                    ),
                }
            )

        def open_from_menu(position: qt.QPoint, entry: str) -> None:
            """設定メニューを実際にクリックし、その位置からの表示を確認する。"""
            menu = widget.settings_menu
            menu.popup(position)
            self._flush_gui()
            point = menu.actionGeometry(
                widget.manage_custom_filters_action
            ).center()
            qt.QCursor.setPos(menu.mapToGlobal(point))
            anchor = qt.QPoint(qt.QCursor.pos())
            self._mouse(menu, qt.QEvent.Type.MouseButtonPress, point)
            self._mouse(menu, qt.QEvent.Type.MouseButtonRelease, point)
            self._flush_gui()
            verify(anchor, entry)

        try:
            # 各モニターの両端で、メニューから表示中の画面も再配置する
            for index, screen in enumerate(qt.QtGui.QGuiApplication.screens()):
                available = screen.availableGeometry()
                for corner, point in (
                    ("top-left", available.topLeft() + qt.QPoint(16, 16)),
                    (
                        "bottom-right",
                        available.bottomRight() - qt.QPoint(16, 16),
                    ),
                ):
                    open_from_menu(point, f"menu-screen-{index}-{corner}")

            # 閉じてから歯車で再表示しても、手動サイズと操作対象を維持する
            manager.resize(900, 520)
            self._flush_gui()
            manual_size = manager.size()
            manual_frame_size = manager.frameGeometry().size()
            manager.close()
            self._select_combo_item(widget.mode_combo, 2)
            self._flush_gui()
            button = widget.setup_panel.manage_button
            point = button.rect().center()
            qt.QCursor.setPos(button.mapToGlobal(point))
            anchor = qt.QPoint(qt.QCursor.pos())
            self._mouse(button, qt.QEvent.Type.MouseButtonPress, point)
            self._mouse(button, qt.QEvent.Type.MouseButtonRelease, point)
            self._flush_gui()
            verify(anchor, "setup-icon-reopen")
            screen = qt.QtGui.QGuiApplication.screenAt(anchor)
            if screen is None:
                raise AssertionError("歯車を操作したモニターがありません")
            available = screen.availableGeometry()
            if (
                manual_frame_size.width() <= available.width()
                and manual_frame_size.height() <= available.height()
            ):
                if manager.size() != manual_size:
                    raise AssertionError("管理画面の手動サイズが失われました")
            image_path = self.output / "43e-manager-near-setup-icon.png"
            if not manager.grab().save(str(image_path)):
                raise RuntimeError("歯車から開いた管理画面を撮影できません")
            self.screenshots.append(str(image_path))

            # 作業領域より大きいWindowだけを縮小し、外枠まで収める
            manager.resize(available.width() + 200, available.height() + 100)
            open_from_menu(available.center(), "menu-fit-oversized-window")
            image_path = self.output / "43f-manager-fitted-to-screen.png"
            if not manager.grab().save(str(image_path)):
                raise RuntimeError("画面内へ縮小した管理画面を撮影できません")
            self.screenshots.append(str(image_path))
            self.steps.append("manager_opens_near_click_and_fits_each_screen")
        finally:
            widget.settings_menu.hide()
            manager.resize(saved_size)
            manager.hide()
            self._select_combo_item(
                widget.mode_combo, widget.mode_combo.findData(saved_mode)
            )
            qt.QCursor.setPos(saved_cursor)

    def _inspect_custom_filter_manager_operations(self) -> None:
        """管理画面の作成後表示と、複数行の移動・再読込・登録解除を確認する。"""
        from bd_tools.bd_channel_box.custom_filters import (
            normalize_filter_path,
        )
        from bd_util.ui import qt

        widget = self._require_window().widget
        registry = widget.custom_filter_registry
        panel = widget.setup_panel
        saved_mode = widget.controller.mode
        saved_target = panel.draft.path if panel.draft is not None else None
        original_paths = tuple(entry.path for entry in registry.entries)
        files = tuple(
            self.output / name
            for name in (
                "Managed New.json",
                "Managed New_copy.json",
                "broken.json",
            )
        )
        temporary_paths = tuple(normalize_filter_path(path) for path in files)
        destinations = iter(files[:2])
        from bd_tools.bd_channel_box import custom_filter_dialogs

        get_save_file = custom_filter_dialogs.get_save_file_name_near

        def choose_path(*_args: object) -> tuple[str, str]:
            """保存先選択だけを固定し、作成完了後の実Windowを検証する。"""
            return str(next(destinations)), "JSON ファイル (*.json)"

        widget.manage_custom_filters_action.trigger()
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("管理画面を再表示できません")
        tree = manager.tree_widget
        try:
            # 保存先ダイアログの戻り値を渡し、新規・複製の完了経路を通す
            custom_filter_dialogs.get_save_file_name_near = choose_path
            for button, expected_path in (
                (manager.new_button, temporary_paths[0]),
                (manager.duplicate_button, temporary_paths[1]),
            ):
                button.click()
                self._flush_gui()
                current = tree.currentItem()
                if (
                    not manager.isVisible()
                    or current is None
                    or current.data(0, qt.Qt.ItemDataRole.UserRole)
                    != expected_path
                    or not current.isSelected()
                    or len(tree.selectedItems()) != 1
                    or panel.draft is None
                    or panel.draft.path != expected_path
                ):
                    raise AssertionError(
                        "新規・複製後に管理画面か作成行の選択が失われました"
                    )
                manager.save_button.click()
            custom_filter_dialogs.get_save_file_name_near = get_save_file
            self.steps.append("manager_create_duplicate_keeps_window_open")

            # 読込失敗も独立した状態列へ残し、離れた2行を操作対象にする
            files[2].write_text("{", encoding="utf-8")
            registry.add_paths((files[2],))
            tree.setCurrentItem(
                tree.topLevelItem(2),
                0,
                qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
            )
            tree.topLevelItem(4).setSelected(True)
            eye_position = tree.visualItemRect(tree.topLevelItem(2)).center()
            eye_position.setX(
                tree.visualItemRect(tree.topLevelItem(2)).left() + 12
            )
            for kind in (
                qt.QEvent.Type.MouseButtonPress,
                qt.QEvent.Type.MouseButtonRelease,
            ):
                self._mouse(tree.viewport(), kind, eye_position)
            selected = (temporary_paths[0], temporary_paths[2])
            if (
                manager.duplicate_button.isEnabled()
                or tree.topLevelItem(2).text(2) != "済"
                or tree.topLevelItem(4).text(2) != "読込エラー"
                or not tree.topLevelItem(4).toolTip(2)
            ):
                raise AssertionError(
                    "複数選択時の操作可否か読込状態の表示が不正です"
                )
            image_path = self.output / "43b-custom-filter-manager-multiple.png"
            if not manager.grab().save(str(image_path)):
                raise RuntimeError("複数選択した管理画面を撮影できません")
            self.screenshots.append(str(image_path))
            manager.move_up_button.click()
            self._flush_gui()
            if tuple(entry.path for entry in registry.entries) != (
                original_paths[0],
                temporary_paths[0],
                original_paths[1],
                temporary_paths[2],
                temporary_paths[1],
            ):
                raise AssertionError(
                    "離れた複数登録をまとめて上移動できません"
                )
            manager.move_down_button.click()
            manager.save_button.click()
            manager.reload_all_button.click()
            self._flush_gui()
            if (
                tuple(entry.path for entry in registry.entries)
                != original_paths + temporary_paths
                or tuple(
                    tree.topLevelItem(index).data(
                        0, qt.Qt.ItemDataRole.UserRole
                    )
                    for index in range(tree.topLevelItemCount())
                    if tree.topLevelItem(index).isSelected()
                )
                != selected
                or registry.entries[2].enabled
                or registry.entries[4].enabled
                or tree.currentItem().data(0, qt.Qt.ItemDataRole.UserRole)
                != temporary_paths[0]
                or manager.move_down_button.isEnabled()
            ):
                raise AssertionError(
                    "移動・再読込で複数選択か表示チェックが変わりました"
                )
            manager.remove_button.click()
            self._flush_gui()
            if tuple(
                entry.path for entry in registry.entries
            ) != original_paths + (temporary_paths[1],) or not all(
                path.is_file() for path in files
            ):
                raise AssertionError(
                    "複数登録の解除結果かJSONファイルの保持が不正です"
                )
            self.steps.append(
                "manager_multiselection_moves_reloads_and_removes"
            )
        finally:
            custom_filter_dialogs.get_save_file_name_near = get_save_file
            panel.discard()
            registry.remove_many(temporary_paths)
            registry.save()
            if saved_target is not None:
                panel.set_target(saved_target)
            self._select_combo_item(
                widget.mode_combo, widget.mode_combo.findData(saved_mode)
            )
            manager.hide()

    def _inspect_custom_filter_hotbox(self) -> None:
        """一覧と操作ボタンのSpaceで標準Hotboxを開閉し、選択を維持する。"""
        from maya.api import OpenMaya as om

        from bd_util.ui import qt

        widget = self._require_window().widget
        widget.manage_custom_filters_action.trigger()
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("Hotbox検証用の管理画面がありません")
        tree = manager.tree_widget
        saved_selected = tuple(tree.selectedItems())
        saved_current = tree.currentItem()
        tree.setCurrentItem(
            tree.topLevelItem(0),
            0,
            qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
        )
        tree.topLevelItem(1).setSelected(True)
        selected = tuple(tree.selectedItems())
        current = tree.currentItem()
        enabled = tuple(
            entry.enabled for entry in widget.custom_filter_registry.entries
        )
        commands: list[str] = []

        def record_command(command: str, _data: object) -> None:
            """標準ショートカットから実行されたHotboxコマンドを記録する。"""
            if "hotbox" in command.lower():
                commands.append(command)

        def send_space(
            target: qt.QWidget,
            kind: qt.QEvent.Type,
            repeated: bool = False,
        ) -> None:
            """WindowsのSpace情報を含む押下・解放をQtの配送経路へ送る。"""
            event = qt.QtGui.QKeyEvent(
                kind,
                qt.Qt.Key.Key_Space,
                qt.Qt.KeyboardModifier.NoModifier,
                0x39,
                0x20,
                0,
                " ",
                repeated,
                1,
            )
            qt.QApplication.sendEvent(target, event)

        def visible_hotbox() -> qt.QWidget | None:
            """Maya本体のHotboxが表示中の場合だけ、そのWindowを返す。"""
            return next(
                (
                    window
                    for window in qt.QApplication.topLevelWidgets()
                    if window.objectName() == "hotboxWindow"
                    and window.isVisible()
                ),
                None,
            )

        callback = om.MCommandMessage.addCommandCallback(record_command)
        try:
            for role, target in (
                ("tree", tree),
                ("toolbar", manager.reload_all_button),
            ):
                commands.clear()
                manager.raise_()
                manager.activateWindow()
                target.setFocus()
                self._flush_gui()
                if qt.QApplication.focusWidget() is not target:
                    raise AssertionError("検証対象へフォーカスが移りません")
                send_space(target, qt.QEvent.Type.ShortcutOverride)
                send_space(target, qt.QEvent.Type.KeyPress)
                try:
                    # 長押し中も標準Hotboxを維持し、一覧やボタンを操作しない
                    loop = qt.QtCore.QEventLoop()
                    qt.QTimer.singleShot(700, loop.quit)
                    loop.exec()
                    for _ in range(3):
                        send_space(target, qt.QEvent.Type.KeyPress, True)
                    self._flush_gui()
                    hotbox = visible_hotbox()
                    if hotbox is None:
                        raise AssertionError("Space長押しでHotboxが開きません")
                    image_path = self.output / (
                        f"43d-manager-hotbox-{role}.png"
                    )
                    if not hotbox.grab().save(str(image_path)):
                        raise RuntimeError("標準Hotboxを撮影できません")
                    self.screenshots.append(str(image_path))
                finally:
                    send_space(target, qt.QEvent.Type.KeyRelease)
                    self._flush_gui()
                if (
                    visible_hotbox() is not None
                    or not any("-release" in command for command in commands)
                    or tuple(tree.selectedItems()) != selected
                    or tree.currentItem() is not current
                    or tuple(
                        entry.enabled
                        for entry in widget.custom_filter_registry.entries
                    )
                    != enabled
                ):
                    raise AssertionError(
                        "Hotboxの終了か一覧状態の保持が不正です"
                    )
                self.diagnostics.append(
                    {"manager_hotbox_target": role, "commands": commands[:]}
                )
                # 次の入力前に、Hotboxの遅延した終了処理も進める
                loop = qt.QtCore.QEventLoop()
                qt.QTimer.singleShot(250, loop.quit)
                loop.exec()
            self.steps.append("manager_space_opens_and_releases_native_hotbox")
        finally:
            om.MMessage.removeCallback(callback)
            tree.clearSelection()
            for item in saved_selected:
                item.setSelected(True)
            tree.setCurrentItem(
                saved_current,
                0,
                qt.QItemSelectionModel.SelectionFlag.NoUpdate,
            )
            manager.hide()

    def _inspect_custom_filter_sweep(self) -> None:
        """設定候補の同列をなぞり、所属だけを変更してsceneとUndoを維持する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        saved_mode = widget.controller.mode
        self._select_combo_item(widget.mode_combo, 2)
        panel = widget.setup_panel
        saved_search = panel.search_edit.text()
        panel.search_edit.setText("multiHidden")
        panel.tool_box.setCurrentWidget(panel.candidate_page)
        self._flush_gui()
        draft = panel.draft
        if draft is None:
            raise AssertionError(
                "なぞり用のカスタムフィルター下書きがありません"
            )
        node = widget.controller.node_names[-1]
        node_type = cast(str, cmds.nodeType(node))
        paths = ("multiHiddenA", "multiHiddenB")
        before = draft.paths(node_type)
        scene_before = tuple(
            (
                cmds.getAttr(f"{node}.{path}"),
                cmds.getAttr(f"{node}.{path}", keyable=True),
                cmds.getAttr(f"{node}.{path}", channelBox=True),
                cmds.getAttr(f"{node}.{path}", lock=True),
            )
            for path in paths
        )
        if any(path in before for path in paths):
            raise AssertionError(
                "なぞり検証の候補は未登録である必要があります"
            )

        def button(path: str, label: str) -> qt.QRadioButton:
            """正式pathと表示ラベルから現在の候補ラジオを取得する。"""
            find_buttons = cast(
                Callable[[type[qt.QRadioButton]], list[qt.QRadioButton]],
                getattr(panel, "findChildren"),
            )
            for candidate in find_buttons(qt.QRadioButton):
                if (
                    candidate.toolTip().splitlines()[0] == path
                    and candidate.text() == label
                ):
                    return candidate
            raise AssertionError(f"候補ラジオがありません: {path}/{label}")

        cmds.flushUndo()
        for included, label in ((True, "含める"), (False, "含めない")):
            first, last = (button(path, label) for path in paths)
            panel.candidate_scroll.ensureWidgetVisible(first)
            self._flush_gui()
            start = qt.QPoint(8, first.height() // 2)
            end = first.mapFromGlobal(
                last.mapToGlobal(qt.QPoint(8, last.height() // 2))
            )
            self._mouse(first, qt.QEvent.Type.MouseButtonPress, start)
            self._mouse(first, qt.QEvent.Type.MouseMove, end)
            self._flush_gui()
            expected = (*before, *paths) if included else before
            if draft.paths(node_type) != expected:
                raise AssertionError(
                    f"候補なぞりが所属へ反映されません: {label}"
                )
            self._capture(f"55-custom-filter-sweep-{included}.png")
            self._mouse(first, qt.QEvent.Type.MouseButtonRelease, end)
            self._flush_gui()
        if scene_before != tuple(
            (
                cmds.getAttr(f"{node}.{path}"),
                cmds.getAttr(f"{node}.{path}", keyable=True),
                cmds.getAttr(f"{node}.{path}", channelBox=True),
                cmds.getAttr(f"{node}.{path}", lock=True),
            )
            for path in paths
        ) or not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("候補のなぞりがsceneまたはUndoを変更しました")
        panel.search_edit.setText(saved_search)
        self._select_combo_item(
            widget.mode_combo, widget.mode_combo.findData(saved_mode)
        )
        self.steps.append("custom_filter_same_column_sweep_preserves_scene")

    def _inspect_custom_filter_order_drag(self) -> None:
        """実画面で左右のドラッグ操作と表示順の保存・伸縮ボタンを確認する。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools import bd_channel_box
        from bd_tools.bd_channel_box.custom_filters import load_custom_filter

        window = self._require_window()
        widget = window.widget
        panel = widget.setup_panel
        registry = widget.custom_filter_registry
        source = self.output / "Middle Drag Order.json"
        initial = (
            "visibility",
            "weight",
            "savedMissing",
            "enabled",
            "mode",
            *(f"savedPath{index:02d}" for index in range(60)),
        )
        _write_json(
            source,
            {
                "schema_version": 1,
                "name": "Middle Drag Order",
                "node_types": {
                    "transform": list(initial),
                    "joint": ["visibility"],
                },
            },
        )
        registry.create_group(self.output / "Order Drag Group.json")
        registry.create_preset(self.output / "Order Drag Preset.json")
        registry.add_paths((source,))
        registry.save()
        widget.controller.set_mode("custom_filter_setup")
        panel.set_target(str(source))
        panel.tool_box.setCurrentWidget(panel.order_page)

        # 独立したfloating配置で、上下ボタンが残りの高さへ均等に追従する
        previous_height = 0
        for height in (600, 800):
            cmds.workspaceControl(
                bd_channel_box.WORKSPACE_CONTROL_NAME,
                edit=True,
                floating=True,
                resizeWidth=640,
                resizeHeight=height,
            )
            self._flush_gui()
            remove, up, down = (
                panel.remove_button,
                panel.up_button,
                panel.down_button,
            )
            if (
                remove.size() != qt.QSize(20, 20)
                or up.width() != 20
                or down.width() != 20
                or min(up.height(), down.height()) < 20
                or abs(up.height() - down.height()) > 1
                or up.height() <= previous_height
                or not (
                    remove.mapToGlobal(qt.QPoint()).y()
                    < up.mapToGlobal(qt.QPoint()).y()
                    < down.mapToGlobal(qt.QPoint()).y()
                )
            ):
                raise AssertionError(
                    "除外・上・下の配置と均等な伸縮が不正です"
                )
            previous_height = up.height()
        self._capture("order-drag-buttons.png")
        self.steps.append("order_buttons_resize_equally_after_fixed_remove")
        order = panel.order_list
        viewport = order.viewport()
        original = source.read_bytes()
        cmds.flushUndo()

        # 左ドラッグは並べ替えず、保存済みの欠落pathも範囲選択する
        start = order.visualItemRect(order.item(0)).center()
        end = order.visualItemRect(order.item(3)).center()
        for kind, position in (
            (qt.QEvent.Type.MouseButtonPress, start),
            (qt.QEvent.Type.MouseMove, end),
            (qt.QEvent.Type.MouseButtonRelease, end),
        ):
            self._mouse(viewport, kind, position)
        self._flush_gui()
        selected = tuple(
            row for row in range(order.count()) if order.item(row).isSelected()
        )
        if selected != (0, 1, 2, 3):
            raise AssertionError("左ドラッグの連続選択が維持されません")
        if panel.draft is None or panel.draft.is_dirty:
            raise AssertionError("左ドラッグで下書きの順序が変わりました")

        # 離れた選択行を、元の順番のまとまりとして指定行間へ移す
        order.clearSelection()
        order.setCurrentRow(1)
        order.item(3).setSelected(True)
        start = order.visualItemRect(order.item(3)).center()
        end = qt.QPoint(start.x(), order.visualItemRect(order.item(5)).top())
        for kind, position in (
            (qt.QEvent.Type.MouseButtonPress, start),
            (qt.QEvent.Type.MouseMove, end),
        ):
            self._mouse(
                viewport,
                kind,
                position,
                mouse_button=qt.Qt.MouseButton.MiddleButton,
            )
        self._flush_gui()
        self._capture("order-drag-insertion-line.png")
        self._mouse(
            viewport,
            qt.QEvent.Type.MouseButtonRelease,
            end,
            mouse_button=qt.Qt.MouseButton.MiddleButton,
        )
        self._flush_gui()
        expected = (
            "visibility",
            "savedMissing",
            "mode",
            "weight",
            "enabled",
            *initial[5:],
        )
        selected_paths = tuple(
            order.item(row).data(qt.Qt.ItemDataRole.UserRole)
            for row in range(order.count())
            if order.item(row).isSelected()
        )
        if (
            panel.draft.paths("transform") != expected
            or selected_paths != ("weight", "enabled")
            or panel.draft.paths("joint") != ("visibility",)
            or source.read_bytes() != original
            or not cmds.undoInfo(query=True, undoQueueEmpty=True)
        ):
            raise AssertionError(
                "中ドラッグの下書き・選択・他型の保持が不正です"
            )
        self._capture("order-drag-after-drop.png")
        self.steps.append(
            "middle_drag_inserts_noncontiguous_paths_as_one_block"
        )

        # 破棄で元へ戻し、同じ操作を保存した後はJSONに新しい順序を残す
        panel.discard()
        self._flush_gui()
        if panel.draft is None or panel.draft.paths("transform") != initial:
            raise AssertionError("中ドラッグの未保存変更を破棄できません")
        order.clearSelection()
        order.setCurrentRow(1)
        order.item(3).setSelected(True)
        start = order.visualItemRect(order.item(3)).center()
        end = qt.QPoint(start.x(), order.visualItemRect(order.item(5)).top())
        for kind, position in (
            (qt.QEvent.Type.MouseButtonPress, start),
            (qt.QEvent.Type.MouseMove, end),
            (qt.QEvent.Type.MouseButtonRelease, end),
        ):
            self._mouse(
                viewport,
                kind,
                position,
                mouse_button=qt.Qt.MouseButton.MiddleButton,
            )
        if not panel.save():
            raise AssertionError("中ドラッグ後の順序を保存できません")
        if load_custom_filter(source).node_types["transform"] != expected:
            raise AssertionError(
                "表示順と保存されたincludeの順序が一致しません"
            )
        self.steps.append("middle_drag_save_and_discard_preserve_scene_undo")

        # 次のstageまでQt timerを進め、下端での自動スクロールを検証する
        order.verticalScrollBar().setValue(0)
        order.clearSelection()
        order.setCurrentRow(0)
        self._flush_gui()
        self._order_drag_scroll_paths = panel.draft.paths("transform")
        self.measurements["order_drag_scroll_before"] = (
            order.verticalScrollBar().value()
        )
        start = order.visualItemRect(order.item(0)).center()
        end = qt.QPoint(start.x(), viewport.height() - 2)
        for kind, position in (
            (qt.QEvent.Type.MouseButtonPress, start),
            (qt.QEvent.Type.MouseMove, end),
        ):
            self._mouse(
                viewport,
                kind,
                position,
                mouse_button=qt.Qt.MouseButton.MiddleButton,
            )

    def _inspect_order_drag_auto_scroll(self) -> None:
        """中ドラッグ中の自動スクロールとEsc取消を実際のevent loopで確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        panel = self._require_window().widget.setup_panel
        order = panel.order_list
        value = order.verticalScrollBar().value()
        self.measurements["order_drag_scroll_after"] = value
        if value <= self.measurements["order_drag_scroll_before"]:
            raise AssertionError("中ドラッグの下端で自動スクロールしません")
        self._capture("order-drag-auto-scroll.png")
        self._key(order, qt.Qt.Key.Key_Escape)
        self._mouse(
            order.viewport(),
            qt.QEvent.Type.MouseButtonRelease,
            qt.QPoint(
                order.viewport().width() // 2, order.viewport().height() - 2
            ),
            mouse_button=qt.Qt.MouseButton.MiddleButton,
        )
        self._flush_gui()
        if (
            panel.draft is None
            or panel.draft.is_dirty
            or panel.draft.paths("transform") != self._order_drag_scroll_paths
            or not cmds.undoInfo(query=True, undoQueueEmpty=True)
        ):
            raise AssertionError("Esc取消で順序またはMaya Undoが変わりました")
        self.steps.append("middle_drag_auto_scroll_and_escape_cancel")

    def _inspect_custom_filter_type_editor(self) -> None:
        """実画面で型の直接編集、検索位置、アイコン操作を確認して撮影する。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools.bd_channel_box.custom_filter_editor import (
            CustomFilterDraft,
            create_custom_filter,
        )

        widget = self._require_window().widget
        panel = widget.setup_panel
        registry = widget.custom_filter_registry
        saved_mode = widget.controller.mode
        saved_selection = tuple(cmds.ls(selection=True, long=True) or ())
        saved_target = panel.draft.path if panel.draft is not None else None
        saved_search = panel.search_edit.text()
        source = self.output / "Type Editor.json"
        path = create_custom_filter(source, "Type Editor")
        draft = CustomFilterDraft(path)
        draft.set_many_included(
            "transform",
            ("visibility", "translate.translateX", "rigMode"),
            True,
        )
        draft.ensure_node_type("joint")
        draft.save()
        registry.add_paths((path,))
        registry.save()

        try:
            # ノード未選択でも型を選び、標準候補と保存済みpathを編集する
            self._select_combo_item(widget.mode_combo, 2)
            panel.target_combo.setCurrentIndex(0)
            if not panel.manage_button.isEnabled():
                raise AssertionError(
                    "フィルター未選択時に管理ボタンが無効です"
                )
            panel.manage_button.click()
            self._flush_gui()
            manager = widget.custom_filter_dialog
            if (
                manager is None
                or not manager.isVisible()
                or panel.draft is not None
            ):
                raise AssertionError("未選択のまま管理画面を開けません")
            manager.hide()
            panel.set_target(path)
            cmds.select(clear=True)
            self._flush_gui()
            self._select_combo_item(
                panel.node_type_combo,
                panel.node_type_combo.findData("transform"),
            )
            panel.tool_box.setCurrentWidget(panel.candidate_page)
            if panel.order_list.count() != 3:
                raise AssertionError("ノードなしで型の定義を表示できません")
            panel.search_edit.setText("translate")
            self._flush_gui()
            if not self._custom_filter_radio(
                "translate.translateX", True
            ).isVisible():
                raise AssertionError("型の標準属性を検索できません")

            # 指定リソースの取得可否と、代替を含む表示用アイコンを別々に記録する
            resources: dict[str, bool] = {}
            for button, icon_name in (
                (panel.up_button, "nodeGrapherArrowUp.png"),
                (panel.down_button, "nodeGrapherArrowDown.png"),
                (panel.remove_button, "RS_delete.png"),
            ):
                resources[icon_name] = (
                    not qt.QIcon(f":/{icon_name}").pixmap(16, 16).isNull()
                )
                if (
                    button.width() != 20
                    or button.height() < 20
                    or (
                        button is panel.remove_button and button.height() != 20
                    )
                ):
                    raise AssertionError(
                        "表示順ボタンの幅・最小高さが不正です"
                    )
                if button.icon().pixmap(16, 16).isNull():
                    raise AssertionError("表示順ボタンのアイコンが空です")
                if (
                    button.mapToGlobal(qt.QPoint()).x()
                    >= panel.order_list.mapToGlobal(qt.QPoint()).x()
                ):
                    raise AssertionError("表示順ボタンが一覧の左にありません")
            for button, combo, icon_name in (
                (panel.new_button, panel.target_combo, "fileNew.png"),
                (
                    panel.rename_button,
                    panel.target_combo,
                    "fileTextureEdit.png",
                ),
                (panel.preset_new_button, panel.preset_combo, "fileNew.png"),
                (
                    panel.preset_rename_button,
                    panel.preset_combo,
                    "fileTextureEdit.png",
                ),
                (
                    panel.clear_type_button,
                    panel.node_type_combo,
                    "RS_delete.png",
                ),
            ):
                resources[icon_name] = (
                    not qt.QIcon(f":/{icon_name}").pixmap(16, 16).isNull()
                )
                height = combo.height() if combo is panel.preset_combo else 20
                if (
                    button.size() != qt.QSize(20, height)
                    or button.icon().pixmap(button.iconSize()).isNull()
                ):
                    raise AssertionError(
                        "新規作成・名前変更・型削除アイコンが正しく表示されません"
                    )
                if (
                    button.mapToGlobal(qt.QPoint()).x()
                    <= combo.mapToGlobal(qt.QPoint()).x() + combo.width()
                ):
                    raise AssertionError(
                        "アイコンが対象ComboBoxの右隣にありません"
                    )
            self.diagnostics.append(
                {"custom_filter_icon_resources": resources}
            )
            toolbar = (
                panel.new_button,
                panel.rename_button,
            )
            global_toolbar = (
                panel.save_button,
                panel.discard_button,
                panel.manage_button,
            )
            for button, icon_name in (
                (panel.save_button, "fileSave.png"),
                (panel.discard_button, "redo_s.png"),
                (panel.manage_button, "QR_settings.png"),
            ):
                resources[icon_name] = (
                    not qt.QIcon(f":/{icon_name}").pixmap(16, 16).isNull()
                )
                if button.size() != qt.QSize(20, 20) or button.icon().isNull():
                    raise AssertionError("全体操作のアイコンが描画されません")
            if any(
                left.mapToGlobal(qt.QPoint()).x()
                >= right.mapToGlobal(qt.QPoint()).x()
                or left.mapToGlobal(qt.QPoint()).y()
                != right.mapToGlobal(qt.QPoint()).y()
                for buttons in (toolbar, global_toolbar)
                for left, right in zip(buttons, buttons[1:])
            ) or not (
                panel.preset_combo.mapToGlobal(qt.QPoint()).y()
                < panel.save_button.mapToGlobal(qt.QPoint()).y()
                < panel.target_combo.mapToGlobal(qt.QPoint()).y()
            ):
                raise AssertionError(
                    "フィルター操作アイコンの順序・行が不正です"
                )
            background = panel.palette().color(qt.QPalette.ColorRole.Window)
            if (
                panel.manage_button.mapTo(
                    panel.global_controls,
                    qt.QPoint(panel.manage_button.width(), 0),
                ).x()
                != panel.global_controls.width()
            ):
                raise AssertionError(
                    "全体操作のアイコンが右端に揃っていません"
                )
            for surface in (
                panel.tool_box,
                panel.order_page,
                panel.candidate_page,
                panel.candidate_scroll.viewport(),
                panel.candidate_container,
            ):
                if (
                    surface.palette().color(surface.backgroundRole())
                    != background
                ):
                    raise AssertionError(
                        "QToolBoxの背景色が周囲と一致しません"
                    )
            if not resources["QR_settings.png"]:
                raise AssertionError(
                    "管理ボタンの指定アイコンを取得できません"
                )
            search_y = panel.search_edit.mapToGlobal(qt.QPoint()).y()
            if not (
                panel.candidate_page.mapToGlobal(qt.QPoint()).y()
                <= search_y
                < panel.candidate_scroll.mapToGlobal(qt.QPoint()).y()
            ):
                raise AssertionError("属性検索が候補一覧の直上にありません")
            self._capture("60-custom-filter-toolbox-candidates.png")
            panel.tool_box.setCurrentWidget(panel.order_page)
            panel.order_list.setCurrentRow(1)
            panel.up_button.click()
            self._flush_gui()
            if (
                panel.draft is None
                or panel.draft.paths("transform")[0] != "translate.translateX"
            ):
                raise AssertionError("型の表示順をアイコンで変更できません")
            self._capture("54-custom-filter-type-editor.png")
            panel.save_button.click()

            # 改名ダイアログからの変更を下書きに保ち、破棄と保存を確認する
            saved_name_content = source.read_bytes()
            occupied_source = self.output / "Type Editor Occupied.json"
            create_custom_filter(occupied_source, "Occupied")
            occupied_content = occupied_source.read_bytes()

            def accept_rename() -> None:
                """現在名を表示した改名ダイアログを新しい表示名で確定する。"""
                dialog = cast(
                    Callable[[], qt.QWidget | None],
                    getattr(qt.QApplication, "activeModalWidget"),
                )()
                if not isinstance(dialog, qt.QDialog):
                    raise AssertionError("名前変更ダイアログが開きません")
                field = dialog.findChild(
                    qt.QLineEdit, "renameCustomFilterName"
                )
                if (
                    not isinstance(field, qt.QLineEdit)
                    or field.text() != "Type Editor"
                ):
                    raise AssertionError(
                        "現在のフィルター名が初期表示されません"
                    )
                buttons = dialog.findChild(qt.QDialogButtonBox)
                message = dialog.findChild(
                    qt.QLabel, "renameCustomFilterError"
                )
                if not isinstance(
                    buttons, qt.QDialogButtonBox
                ) or not isinstance(message, qt.QLabel):
                    raise AssertionError("改名の入力検証UIがありません")
                ok = buttons.button(qt.QDialogButtonBox.StandardButton.Ok)
                field.setText("Type Editor Occupied")
                if (
                    ok is None
                    or ok.isEnabled()
                    or "同名ファイルが存在します" not in message.text()
                ):
                    raise AssertionError("同名ファイルへの改名を確定できます")
                image_path = (
                    self.output / "61-custom-filter-rename-collision.png"
                )
                if not dialog.grab().save(str(image_path)):
                    raise RuntimeError("改名の衝突表示を撮影できません")
                if str(image_path) not in self.screenshots:
                    self.screenshots.append(str(image_path))
                field.setText("Type Editor Renamed")
                if not ok.isEnabled() or message.text():
                    raise AssertionError(
                        "衝突を解消しても改名を確定できません"
                    )
                dialog.accept()

            single_shot = cast(
                Callable[[int, Callable[[], None]], None],
                getattr(qt.QTimer, "singleShot"),
            )
            single_shot(0, accept_rename)
            panel.rename_button.click()
            self._flush_gui()
            if (
                panel.target_combo.currentText() != "Type Editor Renamed *"
                or source.read_bytes() != saved_name_content
            ):
                raise AssertionError("改名が下書きに限定されていません")
            self._capture("56-custom-filter-rename-draft.png")

            # 管理アイコンとメニューは同じWindowを使い、編集中の内容を保持する
            current_draft = panel.draft
            panel.manage_button.click()
            self._flush_gui()
            manager = widget.custom_filter_dialog
            if manager is None or not manager.isVisible():
                raise AssertionError(
                    "設定画面のアイコンから管理画面が開きません"
                )
            widget.manage_custom_filters_action.trigger()
            self._flush_gui()
            if (
                widget.custom_filter_dialog is not manager
                or panel.draft is not current_draft
                or not panel.save_button.isEnabled()
                or panel.target_combo.currentText() != "Type Editor Renamed *"
                or source.read_bytes() != saved_name_content
            ):
                raise AssertionError(
                    "管理画面を開いた際に重複か未保存内容の変更が起きました"
                )
            manager.hide()
            self.steps.append("open_custom_filter_manager_from_setup_icon")
            panel.discard_button.click()
            if panel.target_combo.currentText() != "Type Editor":
                raise AssertionError("表示名を破棄できません")
            single_shot(0, accept_rename)
            panel.rename_button.click()
            panel.save_button.click()
            renamed_source = self.output / "Type Editor Renamed.json"
            if (
                source.exists()
                or "name"
                in json.loads(renamed_source.read_text(encoding="utf-8"))
                or panel.save_button.isEnabled()
                or occupied_source.read_bytes() != occupied_content
            ):
                raise AssertionError("名前変更を保存できません")
            if panel.draft is None:
                raise AssertionError("保存後の編集対象が失われました")
            path = panel.draft.path
            source = renamed_source
            self.steps.append("rename_custom_filter_draft_discard_and_save")
            # 型削除は下書きだけに反映し、JSONの空配列と他型を保つ
            saved_content = source.read_bytes()
            panel.clear_type_button.click()
            self._flush_gui()
            if (
                panel.node_type_combo.currentIndex() != 0
                or panel.clear_type_button.isEnabled()
            ):
                raise AssertionError("型削除後に選択ノードへ戻りません")
            if (
                panel.draft is None
                or panel.draft.has_node_type("transform")
                or not panel.draft.has_node_type("joint")
            ):
                raise AssertionError("型の削除が別型にも影響しました")
            if source.read_bytes() != saved_content:
                raise AssertionError("型削除だけでJSONへ保存されました")
            panel.discard()
            self._select_combo_item(
                panel.node_type_combo,
                panel.node_type_combo.findData("transform"),
            )
            cmds.select(self.nodes[0], replace=True)
            self._flush_gui()
            if panel.node_type_combo.currentData() != "transform":
                raise AssertionError("選択変更で固定した型が切り替わりました")
            widget.manage_custom_filters_action.trigger()
            self._flush_gui()
            manager = widget.custom_filter_dialog
            if manager is None or not manager.duplicate_button.isEnabled():
                raise AssertionError("管理画面で複製を選べません")
            image_path = self.output / "55-custom-filter-manager-duplicate.png"
            if not manager.grab().save(str(image_path)):
                raise RuntimeError("複製ボタンのある管理画面を撮影できません")
            self.screenshots.append(str(image_path))
            manager.hide()
            self.steps.append(
                "edit_custom_filter_type_without_nodes_and_inspect_icons"
            )

        finally:
            # 後続の基準ノード検証へ、元の登録と選択追従を戻す
            panel.discard()
            panel.node_type_combo.setCurrentIndex(0)
            if saved_target is not None:
                panel.set_target(saved_target)
            registry.remove(path)
            registry.save()
            panel.search_edit.setText(saved_search)
            cmds.select(*saved_selection, replace=True)
            self._select_combo_item(
                widget.mode_combo, widget.mode_combo.findData(saved_mode)
            )

    def _inspect_custom_filter_export(self) -> None:
        """右端配置、Maya標準のアドレス操作、保存確認と移設後の参照を検証する。"""
        import shutil

        from bd_util.ui import qt
        from bd_tools.bd_channel_box import config
        from bd_tools.bd_channel_box.custom_filter_dialogs import (
            CustomFilterExportCompleteDialog,
        )
        from bd_tools.bd_channel_box.custom_filter_presets import (
            read_preset_document,
        )
        from bd_tools.bd_channel_box.custom_filters import (
            load_custom_filter,
            normalize_filter_path,
        )

        widget = self._require_window().widget
        panel = widget.setup_panel
        registry = widget.custom_filter_registry
        if not panel.save():
            raise AssertionError("出力検証前の保存に失敗しました")
        widget.manage_custom_filters_action.trigger()
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("出力する管理画面を開けません")
        manager.resize(900, 800)
        self._flush_gui()
        buttons = (
            manager.group_export_button,
            manager.preset_export_button,
            manager.export_button,
        )
        right_edges = tuple(
            button.mapTo(manager, qt.QPoint(button.width(), 0)).x()
            for button in buttons
        )
        if max(right_edges) - min(right_edges) > 2:
            raise AssertionError("出力ボタンの右端が揃っていません")
        for button, previous in zip(
            buttons,
            (
                manager.group_move_down_button,
                manager.preset_move_down_button,
                manager.move_down_button,
            ),
            strict=True,
        ):
            if (
                button.mapTo(manager, qt.QPoint()).x()
                - previous.mapTo(manager, qt.QPoint(previous.width(), 0)).x()
                < 100
            ):
                raise AssertionError(
                    "既存操作と出力の間に伸縮余白がありません"
                )
            if button.icon().pixmap(16, 16).isNull():
                raise AssertionError("出力アイコンを読み込めません")
        image_path = self.output / "65-export-manager.png"
        if not manager.grab().save(str(image_path)):
            raise RuntimeError("出力ボタンの配置を撮影できません")
        self.screenshots.append(str(image_path))
        self.steps.append("export_buttons_align_at_toolbar_right_edges")

        destination = self.output / "ExportDestination"
        destination.mkdir()
        navigation = self.output / "パス入力 テスト"
        child_directory = navigation / "子フォルダー"
        child_directory.mkdir(parents=True)
        clipboard = qt.QApplication.clipboard()
        saved_clipboard = qt.QtCore.QMimeData()
        original_mime = clipboard.mimeData()
        if original_mime is not None:
            for mime_type in original_mime.formats():
                saved_clipboard.setData(
                    mime_type, original_mime.data(mime_type)
                )
        cursor = qt.QCursor.pos()
        screen = qt.QtGui.QGuiApplication.screens()[-1]
        available = screen.availableGeometry()
        anchor = available.bottomRight() - qt.QPoint(3, 3)

        def select_rows(tree: qt.QTreeWidget, count: int) -> None:
            """先頭行を現在行にして、出力する行だけを選択する。"""
            if tree.topLevelItemCount() < count:
                raise AssertionError("出力検証の行が不足しています")
            tree.setCurrentItem(
                tree.topLevelItem(0),
                0,
                qt.QItemSelectionModel.SelectionFlag.ClearAndSelect
                | qt.QItemSelectionModel.SelectionFlag.Rows,
            )
            for index in range(1, count):
                tree.topLevelItem(index).setSelected(True)

        def inspect_path_menu(
            target: qt.QWidget, point: qt.QPoint, expected: str, key: str
        ) -> None:
            """実際のパスメニューを撮影し、標準項目と全文コピーを検証する。"""
            failures: list[str] = []
            seen = [False]
            timer = qt.QTimer(target)
            timer.setSingleShot(True)

            def operate() -> None:
                """開いたメニューを確認し、失敗した場合も待機を解除する。"""
                popup = qt.QApplication.activePopupWidget()
                if not isinstance(popup, qt.QMenu):
                    failures.append("パスメニューが開いていません")
                    return
                try:
                    actions = popup.actions()
                    if [a.text() for a in actions[-3:]] != [
                        "パス",
                        "エクスプローラで開く",
                        "パスをコピーする",
                    ]:
                        failures.append("パスメニューの項目が違います")
                    if not actions[-2].isEnabled():
                        failures.append("存在するパスのExplorer操作が無効です")
                    if isinstance(target, qt.QLineEdit) and len(actions) <= 3:
                        failures.append("標準のコピー項目が失われています")
                    shot = self.output / f"66-path-menu-{key}.png"
                    popup.grab().save(str(shot))
                    self.screenshots.append(str(shot))
                    actions[-1].trigger()
                    if normalize_filter_path(
                        clipboard.text()
                    ) != normalize_filter_path(expected):
                        failures.append("表示パスの全文をコピーできません")
                    seen[0] = True
                except Exception as error:
                    failures.append(str(error))
                finally:
                    popup.close()

            timer.timeout.connect(operate)
            timer.start(50)
            try:
                event = qt.QtGui.QContextMenuEvent(
                    qt.QtGui.QContextMenuEvent.Reason.Mouse,
                    point,
                    target.mapToGlobal(point),
                )
                qt.QApplication.sendEvent(target, event)
            finally:
                timer.stop()
                timer.deleteLater()
            if failures or not seen[0]:
                raise AssertionError(
                    "／".join(failures) or "パスメニューを確認できません"
                )

        def export(button: qt.QToolButton, key: str, cancel: bool) -> None:
            """実ダイアログを自動操作し、出力または保存確認の取消を完了する。"""
            failures: list[str] = []
            chosen = [False]
            confirmed = [False]
            captured = [False]
            address_stage = [0]
            address_focused = [False]
            address_entered = [False]
            address_waits = [0]
            address_enters = [1]
            timer = qt.QTimer(widget)
            safety = qt.QTimer(widget)
            safety.setSingleShot(True)

            def inspect() -> None:
                """保存確認・フォルダー選択・完了通知を種類ごとに操作する。"""
                modal = qt.QApplication.activeModalWidget()
                if isinstance(modal, qt.QFileDialog):
                    if cancel:
                        failures.append("取消後に保存先選択が開きました")
                        modal.reject()
                        return
                    if not available.contains(modal.frameGeometry()):
                        failures.append("フォルダー選択が画面外へ出ています")
                    if modal.metaObject().className() != "QmayaFileDialog":
                        failures.append("Maya標準画面を開いていません")
                    frame = modal.frameGeometry().size()
                    expected_size = qt.QSize(
                        min(
                            config.PATH_DIALOG_WIDTH,
                            available.width()
                            - max(0, frame.width() - modal.width()),
                        ),
                        min(
                            config.PATH_DIALOG_HEIGHT,
                            available.height()
                            - max(0, frame.height() - modal.height()),
                        ),
                    )
                    if modal.size() != expected_size:
                        failures.append(
                            f"初期サイズが設定値と違います: {modal.size()}"
                        )
                    if not captured[0]:
                        shot = self.output / f"65-export-directory-{key}.png"
                        if not modal.grab().save(str(shot)):
                            failures.append("フォルダー選択を撮影できません")
                        self.screenshots.append(str(shot))
                        captured[0] = True
                    # 一度だけ上部欄への貼付・移動・コピーと、一覧からの移動を検証する
                    if key == "group" and address_stage[0] < 4:
                        combos = [
                            c
                            for c in modal.findChildren(qt.QComboBox)
                            if c.objectName() == "lookInCombo"
                        ]
                        if not combos or not combos[0].isEditable():
                            failures.append("上部のパス欄が編集できません")
                            modal.reject()
                            return
                        address = combos[0].lineEdit()
                        if address is None:
                            failures.append("上部のパス入力欄を取得できません")
                            modal.reject()
                            return
                        if address_stage[0] == 0:
                            if not address_focused[0]:
                                modal.raise_()
                                modal.activateWindow()
                                self._activate_native_window(modal)
                                address.setFocus(
                                    qt.Qt.FocusReason.MouseFocusReason
                                )
                                for event_type in (
                                    qt.QEvent.Type.MouseButtonPress,
                                    qt.QEvent.Type.MouseButtonRelease,
                                ):
                                    self._mouse(
                                        address,
                                        event_type,
                                        address.rect().center(),
                                    )
                                address_focused[0] = True
                                return
                            address.setFocus(
                                qt.Qt.FocusReason.MouseFocusReason
                            )
                            clipboard.setText(str(navigation))
                            address.selectAll()
                            self._key(
                                combos[0],
                                qt.Qt.Key.Key_V,
                                modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                                text="v",
                            )
                            self.diagnostics.append(
                                {
                                    "address_pasted": address.text(),
                                    "address_expected": str(navigation),
                                    "address_focused": address.hasFocus(),
                                }
                            )
                            address_stage[0] = 1
                            return
                        current = normalize_filter_path(
                            modal.directory().absolutePath()
                        )
                        if address_stage[0] == 1:
                            if not address_entered[0]:
                                # パス補完の非同期更新が終わってからEnterを送る
                                address_waits[0] += 1
                                if address_waits[0] < 5:
                                    return
                                address_entered[0] = True
                                address_waits[0] = 0
                                self._native_return(address)
                                return
                            if current != normalize_filter_path(navigation):
                                address_waits[0] += 1
                                if address_waits[0] < 3:
                                    return
                                if address_enters[0] < 2:
                                    # 補完候補の確定が先行した場合は、次のEnterで移動する
                                    address_enters[0] += 1
                                    address_waits[0] = 0
                                    self._native_return(address)
                                    return
                                if address_waits[0] < 10:
                                    return
                                failures.append(
                                    "Enterで入力したフォルダーへ移動できません: "
                                    f"current={current}, input={address.text()}"
                                )
                                modal.reject()
                                return
                            address.selectAll()
                            address.copy()
                            address_stage[0] = 2
                            return
                        if address_stage[0] == 2:
                            if (
                                normalize_filter_path(clipboard.text())
                                != current
                            ):
                                failures.append(
                                    "現在のフルパスをコピーできません"
                                )
                                modal.reject()
                                return
                            tree = next(
                                (
                                    t
                                    for t in modal.findChildren(qt.QTreeView)
                                    if t.objectName() == "treeView"
                                ),
                                None,
                            )
                            if tree is None:
                                failures.append(
                                    "Maya標準のフォルダー一覧がありません"
                                )
                                modal.reject()
                                return
                            model = tree.model()
                            root = tree.rootIndex()
                            index = next(
                                (
                                    model.index(row, 0, root)
                                    for row in range(model.rowCount(root))
                                    if model.index(row, 0, root).data()
                                    == child_directory.name
                                ),
                                None,
                            )
                            if index is None:
                                failures.append(
                                    "移動先の子フォルダーが一覧にありません"
                                )
                                modal.reject()
                                return
                            point = tree.visualRect(index).center()
                            for event_type in (
                                qt.QEvent.Type.MouseButtonPress,
                                qt.QEvent.Type.MouseButtonRelease,
                                qt.QEvent.Type.MouseButtonDblClick,
                                qt.QEvent.Type.MouseButtonRelease,
                            ):
                                self._mouse(tree.viewport(), event_type, point)
                            address_stage[0] = 3
                            return
                        if current != normalize_filter_path(
                            child_directory
                        ) or (
                            normalize_filter_path(address.text()) != current
                        ):
                            failures.append(
                                "一覧からの移動で上部パスが更新されません"
                            )
                            modal.reject()
                            return
                        shot = self.output / "65-maya-directory-address.png"
                        modal.grab().save(str(shot))
                        self.screenshots.append(str(shot))
                        self.steps.append(
                            "maya_directory_address_paste_enter_copy_and_navigation"
                        )
                        address_stage[0] = 4
                    chosen[0] = True
                    modal.setDirectory(str(destination))
                    modal.accept()
                elif isinstance(modal, CustomFilterExportCompleteDialog):
                    if not available.contains(modal.frameGeometry()):
                        failures.append("完了画面が画面外へ出ています")
                    if not modal.path_edit.isReadOnly():
                        failures.append("出力パスが編集可能になっています")
                    modal.path_edit.selectAll()
                    self._key(
                        modal.path_edit,
                        qt.Qt.Key.Key_C,
                        modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                    )
                    if clipboard.text() != modal.path_edit.text():
                        failures.append(
                            "完了画面の出力パスをCtrl+Cでコピーできません"
                        )
                    inspect_path_menu(
                        modal.path_edit,
                        modal.path_edit.rect().center(),
                        modal.path_edit.text(),
                        f"complete-{key}",
                    )
                    shot = self.output / f"66-export-complete-{key}.png"
                    modal.grab().save(str(shot))
                    self.screenshots.append(str(shot))
                    modal.accept()
                elif isinstance(modal, qt.QMessageBox):
                    save = modal.button(qt.QMessageBox.StandardButton.Save)
                    if save is not None:
                        confirmed[0] = True
                        if save.text() != "保存してエクスポート":
                            failures.append("保存確認の文言が違います")
                        shot = self.output / f"65-export-confirm-{key}.png"
                        if not modal.grab().save(str(shot)):
                            failures.append("保存確認を撮影できません")
                        self.screenshots.append(str(shot))
                        choice = modal.button(
                            qt.QMessageBox.StandardButton.Cancel
                            if cancel
                            else qt.QMessageBox.StandardButton.Save
                        )
                        if choice is not None:
                            choice.click()
                    else:
                        if modal.icon() == qt.QMessageBox.Icon.Warning:
                            failures.append(modal.text())
                        modal.accept()

            def timeout() -> None:
                """想定外の対話画面も閉じ、停止を検証失敗として記録する。"""
                failures.append("出力の自動操作が時間内に完了しません")
                modal = qt.QApplication.activeModalWidget()
                if isinstance(modal, qt.QDialog):
                    modal.reject()

            timer.timeout.connect(inspect)
            safety.timeout.connect(timeout)
            self._mouse(
                widget,
                qt.QEvent.Type.MouseButtonRelease,
                widget.mapFromGlobal(anchor),
            )
            qt.QCursor.setPos(anchor)
            timer.start(100)
            safety.start(10000)
            try:
                button.click()
                if failures:
                    raise AssertionError("／".join(failures))
                if cancel and not confirmed[0]:
                    raise AssertionError("未保存の確認が開きません")
                if not cancel and not chosen[0]:
                    raise AssertionError("保存先選択が開きません")
                if key == "group" and address_stage[0] != 4:
                    raise AssertionError(
                        f"上部パス欄の検証が未完了です: {address_stage[0]}"
                    )
            finally:
                timer.stop()
                safety.stop()
                timer.deleteLater()
                safety.deleteLater()

        try:
            for tree, key in (
                (manager.group_tree_widget, "group"),
                (manager.preset_tree_widget, "preset"),
                (manager.tree_widget, "filter"),
            ):
                select_rows(tree, min(2, tree.topLevelItemCount()))
                item = tree.topLevelItem(0)
                before = (
                    tree.currentItem(),
                    tree.selectedItems(),
                    manager.registry.active_group,
                    manager.registry.active_preset,
                    manager.registry.is_dirty,
                )
                inspect_path_menu(
                    tree.viewport(),
                    tree.visualItemRect(item).center(),
                    item.text(1),
                    key,
                )
                after = (
                    tree.currentItem(),
                    tree.selectedItems(),
                    manager.registry.active_group,
                    manager.registry.active_preset,
                    manager.registry.is_dirty,
                )
                if before != after:
                    raise AssertionError(
                        "パス操作で選択または編集状態が変わりました"
                    )
            self.steps.append(
                "path_menus_preserve_selection_and_copy_full_paths"
            )
            select_rows(manager.group_tree_widget, 1)
            export(manager.group_export_button, "group", False)
            select_rows(manager.preset_tree_widget, 1)
            export(manager.preset_export_button, "preset", False)
            select_rows(manager.tree_widget, 2)
            if not manager.export_button.isEnabled():
                raise AssertionError("フィルターの複数出力が無効です")
            export(manager.export_button, "filters", False)
            if len(tuple(destination.glob("export_custom_filter*"))) != 3:
                raise AssertionError("3種類の出力を作成できません")

            # 未保存の取消では内容を残し、保存を選んだ場合だけ一式を追加する
            entry = registry.entries[0]
            registry.set_enabled(entry.path, not entry.enabled)
            export(manager.export_button, "cancel", True)
            if not panel.is_dirty or len(tuple(destination.iterdir())) != 3:
                raise AssertionError(
                    "取消で変更が消えたか出力が作成されました"
                )
            export(manager.export_button, "save", False)
            if panel.is_dirty or len(tuple(destination.iterdir())) != 4:
                raise AssertionError("保存後の出力を作成できません")

            # 移設先の参照がすべて一式の中を指すことを再読込して確認する
            relocated = self.output / "RelocatedExports"
            shutil.copytree(destination, relocated)
            for root in relocated.iterdir():
                normalized_root = Path(normalize_filter_path(root))
                for kind, key in (
                    ("preset_group", "presets"),
                    ("preset", "filters"),
                ):
                    for source in (root / kind).glob("*.json"):
                        document = read_preset_document(source, kind)
                        if document.error is not None or any(
                            not Path(ref.path).is_relative_to(normalized_root)
                            for ref in document.references
                        ):
                            raise AssertionError(f"{key}の参照が出力外です")
                for source in (root / "filter").glob("*.json"):
                    load_custom_filter(source)
            self.steps.append("export_all_kinds_save_cancel_and_relocate")
        finally:
            manager.hide()
            qt.QCursor.setPos(cursor)
            clipboard.setMimeData(saved_clipboard)

    def _inspect_custom_filter_modal_placement(self) -> None:
        """確認・通知・入力・追加を各モニターの端で開き、外枠と起点を確認する。"""
        from bd_util.ui import qt
        from bd_tools.bd_channel_box.custom_filter_dialogs import (
            create_registered_filter,
        )

        widget = self._require_window().widget
        panel = widget.setup_panel
        registry = widget.custom_filter_registry
        saved_mode = widget.controller.mode
        saved_target = panel.draft.path if panel.draft is not None else None
        saved_cursor = qt.QCursor.pos()
        widget.controller.set_mode("custom_filter_setup")
        registry.save()
        if panel.draft is None:
            target = next(
                entry.path
                for entry in registry.entries
                if entry.definition is not None
            )
            panel.set_target(target)
        # 操作方法もマウスへ切り替え、直前のキー操作の起点を引き継がない
        for event_type in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(
                panel.manage_button,
                event_type,
                panel.manage_button.rect().center(),
            )
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("配置検証の管理画面を開けません")
        manager.hide()
        failures: list[str] = []
        checked: list[str] = []

        def confirm_unsaved() -> None:
            """下書きだけを変更して実際の確認を開き、取消後に元へ戻す。"""
            if panel.draft is None:
                raise AssertionError("未保存確認の編集対象がありません")
            panel.draft.set_name(panel.draft.name + " Popup QA")
            try:
                panel.confirm_leave()
            finally:
                panel.discard()

        def warn_missing_source() -> None:
            """存在しない複製元を指定し、実際のエラー通知を開く。"""
            create_registered_filter(
                widget,
                registry,
                source=str(self.output / "missing-popup-source.json"),
                position=widget._dialog_anchor.position(),
            )

        operations: tuple[tuple[str, Callable[[], object], bool], ...] = (
            ("group-new", manager.group_new_button.click, True),
            ("group-duplicate", manager.group_duplicate_button.click, True),
            ("manager-preset-new", manager.preset_new_button.click, True),
            ("preset-duplicate", manager.preset_duplicate_button.click, True),
            ("preset-new", panel.preset_new_button.click, True),
            ("preset-rename", panel.preset_rename_button.click, False),
            ("filter-new", panel.new_button.click, True),
            ("filter-duplicate", manager.duplicate_button.click, True),
            ("filter-rename", panel.rename_button.click, False),
            ("group-add", manager.group_add_button.click, True),
            ("preset-add", manager.preset_add_button.click, True),
            ("filter-add", manager.add_button.click, True),
            ("group-move", manager.group_move_file_button.click, True),
            ("preset-move", manager.preset_move_file_button.click, True),
            ("filter-move", manager.move_file_button.click, True),
            ("unsaved", confirm_unsaved, False),
            ("error", warn_missing_source, False),
        )
        try:
            for screen_index, screen in enumerate(
                qt.QtGui.QGuiApplication.screens()[:1]
            ):
                available = screen.availableGeometry()
                for edge, anchor in (
                    ("top-left", available.topLeft() + qt.QPoint(3, 3)),
                    (
                        "bottom-right",
                        available.bottomRight() - qt.QPoint(3, 3),
                    ),
                ):
                    for key, operation, is_file in operations:

                        def inspect() -> None:
                            """表示と位置補正が終わった実ダイアログを撮影して閉じる。"""
                            modal = qt.QApplication.activeModalWidget()
                            if not isinstance(modal, qt.QDialog):
                                return
                            timer.stop()
                            try:
                                if not available.contains(
                                    modal.frameGeometry()
                                ):
                                    failures.append(
                                        f"{key}: 外枠が画面外です {modal.frameGeometry()}"
                                    )
                                frame = modal.frameGeometry()
                                expected = qt.QPoint(
                                    max(
                                        available.left(),
                                        min(
                                            anchor.x() - frame.width() // 2,
                                            available.right()
                                            - frame.width()
                                            + 1,
                                        ),
                                    ),
                                    max(
                                        available.top(),
                                        min(
                                            anchor.y() - frame.height() // 2,
                                            available.bottom()
                                            - frame.height()
                                            + 1,
                                        ),
                                    ),
                                )
                                if (
                                    frame.topLeft() - expected
                                ).manhattanLength() > 2:
                                    failures.append(
                                        f"{key}: 操作位置の基準が違います {frame}"
                                    )
                                if is_file:
                                    if not isinstance(modal, qt.QFileDialog):
                                        failures.append(
                                            f"{key}: Maya標準ファイル画面ではありません"
                                        )
                                    else:
                                        from bd_tools.bd_channel_box import (
                                            config,
                                        )

                                        expected_size = qt.QSize(
                                            min(
                                                config.PATH_DIALOG_WIDTH,
                                                available.width()
                                                - (
                                                    frame.width()
                                                    - modal.width()
                                                ),
                                            ),
                                            min(
                                                config.PATH_DIALOG_HEIGHT,
                                                available.height()
                                                - (
                                                    frame.height()
                                                    - modal.height()
                                                ),
                                            ),
                                        )
                                        if modal.size() != expected_size:
                                            failures.append(
                                                f"{key}: 共通の初期寸法が違います {modal.size()}"
                                            )
                                        if not any(
                                            combo.isEditable()
                                            for combo in modal.findChildren(
                                                qt.QComboBox
                                            )
                                        ):
                                            failures.append(
                                                f"{key}: 編集できるアドレス欄がありません"
                                            )
                                checked.append(key)
                                image_path = (
                                    self.output
                                    / f"64-dialog-{screen_index}-{edge}-{key}.png"
                                )
                                if not modal.grab().save(str(image_path)):
                                    failures.append(f"{key}: 撮影できません")
                                self.screenshots.append(str(image_path))
                            except Exception as error:
                                failures.append(f"{key}: {error}")
                            finally:
                                modal.reject()

                        # 直前の画面内のキー入力と分け、各操作のマウス解放を再現する
                        self._mouse(
                            widget,
                            qt.QEvent.Type.MouseButtonRelease,
                            widget.mapFromGlobal(anchor),
                        )
                        qt.QCursor.setPos(anchor)
                        timer = qt.QTimer(widget)
                        timer.setSingleShot(False)
                        timer.timeout.connect(inspect)
                        timer.start(150)
                        try:
                            operation()
                        finally:
                            timer.stop()
                            timer.deleteLater()
                        if failures:
                            raise AssertionError("／".join(failures))
            if len(checked) != (
                min(1, len(qt.QtGui.QGuiApplication.screens()))
                * 2
                * len(operations)
            ):
                raise AssertionError(
                    "対象のモーダル画面を検証しきれていません"
                )
            self.steps.append("custom_filter_modal_dialogs_fit_click_screen")
        finally:
            manager.hide()
            qt.QCursor.setPos(saved_cursor)
            if saved_target is not None:
                panel.set_target(saved_target)
            else:
                panel.target_combo.setCurrentIndex(0)
            widget.controller.set_mode(saved_mode)

    def _inspect_custom_filter_file_operations(self) -> None:
        """一時JSONだけで3一覧のアイコン・複数移動・削除確認と参照更新を実行する。"""
        from bd_util.ui import qt
        from bd_tools.bd_channel_box.custom_filter_editor import (
            create_custom_filter,
        )
        from bd_tools.bd_channel_box.custom_filter_presets import (
            FilterReference,
            create_preset_document,
            read_preset_document,
        )
        from bd_tools.bd_channel_box.custom_filters import (
            normalize_filter_path,
        )

        widget = self._require_window().widget
        registry = widget.custom_filter_registry
        panel = widget.setup_panel
        if not panel.save():
            raise AssertionError("実ファイル操作前の保存に失敗しました")
        root = self.output / "FileOperations"
        root.mkdir()
        paths = {
            key: root / f"{key}.json"
            for key in ("g1", "g2", "p1", "p2", "f1", "f2")
        }
        for key in ("f1", "f2"):
            create_custom_filter(paths[key], key)
        for key in ("p1", "p2"):
            create_preset_document(
                paths[key],
                "preset",
                tuple(
                    FilterReference(
                        normalize_filter_path(paths[item]), item != "f1"
                    )
                    for item in ("f1", "f2")
                ),
            )
        for key in ("g1", "g2"):
            create_preset_document(
                paths[key],
                "preset_group",
                tuple(
                    FilterReference(normalize_filter_path(paths[item]))
                    for item in ("p1", "p2")
                ),
            )
        registry.add_group_paths((paths["g1"], paths["g2"]))
        registry.select_group(str(paths["g1"]))
        registry.select_preset(str(paths["p1"]))
        registry.save()
        widget.manage_custom_filters_action.trigger()
        manager = widget.custom_filter_dialog
        if manager is None:
            raise AssertionError("実ファイル操作の管理画面がありません")
        manager.resize(1000, 800)
        self._flush_gui()
        failures: list[str] = []

        def select_rows(tree, selected) -> None:
            """現在の表示先を変えず、指定の一時JSONだけを操作対象にする。"""
            selected_ids = {normalize_filter_path(path) for path in selected}
            blocked = tree.blockSignals(True)
            try:
                for index in range(tree.topLevelItemCount()):
                    item = tree.topLevelItem(index)
                    item.setSelected(
                        item.data(0, qt.Qt.ItemDataRole.UserRole)
                        in selected_ids
                    )
            finally:
                tree.blockSignals(blocked)
            tree.itemSelectionChanged.emit()
            self._flush_gui()

        for prefix, tree, move, exclude, delete, rename, up, add in (
            (
                "f",
                manager.tree_widget,
                manager.move_file_button,
                manager.remove_button,
                manager.delete_file_button,
                manager.rename_button,
                manager.move_up_button,
                manager.add_button,
            ),
            (
                "p",
                manager.preset_tree_widget,
                manager.preset_move_file_button,
                manager.preset_remove_button,
                manager.preset_delete_file_button,
                manager.preset_rename_button,
                manager.preset_move_up_button,
                manager.preset_add_button,
            ),
            (
                "g",
                manager.group_tree_widget,
                manager.group_move_file_button,
                manager.group_remove_button,
                manager.group_delete_file_button,
                manager.group_rename_button,
                manager.group_move_up_button,
                manager.group_add_button,
            ),
        ):
            for button, resource in (
                (move, "selectByHierarchy.png"),
                (exclude, "UVTBRemove.png"),
                (delete, "RS_delete.png"),
                (add, "UVTBAdd.png"),
            ):
                expected = qt.QIcon(f":/{resource}").pixmap(16, 16)
                if (
                    expected.isNull()
                    or button.icon().pixmap(16, 16).toImage()
                    != expected.toImage()
                ):
                    raise AssertionError(
                        f"{prefix}: アイコンが違います {resource}"
                    )
            positions = [
                button.mapTo(manager, qt.QPoint()).x()
                for button in (rename, move, exclude, delete, up)
            ]
            if positions != sorted(set(positions)):
                raise AssertionError(
                    f"{prefix}: 実ファイル操作の並びが違います"
                )
            selected = (paths[f"{prefix}1"], paths[f"{prefix}2"])
            select_rows(tree, selected)
            destination = root / f"Moved_{prefix}"
            destination.mkdir()

            def choose_directory() -> None:
                """実際のMaya標準画面で移動先を選び、画面を確定する。"""
                modal = qt.QApplication.activeModalWidget()
                if not isinstance(modal, qt.QDialog):
                    return
                timer.stop()
                try:
                    if not isinstance(modal, qt.QFileDialog):
                        raise AssertionError("Mayaの移動先選択がありません")
                    modal.setDirectory(str(destination))
                    self.diagnostics.append(
                        {
                            "move_picker": prefix,
                            "directory": modal.directory().absolutePath(),
                            "selected": modal.selectedFiles(),
                        }
                    )
                    modal.accept()
                except Exception as error:
                    failures.append(str(error))
                    if isinstance(modal, qt.QDialog):
                        modal.reject()

            timer = qt.QTimer(manager)
            timer.setSingleShot(False)
            timer.timeout.connect(choose_directory)
            timer.start(200)
            try:
                move.click()
            finally:
                timer.stop()
                timer.deleteLater()
            self._flush_gui()
            if failures:
                raise AssertionError("／".join(failures))
            for key in (f"{prefix}1", f"{prefix}2"):
                old = paths[key]
                paths[key] = destination / old.name
                if old.exists() or not paths[key].is_file():
                    raise AssertionError(f"{key}: 実ファイルを移動できません")
            if len(tree.selectedItems()) != 2:
                raise AssertionError("移動後の複数選択が失われました")
            for target_count, accepted in ((2, False), (1, False), (1, True)):
                select_rows(
                    tree,
                    tuple(
                        paths[f"{prefix}{index}"]
                        for index in range(1, target_count + 1)
                    ),
                )

                def inspect_delete() -> None:
                    """対象別の参照元と全件削除ボタンを確認し、取消または削除を選ぶ。"""
                    modal = qt.QApplication.activeModalWidget()
                    try:
                        if (
                            not isinstance(modal, qt.QDialog)
                            or modal.objectName()
                            != "customFilterFileDeleteConfirm"
                        ):
                            raise AssertionError(
                                "実削除の確認画面がありません"
                            )
                        buttons = modal.findChild(qt.QDialogButtonBox)
                        if (
                            buttons is None
                            or not buttons.button(
                                qt.QDialogButtonBox.StandardButton.Cancel
                            ).isDefault()
                        ):
                            raise AssertionError(
                                "実削除の既定ボタンが取消ではありません"
                            )
                        if (
                            buttons.button(
                                qt.QDialogButtonBox.StandardButton.Ok
                            ).text()
                            != f"{target_count}件のファイルを削除"
                        ):
                            raise AssertionError(
                                "全件を削除する件数がボタンに表示されません"
                            )
                        combo = modal.findChild(
                            qt.QComboBox, "deleteFileCombo"
                        )
                        references = modal.findChild(
                            qt.QListWidget, "deleteReferenceList"
                        )
                        label = modal.findChild(
                            qt.QLabel, "deleteReferenceLabel"
                        )
                        if any(
                            item is None for item in (combo, references, label)
                        ):
                            raise AssertionError(
                                "削除対象と対象別の参照元を確認する部品がありません"
                            )
                        if combo.count() != target_count or combo.isEditable():
                            raise AssertionError(
                                "削除対象の確認リストが違います"
                            )
                        expected_prefix = "p" if prefix == "f" else "g"
                        expected_sources = (
                            set()
                            if prefix == "g"
                            else {
                                normalize_filter_path(
                                    paths[f"{expected_prefix}{index}"]
                                )
                                for index in (1, 2)
                            }
                        )
                        for index in range(combo.count()):
                            combo.setCurrentIndex(index)
                            if (
                                combo.currentText()
                                != str(paths[f"{prefix}{index + 1}"].resolve())
                                or combo.toolTip() != combo.currentText()
                            ):
                                raise AssertionError(
                                    "確認対象のフルパスが違います"
                                )
                            actual_sources = {
                                normalize_filter_path(
                                    references.item(row).text()
                                )
                                for row in range(references.count())
                            }
                            if (
                                actual_sources != expected_sources
                                or label.text()
                                != f"更新する参照元ファイル（{len(expected_sources)}件）"
                            ):
                                raise AssertionError(
                                    "確認対象の参照元または件数が違います"
                                )
                            if not references.isVisible():
                                raise AssertionError(
                                    "参照元の一覧が表示されていません"
                                )
                        if not accepted:
                            image_path = (
                                self.output
                                / f"66-delete-{prefix}-confirm-{target_count}.png"
                            )
                            if not modal.grab().save(str(image_path)):
                                raise AssertionError(
                                    "削除確認を撮影できません"
                                )
                            self.screenshots.append(str(image_path))
                        modal.accept() if accepted else modal.reject()
                    except Exception as error:
                        failures.append(str(error))
                        if isinstance(modal, qt.QDialog):
                            modal.reject()

                timer = qt.QTimer(manager)
                timer.setSingleShot(True)
                timer.timeout.connect(inspect_delete)
                timer.start(150)
                try:
                    delete.click()
                finally:
                    timer.stop()
                    timer.deleteLater()
                if failures or paths[f"{prefix}1"].exists() == accepted:
                    raise AssertionError(
                        "／".join(failures) or "実削除・取消の結果が違います"
                    )
            self.steps.append(
                f"bulk_move_and_delete_{prefix}_files_with_confirmation"
            )
        if read_preset_document(paths["g2"], "preset_group").references != (
            FilterReference(normalize_filter_path(paths["p2"])),
        ):
            raise AssertionError("全グループのプリセット参照を更新できません")
        if read_preset_document(paths["p2"], "preset").references != (
            FilterReference(normalize_filter_path(paths["f2"])),
        ):
            raise AssertionError(
                "全プリセットのフィルター参照を更新できません"
            )
        self.steps.append(
            "file_operations_preserve_children_and_update_all_known_parents"
        )
        manager.hide()

    def _inspect_custom_filter_overwrite_placement(self) -> None:
        """Qt内部の上書き確認を各モニターの両端で開き、実際の外枠を確認する。"""
        from bd_tools._shared.window_position import (
            centered_position_within_screen,
        )
        from bd_util.ui import get_save_file_name_near, qt

        widget = self._require_window().widget
        saved_cursor = qt.QPoint(qt.QCursor.pos())
        path = self.output / "overwrite-placement-existing.json"
        if not path.exists():
            _write_json(path, {"overwrite_placement_qa": True})
        original = path.read_bytes()
        failures: list[str] = []
        checked: list[str] = []
        screens = qt.QtGui.QGuiApplication.screens()
        try:
            # 標準上書き確認を本当に開き、保存先選択の親画面とは独立に配置を調べる
            for screen_index, screen in enumerate(screens):
                available = screen.availableGeometry()
                for edge, anchor in (
                    ("top-left", available.topLeft() + qt.QPoint(3, 3)),
                    (
                        "bottom-right",
                        available.bottomRight() - qt.QPoint(3, 3),
                    ),
                ):
                    key = f"overwrite-{screen_index}-{edge}"
                    file_dialogs: list[qt.QFileDialog] = []
                    owner = qt.QObject(widget)

                    def reject_file() -> None:
                        """確認の終了後、次のevent turnで保存先選択も取り消す。"""
                        for dialog in widget.findChildren(qt.QFileDialog):
                            if (
                                qt.isValid(dialog)
                                and dialog.parentWidget() is widget
                                and dialog.isVisible()
                            ):
                                dialog.reject()

                    def inspect_message() -> None:
                        """遅延補正後の外枠と起点を記録し、標準のNoボタンを押す。"""
                        modal = qt.QApplication.activeModalWidget()
                        if (
                            not isinstance(modal, qt.QMessageBox)
                            or modal.parentWidget() not in file_dialogs
                        ):
                            failures.append(
                                f"{key}: 標準上書き確認がありません"
                            )
                            reject_timer.start(0)
                            return
                        try:
                            frame = modal.frameGeometry()
                            expected = centered_position_within_screen(
                                anchor, frame.size(), available
                            )
                            if (
                                not available.contains(frame)
                                or (
                                    frame.topLeft() - expected
                                ).manhattanLength()
                                > 2
                            ):
                                failures.append(
                                    f"{key}: 確認の外枠が起点の配置と違います {frame}"
                                )
                            if modal.standardButtons() != (
                                qt.QMessageBox.StandardButton.Yes
                                | qt.QMessageBox.StandardButton.No
                            ):
                                failures.append(
                                    f"{key}: 標準上書き確認のボタンが違います"
                                )
                            image_path = self.output / f"64-dialog-{key}.png"
                            if not modal.grab().save(str(image_path)):
                                failures.append(f"{key}: 撮影できません")
                            self.screenshots.append(str(image_path))
                            self.diagnostics.append(
                                {
                                    "overwrite_placement": key,
                                    "anchor": (anchor.x(), anchor.y()),
                                    "frame": (
                                        frame.x(),
                                        frame.y(),
                                        frame.width(),
                                        frame.height(),
                                    ),
                                    "available": (
                                        available.x(),
                                        available.y(),
                                        available.width(),
                                        available.height(),
                                    ),
                                }
                            )
                            checked.append(key)
                        except Exception as error:
                            failures.append(f"{key}: {error}")
                        finally:
                            button = modal.button(
                                qt.QMessageBox.StandardButton.No
                            )
                            if button is None:
                                failures.append(f"{key}: Noボタンがありません")
                                modal.reject()
                            else:
                                button.click()
                            reject_timer.start(0)

                    def accept_file() -> None:
                        """実際の保存画面を確定し、内部確認中に別タイマーを実行する。"""
                        modal = qt.QApplication.activeModalWidget()
                        if (
                            not isinstance(modal, qt.QFileDialog)
                            or modal.parentWidget() is not widget
                        ):
                            failures.append(f"{key}: 保存先選択がありません")
                            reject_timer.start(0)
                            return
                        file_dialogs.append(modal)
                        inspect_timer.start(200)
                        modal.accept()

                    def timeout() -> None:
                        """内部確認が現れない場合も親を閉じ、永久待機を防ぐ。"""
                        failures.append(
                            f"{key}: 上書き確認の終了待ちが時間切れです"
                        )
                        for message in widget.findChildren(qt.QMessageBox):
                            if (
                                qt.isValid(message)
                                and message.parentWidget() in file_dialogs
                                and message.isVisible()
                            ):
                                message.reject()
                        reject_timer.start(0)

                    accept_timer = qt.QTimer(owner)
                    accept_timer.setSingleShot(True)
                    accept_timer.timeout.connect(accept_file)
                    inspect_timer = qt.QTimer(owner)
                    inspect_timer.setSingleShot(True)
                    inspect_timer.timeout.connect(inspect_message)
                    reject_timer = qt.QTimer(owner)
                    reject_timer.setSingleShot(True)
                    reject_timer.timeout.connect(reject_file)
                    safety_timer = qt.QTimer(owner)
                    safety_timer.setSingleShot(True)
                    safety_timer.timeout.connect(timeout)
                    qt.QCursor.setPos(anchor)
                    accept_timer.start(150)
                    safety_timer.start(3000)
                    try:
                        result = get_save_file_name_near(
                            widget,
                            "上書き確認の配置検証",
                            str(path),
                            "JSON (*.json)",
                            anchor,
                            "json",
                        )
                        if result != ("", ""):
                            failures.append(
                                f"{key}: 保存先選択が取り消されません"
                            )
                    finally:
                        for timer in (
                            accept_timer,
                            inspect_timer,
                            reject_timer,
                            safety_timer,
                        ):
                            timer.stop()
                        owner.deleteLater()
                    if path.read_bytes() != original:
                        failures.append(
                            f"{key}: 確認だけでJSONが変更されました"
                        )
                    if failures:
                        raise AssertionError("／".join(failures))
            if not screens or len(checked) != len(screens) * 2:
                raise AssertionError(
                    "各モニターの標準上書き確認を検証しきれていません"
                )
            self.steps.append(
                "custom_filter_overwrite_dialog_fits_click_screen"
            )
        finally:
            qt.QCursor.setPos(saved_cursor)

    def _inspect_custom_filter_context_menus(self) -> None:
        """設定専用の右クリック、選択範囲、除外と検索の編集キーを実画面で確認する。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools.bd_channel_box.custom_filter_editor import (
            CustomFilterDraft,
            create_custom_filter,
        )

        widget = self._require_window().widget
        panel = widget.setup_panel
        saved_mode = widget.controller.mode
        saved_target = panel.draft.path if panel.draft is not None else None
        saved_search = panel.search_edit.text()
        source = self.output / "context-menu-filter.json"
        path = create_custom_filter(source, "Context Menu")
        draft = CustomFilterDraft(path)
        draft.set_many_included(
            "transform",
            ("visibility", "translate.translateX", "rigMode"),
            True,
        )
        draft.ensure_node_type("joint")
        draft.save()
        registry = widget.custom_filter_registry
        registry.add_paths((path,))
        registry.save()
        try:
            widget.controller.set_mode("custom_filter_setup")
            panel.set_target(path)
            panel.search_edit.clear()
            panel.node_type_combo.setCurrentIndex(
                panel.node_type_combo.findData("transform")
            )
            panel.tool_box.setCurrentWidget(panel.order_page)
            self._flush_gui()
            cmds.flushUndo()
            before = source.read_bytes()
            order = panel.order_list
            order.setCurrentRow(0)
            order.item(2).setSelected(True)
            self._right_click(
                order.viewport(), order.visualItemRect(order.item(2)).center()
            )
            self._flush_gui()
            if (
                not panel.order_context_menu.isVisible()
                or not order.item(0).isSelected()
                or not order.item(2).isSelected()
                or widget.context_menu.isVisible()
                or [
                    action.text()
                    for action in panel.order_context_menu.actions()
                ]
                != ["除外する"]
            ):
                raise AssertionError(
                    "表示順の右クリックで選択集合か専用メニューが失われました"
                )
            image_path = (
                self.output / "58-custom-filter-order-context-menu.png"
            )
            if not panel.order_context_menu.grab().save(str(image_path)):
                raise RuntimeError(
                    "表示順の右クリックメニューを撮影できません"
                )
            self.screenshots.append(str(image_path))
            menu = panel.order_context_menu
            position = menu.actionGeometry(panel.remove_order_action).center()
            self._mouse(menu, qt.QEvent.Type.MouseButtonPress, position)
            self._mouse(menu, qt.QEvent.Type.MouseButtonRelease, position)
            self._flush_gui()
            if (
                panel.draft is None
                or panel.draft.paths("transform") != ("translate.translateX",)
                or panel.draft.paths("joint") != ()
                or source.read_bytes() != before
                or not panel.target_combo.currentText().endswith(" *")
            ):
                raise AssertionError(
                    "右クリックの除外が選択した下書きだけに適用されません"
                )
            panel.discard_button.click()
            order.setCurrentRow(0)
            order.item(2).setSelected(True)
            self._right_click(
                order.viewport(), order.visualItemRect(order.item(1)).center()
            )
            self._flush_gui()
            if (
                not order.item(1).isSelected()
                or order.item(0).isSelected()
                or order.item(2).isSelected()
            ):
                raise AssertionError(
                    "選択外の右クリックが単独選択になりません"
                )
            panel.order_context_menu.hide()
            blank = order.viewport().rect().bottomRight() - qt.QPoint(3, 3)
            if order.itemAt(blank) is not None:
                raise AssertionError("メニュー検証用の表示順余白がありません")
            self._right_click(order.viewport(), blank)
            self._right_click(
                panel.node_label, panel.node_label.rect().center()
            )
            self._right_click(widget, qt.QPoint(2, 2))

            # 検索の右クリックだけを抑止し、元のclipboardを保って編集キーを試す
            panel.tool_box.setCurrentWidget(panel.candidate_page)
            self._flush_gui()
            field = panel.search_edit
            field.setText("translate")
            self._right_click(field, field.rect().center())
            self._flush_gui()
            popup = cast(
                Callable[[], qt.QWidget | None],
                getattr(qt.QApplication, "activePopupWidget"),
            )()
            if popup is not None or widget.context_menu.isVisible():
                raise AssertionError(
                    "設定の余白か検索欄に不要なメニューが表示されました"
                )
            clipboard = qt.QApplication.clipboard()
            if clipboard is None:
                raise RuntimeError("検索の標準編集キーを検証できません")
            previous = qt.QtCore.QMimeData()
            original = cast(qt.QtCore.QMimeData | None, clipboard.mimeData())
            if original is not None:
                for name in original.formats():
                    previous.setData(name, original.data(name))
            try:
                # Mayaのフォーカス移動とclipboard通知を各キー入力の間に処理する
                field.setFocus()
                self._flush_gui()
                field.selectAll()
                self._key(
                    field,
                    qt.Qt.Key.Key_C,
                    modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                )
                self._flush_gui()
                if clipboard.text() != "translate":
                    raise AssertionError(
                        f"検索欄のCtrl+C結果が不正です: {clipboard.text()!r}"
                    )
                self._key(
                    field,
                    qt.Qt.Key.Key_X,
                    modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                )
                self._flush_gui()
                if field.text():
                    raise AssertionError("検索欄のCtrl+Xが動作しません")
                self._key(
                    field,
                    qt.Qt.Key.Key_V,
                    modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                )
                self._flush_gui()
                if field.text() != "translate":
                    raise AssertionError(
                        f"検索欄のCtrl+V結果が不正です: {field.text()!r}"
                    )
                self._key(
                    field,
                    qt.Qt.Key.Key_Z,
                    modifiers=qt.Qt.KeyboardModifier.ControlModifier,
                )
                self._flush_gui()
                if field.text():
                    raise AssertionError("検索欄のCtrl+Zが動作しません")
            finally:
                clipboard.setMimeData(previous)
            if source.read_bytes() != before or not cmds.undoInfo(
                query=True, undoQueueEmpty=True
            ):
                raise AssertionError(
                    "右クリックか検索がJSON・Maya Undoを変更しました"
                )
            self.steps.append(
                "custom_filter_context_selection_exclusion_and_search_keys"
            )
        finally:
            panel.order_context_menu.hide()
            panel.discard()
            panel.node_type_combo.setCurrentIndex(0)
            if saved_target is not None:
                panel.set_target(saved_target)
            else:
                panel.target_combo.setCurrentIndex(0)
            registry.remove(path)
            registry.save()
            panel.search_edit.setText(saved_search)
            widget.controller.set_mode(saved_mode)

    def _inspect_custom_filter_presets(self) -> None:
        """実画面で3階層の切替、共通保存・破棄、共有参照の改名を確認する。"""
        from bd_util.ui import qt
        from bd_tools.bd_channel_box.custom_filter_editor import (
            create_custom_filter,
        )
        from bd_tools.bd_channel_box.custom_filter_presets import (
            read_preset_document,
        )
        from bd_tools.bd_channel_box.custom_filters import (
            normalize_filter_path,
        )

        widget = self._require_window().widget
        registry = widget.custom_filter_registry
        panel = widget.setup_panel
        if not panel.save():
            raise AssertionError("プリセット検証前の保存に失敗しました")
        saved_mode = widget.controller.mode
        saved_group = registry.active_group
        saved_preset = registry.active_preset
        saved_target = panel.draft.path if panel.draft is not None else None
        root = self.output / "preset-qa"
        for name in ("preset_group", "preset", "filter"):
            (root / name).mkdir(parents=True, exist_ok=True)
        first_file = root / "filter" / "Filter Alpha.json"
        second_file = root / "filter" / "Filter Beta.json"
        create_custom_filter(first_file, first_file.stem)
        create_custom_filter(second_file, second_file.stem)
        first_path = normalize_filter_path(first_file)
        second_path = normalize_filter_path(second_file)
        first_group_file = root / "preset_group" / "Group Alpha.json"
        second_group_file = root / "preset_group" / "Group Beta.json"
        modeling_file = root / "preset" / "Modeling.json"
        rigging_file = root / "preset" / "Rigging.json"
        first_group = registry.create_group(first_group_file)
        modeling = registry.create_preset(modeling_file)
        registry.add_paths((first_file, second_file))
        registry.save()
        rigging = registry.create_preset(rigging_file)
        registry.add_paths((second_file, first_file))
        registry.set_enabled(first_path, False)
        registry.save()
        second_group = registry.create_group(second_group_file)
        registry.add_preset_paths((modeling, rigging))
        registry.save()
        registry.select_group(first_group)
        registry.select_preset(modeling)
        manager = widget.custom_filter_dialog

        def item_for_path(
            tree: qt.QTreeWidget, path: str
        ) -> qt.QTreeWidgetItem:
            """識別パスから行を取得し、並べ替え後も同じ対象を操作する。"""
            for index in range(tree.topLevelItemCount()):
                item = tree.topLevelItem(index)
                if item.data(0, qt.Qt.ItemDataRole.UserRole) == path:
                    return item
            raise AssertionError(f"共有ファイルの行がありません: {path}")

        try:
            # 全Modeで同じプリセット選択欄を使い、ON/OFFは個別に保持する
            for mode in ("values", "states", "custom_filter_setup"):
                widget.controller.set_mode(mode)
                self._flush_gui()
                combo = widget.preset_combo
                if not combo.isVisible() or combo is not panel.preset_combo:
                    raise AssertionError(
                        "全Mode共通のプリセット欄がありません"
                    )
                self._select_combo_item(combo, combo.findData(rigging))
                if (
                    registry.active_preset != rigging
                    or tuple(
                        (entry.path, entry.enabled)
                        for entry in registry.entries
                    )
                    != ((second_path, True), (first_path, False))
                    or widget.filter_combo.count()
                    != (5 if mode == "custom_filter_setup" else 6)
                    or panel.global_controls.isVisible()
                    != (mode == "custom_filter_setup")
                ):
                    raise AssertionError(
                        "プリセット切替後の表示状態が不正です"
                    )
                self._select_combo_item(combo, combo.findData(modeling))
                if tuple(entry.enabled for entry in registry.entries) != (
                    True,
                    True,
                ):
                    raise AssertionError(
                        "別プリセットの目の状態が混在しました"
                    )
            self.steps.append("presets_switch_shared_row_in_every_mode")

            # 複数選択中も現在行が下段を決め、選択解除では残った選択へ移る
            widget.manage_custom_filters_action.trigger()
            manager = widget.custom_filter_dialog
            if manager is None:
                raise AssertionError("3階層の管理画面を開けません")
            group_tree = manager.group_tree_widget
            preset_tree = manager.preset_tree_widget
            if manager.splitter.count() != 3:
                raise AssertionError("管理画面の3段を調整できません")
            model_item = item_for_path(preset_tree, modeling)
            rig_item = item_for_path(preset_tree, rigging)
            preset_tree.setCurrentItem(
                model_item,
                0,
                qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
            )
            rig_item.setSelected(True)
            preset_tree.setCurrentItem(
                rig_item, 0, qt.QItemSelectionModel.SelectionFlag.NoUpdate
            )
            self._flush_gui()
            if (
                len(preset_tree.selectedItems()) != 2
                or registry.active_preset != rigging
            ):
                raise AssertionError(
                    "複数選択中の現在行が下段に反映されません"
                )
            rig_item.setSelected(False)
            current_after_deselect = preset_tree.currentItem()
            self.diagnostics.append(
                {
                    "preset_deselect_immediate": {
                        "active": registry.active_preset,
                        "current": (
                            current_after_deselect.data(
                                0, qt.Qt.ItemDataRole.UserRole
                            )
                            if current_after_deselect is not None
                            else None
                        ),
                        "current_is_model": current_after_deselect
                        is model_item,
                        "selected": [
                            item.data(0, qt.Qt.ItemDataRole.UserRole)
                            for item in preset_tree.selectedItems()
                        ],
                    }
                }
            )
            self._flush_gui()
            if (
                registry.active_preset != modeling
                or preset_tree.currentItem() is not model_item
            ):
                raise AssertionError(
                    "現在行の選択解除後に残りの選択へ戻りません: "
                    f"active={registry.active_preset!r}, "
                    f"expected={modeling!r}, "
                    f"current_is_model={preset_tree.currentItem() is model_item}"
                )
            preset_tree.clearSelection()
            if (
                registry.active_preset is not None
                or manager.tree_widget.topLevelItemCount()
            ):
                raise AssertionError("親の選択解除後に下段が空になりません")
            registry.select_preset(modeling)
            first_item = item_for_path(group_tree, first_group)
            second_item = item_for_path(group_tree, second_group)
            group_tree.setCurrentItem(
                first_item,
                0,
                qt.QItemSelectionModel.SelectionFlag.ClearAndSelect,
            )
            second_item.setSelected(True)
            group_tree.setCurrentItem(
                second_item, 0, qt.QItemSelectionModel.SelectionFlag.NoUpdate
            )
            if (
                len(group_tree.selectedItems()) != 2
                or registry.active_group != second_group
            ):
                raise AssertionError(
                    "グループの複数選択と現在行を両立できません"
                )
            original_groups = tuple(entry.path for entry in registry.groups)
            manager.group_move_up_button.click()
            if (
                tuple(entry.path for entry in registry.groups)
                == original_groups
                or not manager.discard_button.isEnabled()
            ):
                raise AssertionError("グループをまとめて移動できません")
            manager.discard_button.click()
            if (
                tuple(entry.path for entry in registry.groups)
                != original_groups
            ):
                raise AssertionError("グループの順序をまとめて破棄できません")
            registry.select_group(first_group)
            registry.select_preset(modeling)
            self._flush_gui()
            image_path = (
                self.output / "62-custom-filter-three-level-manager.png"
            )
            if not manager.grab().save(str(image_path)):
                raise RuntimeError("3階層の管理画面を撮影できません")
            self.screenshots.append(str(image_path))
            self.steps.append(
                "preset_manager_current_row_and_multiple_selection"
            )

            # 目の編集とフィルター本体を同じボタンで保存し、次の編集は一緒に破棄する
            panel.set_target(first_path)
            if panel.draft is None:
                raise AssertionError("共通保存用のフィルターを選択できません")
            panel.draft.set_included("transform", "visibility", True)
            registry.set_enabled(second_path, False)
            panel._refresh_view()
            manager.save_button.click()
            saved_content = first_file.read_bytes()
            if (
                panel.is_dirty
                or json.loads(saved_content)["node_types"]
                != {
                    "transform": {
                        "include": ["visibility"],
                        "standard": {
                            "enabled": False,
                            "filter": "visible",
                            "position": "last",
                        },
                    }
                }
                or tuple(entry.enabled for entry in registry.entries)
                != (True, False)
            ):
                raise AssertionError("構成と属性をまとめて保存できません")
            if panel.draft is None:
                raise AssertionError("保存後のフィルター編集対象がありません")
            panel.draft.set_included("transform", "rotateOrder", True)
            registry.set_enabled(first_path, False)
            panel._refresh_view()
            manager.discard_button.click()
            if (
                panel.is_dirty
                or first_file.read_bytes() != saved_content
                or panel.draft is None
                or panel.draft.paths("transform") != ("visibility",)
                or tuple(entry.enabled for entry in registry.entries)
                != (True, False)
            ):
                raise AssertionError("構成と属性をまとめて破棄できません")
            self.steps.append("preset_structure_and_filter_share_save_discard")

            # 改名は実ファイルと全登録済み参照元に反映し、相対パスを維持する
            registry.rename_group(first_group, "GROUP Alpha Renamed")
            registry.rename_preset(modeling, "Modeling Renamed")
            panel.draft.rename("Filter Alpha Renamed")
            panel._refresh_view()
            manager.save_button.click()
            renamed_group = first_group_file.with_name(
                "GROUP Alpha Renamed.json"
            )
            renamed_preset = modeling_file.with_name("Modeling Renamed.json")
            renamed_filter = first_file.with_name("Filter Alpha Renamed.json")
            if (
                first_group_file.exists()
                or modeling_file.exists()
                or first_file.exists()
                or not all(
                    path.is_file()
                    for path in (renamed_group, renamed_preset, renamed_filter)
                )
                or panel.is_dirty
            ):
                raise AssertionError("3階層の実ファイル名を変更できません")
            first_group = normalize_filter_path(renamed_group)
            modeling = normalize_filter_path(renamed_preset)
            renamed_filter_path = normalize_filter_path(renamed_filter)
            for file in (renamed_group, second_group_file):
                document = read_preset_document(file, "preset_group")
                if document.error is not None or modeling not in {
                    ref.path for ref in document.references
                }:
                    raise AssertionError(
                        "プリセット改名後の参照元が更新されません"
                    )
            for file in (renamed_preset, rigging_file):
                document = read_preset_document(file, "preset")
                if document.error is not None or renamed_filter_path not in {
                    ref.path for ref in document.references
                }:
                    raise AssertionError(
                        "フィルター改名後の参照元が更新されません"
                    )
            for file in (
                renamed_group,
                second_group_file,
                renamed_preset,
                rigging_file,
                renamed_filter,
                second_file,
            ):
                payload = json.loads(file.read_text(encoding="utf-8"))
                if "name" in payload:
                    raise AssertionError(
                        "ファイル名と別の表示名がJSONに残りました"
                    )
            if (
                panel.target_combo.currentText() != renamed_filter.stem
                or widget.preset_combo.currentText() != renamed_preset.stem
                or not any(
                    path.name == renamed_group.name
                    for path in renamed_group.parent.iterdir()
                )
                or not any(
                    path.name == renamed_preset.name
                    for path in renamed_preset.parent.iterdir()
                )
                or not any(
                    path.name == renamed_filter.name
                    for path in renamed_filter.parent.iterdir()
                )
            ):
                raise AssertionError(
                    "実ファイルの大文字小文字と表示名が一致しません"
                )
            image_path = (
                self.output / "63-custom-filter-preset-shared-rename.png"
            )
            if not manager.grab().save(str(image_path)):
                raise RuntimeError(
                    "共有参照を更新した管理画面を撮影できません"
                )
            self.screenshots.append(str(image_path))
            self.diagnostics.append(
                {
                    "shared_preset_group": str(renamed_group),
                    "shared_preset": str(renamed_preset),
                    "shared_filter": str(renamed_filter),
                }
            )
            self.steps.append(
                "preset_rename_updates_every_registered_reference"
            )
        finally:
            panel.discard()
            registry.select_group(saved_group)
            registry.select_preset(saved_preset)
            registry.remove_groups((first_group, second_group))
            registry.save()
            if saved_target is not None:
                panel.set_target(saved_target)
            else:
                panel.target_combo.setCurrentIndex(0)
            widget.controller.set_mode(saved_mode)
            if manager is not None:
                manager.hide()

    def _inspect_common_header(self) -> None:
        """実画面でモードと検索の有無によらないヘッダー配置と区切りを確認する。"""
        from bd_util.ui import qt

        widget = self._require_window().widget
        panel = widget.setup_panel
        saved_mode = widget.controller.mode
        saved_filter = widget.controller.values_attribute_filter
        expected = (
            widget.mode_combo.geometry(),
            panel.preset_controls.geometry(),
            widget.filter_combo.geometry(),
        )
        for mode in ("states", "custom_filter_setup", "values"):
            widget.controller.set_mode(mode)
            for value in ("all", "visible"):
                widget.controller.set_attribute_filter(value)
                self._flush_gui()
                if (
                    widget.mode_combo.geometry(),
                    panel.preset_controls.geometry(),
                    widget.filter_combo.geometry(),
                ) != expected:
                    raise AssertionError(
                        "モードまたは検索の切替でヘッダー幅が変わりました"
                    )
                if not (
                    expected[0].bottom() < expected[1].top()
                    and expected[1].bottom() < expected[2].top()
                    and widget.preset_combo.mapTo(widget, qt.QPoint()).x()
                    == widget.mode_combo.x()
                    == widget.filter_combo.x()
                ):
                    raise AssertionError(
                        "Mode・プリセット・Attribute Filterの順序や列位置が不正です"
                    )
                setup = mode == "custom_filter_setup"
                if panel.preset_label.text() != (
                    "編集するプリセット:" if setup else "プリセット:"
                ) or any(
                    button.isVisible() != setup
                    for button in (
                        panel.preset_new_button,
                        panel.preset_rename_button,
                    )
                ):
                    raise AssertionError(
                        "モードに応じたプリセット編集操作が表示されません"
                    )
                separator = widget.header_separator
                if (
                    not separator.isVisible()
                    or separator.frameShape() != qt.QFrame.Shape.HLine
                    or separator.y() <= widget.filter_combo.geometry().bottom()
                ):
                    raise AssertionError(
                        "共通ヘッダーの下に区切り線がありません"
                    )
                if (
                    widget.search_edit.isVisible()
                    and widget.search_edit.y() <= separator.geometry().bottom()
                ):
                    raise AssertionError("検索欄が区切り線の下にありません")
                if setup and (
                    panel.global_controls.y() <= separator.geometry().bottom()
                ):
                    raise AssertionError("全体操作が区切り線の下にありません")
            self._capture(f"preset-header-{mode}.png")
        widget.controller.set_attribute_filter(saved_filter)
        widget.controller.set_mode(saved_mode)
        self.steps.append("common_header_geometry_across_modes_and_search")

    def _custom_filter_radio(
        self, path: str, included: bool
    ) -> qt.QRadioButton:
        """設定候補の正式pathと所属方向から現在のラジオを取得する。"""
        from bd_util.ui import qt

        panel = self._require_window().widget.setup_panel
        find_buttons = cast(
            Callable[[type[qt.QRadioButton]], list[qt.QRadioButton]],
            getattr(panel, "findChildren"),
        )
        label = "含める" if included else "含めない"
        for button in find_buttons(qt.QRadioButton):
            if (
                button.toolTip().splitlines()[0] == path
                and button.text() == label
            ):
                return button
        raise AssertionError(f"候補ラジオがありません: {path}/{label}")

    def _inspect_standard_attribute_options(self) -> None:
        """標準属性の前後追加・保存破棄と共通コンボの表示件数を本体で確認する。"""
        from maya import cmds

        from bd_tools import bd_channel_box
        from bd_tools.bd_channel_box.custom_filter_editor import (
            CustomFilterDraft,
            create_custom_filter,
        )
        from bd_tools.bd_channel_box.custom_filters import (
            CustomFilterSelection,
            StandardAttributeOptions,
        )
        from bd_util.ui import (
            BoolCheckBox,
            EnumComboBox,
            FloatSliderSpinBox,
            qt,
        )

        window = self._require_window()
        widget = window.widget
        registry = widget.custom_filter_registry
        saved_group = registry.active_group
        saved_preset = registry.active_preset
        saved_mode = widget.controller.mode
        saved_filter = widget.controller.values_attribute_filter
        source = self.output / "standard-attribute-options.json"
        path = create_custom_filter(source, "Standard Attribute Options")
        initial = CustomFilterDraft(path)
        manual = ("hiddenWeight", "visibility")
        for attribute_path in manual:
            initial.set_included("transform", attribute_path, True)
        initial.save()

        def click(control: qt.QWidget) -> None:
            """設定部品をマウスで押して通常の変更通知を処理する。"""
            position = control.rect().center()
            if isinstance(control, qt.QCheckBox):
                position.setX(8)
            for event_type in (
                qt.QEvent.Type.MouseButtonPress,
                qt.QEvent.Type.MouseButtonRelease,
            ):
                self._mouse(control, event_type, position)
            self._flush_gui()

        def choose(combo: qt.QComboBox, value: str) -> None:
            """保存用dataから候補を探して実マウス入力で選択する。"""
            self._select_combo_item(combo, combo.findData(value))

        def show_values() -> tuple[str, ...]:
            """通常表示へ切り替え、検証用フィルターの実際の表示順を返す。"""
            choose(widget.mode_combo, "values")
            index = next(
                (
                    index
                    for index in range(widget.filter_combo.count())
                    if isinstance(
                        selection := widget.filter_combo.itemData(index),
                        CustomFilterSelection,
                    )
                    and selection.path == path
                ),
                -1,
            )
            self._select_combo_item(widget.filter_combo, index)
            return tuple(row.attribute.path for row in widget.controller.rows)

        # 判定専用のChannelBox属性を用意し、以降のUI操作がsceneを変えないことを確認する
        for node in self.nodes:
            cmds.addAttr(
                node, longName="standardChannel", attributeType="double"
            )
            cmds.setAttr(f"{node}.standardChannel", channelBox=True)
        cmds.select(list(reversed(self.nodes)), replace=True)
        self._flush_gui()
        scene_nodes = tuple(cmds.ls(long=True) or [])
        initial_states = {
            name: self._attribute_states(name)
            for name in (*manual, "weight", "standardChannel")
        }
        cmds.flushUndo()
        try:
            registry.create_group(
                self.output / "standard-attribute-group.json"
            )
            registry.create_preset(
                self.output / "standard-attribute-preset.json"
            )
            registry.add_paths((path,))
            registry.save()
            cmds.workspaceControl(
                bd_channel_box.WORKSPACE_CONTROL_NAME,
                edit=True,
                floating=True,
                resizeWidth=340,
                resizeHeight=700,
            )
            window.window().resize(340, 700)
            choose(widget.mode_combo, "custom_filter_setup")
            panel = widget.setup_panel
            panel.set_target(path)
            self._flush_gui()
            if (
                panel.standard_enabled_checkbox.isChecked()
                or panel.standard_filter_combo.isEnabled()
                or panel.standard_position_combo.isEnabled()
                or panel.is_dirty
            ):
                raise AssertionError("標準属性追加の初期状態が不正です")

            # 条件の3候補を選び、手動登録順を維持したまま先頭追加を保存する
            click(panel.standard_enabled_checkbox)
            for condition in ("keyable", "channel_box", "visible"):
                choose(panel.standard_filter_combo, condition)
                if (
                    panel.draft is None
                    or panel.draft.standard_options("transform").display_filter
                    != condition
                ):
                    raise AssertionError(
                        "標準条件の選択が下書きへ反映されません"
                    )
            choose(panel.standard_position_combo, "first")
            click(panel.save_button)
            first_options = StandardAttributeOptions(True, "visible", "first")
            saved = CustomFilterDraft(path)
            if (
                saved.standard_options("transform") != first_options
                or saved.paths("transform") != manual
                or panel.is_dirty
            ):
                raise AssertionError("先頭への標準追加を保存できません")
            self.measurements["standard_options_window_width"] = window.width()
            if window.width() > 340:
                raise AssertionError(
                    "標準属性追加の画面を最小幅340pxへ縮小できません"
                )
            for control in (
                panel.standard_enabled_checkbox,
                panel.standard_filter_combo,
                panel.standard_position_combo,
            ):
                bounds = qt.QRect(
                    control.mapTo(panel, qt.QPoint()), control.size()
                )
                if not panel.rect().contains(bounds):
                    raise AssertionError(
                        "標準属性追加の操作部品が最小幅からはみ出します"
                    )
            self._capture("64-standard-attribute-controls.png")
            first_rows = show_values()
            if (
                first_rows[-len(manual) :] != manual
                or first_rows.count("visibility") != 1
                or "weight" not in first_rows
                or "standardChannel" not in first_rows
            ):
                raise AssertionError(
                    f"先頭追加の表示順か重複が不正です: {first_rows}"
                )
            if (
                not isinstance(self._row("mode").editor, EnumComboBox)
                or not isinstance(
                    self._row("weight").editor, FloatSliderSpinBox
                )
                or not isinstance(self._row("enabled").editor, BoolCheckBox)
            ):
                raise AssertionError(
                    "標準追加後に既存の属性入力欄が失われました"
                )
            self._assert_values("mode", (5, -2))

            # 同じ手動登録を末尾追加へ切り替え、重複する標準属性は一回だけ表示する
            choose(widget.mode_combo, "custom_filter_setup")
            choose(panel.standard_position_combo, "last")
            click(panel.save_button)
            last_rows = show_values()
            if (
                last_rows[: len(manual)] != manual
                or last_rows.count("visibility") != 1
                or set(last_rows) != set(first_rows)
            ):
                raise AssertionError(
                    f"末尾追加の表示順か重複が不正です: {last_rows}"
                )

            # 条件・位置・有効状態を未保存で変更し、一括破棄で保存済み状態へ戻す
            choose(widget.mode_combo, "custom_filter_setup")
            saved_content = source.read_bytes()
            choose(panel.standard_filter_combo, "keyable")
            choose(panel.standard_position_combo, "first")
            click(panel.standard_enabled_checkbox)
            if not panel.is_dirty:
                raise AssertionError("標準属性追加の変更が未保存になりません")
            click(panel.discard_button)
            if (
                panel.is_dirty
                or not panel.standard_enabled_checkbox.isChecked()
                or panel.standard_filter_combo.currentData() != "visible"
                or panel.standard_position_combo.currentData() != "last"
                or source.read_bytes() != saved_content
            ):
                raise AssertionError("標準属性追加の変更を一括破棄できません")
            payload = json.loads(saved_content)
            if payload["schema_version"] != 3 or payload["node_types"] != {
                "transform": {
                    "include": list(manual),
                    "standard": {
                        "enabled": True,
                        "filter": "visible",
                        "position": "last",
                    },
                }
            }:
                raise AssertionError("標準属性追加の保存形式が不正です")
            if (
                tuple(cmds.ls(long=True) or []) != scene_nodes
                or {
                    name: self._attribute_states(name)
                    for name in initial_states
                }
                != initial_states
                or not cmds.undoInfo(query=True, undoQueueEmpty=True)
            ):
                raise AssertionError(
                    "フィルター設定の操作でsceneが変更されました"
                )
            self.diagnostics.append(
                {
                    "standard_attribute_first": first_rows,
                    "standard_attribute_last": last_rows,
                    "standard_attribute_saved": payload,
                }
            )
            self.steps.append(
                "standard_attribute_save_discard_first_last_unique"
            )
            self._inspect_combo_popup_capacity()
        finally:
            registry.select_group(saved_group)
            registry.select_preset(saved_preset)
            widget.controller.set_attribute_filter(saved_filter)
            widget.controller.set_mode(saved_mode)
            self._flush_gui()

    def _inspect_combo_popup_capacity(self) -> None:
        """共通コンボの全件表示と、画面を超える候補へのスクロールを確認する。"""
        from bd_util.ui import qt

        dialog = qt.QDialog(self._require_window())
        dialog.setWindowTitle("ComboBox popup QA")
        layout = qt.QVBoxLayout(dialog)
        layout.addWidget(qt.QLabel("画面に収まる候補は全件表示", dialog))
        combo = qt.QComboBox(dialog)
        layout.addWidget(combo)
        screen = self._require_window().screen()
        if screen is None:
            raise AssertionError("コンボ検証用の画面を取得できません")
        available = screen.availableGeometry()
        dialog.resize(320, 100)
        dialog.move(available.topLeft() + qt.QPoint(40, 40))
        dialog.show()
        self._flush_gui()
        try:
            for count in (25, 1000):
                combo.clear()
                combo.addItems(
                    [f"Candidate {index:04d}" for index in range(count)]
                )
                combo.showPopup()
                self._flush_gui()
                popup = combo.view().window()
                option = qt.QtWidgets.QStyleOptionComboBox()
                combo.initStyleOption(option)
                self.diagnostics.append(
                    {
                        "combo_popup": {
                            "count": count,
                            "geometry": popup.geometry().getRect(),
                            "frame_geometry": popup.frameGeometry().getRect(),
                            "screen": screen.name(),
                            "screen_geometry": screen.geometry().getRect(),
                            "available_geometry": available.getRect(),
                            "inside_screen": screen.geometry().contains(
                                popup.geometry()
                            ),
                            "inside_available": available.contains(
                                popup.geometry()
                            ),
                            "device_pixel_ratio": popup.devicePixelRatioF(),
                            "style": combo.style().objectName(),
                            "popup_style_hint": combo.style().styleHint(
                                qt.QtWidgets.QStyle.StyleHint.SH_ComboBox_Popup,
                                option,
                                combo,
                            ),
                            "platform": qt.QApplication.platformName(),
                            "all_screens": [
                                {
                                    "name": other.name(),
                                    "geometry": other.geometry().getRect(),
                                    "available_geometry": other.availableGeometry().getRect(),
                                    "device_pixel_ratio": other.devicePixelRatio(),
                                }
                                for other in qt.QApplication.screens()
                            ],
                        }
                    }
                )
                # 失敗時にもpopup自体の描画と画面領域の診断を残す
                image_path = self.output / (
                    "65-combo-popup-all-items.png"
                    if count == 25
                    else "66-combo-popup-screen-limit.png"
                )
                if not popup.grab().save(str(image_path)):
                    raise RuntimeError("候補のpopup画像を保存できません")
                self.screenshots.append(str(image_path))
                # Windows標準のpopupはタスクバー領域も使うため画面全体を上限にする
                if not screen.geometry().contains(popup.geometry()):
                    raise AssertionError(
                        "候補popupが画面全体の領域外へ広がっています: "
                        f"popup={popup.geometry().getRect()}, "
                        f"available={available.getRect()}, "
                        f"screen={screen.geometry().getRect()}"
                    )
                maximum = combo.view().verticalScrollBar().maximum()
                self.measurements[f"combo_{count}_scroll_maximum"] = maximum
                self.measurements[f"combo_{count}_popup_height"] = (
                    popup.height()
                )
                if count == 25:
                    if maximum:
                        raise AssertionError(
                            "画面に収まる25候補が全件表示されません"
                        )
                else:
                    if maximum <= 0:
                        raise AssertionError(
                            "画面を超える候補をスクロールできません"
                        )
                    combo.view().verticalScrollBar().setValue(maximum)
                    self._flush_gui()
                    last_index = combo.model().index(count - 1, 0)
                    if (
                        not combo.view()
                        .viewport()
                        .rect()
                        .intersects(combo.view().visualRect(last_index))
                    ):
                        raise AssertionError(
                            "スクロール後に末尾候補が表示されません"
                        )
                combo.hidePopup()
            self.steps.append("combo_all_items_and_screen_bounded_scrolling")
        finally:
            combo.hidePopup()
            dialog.close()
            dialog.deleteLater()
            self._flush_gui()

    def _inspect_value_filter_preferences(self) -> None:
        """別モードから閉じたツールを再表示し、値編集の標準・カスタム選択を復元する。"""
        from bd_tools import bd_channel_box
        from bd_tools.bd_channel_box.custom_filters import (
            CustomFilterSelection,
        )

        widget = self._require_window().widget
        saved = widget.controller.values_attribute_filter
        self._select_combo_item(widget.mode_combo, 0)
        self._select_combo_item(widget.filter_combo, 5)
        selected = widget.controller.attribute_filter
        if not isinstance(selected, CustomFilterSelection):
            raise AssertionError("保存するカスタムフィルターを選べません")
        self._select_combo_item(widget.mode_combo, 1)
        bd_channel_box.close()
        self._flush_gui()
        self.window = bd_channel_box.show()
        self._flush_gui()
        widget = self._require_window().widget
        restored = widget.controller.attribute_filter
        if (
            widget.controller.mode != "values"
            or not isinstance(restored, CustomFilterSelection)
            or restored.path != selected.path
        ):
            raise AssertionError(
                "別モードからの再表示でカスタム選択が復元されません"
            )

        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("hidden")
        )
        self._select_combo_item(widget.mode_combo, 2)
        bd_channel_box.close()
        self._flush_gui()
        self.window = bd_channel_box.show()
        self._flush_gui()
        widget = self._require_window().widget
        if (
            widget.controller.attribute_filter != "hidden"
            or widget.filter_combo.currentData() != "hidden"
        ):
            raise AssertionError(
                "設定モードからの再表示で値編集の標準選択が復元されません"
            )
        widget.controller.set_attribute_filter(saved)
        self.steps.append(
            "restore_values_filter_after_reopen_from_other_modes"
        )

    def _inspect_reference_only_custom_filter_setup(self) -> None:
        """千ノードの混在選択でも基準型だけの設定画面を操作できるか確認する。"""
        from maya import cmds

        widget = self._require_window().widget
        self._select_combo_item(widget.mode_combo, 2)
        others = tuple(
            cmds.createNode(
                "network", name=f"bdSetupReferenceOnly{index}", skipSelect=True
            )
            for index in range(999)
        )
        reference = self.nodes[-1]
        selected = (*others, f"|{reference}")
        started = time.perf_counter()
        cmds.select(*selected, replace=True)
        self._flush_gui()
        self.measurements["setup_reference_only_1000_selection_ms"] = round(
            (time.perf_counter() - started) * 1000, 3
        )
        if widget.controller.node_names != (f"|{reference}",):
            raise AssertionError(
                "設定モードが基準以外のノードを保持しています"
            )
        if (
            widget.controller.selection_limit_exceeded
            or len(widget.controller.node_ids) != 1
            or not widget.setup_panel.isVisible()
            or "transform 型" not in widget.setup_panel.node_label.text()
        ):
            raise AssertionError("千ノード選択時の基準型設定が表示されません")
        if tuple(cmds.ls(selection=True, long=True)) != selected:
            raise AssertionError("設定モードがMayaの選択を変更しました")
        self._capture("50-custom-filter-1000-reference.png")

        # 基準を異なる型へ替えても設定用の作業中データを保持する
        draft = widget.setup_panel.draft
        cmds.select(f"|{reference}", *others, replace=True)
        self._flush_gui()
        if (
            widget.controller.node_names != others[-1:]
            or "network 型" not in widget.setup_panel.node_label.text()
            or widget.setup_panel.draft is not draft
        ):
            raise AssertionError("混在選択の基準型変更で設定が失われました")
        self._capture("51-custom-filter-1000-network-reference.png")
        self._select_combo_item(widget.mode_combo, 0)
        if len(widget.controller.node_names) != 1000:
            raise AssertionError(
                "値編集へ戻っても全選択を操作対象にできません"
            )
        self._select_combo_item(widget.mode_combo, 1)
        if (
            widget.controller.selection_limit_exceeded
            or len(widget.controller.node_names) != 1000
        ):
            raise AssertionError(
                "表示・ロックで千ノードの選択を保持できません"
            )
        self._select_combo_item(widget.mode_combo, 2)
        if (
            widget.controller.selection_limit_exceeded
            or not widget.setup_panel.isVisible()
        ):
            raise AssertionError("基準だけの設定画面へ戻れません")
        self.steps.append("custom_filter_setup_1000_reference_type_and_modes")

    def _inspect_thousand_node_states(self) -> None:
        """千ノードの基準表示・実クリック・同列なぞりとUndo/Redoを確認する。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools.bd_channel_box.widget import AttributeStateRowWidget

        widget = self._require_window().widget
        saved_selection = tuple(cmds.ls(selection=True, long=True) or ())
        saved_mode = widget.controller.mode
        saved_filter = widget.controller.attribute_filter
        saved_search = widget.search_edit.text()
        nodes = tuple(
            cmds.createNode(
                "transform", name=f"bdStateThousand{index}", skipSelect=True
            )
            for index in range(1000)
        )
        attributes = ("translateX", "translateY", "translateZ")

        def states(*names: str) -> tuple[tuple[bool, bool, bool], ...]:
            """UIの情報を使わず全対象の表示フラグとlockを取得する。"""
            return tuple(
                (
                    bool(cmds.getAttr(path, keyable=True)),
                    bool(cmds.getAttr(path, channelBox=True)),
                    bool(cmds.getAttr(path, lock=True)),
                )
                for node in nodes
                for name in names
                for path in (f"{node}.{name}",)
            )

        try:
            # 基準は既に要求状態にし、同値入力でも他の999ノードを変更する
            for name in attributes:
                cmds.setAttr(
                    f"{nodes[-1]}.{name}", keyable=False, channelBox=True
                )
            widget.search_edit.clear()
            started = time.perf_counter()
            cmds.select(*nodes, replace=True)
            self._select_combo_item(widget.mode_combo, 1)
            self._select_combo_item(
                widget.filter_combo, widget.filter_combo.findData("visible")
            )
            self._flush_gui()
            self.measurements["states_1000_reference_display_ms"] = round(
                (time.perf_counter() - started) * 1000, 3
            )
            if (
                len(widget.controller.node_names) != 1000
                or widget.controller.selection_limit_exceeded
                or not widget.row_widgets
            ):
                raise AssertionError("千ノードの表示・ロック画面を開けません")
            for row in widget.row_widgets:
                if (
                    not isinstance(row, AttributeStateRowWidget)
                    or len(row.row.state_binding.state.targets) != 1
                ):
                    raise AssertionError("状態表示が基準一件に限定されません")
            self._capture("52-state-1000-reference.png")

            # 二状態lockの実クリックを全対象へ適用し、Undo/Redoを独立に確かめる
            check = self._state_row("visibility").lock_check_box
            if check.isTristate() or check.isChecked():
                raise AssertionError("千ノード表示のlock初期状態が不正です")
            cmds.flushUndo()
            for event_type in (
                qt.QEvent.Type.MouseButtonPress,
                qt.QEvent.Type.MouseButtonRelease,
            ):
                self._mouse(
                    check, event_type, qt.QPoint(8, check.height() // 2)
                )
            self._flush_gui()
            if states("visibility") != ((True, False, True),) * len(nodes):
                raise AssertionError("実クリックで千ノードをロックできません")
            cmds.undo()
            self._flush_gui()
            if states("visibility") != ((True, False, False),) * len(nodes):
                raise AssertionError("千ノードのlockをUndoで復元できません")
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError("千ノードのlockが複数Undoに分かれました")
            cmds.redo()
            self._flush_gui()
            if states("visibility") != ((True, False, True),) * len(nodes):
                raise AssertionError("千ノードのlockをRedoで再適用できません")
            cmds.undo()
            self._flush_gui()

            # 選択済みのradio再クリックでも基準以外へ明示入力する
            before_x = states("translateX")
            source = self._state_row("translate.translateX")
            if not source.display_buttons["channel_box"].isChecked():
                raise AssertionError("基準ノードのChannelBox状態が未選択です")
            cmds.flushUndo()
            self._select_radio_button(source.display_buttons["channel_box"])
            applied_x = ((False, True, False),) * len(nodes)
            if states("translateX") != applied_x:
                raise AssertionError("同値radio入力が全対象へ反映されません")
            cmds.undo()
            self._flush_gui()
            if states("translateX") != before_x or not cmds.undoInfo(
                query=True, undoQueueEmpty=True
            ):
                raise AssertionError("同値radio入力を一回でUndoできません")
            cmds.redo()
            self._flush_gui()
            if states("translateX") != applied_x:
                raise AssertionError("同値radio入力をRedoできません")
            cmds.undo()
            self._flush_gui()

            # 選択には未通過行を混ぜ、なぞりは同じ列の通過三行だけへ適用する
            first_row = self._state_row("translate.translateX")
            last_row = self._state_row("translate.translateZ")
            unvisited = self._state_row("rotate.rotateZ")
            widget.table_view.select_keys(
                tuple(
                    (row.row.attribute.path, row.row.attribute.kind)
                    for row in (first_row, unvisited)
                )
            )
            widget.scroll_area.verticalScrollBar().setValue(0)
            self._flush_gui()
            first = first_row.display_buttons["channel_box"]
            last = last_row.display_buttons["channel_box"]
            start = qt.QPoint(8, first.height() // 2)
            end = first.mapFromGlobal(
                last.mapToGlobal(qt.QPoint(8, last.height() // 2))
            )
            before = states(*attributes)
            rows = widget.row_widgets
            cmds.flushUndo()
            self._mouse(first, qt.QEvent.Type.MouseButtonPress, start)
            self._mouse(first, qt.QEvent.Type.MouseMove, end)
            self._flush_gui()
            applied = ((False, True, False),) * (len(nodes) * 3)
            if (
                states(*attributes) != applied
                or not widget.state_sweep.is_active
            ):
                raise AssertionError("千ノードの同値行なぞりに失敗しました")
            if widget.row_widgets != rows or states("rotateZ") != (
                (True, False, False),
            ) * len(nodes):
                raise AssertionError(
                    "なぞり中の行構築または未通過行が変わりました"
                )
            self._capture("53-state-1000-sweep-during-drag.png")
            self._mouse(first, qt.QEvent.Type.MouseButtonRelease, end)
            self._flush_gui()
            if widget.controller.state_edit_session.is_editing:
                raise AssertionError("千ノードのなぞりUndoが終了していません")
            cmds.undo()
            self._flush_gui()
            if states(*attributes) != before or not cmds.undoInfo(
                query=True, undoQueueEmpty=True
            ):
                raise AssertionError("千ノードのなぞりを一回でUndoできません")
            cmds.redo()
            self._flush_gui()
            if states(*attributes) != applied:
                raise AssertionError("千ノードのなぞりを一回でRedoできません")
            if any(
                cmds.getAttr(f"{node}.translate{axis}") != 0.0
                for node in nodes
                for axis in "XYZ"
            ):
                raise AssertionError("表示操作で数値が変更されました")
            self._capture("54-state-1000-sweep-redo.png")
            self.steps.append("states_1000_reference_click_sweep_undo_redo")
        finally:
            # 再起動検証へ渡すsceneと設定に検証専用ノードを残さない
            if saved_selection:
                cmds.select(*saved_selection, replace=True)
            else:
                cmds.select(clear=True)
            self._flush_gui()
            self._select_combo_item(
                widget.mode_combo, widget.mode_combo.findData(saved_mode)
            )
            self._select_combo_item(
                widget.filter_combo, widget.filter_combo.findData(saved_filter)
            )
            widget.search_edit.setText(saved_search)
            cmds.delete(*nodes)
            self._flush_gui()
            cmds.flushUndo()

    def _inspect_filters(self) -> None:
        """両モードの絞り込み、選択保持と状態操作後の行の出入りを実UIで確認する。"""
        from maya import cmds

        widget = self._require_window().widget
        custom = {"enabled", "weight", "mode", "modeCopy", "hiddenWeight"}
        initial = self._attribute_states("weight")
        cmds.flushUndo()
        for mode_index in (0, 1):
            self._select_combo_item(widget.mode_combo, mode_index)
            for value, expected in (
                ("all", custom),
                ("visible", custom - {"hiddenWeight"}),
                ("keyable", custom - {"hiddenWeight"}),
                ("channel_box", set()),
                ("hidden", {"hiddenWeight"}),
            ):
                self._select_combo_item(
                    widget.filter_combo, widget.filter_combo.findData(value)
                )
                actual = {
                    row.row.attribute.path for row in widget.row_widgets
                }.intersection(custom)
                if actual != expected:
                    raise AssertionError(
                        f"フィルター結果が異なります: {mode_index}/{value}: {actual}"
                    )
                if widget.scroll_area.horizontalScrollBar().maximum():
                    raise AssertionError(
                        "絞り込み後に横スクロールが発生しました"
                    )
            if mode_index == 0:
                self._row("hiddenWeight")
                self._capture("15-values-hidden-filter.png")
        self._select_combo_item(widget.mode_combo, 0)
        if widget.filter_combo.currentData() != "hidden":
            raise AssertionError("値モードのフィルターが保持されません")
        self._select_combo_item(widget.mode_combo, 1)
        if widget.filter_combo.currentData() != "hidden":
            raise AssertionError("状態モードのフィルターが保持されません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("フィルター切替でUndo履歴が増えました")
        self._assert_values("hiddenWeight", (0.2, 0.6))
        self.steps.append("five_filters_in_both_modes_and_per_mode_memory")

        # 絞り込み対象から外れる操作でも、両ノードへの入力とUndoを完了する
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("keyable")
        )
        if widget.scroll_area.verticalScrollBar().isVisible():
            raise AssertionError(
                "設定行を絞り込んでも縦スクロールバーが残ります"
            )
        self._capture("16-states-keyable-filter.png")
        row = self._state_row("weight")
        self._select_radio_button(row.display_buttons["hidden"])
        if self._attribute_states("weight") != ((False, False, False),) * 2:
            raise AssertionError(
                "絞り込み中の表示変更が両対象へ反映されません"
            )
        if any(r.row.attribute.path == "weight" for r in widget.row_widgets):
            raise AssertionError("条件から外れた行が表示に残っています")
        cmds.undo()
        self._flush_gui()
        self._state_row("weight")
        if self._attribute_states("weight") != initial:
            raise AssertionError("絞り込み中の表示変更をUndoできません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("絞り込み中の表示変更が1回のUndoになりません")
        cmds.redo()
        self._flush_gui()
        if any(r.row.attribute.path == "weight" for r in widget.row_widgets):
            raise AssertionError("Redo後に行が再度絞り込まれません")
        cmds.undo()
        self._flush_gui()
        self.steps.append("filtered_state_edit_removal_undo_redo")

        # 後続のclose・reload確認へ既定の表示を引き継ぐ
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("all")
        )
        self._select_combo_item(widget.mode_combo, 0)
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("visible")
        )

    def _inspect_attribute_order(self) -> None:
        """jointの優先順を両モードの実画面で確認し、通常の選択へ戻す。"""
        from maya import cmds

        widget = self._require_window().widget
        joint = cmds.createNode("joint", name="bdChannelBoxOrderQA")
        cmds.select(joint, replace=True)
        self._flush_gui()
        expected = ["visibility"]
        for parent, children in (
            ("translate", "XYZ"),
            ("rotate", "XYZ"),
            ("scale", "XYZ"),
            ("jointOrient", "XYZ"),
            ("", ("rotateOrder",)),
            ("rotateAxis", "XYZ"),
            ("shear", ("XY", "XZ", "YZ")),
            ("rotatePivot", "XYZ"),
            ("rotatePivotTranslate", "XYZ"),
            ("scalePivot", "XYZ"),
            ("scalePivotTranslate", "XYZ"),
        ):
            expected.extend(
                f"{parent}.{parent}{child}" if parent else child
                for child in children
            )
        cmds.flushUndo()
        for mode_index in (0, 1):
            self._select_combo_item(widget.mode_combo, mode_index)
            self._select_combo_item(
                widget.filter_combo, widget.filter_combo.findData("all")
            )
            paths = [r.row.attribute.path for r in widget.row_widgets]
            if paths[:32] != expected:
                raise AssertionError(
                    f"jointの優先順が異なります: {paths[:32]}"
                )
            if paths[32:34] != [
                "drawOverride.overrideEnabled",
                "drawOverride.overrideDisplayType",
            ]:
                raise AssertionError(
                    "drawOverrideの先頭がoverrideEnabledになっていません"
                )
            widget.scroll_area.verticalScrollBar().setValue(0)
            self._flush_gui()
            self._capture(f"17-attribute-order-mode-{mode_index}.png")
            target = widget.row_widgets[32]
            widget.scroll_area.verticalScrollBar().setValue(target.y())
            self._flush_gui()
            self._capture(f"18-draw-override-mode-{mode_index}.png")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("表示順の確認でUndo履歴が増えました")
        self.steps.append("joint_priority_order_in_both_modes")

        # 検証用jointを除き、QA0を基準とした後続工程の選択と表示へ戻す
        cmds.select(list(reversed(self.nodes)), replace=True)
        self._flush_gui()
        cmds.delete(joint)
        self._select_combo_item(widget.mode_combo, 0)
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("visible")
        )

    def _inspect_multi_attribute_selection(self) -> None:
        """実画面で六行を選択し、直接入力・選択メニュー・一Undoを確認する。"""
        from maya import cmds

        from bd_util.ui import FloatValueStepSpinBox, qt

        widget = self._require_window().widget
        attributes = tuple(
            f"{parent}{axis}"
            for parent in ("translate", "rotate")
            for axis in "XYZ"
        )
        keys = tuple(
            (f"{parent}.{parent}{axis}", kind)
            for parent, kind in (
                ("translate", "distance"),
                ("rotate", "angle"),
            )
            for axis in "XYZ"
        )
        before = {
            name: tuple(cmds.getAttr(f"{node}.{name}") for node in self.nodes)
            for name in attributes
        }
        first = self._row("translate.translateX").name_label
        last = self._row("rotate.rotateZ").name_label
        value_palettes: dict[str, tuple[qt.QtGui.QColor, qt.QtGui.QColor]] = {}
        for path, _kind in keys:
            editor = self._row(path).editor
            if not isinstance(editor, FloatValueStepSpinBox):
                raise AssertionError(f"数値の入力Viewがありません: {path}")
            palette = editor.spin_box.palette()
            value_palettes[path] = (
                palette.color(qt.QPalette.ColorRole.Base),
                palette.color(qt.QPalette.ColorRole.Text),
            )
        widget.table_view.ensureWidgetVisible(first)
        self._flush_gui()
        cmds.flushUndo()

        # 名前欄のドラッグを実際のtable選択として処理する
        self._mouse(
            first, qt.QEvent.Type.MouseButtonPress, first.rect().center()
        )
        end = first.mapFromGlobal(last.mapToGlobal(last.rect().center()))
        self._mouse(first, qt.QEvent.Type.MouseMove, end)
        self._mouse(first, qt.QEvent.Type.MouseButtonRelease, end)
        if widget.table_view.selected_keys() != keys:
            raise AssertionError("六属性のドラッグ選択に失敗しました")
        highlight = widget.table_view.palette().color(
            qt.QPalette.ColorRole.Highlight
        )
        for path, _kind in keys:
            row = self._row(path)
            if row.name_label.contentsMargins().right() != 4:
                raise AssertionError(f"属性名の右余白が不正です: {path}")
            if (
                row.input_indicator.x()
                != row.name_label.x() + row.name_label.width()
                or row.input_indicator.width() != 6
                or row.editor.x()
                != row.input_indicator.x() + row.input_indicator.width()
            ):
                raise AssertionError(
                    f"属性名・接続表示・入力欄の配置が不正です: {path}"
                )
            if (
                row.name_label.palette().color(qt.QPalette.ColorRole.Window)
                != highlight
            ):
                raise AssertionError(f"属性名へ選択色が付きません: {path}")
            editor = row.editor
            assert isinstance(editor, FloatValueStepSpinBox)
            palette = editor.spin_box.palette()
            current = (
                palette.color(qt.QPalette.ColorRole.Base),
                palette.color(qt.QPalette.ColorRole.Text),
            )
            if current != value_palettes[path]:
                raise AssertionError(f"値欄の配色が変わりました: {path}")
        self._capture("25-multi-attribute-selection.png")
        view = self._row("rotate.rotateZ").editor
        if not isinstance(view, FloatValueStepSpinBox):
            raise AssertionError("数値の入力Viewがありません")

        # 実際のWindowsクリックで、初回だけ入力文字を全選択する
        widget.filter_combo.setFocus()
        self._flush_gui()
        value_line_edit = view.spin_box.lineEdit()
        self._native_left_click(value_line_edit)
        self._flush_gui()
        if value_line_edit.selectedText() != value_line_edit.text():
            raise AssertionError("値欄の初回クリックで全選択されません")
        self._mouse(
            value_line_edit,
            qt.QEvent.Type.MouseButtonPress,
            value_line_edit.rect().center(),
        )
        self._mouse(
            value_line_edit,
            qt.QEvent.Type.MouseButtonRelease,
            value_line_edit.rect().center(),
        )
        self._flush_gui()
        if value_line_edit.selectedText():
            raise AssertionError("値欄の再クリックで全選択が解除されません")

        widget.filter_combo.setFocus()
        self._flush_gui()
        step_line_edit = view.step_spin_box.lineEdit()
        self._native_left_click(step_line_edit)
        self._flush_gui()
        if step_line_edit.selectedText() != step_line_edit.text():
            raise AssertionError("Step欄の初回クリックで全選択されません")
        if widget.table_view.selected_keys() != keys:
            raise AssertionError("数値欄のクリックで属性選択が変わりました")
        self._key(view.spin_box, qt.Qt.Key.Key_5, text="5")
        focused = cast(
            Callable[[], qt.QWidget | None],
            getattr(qt.QApplication, "focusWidget"),
        )()
        if (
            not isinstance(focused, qt.QLineEdit)
            or focused.objectName() != "channel_batch_numeric_editor"
        ):
            raise AssertionError("一括入力欄が開きません")
        for name in attributes:
            self._assert_values(name, before[name])
        self._capture("26-multi-attribute-typing.png")
        self._key(focused, qt.Qt.Key.Key_Return)
        self._flush_gui()
        for name in attributes:
            self._assert_values(name, (5.0, 5.0))
        self._capture("27-multi-attribute-applied.png")
        cmds.undo()
        self._flush_gui()
        for name in attributes:
            self._assert_values(name, before[name])
        if widget.table_view.selected_keys() != keys:
            raise AssertionError("Undoで属性選択が失われました")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数属性の数値入力が一Undoになっていません")

        # 選択内の右クリックから全属性をロックし、一回で復元する
        row = self._row("translate.translateX")
        self._open_context_menu(row.name_label)
        lock_menu_action = next(
            action
            for action in row.context_menu.actions()
            if action.text() == "ロック" and action.menu() is not None
        )
        lock_menu = lock_menu_action.menu()
        if lock_menu is None:
            raise AssertionError("ロックのサブメニューがありません")
        lock_action = next(
            action
            for action in lock_menu.actions()
            if action.objectName() == "selected_lock"
        )
        row.context_menu.setActiveAction(lock_menu_action)
        self._key(row.context_menu, qt.Qt.Key.Key_Right)
        if not lock_menu.isVisible():
            raise AssertionError("ロックのサブメニューを開けません")
        lock_menu.setActiveAction(lock_action)
        menu_path = self.output / "28-multi-attribute-menu.png"
        if not lock_menu.grab().save(str(menu_path)):
            raise RuntimeError("選択属性メニューの画像を保存できません")
        self.screenshots.append(str(menu_path))
        self._key(lock_menu, qt.Qt.Key.Key_Return)
        for node in self.nodes:
            for name in attributes:
                if not cmds.getAttr(f"{node}.{name}", lock=True):
                    raise AssertionError(
                        "選択メニューの一括ロックに失敗しました"
                    )
        cmds.undo()
        self._flush_gui()
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数属性のロックが一Undoになっていません")
        self.steps.append(
            "multi_attribute_selection_numeric_input_menu_and_undo"
        )

    def _inspect_multi_value_controls(self) -> None:
        """既存の上下・Slider・bool・enum入力を選択属性へ一括適用する。"""
        from maya import cmds

        from bd_util.ui import (
            BoolCheckBox,
            EnumComboBox,
            FloatSliderSpinBox,
            FloatValueStepSpinBox,
        )

        widget = self._require_window().widget

        # 操作元のStepによる共通増減量を六つの数値属性へ加える
        numeric_paths = (
            "translate.translateX",
            "translate.translateY",
            "translate.translateZ",
            "rotate.rotateX",
            "rotate.rotateY",
            "rotate.rotateZ",
        )
        numeric_keys = tuple(
            (
                self._row(path).row.attribute.path,
                self._row(path).row.attribute.kind,
            )
            for path in numeric_paths
        )
        numeric_before = {
            path: tuple(
                cmds.getAttr(f"{node}.{path.rsplit('.', 1)[-1]}")
                for node in self.nodes
            )
            for path in numeric_paths
        }
        widget.table_view.select_keys(numeric_keys)
        step_editor = self._row("translate.translateX").editor
        if not isinstance(step_editor, FloatValueStepSpinBox):
            raise AssertionError("translateXに値とStepのViewがありません")
        step_editor.setSingleStep(0.5)
        cmds.flushUndo()
        step_editor.spin_box.stepUp()
        self._flush_gui()
        for path in numeric_paths:
            name = path.rsplit(".", 1)[-1]
            expected = tuple(value + 0.5 for value in numeric_before[path])
            self._assert_values(name, expected)
        cmds.undo()
        self._flush_gui()
        for path in numeric_paths:
            self._assert_values(path.rsplit(".", 1)[-1], numeric_before[path])
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数属性の上下操作が一Undoになっていません")

        # Sliderの連続入力で、選択数値を同じ表示値へ揃える
        slider_row = self._row("weight")
        slider_editor = slider_row.editor
        if not isinstance(slider_editor, FloatSliderSpinBox):
            raise AssertionError("weight行にSlider付きViewがありません")
        slider_keys = tuple(
            (row.row.attribute.path, row.row.attribute.kind)
            for row in (slider_row, self._row("translate.translateX"))
        )
        widget.table_view.select_keys(slider_keys)
        cmds.flushUndo()
        slider_editor.slider.setSliderDown(True)
        slider_editor.slider.setValue(600)
        slider_editor.slider.setValue(700)
        slider_editor.slider.setSliderDown(False)
        self._flush_gui()
        self._assert_values("weight", (0.7, 0.7))
        self._assert_values("translateX", (0.7, 0.7))
        cmds.undo()
        self._flush_gui()
        self._assert_values("weight", (0.25, 0.75))
        self._assert_values(
            "translateX", numeric_before["translate.translateX"]
        )
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError(
                "複数属性のSlider操作が一Undoになっていません"
            )

        # boolと互換enumも、それぞれ操作した状態・項目へ揃える
        enabled_row = self._row("enabled")
        visibility_row = self._row("visibility")
        if not isinstance(enabled_row.editor, BoolCheckBox):
            raise AssertionError("enabled行にCheckBoxがありません")
        widget.table_view.select_keys(
            tuple(
                (row.row.attribute.path, row.row.attribute.kind)
                for row in (enabled_row, visibility_row)
            )
        )
        cmds.flushUndo()
        enabled_row.editor.click()
        self._flush_gui()
        self._assert_values("enabled", (True, True))
        self._assert_values("visibility", (True, True))
        cmds.undo()
        self._flush_gui()
        self._assert_values("enabled", (False, True))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数bool属性の入力が一Undoになっていません")

        mode_row = self._row("mode")
        copy_row = self._row("modeCopy")
        if not isinstance(mode_row.editor, EnumComboBox):
            raise AssertionError("mode行にComboBoxがありません")
        widget.table_view.select_keys(
            tuple(
                (row.row.attribute.path, row.row.attribute.kind)
                for row in (mode_row, copy_row)
            )
        )
        cmds.flushUndo()
        self._select_combo_item(mode_row.editor, 3)
        self._assert_values("mode", (10, 10))
        self._assert_values("modeCopy", (10, 10))
        cmds.undo()
        self._flush_gui()
        self._assert_values("mode", (5, -2))
        self._assert_values("modeCopy", (0, 10))
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("複数enum属性の入力が一Undoになっていません")
        self._capture("29-multi-attribute-value-controls.png")
        self.steps.append("multi_attribute_value_controls_and_undo")

    def _inspect_multi_state_controls(self) -> None:
        """表示・lockの直接入力を選択属性へ一括適用する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        self._select_combo_item(widget.mode_combo, 1)
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("all")
        )
        paths = ("translate.translateX", "translate.translateY")
        rows = tuple(self._state_row(path) for path in paths)
        selected = tuple(
            (row.row.attribute.path, row.row.attribute.kind) for row in rows
        )
        widget.table_view.select_keys(selected)

        # 選択行の表示ボタンから、全属性をHideへ揃える
        cmds.flushUndo()
        self._select_radio_button(rows[0].display_buttons["hidden"])
        for name in ("translateX", "translateY"):
            if self._attribute_states(name) != (
                (False, False, False),
                (False, False, False),
            ):
                raise AssertionError(
                    f"選択属性のHide一括操作に失敗しました: {name}"
                )
        self._capture("34-multi-attribute-display-state.png")
        cmds.undo()
        self._flush_gui()
        for name in ("translateX", "translateY"):
            if self._attribute_states(name) != (
                (True, False, False),
                (True, False, False),
            ):
                raise AssertionError("Hide一括操作をUndoで戻せません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("Hide一括操作が一Undoになっていません")

        # lockのSpace入力も選択属性へ適用する
        rows = tuple(self._state_row(path) for path in paths)
        widget.table_view.select_keys(selected)
        cmds.flushUndo()
        self._key(rows[0].lock_check_box, qt.Qt.Key.Key_Space)
        self._flush_gui()
        for name in ("translateX", "translateY"):
            if self._attribute_states(name) != (
                (True, False, True),
                (True, False, True),
            ):
                raise AssertionError("lockの選択属性操作に失敗しました")
        self._capture("35-multi-attribute-lock-state.png")
        cmds.undo()
        self._flush_gui()
        for name in ("translateX", "translateY"):
            if self._attribute_states(name) != (
                (True, False, False),
                (True, False, False),
            ):
                raise AssertionError("lock一括操作をUndoで戻せません")
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("lock一括操作が一Undoになっていません")

        self._select_combo_item(widget.mode_combo, 0)
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("visible")
        )
        self.steps.append("multi_attribute_state_controls_and_undo")

    def _inspect_clipboard_value_transfer(self) -> None:
        """実メニューのCopyと表示条件を含むPaste規則を一Undoまで確認する。"""
        from maya import cmds

        from bd_util.maya.ui import MayaScalarValueClipboard
        from bd_util.ui import qt

        widget = self._require_window().widget
        clipboard = qt.QApplication.clipboard()
        saved = qt.QtCore.QMimeData()
        original_mime = clipboard.mimeData()
        serialized_mime: list[dict[str, str]] = []
        for mime_type in original_mime.formats():
            data = original_mime.data(mime_type)
            saved.setData(mime_type, data)
            serialized_mime.append(
                {
                    "format": mime_type,
                    "data": base64.b64encode(bytes(data)).decode("ascii"),
                }
            )
        original_values = {
            name: tuple(cmds.getAttr(f"{node}.{name}") for node in self.nodes)
            for name in (
                "translateX",
                "translateY",
                "translateZ",
                "weight",
                "enabled",
                "mode",
            )
        }
        original_display_states = {
            f"{node}.{name}": (
                bool(cmds.getAttr(f"{node}.{name}", keyable=True)),
                bool(cmds.getAttr(f"{node}.{name}", channelBox=True)),
            )
            for node in self.nodes
            for name in ("weight", "enabled", "mode")
        }
        try:
            # 選択した一属性だけをCopyし、異なる同型pathへ展開する
            cmds.setAttr(f"{self.nodes[0]}.translateX", 4.25)
            source = self._row("translate.translateX")
            widget.table_view.select_keys(
                ((source.row.attribute.path, source.row.attribute.kind),)
            )
            cmds.flushUndo()
            self._open_context_menu(source.name_label)
            copy_selected = source.context_menu.copy_selected_values_action
            if not copy_selected.isEnabled():
                raise AssertionError("選択属性のCopyが有効になりません")
            copy_selected.trigger()
            source.context_menu.close()
            targets = tuple(
                self._row(path)
                for path in (
                    "translate.translateY",
                    "translate.translateZ",
                )
            )
            widget.table_view.select_keys(
                tuple(
                    (row.row.attribute.path, row.row.attribute.kind)
                    for row in targets
                )
            )
            target = targets[0]
            self._open_context_menu(target.name_label)
            selected_paste = target.context_menu.paste_selected_values_action
            if not selected_paste.isEnabled():
                raise AssertionError(
                    "一つのコピー値を選択属性へ貼る操作が有効になりません"
                )
            target.context_menu.paste_menu.popup(
                target.name_label.mapToGlobal(
                    qt.QPoint(target.name_label.width(), 0)
                )
            )
            self._flush_gui()
            menu_path = self.output / "32-clipboard-value-menu.png"
            if not target.context_menu.paste_menu.grab().save(str(menu_path)):
                raise RuntimeError(
                    "一値を選択属性へ貼るメニュー画像を保存できません"
                )
            self.screenshots.append(str(menu_path))
            with _capture_tool_warnings() as warnings:
                selected_paste.trigger()
                target.context_menu.paste_menu.close()
                target.context_menu.close()
                self._flush_gui()
            self._assert_values(
                "translateX", (4.25, original_values["translateX"][1])
            )
            self._assert_values("translateY", (4.25, 4.25))
            self._assert_values("translateZ", (4.25, 4.25))
            if warnings:
                raise AssertionError(
                    f"選択属性Pasteで警告が出ました: {warnings}"
                )
            cmds.undo()
            self._flush_gui()
            self._assert_values(
                "translateX", (4.25, original_values["translateX"][1])
            )
            self._assert_values("translateY", original_values["translateY"])
            self._assert_values("translateZ", original_values["translateZ"])
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError(
                    "一値から選択属性へのPasteが一回のUndoになっていません"
                )

            # 選択属性だけをCopyし、Copy元と同じpathへ貼り付ける
            rows = tuple(
                self._row(path) for path in ("weight", "enabled", "mode")
            )
            widget.table_view.select_keys(
                tuple(
                    (row.row.attribute.path, row.row.attribute.kind)
                    for row in rows
                )
            )
            cmds.flushUndo()
            widget.edit_menu.aboutToShow.emit()
            if not widget.copy_selected_values_action.isEnabled():
                raise AssertionError("選択属性のCopyが有効になりません")
            widget.copy_selected_values_action.trigger()
            transfer = MayaScalarValueClipboard().read()
            copied = {
                snapshot.path: snapshot.value
                for snapshot in transfer.nodes[0].values
            }
            expected = {"weight": 0.25, "enabled": False, "mode": 5}
            if any(
                copied.get(path) != value for path, value in expected.items()
            ):
                raise AssertionError(f"選択属性のCopy値が不正です: {copied}")
            if len(copied) != len(expected):
                raise AssertionError("選択外の属性までCopyされています")
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError("CopyでUndo履歴が増えました")

            # Copy後のsceneを変え、snapshot値が全選択nodeへ貼られることを確認する
            for node in self.nodes:
                cmds.setAttr(f"{node}.weight", 0.9)
                cmds.setAttr(f"{node}.enabled", True)
                cmds.setAttr(f"{node}.mode", 10)
            cmds.flushUndo()
            target_row = self._row("translate.translateX")
            widget.table_view.select_keys(
                (
                    (
                        target_row.row.attribute.path,
                        target_row.row.attribute.kind,
                    ),
                )
            )
            self._open_context_menu(target_row.name_label)
            paste_action = target_row.context_menu.paste_copied_values_action
            if not paste_action.isEnabled():
                raise AssertionError("対応clipboardのPasteが有効になりません")
            with _capture_tool_warnings() as warnings:
                paste_action.trigger()
                target_row.context_menu.close()
                self._flush_gui()
            self._assert_values("weight", (0.25, 0.25))
            self._assert_values("enabled", (False, False))
            self._assert_values("mode", (5, 5))
            if warnings:
                raise AssertionError(
                    f"同path Pasteで警告が出ました: {warnings}"
                )

            # 貼り付け後の全属性CopyをMaya再起動後のOS clipboard検証へ残す
            widget.edit_menu.aboutToShow.emit()
            if not widget.copy_all_values_action.isEnabled():
                raise AssertionError(
                    "基準nodeの全属性値Copyが有効になりません"
                )
            widget.copy_all_values_action.trigger()
            copied = {
                snapshot.path: snapshot.value
                for snapshot in MayaScalarValueClipboard()
                .read()
                .nodes[0]
                .values
            }
            if len(copied) <= len(expected):
                raise AssertionError("全対応属性がCopyされていません")
            cmds.undo()
            self._flush_gui()
            self._assert_values("weight", (0.9, 0.9))
            self._assert_values("enabled", (True, True))
            self._assert_values("mode", (10, 10))
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError("Pasteが一回のUndoになっていません")

            # 基準nodeの表示状態でpathを決め、他のnodeにも同じpathを貼る
            cmds.setAttr(f"{self.nodes[0]}.weight", keyable=True)
            cmds.setAttr(f"{self.nodes[0]}.enabled", keyable=False)
            cmds.setAttr(f"{self.nodes[0]}.enabled", channelBox=True)
            cmds.setAttr(f"{self.nodes[0]}.mode", keyable=False)
            cmds.setAttr(f"{self.nodes[0]}.mode", channelBox=False)
            cmds.setAttr(f"{self.nodes[1]}.weight", keyable=False)
            cmds.setAttr(f"{self.nodes[1]}.weight", channelBox=False)
            cmds.setAttr(f"{self.nodes[1]}.enabled", keyable=False)
            cmds.setAttr(f"{self.nodes[1]}.enabled", channelBox=False)
            cmds.setAttr(f"{self.nodes[1]}.mode", keyable=True)
            self._flush_gui()
            target_row = self._row("translate.translateX")
            self._open_context_menu(target_row.name_label)
            expected_labels = (
                "コピー元と同じ属性：全て",
                "コピー元と同じ属性：Keyable + ChannelBox",
                "コピー元と同じ属性：Keyable",
                "コピー元と同じ属性：ChannelBox",
                "コピー元と同じ属性：Hide",
            )
            actual_labels = tuple(
                action.text()
                for action in target_row.context_menu.paste_copied_values_actions.values()
            )
            if actual_labels != expected_labels:
                raise AssertionError(
                    f"表示状態Pasteメニューが不正です: {actual_labels}"
                )
            target_row.context_menu.paste_menu.popup(
                target_row.name_label.mapToGlobal(
                    qt.QPoint(target_row.name_label.width(), 0)
                )
            )
            self._flush_gui()
            filter_menu_path = self.output / "33-clipboard-filter-menu.png"
            if not target_row.context_menu.paste_menu.grab().save(
                str(filter_menu_path)
            ):
                raise RuntimeError(
                    "表示状態でPaste対象を選ぶメニュー画像を保存できません"
                )
            self.screenshots.append(str(filter_menu_path))
            cmds.flushUndo()
            with _capture_tool_warnings() as warnings:
                target_row.context_menu.paste_copied_values_actions[
                    "channel_box"
                ].trigger()
                target_row.context_menu.paste_menu.close()
                target_row.context_menu.close()
                self._flush_gui()
            self._assert_values("weight", (0.9, 0.9))
            self._assert_values("enabled", (False, False))
            self._assert_values("mode", (10, 10))
            if warnings:
                raise AssertionError(
                    f"表示状態Pasteで警告が出ました: {warnings}"
                )
            cmds.undo()
            self._flush_gui()
            self._assert_values("enabled", (True, True))
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError(
                    "表示状態Pasteが一回のUndoになっていません"
                )
        finally:
            if os.environ.get(_PREPARE_RESTART_VARIABLE) == "1":
                _write_json(
                    self.output / "clipboard-original.json",
                    serialized_mime,
                )
            else:
                clipboard.setMimeData(saved)
            for name, values in original_values.items():
                for node, value in zip(self.nodes, values, strict=True):
                    cmds.setAttr(f"{node}.{name}", value)
            for path, state in original_display_states.items():
                cmds.setAttr(path, keyable=state[0])
                cmds.setAttr(path, channelBox=state[1])
            cmds.flushUndo()
            self._flush_gui()
        self.steps.append("clipboard_copy_and_filtered_paste_modes")

    def _inspect_state_sweep(self) -> None:
        """実画面で三行をなぞり、即時反映、絞り込み保留と一回Undoを確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        self._select_combo_item(widget.mode_combo, 1)
        self._select_combo_item(
            widget.filter_combo, widget.filter_combo.findData("keyable")
        )
        first = self._state_row("translate.translateX").display_buttons[
            "hidden"
        ]
        last = self._state_row("translate.translateZ").display_buttons[
            "hidden"
        ]
        self._flush_gui()
        rows = widget.row_widgets
        start = qt.QPoint(8, first.height() // 2)
        end = first.mapFromGlobal(
            last.mapToGlobal(qt.QPoint(8, last.height() // 2))
        )
        cmds.flushUndo()
        self._mouse(first, qt.QEvent.Type.MouseButtonPress, start)
        self._mouse(first, qt.QEvent.Type.MouseMove, end)
        self._flush_gui()
        if not widget.state_sweep.is_active or widget.row_widgets != rows:
            raise AssertionError(
                "なぞり中に操作が終了、または行が再構築されました"
            )
        for attribute in ("translateX", "translateY", "translateZ"):
            if (
                self._attribute_states(attribute)
                != ((False, False, False),) * 2
            ):
                raise AssertionError(
                    f"途中の行を含む状態変更に失敗: {attribute}"
                )
        self._capture("19-state-sweep-during-drag.png")
        self._mouse(first, qt.QEvent.Type.MouseButtonRelease, end)
        self._flush_gui()
        if widget.state_sweep.is_active or any(
            row.row.attribute.name.startswith("translate")
            for row in widget.row_widgets
        ):
            raise AssertionError("なぞり終了後の絞り込みが反映されません")
        self._capture("20-state-sweep-after-release.png")
        cmds.undo()
        self._flush_gui()
        for attribute in ("translateX", "translateY", "translateZ"):
            if (
                self._attribute_states(attribute)
                != ((True, False, False),) * 2
            ):
                raise AssertionError(
                    f"一回のUndoで元に戻りません: {attribute}"
                )
        if not cmds.undoInfo(query=True, undoQueueEmpty=True):
            raise AssertionError("なぞり操作が複数のUndoに分かれています")
        cmds.redo()
        self._flush_gui()
        for attribute in ("translateX", "translateY", "translateZ"):
            if (
                self._attribute_states(attribute)
                != ((False, False, False),) * 2
            ):
                raise AssertionError(
                    f"一回のRedoで再適用できません: {attribute}"
                )
        cmds.undo()
        self._flush_gui()
        self.steps.append("radio_sweep_filter_deferral_and_single_undo_redo")
        self._select_combo_item(widget.mode_combo, 0)

    def _inspect_lock_sweep(self) -> None:
        """実画面でlock列を往復し、複数行のロック・解除とUndoを確認する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        self._select_combo_item(widget.mode_combo, 1)
        for locked in (True, False):
            first = self._state_row("translate.translateX").lock_check_box
            last = self._state_row("translate.translateZ").lock_check_box
            start = qt.QPoint(8, first.height() // 2)
            end = first.mapFromGlobal(
                last.mapToGlobal(qt.QPoint(8, last.height() // 2))
            )
            cmds.flushUndo()
            self._mouse(first, qt.QEvent.Type.MouseButtonPress, start)
            self._mouse(first, qt.QEvent.Type.MouseMove, end)
            self._mouse(first, qt.QEvent.Type.MouseMove, start)
            self._flush_gui()
            if not widget.lock_sweep.is_active:
                raise AssertionError("lockなぞりが途中で終了しました")
            for attribute in ("translateX", "translateY", "translateZ"):
                if (
                    self._attribute_states(attribute)
                    != ((True, False, locked),) * 2
                ):
                    raise AssertionError(
                        f"lockなぞりの反映に失敗: {attribute}"
                    )
            self._capture(f"21-lock-sweep-{locked}.png")
            self._mouse(first, qt.QEvent.Type.MouseButtonRelease, start)
            if widget.controller.state_edit_session.is_editing:
                raise AssertionError("lockなぞりのUndoが終了していません")
            cmds.undo()
            self._flush_gui()
            for attribute in ("translateX", "translateY", "translateZ"):
                if (
                    self._attribute_states(attribute)
                    != ((True, False, not locked),) * 2
                ):
                    raise AssertionError(f"lockの一回Undoに失敗: {attribute}")
            if not cmds.undoInfo(query=True, undoQueueEmpty=True):
                raise AssertionError("lockなぞりが複数のUndoに分かれています")
            cmds.redo()
            self._flush_gui()
            for attribute in ("translateX", "translateY", "translateZ"):
                if (
                    self._attribute_states(attribute)
                    != ((True, False, locked),) * 2
                ):
                    raise AssertionError(f"lockの一回Redoに失敗: {attribute}")
        self.steps.append("lock_sweep_round_trip_and_single_undo_redo")
        self._select_combo_item(widget.mode_combo, 0)

    def _close(self) -> None:
        """Maya側のclose操作からworkspaceControlごと完全破棄する。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME, edit=True, close=True
        )
        self.steps.append("close")

    def _reopen(self) -> None:
        """close後のcallback解放を確認し、新しいWindowを表示する。"""
        from bd_tools import bd_channel_box
        from bd_util.ui import FloatValueStepSpinBox, qt

        if self.window is not None and qt.isValid(self.window):
            raise AssertionError("close後にWindowが破棄されていません")
        if self._callback_counts() != self.baseline_callbacks:
            raise AssertionError("close後にnode callbackが残っています")
        self.window = bd_channel_box.show()
        self._flush_gui()
        if self.window.widget.wheel_menu.settings.override is not False:
            raise AssertionError("再表示後にホイール編集設定を復元できません")
        step = self._row("translate.translateX").editor
        if (
            not isinstance(step, FloatValueStepSpinBox)
            or step.singleStep() != _PERSISTED_STEP
        ):
            raise AssertionError("再表示後に属性Stepを復元できません")
        self.steps.append("reopen_without_callback_leak")

    def _change_selection(self) -> None:
        """異なる選択へ切り替えて追従処理を実行する。"""
        from maya import cmds

        cmds.select(self.nodes[1], replace=True)
        self.steps.append("change_selection")

    def _close_for_reload(self) -> None:
        """選択追従を確認し、標準Mayaだけのcallback基準値を取り直す。"""
        from bd_tools import bd_channel_box

        window = self._require_window()
        names = window.widget.controller.node_names
        if len(names) != 1 or names[0].rsplit("|", 1)[-1] != self.nodes[1]:
            raise AssertionError(f"新しい選択へ追従していません: {names}")
        self._capture("02-single-selection.png")
        bd_channel_box.dispose()

    def _reopen_for_reload(self) -> None:
        """現在の選択でcallback基準値を記録し、reload対象を表示する。"""
        from bd_tools import bd_channel_box

        self.baseline_callbacks = self._callback_counts()
        self.window = bd_channel_box.show()
        self._reload_open_callbacks = self._callback_counts()

    def _reload(self) -> None:
        """表示中のWindowを含めてutilとtoolsをreloadする。"""
        import bd_tools

        bd_tools.reload_package(reload_util=True)
        self.steps.append("reload_util_and_tools")

    def _show_after_reload(self) -> None:
        """古いWindowが消え、開いていたWindowだけが自動再表示されたことを確認する。"""
        from bd_tools.bd_channel_box import ui
        from bd_util.ui import qt

        if self.window is not None and qt.isValid(self.window):
            raise AssertionError("reload後に古いWindowが残っています")
        window = ui._controller.window
        if window is None or not qt.isValid(window):
            raise AssertionError("reload後にWindowが自動再表示されていません")
        if self._callback_counts() != self._reload_open_callbacks:
            raise AssertionError("reload後のnode callback数が一致しません")
        self.window = window
        self.steps.append("reopened_after_reload")

    def _capture_after_reload(self) -> None:
        """reload後の表示結果を保存し、負荷測定前に入力Windowを終了する。"""
        from bd_tools import bd_channel_box
        from bd_util.ui import FloatValueStepSpinBox

        wheel = self._require_window().widget.wheel_menu
        if wheel.settings.override is not False:
            raise AssertionError("reload後にホイール編集設定を復元できません")
        step = self._row("translate.translateX").editor
        if (
            not isinstance(step, FloatValueStepSpinBox)
            or step.singleStep() != _PERSISTED_STEP
        ):
            raise AssertionError("reload後に属性Stepを復元できません")
        self._capture("03-after-reload.png")
        bd_channel_box.dispose()

    def _benchmark(self) -> None:
        """10ノード・30追加属性で生成、一括入力、選択切替を計測する。"""
        from maya import cmds

        from bd_tools import bd_channel_box
        from bd_util.ui import FloatValueStepSpinBox

        cmds.file(new=True, force=True)
        self.nodes = []
        for node_index in range(10):
            node = cmds.createNode(
                "transform", name=f"bdChannelBoxBench{node_index}"
            )
            for attribute_index in range(30):
                cmds.addAttr(
                    node,
                    longName=f"field{attribute_index:02d}",
                    attributeType="double",
                    keyable=True,
                )
            self.nodes.append(node)
        cmds.select(self.nodes, replace=True)
        self._flush_gui()
        baseline_count = sum(self._callback_counts().values())

        # 起動時の行構築とQtへの表示更新を同じ測定区間へ含める
        started = time.perf_counter()
        self.window = bd_channel_box.show()
        self._flush_gui()
        self.measurements["create_window_ms"] = round(
            (time.perf_counter() - started) * 1000, 3
        )
        self.measurements["nodes"] = len(self.nodes)
        self.measurements["rows"] = len(self.window.widget.row_widgets)
        self.measurements["node_callbacks_added"] = (
            sum(self._callback_counts().values()) - baseline_count
        )
        row = self._row("field00")
        if not isinstance(row.editor, FloatValueStepSpinBox):
            raise AssertionError("負荷測定用float属性のViewがありません")
        started = time.perf_counter()
        row.editor.spin_box.setValue(0.5)
        self._flush_gui()
        self.measurements["edit_ten_targets_ms"] = round(
            (time.perf_counter() - started) * 1000, 3
        )
        self._assert_values("field00", (0.5,) * 10)

        # 行数の違いによる値同期の負荷を、warm-up後の中央値で比較する
        for selected in ("keyable", "all"):
            self.window.widget.controller.set_attribute_filter(selected)
            self._flush_gui()
            view = self._row("field00").editor
            if not isinstance(view, FloatValueStepSpinBox):
                raise AssertionError("負荷測定用float属性のViewがありません")
            samples: list[float] = []
            for index in range(11):
                started = time.perf_counter()
                view.spin_box.setValue(float(index + 1))
                self._flush_gui()
                elapsed = (time.perf_counter() - started) * 1000
                if index >= 2:
                    samples.append(elapsed)
            self.measurements[f"edit_{selected}_rows"] = len(
                self.window.widget.row_widgets
            )
            self.measurements[f"edit_{selected}_median_ms"] = round(
                statistics.median(samples), 3
            )
            self._assert_values("field00", (11.0,) * 10)
        self.window.widget.controller.set_attribute_filter("visible")
        self._flush_gui()

        # 全選択から1ノードへの切替と古い入力行の破棄を計測する
        started = time.perf_counter()
        cmds.select(self.nodes[-1], replace=True)
        self._flush_gui()
        self.measurements["selection_to_one_node_ms"] = round(
            (time.perf_counter() - started) * 1000, 3
        )
        if len(self.window.widget.controller.node_names) != 1:
            raise AssertionError("負荷測定時に選択追従が完了していません")
        self._benchmark_selection()
        self.steps.append("benchmark_10_nodes_30_attributes")

    def _benchmark_selection(self) -> None:
        """代表ノードを切り替え、行の破棄と描画まで含む中央値を記録する。"""
        from maya import cmds

        from bd_tools.bd_channel_box.controller import (
            ChannelAttributeFilter,
            ChannelBoxMode,
        )

        widget = self._require_window().widget
        cases: tuple[
            tuple[int, ChannelBoxMode, ChannelAttributeFilter], ...
        ] = (
            (1, "values", "visible"),
            (1, "values", "all"),
            (10, "values", "all"),
            (1, "states", "all"),
        )
        for count, mode, selected in cases:
            widget.controller.set_mode(mode)
            widget.controller.set_attribute_filter(selected)
            self._flush_gui()
            samples: list[float] = []
            for index in range(9):
                targets = (
                    self.nodes if index % 2 else list(reversed(self.nodes))
                )[:count]
                started = time.perf_counter()
                cmds.select(targets, replace=True)
                self._flush_gui()
                elapsed = (time.perf_counter() - started) * 1000
                names = widget.controller.node_names
                representative = widget.controller.representative_node_name
                if (
                    len(names) != count
                    or names[0].rsplit("|", 1)[-1] != targets[0]
                    or representative is None
                    or representative.rsplit("|", 1)[-1] != targets[-1]
                ):
                    raise AssertionError("計測中に選択追従が完了していません")
                if index >= 2:
                    samples.append(elapsed)
            key = f"selection_{mode}_{selected}_{count}_nodes"
            self.measurements[f"{key}_median_ms"] = round(
                statistics.median(samples), 3
            )
            self.measurements[f"{key}_rows"] = len(widget.row_widgets)
        self._assert_values("field00", (11.0,) * len(self.nodes))

    def _inspect_input_colors(self) -> None:
        """Maya本体で接続種類・ロック色と上下の隙間を確認して撮影する。"""
        from maya import cmds

        from bd_util.ui import qt

        widget = self._require_window().widget
        widget.controller.set_mode("values")
        widget.controller.set_attribute_filter("visible")
        cmds.file(new=True, force=True)
        target = cmds.createNode("transform", name="bdChannelBoxInputColors")
        driver = cmds.createNode("transform", name="bdChannelBoxInputDriver")
        cmds.currentTime(5)
        cmds.setKeyframe(target + ".translateX", time=5, value=5)
        cmds.setKeyframe(target + ".translateY", time=1, value=1)
        cmds.connectAttr(driver + ".translateZ", target + ".translateZ")
        blend = cmds.createNode("pairBlend")
        constraint = cmds.createNode("scaleConstraint")
        cmds.connectAttr(blend + ".outRotate", target + ".rotate")
        cmds.connectAttr(constraint + ".constraintScale", target + ".scale")
        cmds.setAttr(target + ".visibility", lock=True)
        cmds.select(target, replace=True)
        self._flush_gui()
        expected = (
            ("translate.translateX", "#CD2729"),
            ("translate.translateY", "#DD727A"),
            ("translate.translateZ", "#F1F1A5"),
            ("rotate.rotateX", "#ACF1AC"),
            ("rotate.rotateY", "#ACF1AC"),
            ("rotate.rotateZ", "#ACF1AC"),
            ("scale.scaleX", "#A3CBF0"),
            ("scale.scaleY", "#A3CBF0"),
            ("scale.scaleZ", "#A3CBF0"),
            ("visibility", "#5C6874"),
        )
        for path, color in expected:
            indicator = self._row(path).input_indicator
            image = indicator.grab().toImage()
            background = (
                indicator.palette()
                .color(qt.QPalette.ColorRole.Window)
                .name()
                .upper()
            )
            actual = (
                image.pixelColor(image.width() // 2, image.height() // 2)
                .name()
                .upper()
            )
            if actual != (background if color is None else color):
                raise AssertionError(
                    f"入力接続の帯色が不正です: {path}: {actual} != {color}"
                )
            for y in (0, image.height() - 1):
                edge = image.pixelColor(image.width() // 2, y).name().upper()
                if edge != background:
                    raise AssertionError(
                        f"入力接続の上下余白が不正です: {path}: {edge}"
                    )
        self._capture("39-input-connection-colors.png")
        self.steps.append("input_connection_and_lock_colors")

        # 特殊な駆動元を一つのtransformへ置いて、新しい色を実画面で照合する
        target = cmds.createNode("transform", name="bdChannelBoxSpecialColors")
        cmds.select(target, replace=True)
        cmds.currentTime(1)
        cmds.setKeyframe(target + ".scaleX", time=1, value=1)
        cmds.setKeyframe(target + ".scaleX", time=10, value=2)
        cmds.timeEditorComposition("ProbeComposition", createTrack=True)
        cmds.timeEditorClip(
            "ProbeClip",
            addSelectedObjects=True,
            type=["animCurveTU"],
            track="ProbeComposition:0",
        )
        driver = cmds.createNode("transform", name="bdChannelBoxSpecialDriver")
        cmds.addAttr(
            driver, longName="control", attributeType="double", keyable=True
        )
        cmds.setDrivenKeyframe(
            target + ".translateX",
            currentDriver=driver + ".control",
            value=5,
        )
        cmds.expression(
            string=f"{target}.translateY = {driver}.translateY * 2;"
        )
        cmds.setKeyframe(target + ".translateZ", time=1, value=1)
        cmds.mute(target + ".translateZ")
        layer = cmds.animLayer("ProbeLayer", attribute=[target + ".rotateZ"])
        cmds.setKeyframe(target + ".rotateZ", time=1, value=5, animLayer=layer)
        cmds.setAttr(target + ".rotateY", keyable=False, channelBox=True)
        cmds.setKeyframe(target + ".scaleY", time=1, value=2)
        cmds.setAttr(target + ".scaleY", 5)
        cmds.select(target, replace=True)
        self._flush_gui()
        for path, color in (
            ("translate.translateX", "#5099DA"),
            ("translate.translateY", "#CBA5F1"),
            ("translate.translateZ", "#BFA182"),
            ("rotate.rotateZ", "#4DB6AC"),
            ("rotate.rotateY", "#949494"),
            ("scale.scaleX", "#FFCC80"),
            ("scale.scaleY", "#FDCBC4"),
        ):
            indicator = self._row(path).input_indicator
            image = indicator.grab().toImage()
            actual = (
                image.pixelColor(image.width() // 2, image.height() // 2)
                .name()
                .upper()
            )
            if actual != color:
                raise AssertionError(
                    f"特殊入力の帯色が不正です: {path}: {actual} != {color}"
                )
        self._capture("40-special-input-colors.png")
        self.steps.append("special_input_colors")

    def _inspect_connected_values(self) -> None:
        """実画面の値欄で時間キー・SDK・LayerとAuto Key・Undoを照合する。"""
        from maya import cmds

        from bd_util.ui import FloatSliderSpinBox, FloatValueStepSpinBox

        widget = self._require_window().widget
        widget.controller.set_mode("values")
        widget.controller.set_attribute_filter("visible")
        cmds.autoKeyframe(state=False)
        cmds.file(new=True, force=True)
        for auto_key in (False, True):
            target = cmds.createNode(
                "transform", name=f"bdChannelBoxConnected{int(auto_key)}"
            )
            driver = cmds.createNode("transform", name=target + "Driver")
            for attribute in ("timeValue", "sdkValue", "layerValue"):
                cmds.addAttr(
                    target,
                    longName=attribute,
                    attributeType="double",
                    minValue=0,
                    maxValue=10,
                    keyable=True,
                )
            cmds.setKeyframe(target + ".timeValue", time=1, value=1)
            cmds.setKeyframe(target + ".timeValue", time=10, value=10)
            cmds.setDrivenKeyframe(
                target + ".sdkValue",
                currentDriver=driver + ".translateX",
                driverValue=0,
                value=1,
            )
            cmds.setDrivenKeyframe(
                target + ".sdkValue",
                currentDriver=driver + ".translateX",
                driverValue=10,
                value=5,
            )
            cmds.setKeyframe(target + ".layerValue", time=1, value=1)
            layer = cast(
                str,
                cmds.animLayer(
                    target + "Layer", attribute=target + ".layerValue"
                ),
            )
            cmds.setKeyframe(
                target + ".layerValue", time=1, value=2, animLayer=layer
            )
            root = cast(str, cmds.animLayer(query=True, root=True))
            cmds.animLayer(root, edit=True, selected=False)
            cmds.animLayer(layer, edit=True, selected=True, preferred=True)
            cmds.pointConstraint(driver, target)
            cmds.currentTime(5)
            cmds.select(target, replace=True)
            cmds.autoKeyframe(state=auto_key)
            self._flush_gui()

            # tooltipを表示せず、禁止したconstraintの値欄と内部の理由を維持する
            constrained = self._row("translate.translateX")
            assert isinstance(constrained.editor, FloatValueStepSpinBox)
            assert not constrained.editor.spin_box.isEnabled()
            assert constrained.row.binding.target_states[0].reason
            assert constrained.editor.step_spin_box.toolTip() == ""
            for attribute in ("timeValue", "sdkValue", "layerValue"):
                row = self._row(attribute)
                assert isinstance(row.editor, FloatSliderSpinBox)
                assert row.editor.spin_box.isEnabled()
                assert row.name_label.toolTip() == ""
                assert row.input_indicator.toolTip() == ""
                assert row.editor.toolTip() == ""
                description = row.row.binding.target_states[0].edit_description
                assert description is not None
                assert (
                    "SDK" in description
                    if attribute == "sdkValue"
                    else "Auto Key" in description
                )
                if attribute == "layerValue":
                    assert layer in description
                    curves = cast(
                        list[str],
                        cmds.animLayer(layer, query=True, animCurves=True),
                    )
                else:
                    curves = cmds.keyframe(
                        target + "." + attribute, query=True, name=True
                    )
                assert curves
                before = cmds.getAttr(target + "." + attribute)
                original = cmds.keyframe(
                    curves[0], query=True, valueChange=True
                )
                cmds.flushUndo()

                # 実際の数値Viewへ入力し、保存方式と一回Undoを確認する
                row.editor.spin_box.setValue(7)
                self._flush_gui()
                assert cmds.getAttr(target + "." + attribute) == 7
                if attribute == "sdkValue" or not auto_key:
                    assert (
                        cmds.keyframe(curves[0], query=True, valueChange=True)
                        == original
                    )
                else:
                    assert (
                        cmds.keyframe(
                            curves[0],
                            query=True,
                            time=(5, 5),
                            keyframeCount=True,
                        )
                        == 1
                    )
                cmds.undo()
                self._flush_gui()
                assert cmds.getAttr(target + "." + attribute) == before
                assert cmds.undoInfo(query=True, undoQueueEmpty=True)
                cmds.redo()
                self._flush_gui()
                assert cmds.getAttr(target + "." + attribute) == 7

            self._capture(f"41-connected-values-auto-key-{int(auto_key)}.png")
            cmds.setAttr(driver + ".translateX", 10)
            assert cmds.getAttr(target + ".sdkValue") == 5
            self.steps.append(f"connected_values_auto_key_{int(auto_key)}")
            cmds.autoKeyframe(state=False)

    def _inspect_connected_drag(self) -> None:
        """時刻変更で接続属性のSlider操作を終了し、次の時刻への入力を防ぐ。"""
        from maya import cmds

        from bd_util.ui import FloatSliderSpinBox

        widget = self._require_window().widget
        cmds.select("bdChannelBoxConnected1", replace=True)
        cmds.currentTime(5)
        cmds.autoKeyframe(state=True)
        self._flush_gui()
        row = self._row("timeValue")
        assert isinstance(row.editor, FloatSliderSpinBox)
        slider = row.editor.slider
        slider.setSliderDown(True)
        slider.setValue(slider.maximum() * 4 // 10)
        assert widget.controller.value_edit_session.is_editing
        cmds.currentTime(6)
        self._flush_gui()
        assert not widget.controller.value_edit_session.is_editing
        assert not slider.isSliderDown()
        assert (
            cmds.keyframe(
                "bdChannelBoxConnected1.timeValue",
                query=True,
                time=(6, 6),
                keyframeCount=True,
            )
            == 0
        )
        cmds.autoKeyframe(state=False)
        self.steps.append("connected_drag_finishes_at_time_change")

    def _inspect_pose_set_docking(self) -> None:
        """姿勢維持Windowの浮動表示、ドッキング、再利用をMaya本体で調べる。"""
        from maya import cmds

        from bd_tools import bd_rotation_preserving_pose as rotation_set_ui

        node = cmds.createNode("joint", name="poseSetDockTarget")
        cmds.select(node, replace=True)
        window = rotation_set_ui.show("jointOrient")
        self._flush_gui()
        name = rotation_set_ui.WORKSPACE_CONTROL_NAME
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError("姿勢維持workspaceControlがありません")
        if not cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError(
                "姿勢維持Windowの初回表示が浮動状態ではありません"
            )
        if window.rotation_page.target() != "jointOrient":
            raise AssertionError("メニュー指定の回転属性が反映されません")
        self.steps.append("pose_set_floating_and_target")

        cmds.workspaceControl(
            name, edit=True, dockToMainWindow=("right", True)
        )
        self._flush_gui()
        if cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("姿勢維持WindowをMayaへドッキングできません")
        if rotation_set_ui.show("rotate") is not window:
            raise AssertionError("再表示で姿勢維持Windowが重複しました")
        self._flush_gui()
        if window.rotation_page.target() != "rotate":
            raise AssertionError("再表示時の回転属性が反映されません")
        cmds.workspaceControl(name, edit=True, floating=True)
        self._flush_gui()
        if not cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("姿勢維持Windowを浮動状態へ戻せません")
        self.steps.append("pose_set_docks_and_reuses_window")

    def _prepare_pose_set_restart(self) -> None:
        """姿勢維持dockの浮動配置を保存し、再起動検証へ渡す。"""
        from maya import cmds

        from bd_tools import bd_rotation_preserving_pose as rotation_set_ui

        name = rotation_set_ui.WORKSPACE_CONTROL_NAME
        cmds.workspaceControl(
            name, edit=True, floating=True, resizeWidth=360, resizeHeight=250
        )
        self._flush_gui()
        geometry = rotation_set_ui.show().window().geometry().getRect()
        cmds.workspaceLayoutManager(save=True)
        cmds.savePrefs(general=True, uiLayout=True)
        _write_json(
            self.output / "prepared-restart.json",
            {
                "maya_version": str(cmds.about(version=True)),
                "control_name": name,
                "geometry": geometry,
            },
        )
        self.steps.append("save_pose_set_dock_for_restart")

    def _inspect_pose_set_restart(self) -> None:
        """MayaのuiScriptによる姿勢維持dockの復元と再利用を確かめる。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools import bd_rotation_preserving_pose as rotation_set_ui
        from bd_tools.bd_rotation_preserving_pose.dock_window import (
            RotationSetDockWindow,
        )

        self._flush_gui()
        name = rotation_set_ui.WORKSPACE_CONTROL_NAME
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError("Maya再起動で姿勢維持dockが復元されません")
        windows = [
            widget
            for widget in qt.QApplication.allWidgets()
            if isinstance(widget, RotationSetDockWindow)
        ]
        if len(windows) != 1:
            raise AssertionError(
                f"姿勢維持Windowの復元数が不正です: {len(windows)}"
            )
        window = windows[0]
        if not cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("姿勢維持Windowの浮動配置が復元されません")
        saved = json.loads(
            (self.output / "prepared-restart.json").read_text(encoding="utf-8")
        )
        geometry = window.window().geometry().getRect()
        if any(
            abs(left - right) > 40
            for left, right in zip(geometry, saved["geometry"])
        ):
            raise AssertionError(
                "姿勢維持Windowの保存配置と復元結果が異なります: "
                f"{saved['geometry']} -> {geometry}"
            )
        if rotation_set_ui.show() is not window:
            raise AssertionError("復元後の再表示でWindowが重複しました")
        self.steps.append("maya_restart_restores_pose_set_dock")

    def _inspect_child_set_tabs(self) -> None:
        """回転からの初回起動と共通dockのタブ別浮動サイズを調べる。"""
        from maya import cmds

        from bd_tools import bd_child_compensated_set as child_set_ui
        from bd_tools.bd_child_compensated_set.dock_window import (
            ROTATION_INITIAL_HEIGHT,
            ROTATION_INITIAL_WIDTH,
            TRANSLATE_INITIAL_HEIGHT,
            TRANSLATE_INITIAL_WIDTH,
        )

        name = child_set_ui.WORKSPACE_CONTROL_NAME
        window = child_set_ui.show("rotation", "rotateAxis")
        self._flush_gui()
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError("子維持の共通workspaceControlがありません")
        if not cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("子維持の初回表示が浮動状態ではありません")
        if window.tabs.currentIndex() != 1:
            raise AssertionError("回転メニューで回転タブが選ばれません")
        if window.rotation_page.target() != "rotateAxis":
            raise AssertionError("右クリックした回転属性が反映されません")
        self._capture_child_set_window("child-set-rotation.png", window)
        width, height = self._child_set_floating_size(name, window)
        if (
            abs(width - ROTATION_INITIAL_WIDTH) > 1
            or abs(height - ROTATION_INITIAL_HEIGHT) > 1
        ):
            raise AssertionError(
                f"回転タブの初回サイズが不正です: {width}x{height}"
            )

        if child_set_ui.show("translate", "translate") is not window:
            raise AssertionError("移動メニューが別Windowを作成しました")
        self._flush_gui()
        if window.tabs.currentIndex() != 0:
            raise AssertionError("移動メニューで移動タブが選ばれません")
        width, height = self._child_set_floating_size(name, window)
        if (
            abs(width - TRANSLATE_INITIAL_WIDTH) > 1
            or abs(height - TRANSLATE_INITIAL_HEIGHT) > 1
        ):
            raise AssertionError(
                f"回転メニュー初回起動後の移動サイズが不正です: {width}x{height}"
            )
        self.steps.append("child_set_rotation_first_keeps_translate_default")
        self._capture_child_set_window("child-set-translate.png", window)

        cmds.workspaceControl(
            name, edit=True, resizeWidth=380, resizeHeight=245
        )
        self._flush_gui()
        translate_size = self._child_set_floating_size(name, window)
        if child_set_ui.show("rotation", "rotateAxis") is not window:
            raise AssertionError("回転メニューが別Windowを作成しました")
        self._flush_gui()

        cmds.workspaceControl(
            name, edit=True, resizeWidth=420, resizeHeight=350
        )
        self._flush_gui()
        rotation_size = self._child_set_floating_size(name, window)
        child_set_ui.show("translate", "translate")
        self._flush_gui()
        width, height = self._child_set_floating_size(name, window)
        if (width, height) != translate_size:
            raise AssertionError(
                "移動タブの保存サイズが不正です: "
                f"{translate_size} -> {(width, height)}"
            )
        for index in range(10):
            window.tabs.setCurrentIndex(1)
            self._flush_gui()
            current_rotation = self._child_set_floating_size(name, window)
            if current_rotation != rotation_size:
                raise AssertionError(
                    "回転タブが繰り返し切替で変化しました: "
                    f"{rotation_size} -> {current_rotation} ({index + 1}回目)"
                )
            window.tabs.setCurrentIndex(0)
            self._flush_gui()
            current_translate = self._child_set_floating_size(name, window)
            if current_translate != translate_size:
                raise AssertionError(
                    "移動タブが繰り返し切替で変化しました: "
                    f"{translate_size} -> {current_translate} ({index + 1}回目)"
                )
        self.steps.append("child_set_tabs_restore_floating_sizes")
        self.steps.append("child_set_tab_sizes_stable_after_ten_round_trips")

    def _inspect_child_set_docking(self) -> None:
        """ドック中のタブ切替がMayaのパネル寸法を変えないことを調べる。"""
        from maya import cmds

        from bd_tools import bd_child_compensated_set as child_set_ui

        name = child_set_ui.WORKSPACE_CONTROL_NAME
        window = child_set_ui.show()
        cmds.workspaceControl(
            name, edit=True, dockToMainWindow=("right", True)
        )
        self._flush_gui()
        if cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("Maya右側へドッキングできません")
        before = (
            cmds.workspaceControl(name, query=True, width=True),
            cmds.workspaceControl(name, query=True, height=True),
        )
        window.tabs.setCurrentIndex(1)
        self._flush_gui()
        after = (
            cmds.workspaceControl(name, query=True, width=True),
            cmds.workspaceControl(name, query=True, height=True),
        )
        if any(abs(left - right) > 12 for left, right in zip(before, after)):
            raise AssertionError(
                "タブ切替でドックサイズが変化しました: "
                f"{before} -> {after}; "
                f"floating={cmds.workspaceControl(name, query=True, floating=True)}, "
                f"window_min={window.minimumSizeHint()}, "
                f"tabs_min={window.tabs.minimumSizeHint()}, "
                f"scroll_min={window.rotation_scroll.minimumSizeHint()}, "
                f"page_min={window.rotation_page.minimumSizeHint()}"
            )
        cmds.workspaceControl(name, edit=True, floating=True)
        self._flush_gui()
        window.tabs.setCurrentIndex(0)
        self._flush_gui()
        self.steps.append("child_set_docked_size_is_stable")

    def _prepare_child_set_restart(self) -> None:
        """タブ別サイズと選択設定を保存して実Maya再起動へ渡す。"""
        from maya import cmds

        from bd_tools import bd_child_compensated_set as child_set_ui

        window = child_set_ui.show("rotation", "rotateAxis")
        name = child_set_ui.WORKSPACE_CONTROL_NAME
        cmds.workspaceControl(
            name, edit=True, floating=True, resizeWidth=420, resizeHeight=350
        )
        self._flush_gui()
        if window.tabs.currentIndex() != 1:
            raise AssertionError("再起動前の回転タブが選ばれていません")
        translate = window.translate_page
        rotation = window.rotation_page
        translate.space_combo.setCurrentIndex(
            translate.space_combo.findData("world")
        )
        rotation.space_combo.setCurrentIndex(
            rotation.space_combo.findData("world")
        )
        if rotation.preservation_combo is None:
            raise AssertionError("子の維持範囲がありません")
        rotation.preservation_combo.setCurrentIndex(
            rotation.preservation_combo.findData("orientation")
        )
        if rotation.joint_child_combo is None:
            raise AssertionError("子Jointの補償属性がありません")
        rotation.joint_child_combo.setCurrentIndex(
            rotation.joint_child_combo.findData("jointOrient")
        )
        if not window.ui_state.save():
            raise AssertionError("選択中のタブと設定を保存できません")
        window._save_sizes()
        cmds.workspaceLayoutManager(save=True)
        cmds.savePrefs(general=True, uiLayout=True)
        _write_json(
            self.output / "prepared-restart.json",
            {
                "maya_version": str(cmds.about(version=True)),
                "control_name": name,
            },
        )
        self.steps.append("save_child_set_tabs_sizes_and_options_for_restart")

    def _inspect_child_set_restart(self) -> None:
        """Mayaの自動復元で選択タブ・サイズ・設定を確かめる。"""
        from maya import cmds

        from bd_util.ui import qt
        from bd_tools import bd_child_compensated_set as child_set_ui
        from bd_tools.bd_child_compensated_set.dock_window import (
            ChildSetDockWindow,
        )

        self._flush_gui()
        name = child_set_ui.WORKSPACE_CONTROL_NAME
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError("Maya再起動で子維持dockが復元されません")
        windows = [
            widget
            for widget in qt.QApplication.allWidgets()
            if isinstance(widget, ChildSetDockWindow)
        ]
        if len(windows) != 1:
            raise AssertionError(
                f"子維持Windowの復元数が不正です: {len(windows)}"
            )
        window = windows[0]
        if window.tabs.currentIndex() != 1:
            raise AssertionError("回転タブがMaya再起動後に復元されません")
        rotation = window.rotation_page
        if rotation.space() != "world":
            raise AssertionError("回転の入力空間が復元されません")
        if rotation.compensate_child_translate():
            raise AssertionError("子の維持範囲が復元されません")
        if rotation.joint_child_compensation_attr() != "jointOrient":
            raise AssertionError("子Jointの補償属性が復元されません")
        width, height = self._child_set_floating_size(name, window)
        if abs(width - 420) > 1 or abs(height - 350) > 1:
            raise AssertionError(
                f"回転タブの復元サイズが不正です: {width}x{height}"
            )
        if child_set_ui.show("translate", "translate") is not window:
            raise AssertionError("再起動後のメニューでWindowが重複しました")
        self._flush_gui()
        if window.translate_page.space() != "world":
            raise AssertionError("移動の入力空間が復元されません")
        width, height = self._child_set_floating_size(name, window)
        if abs(width - 380) > 1 or abs(height - 245) > 1:
            raise AssertionError(
                f"移動タブの復元サイズが不正です: {width}x{height}"
            )
        self.steps.append("maya_restart_restores_child_set_tabs_sizes_options")

    def _finish(self) -> None:
        """すべての操作結果を保存し、検証専用Mayaを終了する。"""
        from bd_tools import bd_channel_box
        from bd_tools import bd_child_compensated_set as child_set_ui
        from bd_tools import bd_rotation_preserving_pose as rotation_set_ui

        bd_channel_box.dispose()
        if os.environ.get(_CHILD_SET_ONLY_VARIABLE) == "1":
            if os.environ.get(_PREPARE_RESTART_VARIABLE) == "1":
                self._prepare_child_set_restart()
            else:
                child_set_ui.dispose()
        if os.environ.get(_POSE_SET_ONLY_VARIABLE) == "1":
            if os.environ.get(_PREPARE_RESTART_VARIABLE) == "1":
                self._prepare_pose_set_restart()
            else:
                rotation_set_ui.dispose()
        self.steps.append("dispose")
        if (
            os.environ.get(_PREPARE_RESTART_VARIABLE) == "1"
            and os.environ.get(_CHILD_SET_ONLY_VARIABLE) != "1"
            and os.environ.get(_POSE_SET_ONLY_VARIABLE) != "1"
        ):
            self._prepare_restart()
        self._complete(True)

    def _prepare_restart(self) -> None:
        """独立profileへfloating配置を保存し、次のMaya起動の検証資料を残す。"""
        from maya import cmds
        from bd_tools import bd_channel_box

        self.window = bd_channel_box.show()
        cmds.workspaceControl(
            bd_channel_box.WORKSPACE_CONTROL_NAME,
            edit=True,
            floating=True,
            resizeWidth=420,
            resizeHeight=360,
        )
        self._flush_gui()
        host = self._require_window().window()
        geometry = host.geometry().getRect()
        cmds.workspaceLayoutManager(save=True)
        cmds.savePrefs(general=True, uiLayout=True)
        _write_json(
            self.output / "prepared-restart.json",
            {
                "maya_version": str(cmds.about(version=True)),
                "control_name": bd_channel_box.WORKSPACE_CONTROL_NAME,
                "geometry": geometry,
            },
        )
        self.steps.append("save_floating_workspace_for_restart")

    def _inspect_restart(self) -> None:
        """showを呼ぶ前に、Mayaの保存workspaceとuiScriptだけで復元したUIを確認する。"""
        from maya import cmds
        from bd_tools import bd_channel_box
        from bd_util.ui import qt

        self._inspect_clipboard_across_maya_processes()
        name = bd_channel_box.WORKSPACE_CONTROL_NAME
        if not cmds.workspaceControl(name, query=True, exists=True):
            raise AssertionError(
                "Maya再起動でworkspaceControlが復元されません"
            )
        windows = [
            widget
            for widget in qt.QApplication.allWidgets()
            if isinstance(widget, bd_channel_box.ChannelBoxWindow)
        ]
        if len(windows) != 1:
            raise AssertionError(
                f"復元されたbdChannelBoxの数が不正です: {len(windows)}"
            )
        self.window = windows[0]
        if not cmds.workspaceControl(name, query=True, floating=True):
            raise AssertionError("保存したfloating配置が復元されません")
        saved = json.loads(
            (self.output / "prepared-restart.json").read_text(encoding="utf-8")
        )
        geometry = self.window.window().geometry().getRect()
        if any(abs(a - b) > 40 for a, b in zip(geometry, saved["geometry"])):
            raise AssertionError(
                f"floatingの保存配置と復元結果が異なります: {saved['geometry']} -> {geometry}"
            )
        if bd_channel_box.show() is not self.window:
            raise AssertionError("再起動後のshowでWindowが重複しました")
        self.steps.append("maya_restart_restores_workspace_and_content")

    def _inspect_clipboard_across_maya_processes(self) -> None:
        """前のMayaがOSへ残した属性値を読取り、元のclipboardへ復元する。"""
        from bd_util.maya.ui import MayaScalarValueClipboard
        from bd_util.ui import qt

        saved_path = self.output / "clipboard-original.json"
        if not saved_path.is_file():
            raise AssertionError("再起動前のclipboard退避dataがありません")
        saved_items = json.loads(saved_path.read_text(encoding="utf-8"))
        clipboard = qt.QApplication.clipboard()
        restored = qt.QtCore.QMimeData()
        for item in saved_items:
            restored.setData(
                item["format"],
                qt.QByteArray(base64.b64decode(item["data"])),
            )
        try:
            transfer = MayaScalarValueClipboard().read()
            copied = {
                snapshot.path: snapshot.value
                for snapshot in transfer.nodes[0].values
            }
            expected = {"weight": 0.25, "enabled": False, "mode": 5}
            if any(
                copied.get(path) != value for path, value in expected.items()
            ):
                raise AssertionError(
                    f"別Maya processのclipboard値が不正です: {copied}"
                )
            if len(copied) <= len(expected):
                raise AssertionError(
                    "別Maya processで全対応属性を読取れていません"
                )
        finally:
            clipboard.setMimeData(restored)
            self._flush_gui()
        self.steps.append("clipboard_transfer_across_maya_processes")

    def _edit_after_restart(self) -> None:
        """復元したUIが新しい選択と一括入力へ追従することを確認する。"""
        from bd_util.ui import FloatValueStepSpinBox

        view = self._row("translate.translateX").editor
        if not isinstance(view, FloatValueStepSpinBox):
            raise AssertionError("復元したUIに入力Viewがありません")
        if view.singleStep() != _PERSISTED_STEP:
            raise AssertionError("Maya再起動後に属性Stepを復元できません")
        view.spin_box.setValue(0.5)
        self._assert_values("translateX", (0.5, 0.5))
        if (
            self._require_window()
            .widget.scroll_area.horizontalScrollBar()
            .maximum()
        ):
            raise AssertionError(
                "再起動後の標準属性の入力欄が横幅に収まりません"
            )
        self._capture("07-after-maya-restart.png")
        self.steps.append("edit_multiple_nodes_after_maya_restart")

    @staticmethod
    def _flush_gui() -> None:
        """予約された構成更新とQObject削除を進め、測定区間へ含める。"""
        from bd_util.ui import qt

        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    def _require_window(self) -> ChannelBoxWindow:
        """生存している検証対象Windowを返す。"""
        from bd_util.ui import qt

        if self.window is None or not qt.isValid(self.window):
            raise AssertionError("bdChannelBoxのWindowがありません")
        return self.window

    def _row(self, attribute_name: str) -> AttributeRowWidget:
        """指定した属性pathに対応する表示中の入力行を返す。"""
        from bd_tools.bd_channel_box.widget import AttributeRowWidget

        window = self._require_window()
        for row in window.widget.row_widgets:
            if (
                isinstance(row, AttributeRowWidget)
                and row.row.attribute.path == attribute_name
            ):
                window.widget.scroll_area.ensureWidgetVisible(row)
                return row
        raise AssertionError(f"入力行が見つかりません: {attribute_name}")

    def _state_row(self, attribute_name: str) -> AttributeStateRowWidget:
        """指定した属性pathに対応する表示中の状態行を返す。"""
        from bd_tools.bd_channel_box.widget import AttributeStateRowWidget

        window = self._require_window()
        for row in window.widget.row_widgets:
            if (
                isinstance(row, AttributeStateRowWidget)
                and row.row.attribute.path == attribute_name
            ):
                window.widget.scroll_area.ensureWidgetVisible(row)
                return row
        self._capture("failure-state-row.png")
        raise AssertionError(
            f"状態行が見つかりません: {attribute_name}; "
            f"mode={window.widget.controller.mode}, "
            f"filter={window.widget.controller.attribute_filter}, "
            f"rows={len(window.widget.row_widgets)}"
        )

    def _row_layout(
        self, row: AttributeRowWidget | AttributeStateRowWidget
    ) -> tuple[int, int, int, int]:
        """同じ属性のWindow幅と名前・入力列の位置を取得する。"""
        from bd_util.ui import qt

        window = self._require_window()
        return (
            window.width(),
            row.name_label.width(),
            row.editor.mapTo(window.widget, qt.QPoint(0, 0)).x(),
            row.editor.width(),
        )

    def _assert_state_layout(self, row: AttributeStateRowWidget) -> None:
        """Window幅を維持し、操作欄へ全ボタンが隙間なく収まることを確認する。"""
        actual = self._row_layout(row)
        expected = self._value_layout
        buttons = (*row.display_buttons.values(), row.lock_check_box)
        required_width = sum(
            button.sizeHint().width() for button in buttons
        ) + 6 * (len(buttons) - 1)
        if expected is None or (actual[0], actual[3]) != (
            expected[0],
            required_width,
        ):
            raise AssertionError(
                f"Window幅または設定モードの操作幅が異なります: "
                f"{self._value_layout} -> {actual}"
            )
        if (
            self._require_window()
            .widget.scroll_area.horizontalScrollBar()
            .maximum()
        ):
            raise AssertionError("状態入力欄がWindow幅に収まりません")
        for button in buttons:
            if (
                button.width() < button.sizeHint().width()
                or button.x() + button.width() > row.editor.width()
            ):
                raise AssertionError("状態ボタンが操作欄に収まりません")
        for left, right in zip(buttons, buttons[1:]):
            if right.x() - left.x() - left.width() != 6:
                raise AssertionError("状態ボタン間に不要な余白があります")

    def _attribute_states(
        self, name: str
    ) -> tuple[tuple[bool, bool, bool], ...]:
        """Mayaの実属性からkeyable・channelBox・lockを読み取る。"""
        from maya import cmds

        return tuple(
            (
                bool(cmds.getAttr(f"{node}.{name}", keyable=True)),
                bool(cmds.getAttr(f"{node}.{name}", channelBox=True)),
                bool(cmds.getAttr(f"{node}.{name}", lock=True)),
            )
            for node in self.nodes
        )

    def _select_radio_button(self, button: qt.QRadioButton) -> None:
        """ラジオボタンを実マウス入力で選択し、遅延同期まで処理する。"""
        from bd_util.ui import qt

        self._flush_gui()
        for event_type in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(button, event_type, button.rect().center())
        self._flush_gui()

    def _select_combo_item(self, combo: qt.QComboBox, index: int) -> None:
        """ComboBoxを開いて項目をマウスで選び、通常の選択通知を通す。"""
        from bd_util.ui import qt

        if not 0 <= index < combo.count():
            raise AssertionError(f"選択するComboBox項目がありません: {index}")
        combo.showPopup()
        self._flush_gui()
        view = combo.view()
        model_index = combo.model().index(index, 0)
        view.scrollTo(model_index)
        position = view.visualRect(model_index).center()
        for event_type in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            self._mouse(view.viewport(), event_type, position)
        self._flush_gui()

    def _assert_values(
        self, name: str, expected: tuple[float | bool, ...]
    ) -> None:
        """表示用情報を経由せずMayaから各対象の実値を取得して比較する。"""
        from maya import cmds

        values = tuple(cmds.getAttr(f"{node}.{name}") for node in self.nodes)
        if len(values) != len(expected) or any(
            abs(a - b) > 1e-8 for a, b in zip(values, expected)
        ):
            raise AssertionError(
                f"{name}: expected={expected}, actual={values}"
            )

    @staticmethod
    def _right_click(widget: qt.QWidget, position: qt.QPoint) -> None:
        """右ボタンの押下・解放とメニュー通知を同じ位置へ送り、選択経路も通す。"""
        from bd_util.ui import qt

        for kind in (
            qt.QEvent.Type.MouseButtonPress,
            qt.QEvent.Type.MouseButtonRelease,
        ):
            event = qt.QtGui.QMouseEvent(
                kind,
                qt.QPointF(position),
                qt.QPointF(widget.mapToGlobal(position)),
                qt.Qt.MouseButton.RightButton,
                (
                    qt.Qt.MouseButton.RightButton
                    if kind == qt.QEvent.Type.MouseButtonPress
                    else qt.Qt.MouseButton.NoButton
                ),
                qt.Qt.KeyboardModifier.NoModifier,
            )
            qt.QApplication.sendEvent(widget, event)
        context = qt.QtGui.QContextMenuEvent(
            qt.QtGui.QContextMenuEvent.Reason.Mouse,
            position,
            widget.mapToGlobal(position),
        )
        qt.QApplication.sendEvent(widget, context)

    @staticmethod
    def _open_context_menu(widget: qt.QWidget) -> None:
        """属性名へ右クリック通知を送り、通常のイベント伝播でメニューを開く。"""
        from bd_util.ui import qt

        position = widget.rect().center()
        event = qt.QtGui.QContextMenuEvent(
            qt.QtGui.QContextMenuEvent.Reason.Mouse,
            position,
            widget.mapToGlobal(position),
        )
        qt.QApplication.sendEvent(widget, event)

    @staticmethod
    def _activate_native_window(widget: qt.QWidget) -> None:
        """入力の前段階で、検証対象だけをWindowsの前景Windowへ切り替える。"""
        import ctypes
        from ctypes import wintypes

        activate = ctypes.windll.user32.SetForegroundWindow
        activate.argtypes = [wintypes.HWND]
        activate.restype = wintypes.BOOL
        activate(int(widget.window().winId()))

    @staticmethod
    def _native_return(widget: qt.QWidget) -> None:
        """対象Windowのqueueだけに、走査コード付きEnter入力を送る。"""
        import ctypes
        from ctypes import wintypes

        send = ctypes.windll.user32.PostMessageW
        send.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        send.restype = wintypes.BOOL
        handle = int(widget.window().winId())
        scan = ctypes.windll.user32.MapVirtualKeyW(0x0D, 0)
        flags = 1 | (scan << 16)
        send(handle, 0x0100, 0x0D, flags)
        send(handle, 0x0101, 0x0D, flags | (1 << 30) | (1 << 31))

    @staticmethod
    def _key(
        widget: qt.QWidget,
        key: int,
        *,
        text: str = "",
        modifiers: qt.Qt.KeyboardModifier | None = None,
    ) -> None:
        """Widgetへキーの押下と解放を送り、実際の入力処理を通す。"""
        from bd_util.ui import qt

        widget.setFocus()
        if modifiers is None:
            modifiers = qt.Qt.KeyboardModifier.NoModifier
        for event_type in (qt.QEvent.Type.KeyPress, qt.QEvent.Type.KeyRelease):
            event = qt.QtGui.QKeyEvent(event_type, key, modifiers, text)
            qt.QApplication.sendEvent(widget, event)

    @staticmethod
    def _mouse(
        widget: qt.QWidget,
        event_type: qt.QEvent.Type,
        position: qt.QPoint,
        *,
        modifiers: qt.Qt.KeyboardModifier | None = None,
        mouse_button: qt.Qt.MouseButton | None = None,
    ) -> None:
        """Widget内の位置へマウス操作を送り、連続編集の開始と終了を通す。"""
        from bd_util.ui import qt

        if modifiers is None:
            modifiers = qt.Qt.KeyboardModifier.NoModifier
        button = (
            qt.Qt.MouseButton.LeftButton
            if mouse_button is None
            else mouse_button
        )
        buttons = button
        if event_type == qt.QEvent.Type.MouseMove:
            button = qt.Qt.MouseButton.NoButton
        elif event_type == qt.QEvent.Type.MouseButtonRelease:
            buttons = qt.Qt.MouseButton.NoButton
        event = qt.QtGui.QMouseEvent(
            event_type,
            qt.QPointF(position),
            qt.QPointF(widget.mapToGlobal(position)),
            button,
            buttons,
            modifiers,
        )
        qt.QApplication.sendEvent(widget, event)

    @staticmethod
    def _wheel(widget: qt.QWidget) -> None:
        """Windowsの入力経路で、Qtの自動フォーカス処理を含めて検証する。"""
        import ctypes
        from ctypes import wintypes

        # sendEventではspontaneousにならず、WheelFocusの自動移動を再現しない
        window = widget.window()
        position = widget.mapTo(window, widget.rect().center())
        ratio = window.devicePixelRatioF()
        point = wintypes.POINT(
            round(position.x() * ratio), round(position.y() * ratio)
        )
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.ClientToScreen.argtypes = (
            wintypes.HWND,
            ctypes.POINTER(wintypes.POINT),
        )
        user32.ClientToScreen.restype = wintypes.BOOL
        user32.SendMessageW.argtypes = (
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.SendMessageW.restype = wintypes.LPARAM
        handle = int(window.winId())
        if not user32.ClientToScreen(handle, ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        coordinates = (point.x & 0xFFFF) | ((point.y & 0xFFFF) << 16)
        user32.SendMessageW(handle, 0x020A, 120 << 16, coordinates)

    @staticmethod
    def _native_left_click(widget: qt.QWidget) -> None:
        """Windowsの入力経路でWidget中央へ左クリックを送る。"""
        import ctypes
        from ctypes import wintypes

        window = widget.window()
        position = widget.mapTo(window, widget.rect().center())
        ratio = window.devicePixelRatioF()
        point = wintypes.POINT(
            round(position.x() * ratio), round(position.y() * ratio)
        )
        coordinates = (point.x & 0xFFFF) | ((point.y & 0xFFFF) << 16)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SendMessageW.argtypes = (
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        user32.SendMessageW.restype = wintypes.LPARAM
        handle = int(window.winId())
        user32.SendMessageW(handle, 0x0201, 0x0001, coordinates)
        user32.SendMessageW(handle, 0x0202, 0, coordinates)

    def _capture(self, filename: str) -> None:
        """現在のWindowをQtからPNGとして保存する。"""
        window = self._require_window()
        image_path = self.output / filename
        if not window.grab().save(str(image_path)):
            raise RuntimeError(f"Window画像を保存できません: {image_path}")
        self.screenshots.append(str(image_path))

    def _capture_child_set_window(self, filename: str, window: object) -> None:
        """子維持Windowのタブ内容を配置確認用PNGへ保存する。"""
        from bd_tools.bd_child_compensated_set.dock_window import (
            ChildSetDockWindow,
        )

        if not isinstance(window, ChildSetDockWindow):
            raise TypeError("子維持Windowを指定してください")
        image_path = self.output / filename
        if not window.grab().save(str(image_path)):
            raise RuntimeError(
                f"子維持Window画像を保存できません: {image_path}"
            )
        self.screenshots.append(str(image_path))

    def _child_set_floating_size(
        self, name: str, window: object
    ) -> tuple[int, int]:
        """子維持workspaceControlの浮動枠寸法を返す。"""
        from bd_util.maya.ui.dock import workspace_control
        from bd_tools.bd_child_compensated_set.dock_window import (
            ChildSetDockWindow,
        )

        if not isinstance(window, ChildSetDockWindow):
            raise TypeError("子維持Windowを指定してください")
        host = workspace_control.find_floating_host(name, window)
        if host is None:
            raise AssertionError("子維持workspaceControlの浮動枠がありません")
        size = host.size()
        return size.width(), size.height()

    def _capture_maya(self, filename: str) -> None:
        """独立したMaya main windowを描画し、ドッキング位置の確認画像を保存する。"""
        from bd_util.maya.ui import get_main_window

        window = get_main_window()
        image_path = self.output / filename
        if window is None or not window.grab().save(str(image_path)):
            raise RuntimeError("Maya全体のドッキング画像を保存できません")
        self.screenshots.append(str(image_path))

    def _callback_counts(self) -> dict[str, int]:
        """検証nodeに登録されたMaya callbackの本数を返す。"""
        from maya.api import OpenMaya as om

        result: dict[str, int] = {}
        for name in self.nodes:
            selection = om.MSelectionList()
            selection.add(name)
            result[name] = len(
                om.MMessage.nodeCallbacks(selection.getDependNode(0))
            )
        return result

    def _complete(self, success: bool, error: str | None = None) -> None:
        """結果を確定し、この検証processだけを正常な経路で終了する。"""
        from maya import cmds, mel

        faulthandler.cancel_dump_traceback_later()
        self._trace_file.close()
        slot_errors = self.output / "python-slot-errors.log"
        if success and slot_errors.is_file():
            success = False
            error = slot_errors.read_text(encoding="utf-8")
        _write_json(
            self.output
            / (
                "result-restart.json"
                if self._phase == "restart"
                else "result.json"
            ),
            {
                "success": success,
                "maya_version": cmds.about(version=True),
                "process_id": os.getpid(),
                "steps": self.steps,
                "screenshots": self.screenshots,
                "measurements": self.measurements,
                "diagnostics": self.diagnostics,
                "error": error,
            },
        )
        # Python callbackを戻してから、Mayaのnative MEL idleで終了する
        exit_code = 0 if success else 1
        mel.eval(
            "evalDeferred -lowestPriority "
            f'"quit -force -exitCode {exit_code};";'
        )

    def _record_state(self, stage: str) -> None:
        """各段階のUndo状態を保存し、起動時処理の割込みを診断する。"""
        from maya import cmds
        from maya.api import OpenMaya as om

        self.diagnostics.append(
            {
                "stage": stage,
                "elapsed_seconds": round(
                    time.perf_counter() - self._started_at, 3
                ),
                "maya_state": int(om.MGlobal.mayaState()),
                "undo_enabled": bool(cmds.undoInfo(query=True, state=True)),
                "undo_queue_empty": bool(
                    cmds.undoInfo(query=True, undoQueueEmpty=True)
                ),
                "undo_name": cmds.undoInfo(query=True, undoName=True),
            }
        )


def _start_inside_maya() -> None:
    """起動処理完了後のMaya event loopでUI検証を始める。"""
    import __main__

    output = Path(os.environ[_OUTPUT_VARIABLE]).resolve()
    session = _MayaSmokeSession(output)
    # singleShotのbound method参照だけへ寿命を委ねず、専用processで保持する
    setattr(__main__, "_bd_tools_bd_channel_box_qa_session", session)
    session.defer_until_idle()


def _launch(
    maya_version: str,
    util_root: Path,
    timeout: int,
    *,
    prepare_restart: bool = False,
    restart_from: Path | None = None,
    name_only: bool = False,
    help_only: bool = False,
    inactive_tab_only: bool = False,
    playback_only: bool = False,
    connections_only: bool = False,
    custom_filters_only: bool = False,
    order_drag_only: bool = False,
    standard_options_only: bool = False,
    dialogs_only: bool = False,
    exports_only: bool = False,
    file_operations_only: bool = False,
    child_set_only: bool = False,
    pose_set_only: bool = False,
) -> int:
    """固有の設定と作業ディレクトリを使う検証Maya processを起動する。"""
    repository = Path(__file__).resolve().parents[1]
    executable = Path(
        f"C:/Program Files/Autodesk/Maya{maya_version}/bin/maya.exe"
    )
    if not executable.is_file():
        raise FileNotFoundError(executable)
    util_python = util_root / "bakedanuki" / "bakedanuki-util" / "python"
    if not (util_python / "bd_util" / "__init__.py").is_file():
        raise FileNotFoundError(util_python)

    # 既存Mayaの設定、起動script、作業sceneを参照しないprocess環境にする
    phase = "restart" if restart_from is not None else "initial"
    if restart_from is None:
        output = Path(
            tempfile.mkdtemp(prefix=f"bd-channel-box-maya{maya_version}-")
        )
        for name in ("prefs", "env", "project", "scripts"):
            (output / name).mkdir()
    else:
        output = restart_from.resolve()
        # 通常のMaya設定を再起動検証に流用せず、このrunnerの保存資料だけを許可する
        if not output.name.startswith(f"bd-channel-box-maya{maya_version}-"):
            raise ValueError(
                "このrunnerが作成した検証ディレクトリを指定してください"
            )
        prepared = json.loads(
            (output / "prepared-restart.json").read_text(encoding="utf-8")
        )
        if prepared["maya_version"] != maya_version:
            raise ValueError("再起動前後のMaya versionが異なります")
    environment = os.environ.copy()
    environment.pop("QT_QPA_PLATFORM", None)
    environment["MAYA_APP_DIR"] = str(output / "prefs")
    environment["MAYA_ENV_DIR"] = str(output / "env")
    environment["MAYA_PROJECT"] = str(output / "project")
    environment["MAYA_SCRIPT_PATH"] = str(output / "scripts")
    environment["MAYA_SKIP_USERSETUP_PY"] = "1"
    environment["MAYA_DISABLE_ADP"] = "1"
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment[_OUTPUT_VARIABLE] = str(output)
    environment[_PHASE_VARIABLE] = phase
    environment[_PREPARE_RESTART_VARIABLE] = "1" if prepare_restart else "0"
    environment[_NAME_ONLY_VARIABLE] = "1" if name_only else "0"
    environment[_HELP_ONLY_VARIABLE] = "1" if help_only else "0"
    environment[_INACTIVE_TAB_ONLY_VARIABLE] = (
        "1" if inactive_tab_only else "0"
    )
    environment[_PLAYBACK_ONLY_VARIABLE] = "1" if playback_only else "0"
    environment[_CONNECTIONS_ONLY_VARIABLE] = "1" if connections_only else "0"
    environment[_CUSTOM_FILTERS_ONLY_VARIABLE] = (
        "1" if custom_filters_only else "0"
    )
    environment[_ORDER_DRAG_ONLY_VARIABLE] = "1" if order_drag_only else "0"
    environment[_STANDARD_OPTIONS_ONLY_VARIABLE] = (
        "1" if standard_options_only else "0"
    )
    environment[_DIALOGS_ONLY_VARIABLE] = "1" if dialogs_only else "0"
    environment[_EXPORTS_ONLY_VARIABLE] = "1" if exports_only else "0"
    environment[_FILE_OPERATIONS_ONLY_VARIABLE] = (
        "1" if file_operations_only else "0"
    )
    environment[_CHILD_SET_ONLY_VARIABLE] = "1" if child_set_only else "0"
    environment[_POSE_SET_ONLY_VARIABLE] = "1" if pose_set_only else "0"
    environment["BAKEDANUKI_UTIL_ROOT"] = str(util_root)
    environment["PYTHONPATH"] = os.pathsep.join(
        (
            str(repository / "bakedanuki" / "bakedanuki-tools" / "python"),
            str(util_python),
        )
    )
    environment["MAYA_MODULE_PATH"] = os.pathsep.join(
        (
            str(repository / "bakedanuki" / "modules"),
            str(util_root / "bakedanuki" / "modules"),
        )
    )

    # MELの引用規則に合わせた起動ファイルから同じPython runnerを呼び出す
    python_command = (
        "import runpy; runpy.run_path("
        + repr(Path(__file__).resolve().as_posix())
        + ", run_name='__maya_ui_smoke__')"
    )
    mel_command = python_command.replace("\\", "\\\\").replace('"', '\\"')
    startup_script = output / f"startup-{phase}.mel"
    startup_script.write_text(f'python("{mel_command}");\n', encoding="utf-8")
    startup_info = subprocess.STARTUPINFO()
    startup_info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup_info.wShowWindow = subprocess.SW_HIDE
    # Mayaの補助processにもrunnerの出力pipeを引き継がせない
    result_path = output / (
        "result-restart.json" if phase == "restart" else "result.json"
    )
    # 同じprofileの再検証で、前回の成功結果を今回の結果として扱わない
    result_path.unlink(missing_ok=True)
    with (output / f"process-{phase}.log").open("wb") as process_log:
        process = subprocess.Popen(
            [
                str(executable),
                "-noAutoloadPlugins",
                "-proj",
                str(output / "project"),
                "-log",
                str(output / f"maya-{phase}.log"),
                "-script",
                str(startup_script),
            ],
            cwd=str(output),
            env=environment,
            startupinfo=startup_info,
            stdin=subprocess.DEVNULL,
            stdout=process_log,
            stderr=subprocess.STDOUT,
        )
        print(
            json.dumps(
                {
                    "process_id": process.pid,
                    "output": str(output),
                    "phase": phase,
                }
            ),
            flush=True,
        )
        try:
            exit_code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            # 起動した専用processだけを停止し、検証資料は削除せず残す
            process.terminate()
            process.wait(timeout=30)
            if result_path.is_file():
                print(result_path.read_text(encoding="utf-8"), flush=True)
                raise RuntimeError(
                    "操作結果は保存済みですが、Maya本体の終了が"
                    f"時間内に完了しませんでした: {output}"
                ) from None
            raise RuntimeError(
                f"Maya UI検証が時間内に完了しませんでした: {output}"
            ) from None
    if not result_path.is_file():
        raise RuntimeError(f"Maya UI検証結果がありません: {output}")
    print(result_path.read_text(encoding="utf-8"), flush=True)
    result = json.loads(result_path.read_text(encoding="utf-8"))
    return 0 if result["success"] and exit_code == 0 else 1


def main() -> int:
    """Maya versionとutil配置を解釈して独立したUI検証を実行する。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--maya-version", choices=("2025", "2026", "2027"), default="2025"
    )
    parser.add_argument("--util-root", type=Path)
    parser.add_argument("--timeout", type=int, default=180)
    restart_group = parser.add_mutually_exclusive_group()
    restart_group.add_argument("--prepare-restart", action="store_true")
    restart_group.add_argument("--restart-from", type=Path)
    restart_group.add_argument("--name-only", action="store_true")
    restart_group.add_argument("--help-only", action="store_true")
    restart_group.add_argument("--inactive-tab-only", action="store_true")
    restart_group.add_argument("--playback-only", action="store_true")
    restart_group.add_argument("--connections-only", action="store_true")
    restart_group.add_argument("--custom-filters-only", action="store_true")
    restart_group.add_argument("--order-drag-only", action="store_true")
    restart_group.add_argument("--standard-options-only", action="store_true")
    restart_group.add_argument("--dialogs-only", action="store_true")
    restart_group.add_argument("--exports-only", action="store_true")
    restart_group.add_argument("--file-operations-only", action="store_true")
    parser.add_argument("--child-set-only", action="store_true")
    parser.add_argument("--pose-set-only", action="store_true")
    arguments = parser.parse_args()
    util_root = arguments.util_root or Path(
        os.environ.get(
            "BAKEDANUKI_UTIL_ROOT",
            str(Path(__file__).resolve().parents[2] / "bakedanuki-util"),
        )
    )
    return _launch(
        arguments.maya_version,
        util_root.resolve(),
        arguments.timeout,
        prepare_restart=arguments.prepare_restart,
        restart_from=arguments.restart_from,
        name_only=arguments.name_only,
        help_only=arguments.help_only,
        inactive_tab_only=arguments.inactive_tab_only,
        playback_only=arguments.playback_only,
        connections_only=arguments.connections_only,
        custom_filters_only=arguments.custom_filters_only,
        order_drag_only=arguments.order_drag_only,
        standard_options_only=arguments.standard_options_only,
        dialogs_only=arguments.dialogs_only,
        exports_only=arguments.exports_only,
        file_operations_only=arguments.file_operations_only,
        child_set_only=arguments.child_set_only,
        pose_set_only=arguments.pose_set_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())
elif __name__ == "__maya_ui_smoke__":
    _start_inside_maya()
