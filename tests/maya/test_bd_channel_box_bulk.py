# coding: utf-8
"""多数ノードモードの基準表示と、操作時だけの全対象編集を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from math import isclose
from pathlib import Path
from typing import Literal, cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_util.maya.node.inspection import (
    ScalarAttributeInfo,
    ScalarAttributeTypeInfo,
)
from bd_util.maya.ui import (
    MayaEditSession,
    MayaEnumPlugsBinding,
    MayaEnumValueEdit,
    MayaFloatPlug,
    MayaIntPlug,
    MayaNodeValueSnapshot,
    MayaPlugsValueEdit,
    MayaScalarPasteResult,
    MayaScalarValueSnapshot,
    MayaScalarValueTransfer,
)
from bd_util.maya.ui.binding._enum_plug_value import EnumPlugValue
from bd_util.ui import (
    EnumComboBox,
    EnumDefinition,
    FloatSliderSpinBox,
    FloatValueStepSpinBox,
    FloatViewModel,
    IntSliderSpinBox,
    IntValueStepSpinBox,
    StringLineEdit,
    ValueLadder,
    qt,
)
import bd_tools.bd_channel_box.controller as controller_module
from bd_tools.bd_channel_box import config
from bd_tools.bd_channel_box.widget import (
    AttributeRowWidget,
    AttributeStateRowWidget,
    ChannelBoxWidget,
)
from scripts._stage4_drag import wait_ladder_unlock


def _events() -> None:
    """通知の同期と、旧入力部品の遅延削除を完了する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _set(path: str, value: float | int | bool) -> None:
    """Mayaの数値設定の型境界を閉じる。"""
    cast(Callable[[str, float | int | bool], None], cmds.setAttr)(path, value)


def _row(editor: ChannelBoxWidget, name: str) -> AttributeRowWidget:
    """属性の正式名に対応する値編集行を取得する。"""
    result = next(
        widget
        for widget in editor.row_widgets
        if widget.row.attribute.name == name
    )
    assert isinstance(result, AttributeRowWidget)
    return result


def test_menus_stay_uncreated_during_input_undo_and_rebuild(
    editor: ChannelBoxWidget,
) -> None:
    """表示・値同期・Undo/Redo・終了で未使用の行メニューを作らない。"""
    assert all(
        not widget.has_context_menu
        for widget in editor.row_widgets
        if isinstance(widget, AttributeRowWidget)
    )
    key = (_row(editor, "free").row.attribute.path, "number")
    cmds.flushUndo()
    assert editor.controller.offset_numeric_values((key,), 1.0)
    editor.controller.finish_value_edit()
    _events()
    for operation in (cmds.undo, cmds.redo, editor.refresh):
        operation()
        _events()
        assert all(
            not widget.has_context_menu
            for widget in editor.row_widgets
            if isinstance(widget, AttributeRowWidget)
        )
    rows = editor.row_widgets
    editor.dispose()
    assert all(
        not widget.has_context_menu
        for widget in rows
        if isinstance(widget, AttributeRowWidget)
    )


def test_row_menu_is_created_and_connected_only_once(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """初回利用時だけ対象行のメニューを作り、操作の接続を重複させない。"""
    row = _row(editor, "free")
    calls: list[tuple[str, tuple[str, str]]] = []

    def record(action: str, key: tuple[str, str]) -> None:
        """選択属性の操作が一回だけ呼ばれることを記録する。"""
        calls.append((action, key))

    monkeypatch.setattr(editor, "_run_selected_action", record)
    menu = row.context_menu
    assert row.context_menu is menu
    menu.aboutToShow.emit()
    menu.aboutToShow.emit()
    menu.set_key_selected_action.trigger()
    assert calls == [("key_selected", (row.row.attribute.path, "number"))]
    assert all(
        not widget.has_context_menu
        for widget in editor.row_widgets
        if isinstance(widget, AttributeRowWidget) and widget is not row
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _keys(
    editor: ChannelBoxWidget, *names: str
) -> tuple[tuple[str, str], ...]:
    """表示行の正式pathと型を操作対象の識別子として返す。"""
    return tuple(
        (
            _row(editor, name).row.attribute.path,
            _row(editor, name).row.attribute.kind,
        )
        for name in names
    )


def _values(name: str) -> list[object]:
    """後続ノード、基準ノードの順に現在の値を返す。"""
    return [
        cmds.getAttr(node + "." + name)
        for node in ("bulkOther", "bulkReference")
    ]


def _assert_values(expected: dict[str, list[object]]) -> None:
    """指定した全属性を照合し、floatの格納誤差だけ許容する。"""
    for name, values in expected.items():
        for actual, wanted in zip(_values(name), values, strict=True):
            if isinstance(wanted, float):
                assert isinstance(actual, (float, int))
                assert isclose(actual, wanted, rel_tol=1e-10, abs_tol=1e-10)
            else:
                assert actual == wanted


def _key(widget: qt.QWidget, key: qt.Qt.Key, text: str = "") -> None:
    """実際のキーイベントで文字入力と確定を行う。"""
    for kind in (qt.QEvent.Type.KeyPress, qt.QEvent.Type.KeyRelease):
        qt.QApplication.sendEvent(
            widget,
            qt.QtGui.QKeyEvent(
                kind, key, qt.Qt.KeyboardModifier.NoModifier, text
            ),
        )


class _MemoryClipboard:
    """OS clipboardへ影響を与えず、コピー元と貼付け先を確認する。"""

    def __init__(self) -> None:
        """未コピー状態を作る。"""
        self.transfer: MayaScalarValueTransfer | None = None

    def contains(self) -> bool:
        """値が保存されているか返す。"""
        return self.transfer is not None

    def read(self) -> MayaScalarValueTransfer:
        """保存済みの属性値を返す。"""
        assert self.transfer is not None
        return self.transfer

    def write(self, transfer: MayaScalarValueTransfer) -> None:
        """コピー結果を保持する。"""
        self.transfer = transfer


@pytest.fixture
def editor(qt_application: qt.QApplication) -> Iterator[ChannelBoxWidget]:
    """異なる値を持つ二ノードを多数ノードモードへ接続する。"""
    del qt_application
    auto_key = bool(cmds.autoKeyframe(query=True, state=True))
    cmds.autoKeyframe(state=False)
    cast(Callable[..., str], cmds.file)(new=True, force=True)
    cmds.undoInfo(state=True)
    cmds.currentUnit(linear="cm", angle="deg")
    for node, initial in (("bulkOther", 1), ("bulkReference", 3)):
        cmds.createNode("transform", name=node)
        cmds.addAttr(
            node, longName="free", attributeType="double", keyable=True
        )
        cmds.addAttr(
            node,
            longName="gain",
            attributeType="double",
            minValue=0,
            maxValue=10,
            keyable=True,
        )
        cmds.addAttr(
            node,
            longName="count",
            attributeType="long",
            minValue=0,
            maxValue=100,
            keyable=True,
        )
        cmds.addAttr(
            node, longName="enabled", attributeType="bool", keyable=True
        )
        cmds.addAttr(
            node,
            longName="mode",
            attributeType="enum",
            enumName="First:Second:Third",
            keyable=True,
        )
        cmds.addAttr(node, longName="label", dataType="string", keyable=True)
        for attribute in ("free", "gain", "count"):
            _set(node + "." + attribute, initial)
        _set(node + ".enabled", node == "bulkReference")
        _set(node + ".mode", int(node == "bulkReference"))
        cmds.setAttr(node + ".label", node, type="string")
    cmds.select("bulkOther", "bulkReference", replace=True)
    widget = ChannelBoxWidget()
    widget.resize(420, 650)
    widget.show()
    _events()
    cmds.flushUndo()
    yield widget
    widget.dispose()
    widget.close()
    widget.deleteLater()
    _events()
    cmds.autoKeyframe(state=auto_key)
    cast(Callable[..., str], cmds.file)(new=True, force=True)


def test_bulk_numeric_rows_share_nodes_only_during_one_preparation(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """複数float・int行の構築内だけnodeを共有し、次の操作とUndoを独立させる。"""
    original_float = controller_module.resolve_float_plug
    original_int = controller_module.resolve_int_plug
    resolved: dict[str, list[MayaFloatPlug | MayaIntPlug]] = {}

    def resolve_float(node_name: str, path: str) -> MayaFloatPlug:
        """実resolverを通し、生成した行のnode実体を記録する。"""
        plug = original_float(node_name, path)
        resolved.setdefault(node_name, []).append(plug)
        return plug

    def resolve_int(node_name: str, path: str) -> MayaIntPlug:
        """整数もfloatと同じ共有範囲へ参加したことを記録する。"""
        plug = original_int(node_name, path)
        resolved.setdefault(node_name, []).append(plug)
        return plug

    monkeypatch.setattr(controller_module, "resolve_float_plug", resolve_float)
    monkeypatch.setattr(controller_module, "resolve_int_plug", resolve_int)
    keys = _keys(editor, "free", "gain", "count")
    assert editor.controller.apply_numeric_values(keys, 7)
    editor.controller.finish_value_edit()
    first = dict(resolved)
    assert len(first) == 2
    assert all(
        len(plugs) == 3 and all(plug.node is plugs[0].node for plug in plugs)
        for plugs in first.values()
    )
    resolved.clear()
    assert editor.controller.apply_numeric_values(keys, 8)
    editor.controller.finish_value_edit()
    assert resolved.keys() == first.keys()
    for name, plugs in resolved.items():
        assert len(plugs) == 3
        assert all(plug.node is plugs[0].node for plug in plugs)
        assert plugs[0].node is not first[name][0].node
    for operation, expected in (
        (cmds.undo, [7, 7]),
        (cmds.undo, [1, 3]),
        (cmds.redo, [7, 7]),
        (cmds.redo, [8, 8]),
    ):
        operation()
        _events()
        for name in ("free", "gain", "count"):
            assert _values(name) == expected


def test_hidden_refresh_defers_clipboard_read_until_menu_display(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非表示の再構築は全量解析せず、編集・行メニューは最新内容を説明する。"""
    memory = _MemoryClipboard()
    single = MayaScalarValueSnapshot("free", "number", 7.5)
    memory.transfer = MayaScalarValueTransfer(
        (MayaNodeValueSnapshot((single,)),)
    )
    original_read = memory.read
    reads: list[None] = []

    def read() -> MayaScalarValueTransfer:
        """メニュー説明文を決めるための全量読取りだけを数える。"""
        reads.append(None)
        return original_read()

    monkeypatch.setattr(memory, "read", read)
    monkeypatch.setattr(editor.controller, "_value_clipboard", memory)
    editor.refresh()
    _events()
    assert reads == []
    assert all(
        action.isEnabled()
        for action in editor.paste_copied_values_actions.values()
    )
    editor.table_view.select_keys(_keys(editor, "free"))
    editor.edit_menu.aboutToShow.emit()
    assert len(reads) == 1
    assert "一つの値" in editor.paste_selected_values_action.toolTip()
    memory.transfer = MayaScalarValueTransfer(
        (
            MayaNodeValueSnapshot(
                (single, MayaScalarValueSnapshot("gain", "number", 8.5))
            ),
        )
    )
    editor.refresh()
    _events()
    assert len(reads) == 1
    editor.edit_menu.aboutToShow.emit()
    assert len(reads) == 2
    assert "同じ正式path" in editor.paste_selected_values_action.toolTip()
    row = _row(editor, "free")
    row.context_menu.aboutToShow.emit()
    assert len(reads) == 3
    assert (
        "同じ正式path"
        in row.context_menu.paste_selected_values_action.toolTip()
    )


def test_paste_reads_fresh_values_and_undo_does_not_prepare_hidden_tooltips(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """メニュー表示後のコピー内容を適用し、Undo再構築は説明文を解析しない。"""
    memory = _MemoryClipboard()
    memory.transfer = MayaScalarValueTransfer(
        (
            MayaNodeValueSnapshot(
                (MayaScalarValueSnapshot("free", "number", 7.5),)
            ),
        )
    )
    monkeypatch.setattr(editor.controller, "_value_clipboard", memory)
    editor.table_view.select_keys(_keys(editor, "free"))
    editor.edit_menu.aboutToShow.emit()
    memory.transfer = MayaScalarValueTransfer(
        (
            MayaNodeValueSnapshot(
                (MayaScalarValueSnapshot("free", "number", 8.5),)
            ),
        )
    )
    editor.paste_selected_values_action.trigger()
    _events()
    assert _values("free") == [8.5, 8.5]

    def reject_hidden_read() -> MayaScalarValueTransfer:
        """非表示メニューを準備するための全量解析を拒否する。"""
        raise AssertionError("非表示中のclipboard解析")

    monkeypatch.setattr(memory, "read", reject_hidden_read)
    cmds.undo()
    _events()
    assert _values("free") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert _values("free") == [8.5, 8.5]


def test_value_mode_is_default_and_has_only_one_value_entry(
    editor: ChannelBoxWidget,
) -> None:
    """値編集を先頭・初期選択へ統一し、廃止したモードキーを受け付けない。"""
    assert editor.controller.mode == "values"
    assert editor.mode_combo.currentIndex() == 0
    assert [
        (editor.mode_combo.itemText(index), editor.mode_combo.itemData(index))
        for index in range(editor.mode_combo.count())
    ] == [
        ("値編集", "values"),
        ("表示・ロック", "states"),
        ("カスタムフィルター設定", "custom_filter_setup"),
    ]
    assert "基準ノード" in editor.mode_combo.toolTip()
    with pytest.raises(ValueError, match="未対応"):
        cast(Callable[[str], None], editor.controller.set_mode)("bulk_values")


@pytest.mark.parametrize("mode", ["values", "states"])
def test_thousand_nodes_inspect_and_bind_only_the_reference(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    mode: Literal["values", "states"],
) -> None:
    """千ノード選択でも、表示用の属性取得とBindingは基準一個に限定する。"""
    nodes = tuple(
        cmds.createNode("network", name=f"bulkThousand{index}")
        for index in range(999)
    ) + ("bulkReference",)
    editor.controller.set_mode(mode)
    _events()
    original = controller_module.inspect_scalar_attributes
    inspected: list[str] = []

    def record(name: str) -> tuple[ScalarAttributeInfo, ...]:
        """属性情報を取得したノードを記録する。"""
        inspected.append(name)
        return original(name)

    monkeypatch.setattr(controller_module, "inspect_scalar_attributes", record)
    cmds.select(*nodes, replace=True)
    _events()
    assert len(editor.controller.node_names) == 1000
    assert not editor.controller.selection_limit_exceeded
    assert inspected and set(inspected) == {"|bulkReference"}
    assert editor.selection_count_label.text() == "1000 ノード"
    assert editor.row_widgets
    for widget in editor.row_widgets:
        assert len(widget.row.target_names) == 1
        if mode == "states":
            assert isinstance(widget, AttributeStateRowWidget)
            snapshot = widget.row.state_binding.state
            assert len(snapshot.targets) == 1
            assert not snapshot.lock_mixed
            assert not snapshot.display_mixed
            assert not widget.lock_check_box.isTristate()
        else:
            assert isinstance(widget, AttributeRowWidget)
            assert len(widget.row.binding.target_states) == 1
            assert not widget.row.binding.is_mixed
    if mode == "values":
        assert isinstance(_row(editor, "free").editor, FloatValueStepSpinBox)
        assert isinstance(_row(editor, "count").editor, IntSliderSpinBox)


def test_state_and_value_mode_round_trip_keeps_all_selected_nodes(
    editor: ChannelBoxWidget,
) -> None:
    """旧上限を超えてモードを往復しても、選択対象と基準表示を維持する。"""
    nodes = tuple(
        cmds.createNode("network", name=f"bulkLimit{index}")
        for index in range(50)
    ) + ("bulkReference",)
    cmds.select(*nodes, replace=True)
    _events()
    assert len(editor.controller.node_names) == 51
    editor.controller.set_mode("states")
    _events()
    assert not editor.controller.selection_limit_exceeded
    assert len(editor.controller.node_names) == 51
    assert editor.row_widgets
    assert all(
        isinstance(row, AttributeStateRowWidget)
        and len(row.row.state_binding.state.targets) == 1
        for row in editor.row_widgets
    )
    editor.controller.set_mode("values")
    _events()
    assert not editor.controller.selection_limit_exceeded
    assert len(editor.controller.node_names) == 51
    assert _row(editor, "free").row.binding.value == 3


def test_reference_display_does_not_propagate_external_changes(
    editor: ChannelBoxWidget,
) -> None:
    """基準の表示更新と他ノードの外部変更は一括入力を発生させない。"""
    original = editor.row_widgets
    _set("bulkOther.free", 8)
    _events()
    assert _row(editor, "free").row.binding.value == 3
    assert not _row(editor, "free").row.binding.is_mixed
    _set("bulkReference.free", 5)
    _events()
    assert editor.row_widgets == original
    assert _row(editor, "free").row.binding.value == 5
    assert _values("free") == [8, 5]


@pytest.mark.parametrize("attribute", ["free", "count"])
def test_explicit_same_numeric_value_edits_other_nodes_and_undoes(
    editor: ChannelBoxWidget, attribute: str
) -> None:
    """基準と同じ数値の明示確定でも他ノードを揃え、一度のUndoで戻す。"""
    view = _row(editor, attribute).editor
    assert isinstance(view, (FloatValueStepSpinBox, IntSliderSpinBox))
    view.spin_box.setFocus()
    view.spin_box.selectAll()
    _key(view.spin_box, qt.Qt.Key.Key_3, "3")
    focused = qt.QApplication.focusWidget()
    assert isinstance(focused, qt.QLineEdit)
    _key(focused, qt.Qt.Key.Key_Return)
    _events()
    assert _values(attribute) == [3, 3]
    cmds.undo()
    _events()
    assert _values(attribute) == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert _values(attribute) == [3, 3]
    assert _row(editor, attribute).row.binding.value == 3


@pytest.mark.parametrize("selected", [False, True])
def test_single_numeric_input_preserves_caret_and_selection(
    editor: ChannelBoxWidget, selected: bool
) -> None:
    """単一属性の部分編集は元のカーソル・選択範囲を維持して全対象へ適用する。"""
    editor.controller.apply_numeric_values(_keys(editor, "free"), 123)
    view = _row(editor, "free").editor
    assert isinstance(view, FloatValueStepSpinBox)
    view.spin_box.setFocus()
    source = view.spin_box.findChild(qt.QLineEdit)
    assert isinstance(source, qt.QLineEdit)
    source.deselect()
    source.setCursorPosition(3)
    if selected:
        source.setSelection(1, 1)
    _key(source, qt.Qt.Key.Key_4, "4")
    focused = qt.QApplication.focusWidget()
    assert isinstance(focused, qt.QLineEdit)
    _key(focused, qt.Qt.Key.Key_Return)
    assert _values("free") == ([143, 143] if selected else [1234, 1234])


@pytest.mark.parametrize(
    ("text", "expected"), [("3", [3, 3]), ("*=-2", [-2, -6])]
)
def test_pasted_numeric_value_or_arithmetic_edits_other_nodes(
    editor: ChannelBoxWidget, text: str, expected: list[int]
) -> None:
    """基準と同じ値の貼付けは全対象を揃え、演算の貼付けは個別に計算する。"""
    clipboard = qt.QApplication.clipboard()
    assert clipboard is not None
    saved = qt.QtCore.QMimeData()
    previous = cast(qt.QtCore.QMimeData | None, clipboard.mimeData())
    if previous is not None:
        for format_name in previous.formats():
            saved.setData(format_name, previous.data(format_name))
    try:
        clipboard.setText(text)
        view = _row(editor, "free").editor
        assert isinstance(view, FloatValueStepSpinBox)
        view.spin_box.setFocus()
        view.spin_box.selectAll()
        event = qt.QtGui.QKeyEvent(
            qt.QEvent.Type.KeyPress,
            qt.Qt.Key.Key_V,
            qt.Qt.KeyboardModifier.ControlModifier,
            "v",
        )
        qt.QApplication.sendEvent(view.spin_box, event)
        focused = qt.QApplication.focusWidget()
        assert isinstance(focused, qt.QLineEdit)
        _key(focused, qt.Qt.Key.Key_Return)
        assert _values("free") == expected
    finally:
        clipboard.setMimeData(saved)


def _press_focused(
    key: qt.Qt.Key,
    text: str = "",
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
) -> None:
    """キーごとに実際のフォーカス先へ送り、確定と遅延描画を待つ。"""
    for kind in (qt.QEvent.Type.KeyPress, qt.QEvent.Type.KeyRelease):
        focused = qt.QApplication.focusWidget()
        assert isinstance(focused, qt.QWidget)
        qt.QApplication.sendEvent(
            focused, qt.QtGui.QKeyEvent(kind, key, modifiers, text)
        )
    _events()


def _assert_numeric_focus(editor: ChannelBoxWidget, name: str) -> None:
    """移動先でクリックせず表示値を丸ごと置換できることを確認する。"""
    view = _row(editor, name).editor
    assert isinstance(
        view,
        (
            FloatValueStepSpinBox,
            IntValueStepSpinBox,
            FloatSliderSpinBox,
            IntSliderSpinBox,
        ),
    )
    assert view.spin_box.hasFocus()
    line = view.spin_box.findChild(qt.QLineEdit)
    assert isinstance(line, qt.QLineEdit)
    assert line.selectedText() == line.text() != ""


@pytest.mark.parametrize("enter_first", [False, True])
def test_numeric_tab_continues_input_without_clicking(
    editor: ChannelBoxWidget, enter_first: bool
) -> None:
    """一時欄からXYZを連続入力し、Enter後も次のTabを値欄で受ける。"""
    table = editor.table_view
    names = ("translateX", "translateY", "translateZ")
    table.select_keys(_keys(editor, names[0]))
    view = _row(editor, names[0]).editor
    assert isinstance(view, FloatValueStepSpinBox)
    view.spin_box.setFocus()
    view.spin_box.selectAll()
    keys = qt.Qt.Key

    # 最初の値欄以外にはフォーカスも文字選択も手動で設定しない
    _press_focused(keys.Key_1, "1")
    if enter_first:
        _press_focused(keys.Key_Return, "\r")
        _assert_numeric_focus(editor, names[0])
    _press_focused(keys.Key_Tab, "\t")
    _assert_numeric_focus(editor, names[1])
    assert table.selected_keys() == _keys(editor, names[1])
    _press_focused(keys.Key_2, "2")
    _press_focused(keys.Key_Tab, "\t")
    _assert_numeric_focus(editor, names[2])
    assert table.selected_keys() == _keys(editor, names[2])
    _press_focused(keys.Key_3, "3")
    _press_focused(keys.Key_Enter, "\r", qt.Qt.KeyboardModifier.KeypadModifier)
    _assert_numeric_focus(editor, names[2])
    assert [_values(n) for n in names] == [[1, 1], [2, 2], [3, 3]]

    # 確定ごとに一度だけUndoされ、Redoでも同じ結果になる
    for name in reversed(names):
        cmds.undo()
        _events()
        assert _values(name) == [0, 0]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for name in names:
        cmds.redo()
        _events()
    assert [_values(n) for n in names] == [[1, 1], [2, 2], [3, 3]]


def test_numeric_tab_commits_selection_then_moves_to_one_row(
    editor: ChannelBoxWidget,
) -> None:
    """複数行への確定後、次の値と逆方向の移動は操作元の行を基準にする。"""
    table = editor.table_view
    table.select_keys(_keys(editor, "translateX", "translateY", "translateZ"))
    view = _row(editor, "translateY").editor
    assert isinstance(view, FloatValueStepSpinBox)
    view.spin_box.setFocus()
    keys = qt.Qt.Key
    _press_focused(keys.Key_5, "5")
    _press_focused(keys.Key_Tab, "\t")
    _assert_numeric_focus(editor, "translateZ")
    assert table.selected_keys() == _keys(editor, "translateZ")
    _press_focused(keys.Key_8, "8")
    _press_focused(
        keys.Key_Backtab, "\t", qt.Qt.KeyboardModifier.ShiftModifier
    )
    _assert_numeric_focus(editor, "translateY")
    assert table.selected_keys() == _keys(editor, "translateY")
    assert _values("translateX") == _values("translateY") == [5, 5]
    assert _values("translateZ") == [8, 8]
    cmds.undo()
    assert _values("translateZ") == [5, 5]
    cmds.undo()
    assert _values("translateX") == _values("translateY") == [0, 0]
    assert _values("translateZ") == [0, 0]


def test_numeric_enter_repeats_arithmetic_on_selected_rows(
    editor: ChannelBoxWidget,
) -> None:
    """一覧から演算を続けて入力し、Enterでは操作元と複数選択を維持する。"""
    table = editor.table_view
    selected = _keys(editor, "free", "count")
    other = _row(editor, "count").editor
    assert isinstance(other, IntSliderSpinBox)
    table.select_keys(selected)
    table.setFocus()
    keys = qt.Qt.Key
    for multiplier in (2, 4):
        _press_focused(keys.Key_Asterisk, "*")
        _press_focused(keys.Key_Equal, "=")
        _press_focused(keys.Key_2, "2")
        _press_focused(keys.Key_Return, "\r")
        _assert_numeric_focus(editor, "free")
        assert not other.spin_box.lineEdit().hasSelectedText()
        assert table.selected_keys() == selected
        expected = [multiplier, multiplier * 3]
        assert _values("free") == _values("count") == expected


def _arithmetic_draft(
    editor: ChannelBoxWidget, name: str, expression: str
) -> qt.QLineEdit:
    """値欄への演算子の一文字目で入力を開始し、確定前の欄を返す。"""
    view = _row(editor, name).editor
    assert isinstance(
        view,
        (
            FloatSliderSpinBox,
            FloatValueStepSpinBox,
            IntSliderSpinBox,
            IntValueStepSpinBox,
        ),
    )
    keys = {
        "+": qt.Qt.Key.Key_Plus,
        "-": qt.Qt.Key.Key_Minus,
        "*": qt.Qt.Key.Key_Asterisk,
        "/": qt.Qt.Key.Key_Slash,
    }
    view.spin_box.setFocus()
    view.spin_box.selectAll()
    _key(view.spin_box, keys[expression[0]], expression[0])
    field = qt.QApplication.focusWidget()
    assert isinstance(field, qt.QLineEdit)
    field.insert(expression[1:])
    assert field.text() == expression
    return field


@pytest.mark.parametrize(
    ("name", "expression", "expected"),
    [
        ("free", "-2", [-2, -2]),
        ("free", "-=2", [-1, 1]),
        ("free", "*=0", [0, 0]),
        ("gain", "+=0.5", [1.5, 3.5]),
        ("count", "/=2", [1, 2]),
    ],
)
def test_arithmetic_unselected_row_only(
    editor: ChannelBoxWidget, name: str, expression: str, expected: list[float]
) -> None:
    """選択外の数値欄はその属性だけを確定し、負数と減算を区別する。"""
    selected = _keys(editor, "translateX", "translateY")
    editor.table_view.select_keys(selected)
    field = _arithmetic_draft(editor, name, expression)
    assert _values(name) == [1, 3]
    _key(field, qt.Qt.Key.Key_Return)
    _events()
    _assert_numeric_values(name, expected)
    assert _values("translateX") == _values("translateY") == [0, 0]
    assert editor.table_view.selected_keys() == selected
    cmds.undo()
    _events()
    assert _values(name) == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_arithmetic_started_from_table_with_one_row(
    editor: ChannelBoxWidget,
) -> None:
    """一覧からの演算入力は値欄に残ったカーソル位置に関係なく式から始める。"""
    table = editor.table_view
    table.select_keys(_keys(editor, "free"))
    table.setFocus()
    _key(table, qt.Qt.Key.Key_Asterisk, "*")
    field = qt.QApplication.focusWidget()
    assert isinstance(field, qt.QLineEdit)
    assert field.text() == "*"
    _key(field, qt.Qt.Key.Key_Equal, "=")
    _key(field, qt.Qt.Key.Key_2, "2")
    _key(field, qt.Qt.Key.Key_Return)
    _events()
    assert _values("free") == [2, 6]


@pytest.mark.parametrize("name", ["free", "count"])
def test_arithmetic_inserted_directly_into_spin_box(
    editor: ChannelBoxWidget, name: str
) -> None:
    """キー入力を経由しない値欄への挿入でも、各実値から一度だけ演算する。"""
    view = _row(editor, name).editor
    assert isinstance(view, (FloatValueStepSpinBox, IntSliderSpinBox))
    spin = view.spin_box
    spin.setFocus()
    spin.selectAll()
    line = spin.findChild(qt.QLineEdit)
    assert isinstance(line, qt.QLineEdit)
    line.insert("*=2")
    assert _values(name) == [1, 3]
    _key(spin, qt.Qt.Key.Key_Return)
    _events()
    assert _values(name) == [2, 6]
    assert spin.value() == 6
    cmds.undo()
    _events()
    assert _values(name) == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_arithmetic_discard_draft_on_single_node_change(
    editor: ChannelBoxWidget,
) -> None:
    """単一ノードに切り替えた後は、切り替え後に入力した式だけを適用する。"""
    _arithmetic_draft(editor, "free", "*=2")
    cmds.select("bulkReference", replace=True)
    _events()
    assert _values("free") == [1, 3]

    cmds.flushUndo()
    field = _arithmetic_draft(editor, "free", "/=-2")
    _key(field, qt.Qt.Key.Key_Return)
    _events()
    assert _values("free") == [1, -1.5]
    cmds.undo()
    _events()
    assert _values("free") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_arithmetic_source_type_and_display_units(
    editor: ChannelBoxWidget,
) -> None:
    """加減算は操作元の単位と型に限り、フォーカスが外れた時に一度だけ確定する。"""
    _set("bulkOther.translateX", 100)
    cmds.currentUnit(linear="m")
    _events()
    selected = _keys(
        editor, "translateX", "translateY", "rotateX", "free", "gain", "count"
    )
    editor.table_view.select_keys(selected)
    cmds.flushUndo()

    # 選択の先頭とは異なる通常数値から入力し、整数と距離・角度を除く
    _arithmetic_draft(editor, "gain", "+=0.25")
    editor.filter_combo.setFocus()
    _events()
    assert editor.filter_combo.hasFocus()
    assert _values("free") == _values("gain") == [1.25, 3.25]
    assert _values("count") == [1, 3]
    assert _values("translateX") == [1, 0]
    assert _values("rotateX") == [0, 0]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 表示単位で指定した距離を個別の開始値に加える
    field = _arithmetic_draft(editor, "translateY", "+=0.25")
    _key(field, qt.Qt.Key.Key_Return)
    _events()
    cmds.currentUnit(linear="cm")
    _assert_numeric_values("translateX", [125, 25])
    _assert_numeric_values("translateY", [25, 25])
    assert _values("free") == _values("gain") == _values("count") == [1, 3]
    assert _values("rotateX") == [0, 0]


def test_arithmetic_mixed_scale_and_integer_midpoints(
    editor: ChannelBoxWidget,
) -> None:
    """異なる単位の数値と整数を同時に乗算し、正負の中間値を0から遠ざける。"""
    cmds.select(clear=True)
    for node, value in (("bulkOther", -5), ("bulkReference", 5)):
        cmds.addAttr(
            node, longName="signedCount", attributeType="long", keyable=True
        )
        _set(node + ".signedCount", value)
        _set(node + ".translateX", value)
        _set(node + ".rotateX", value * 2)
    cmds.select("bulkOther", "bulkReference", replace=True)
    editor.refresh()
    _events()
    editor.table_view.select_keys(
        _keys(
            editor,
            "signedCount",
            "translateX",
            "rotateX",
            "free",
            "enabled",
            "mode",
        )
    )
    cmds.flushUndo()
    field = _arithmetic_draft(editor, "signedCount", "*=0.5")
    _key(field, qt.Qt.Key.Key_Return)
    _events()
    expected: dict[str, list[object]] = {
        "signedCount": [-3, 3],
        "translateX": [-2.5, 2.5],
        "rotateX": [-5.0, 5.0],
        "free": [0.5, 1.5],
        "enabled": [False, True],
        "mode": [0, 1],
    }
    _assert_values(expected)
    cmds.undo()
    _events()
    assert _values("signedCount") == _values("translateX") == [-5, 5]
    _assert_numeric_values("rotateX", [-10, 10])
    assert _values("free") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    _assert_values(expected)


def test_invalid_or_cancelled_arithmetic_is_atomic(
    editor: ChannelBoxWidget,
) -> None:
    """未完成・ゼロ除算・後続だけの範囲超過・Escでは全属性とUndoを保つ。"""
    _set("bulkOther.gain", 8)
    _events()
    editor.table_view.select_keys(_keys(editor, "free", "gain"))
    cmds.flushUndo()
    for text in ("+=", "/=0", "*=2", "-=1"):
        field = _arithmetic_draft(editor, "free", text)
        _key(
            field,
            qt.Qt.Key.Key_Escape if text == "-=1" else qt.Qt.Key.Key_Return,
        )
        _events()
        assert _values("free") == [1, 3]
        assert _values("gain") == [8, 3]
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _drag_mouse(
    source: qt.QWidget,
    kind: qt.QEvent.Type,
    dx: int = 0,
    dy: int = 0,
    *,
    button: qt.Qt.MouseButton = qt.Qt.MouseButton.LeftButton,
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
) -> None:
    """押下元の中央からの移動距離でマウスイベントを送り、値の同期まで進める。"""
    point = source.rect().center() + qt.QPoint(dx, dy)
    none = qt.Qt.MouseButton.NoButton
    event = qt.QtGui.QMouseEvent(
        kind,
        qt.QPointF(point),
        qt.QPointF(source.mapToGlobal(point)),
        none if kind == qt.QEvent.Type.MouseMove else button,
        none if kind == qt.QEvent.Type.MouseButtonRelease else button,
        modifiers,
    )
    qt.QApplication.sendEvent(source, event)
    _events()


def _assert_field_selection(
    field: qt.QDoubleSpinBox | qt.QLineEdit, selected: bool = True
) -> None:
    """数値欄と文字欄で全選択または選択解除の状態を検証する。"""
    line = field if isinstance(field, qt.QLineEdit) else field.lineEdit()
    if selected:
        assert line.selectedText() == line.text() != ""
    else:
        assert line.selectedText() == ""


def _drag_field_range(line: qt.QLineEdit, target: qt.QWidget) -> None:
    """文字部分で縦に動き始め、別の欄の中央まで移動して解放する。"""
    offset = target.mapToGlobal(target.rect().center()) - line.mapToGlobal(
        line.rect().center()
    )
    kind = qt.QEvent.Type
    direction = 1 if offset.y() > 0 else -1
    _drag_mouse(line, kind.MouseButtonPress)
    for dy in (2, 4, 6):
        _drag_mouse(line, kind.MouseMove, dy=direction * dy)
    _drag_mouse(line, kind.MouseMove, offset.x(), offset.y())
    _assert_field_selection(line)
    _drag_mouse(line, kind.MouseButtonRelease, offset.x(), offset.y())


def _translation_views(
    editor: ChannelBoxWidget,
) -> list[FloatValueStepSpinBox]:
    """範囲選択で操作する移動XYZの数値欄とStep欄を取得する。"""
    views: list[FloatValueStepSpinBox] = []
    for name in ("translateX", "translateY", "translateZ"):
        view = _row(editor, name).editor
        assert isinstance(view, FloatValueStepSpinBox)
        views.append(view)
    return views


def test_field_range_tracks_selection_before_release(
    editor: ChannelBoxWidget,
) -> None:
    """ドラッグ中に範囲を広げて戻すと、選択した値欄だけが全選択になる。"""
    views = _translation_views(editor)
    line = views[0].spin_box.lineEdit()
    kind = qt.QEvent.Type
    start = line.mapToGlobal(line.rect().center())
    dy = 6
    _drag_mouse(line, kind.MouseButtonPress)
    _drag_mouse(line, kind.MouseMove, dy=dy)
    _assert_field_selection(line)
    for last in (1, 2, 1):
        target = views[last].spin_box
        dy = target.mapToGlobal(target.rect().center()).y() - start.y()
        _drag_mouse(line, kind.MouseMove, dy=dy)
        for index, view in enumerate(views):
            _assert_field_selection(view.spin_box, index <= last)
            _assert_field_selection(view.step_spin_box, False)
    _drag_mouse(line, kind.MouseButtonRelease, dy=dy)
    assert editor.table_view.selected_keys() == _keys(
        editor, "translateX", "translateY"
    )
    _assert_field_selection(views[1].spin_box)
    _assert_field_selection(views[2].spin_box, False)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_field_range_skips_locked_and_clears_on_name_selection(
    editor: ChannelBoxWidget,
) -> None:
    """ロック行の値欄は強調せず、属性名で選び直すと他行の強調を解除する。"""
    cmds.setAttr("bulkReference.translateY", lock=True)
    editor.refresh()
    _events()
    views = _translation_views(editor)
    cmds.flushUndo()
    _drag_field_range(views[0].spin_box.lineEdit(), views[2].spin_box)
    assert editor.table_view.selected_keys() == _keys(
        editor, "translateX", "translateY", "translateZ"
    )
    _assert_field_selection(views[1].spin_box, False)
    _assert_field_selection(views[2].spin_box)

    # 名前欄からの選択には値欄の文字選択を付けない
    label = _row(editor, "translateZ").name_label
    kind = qt.QEvent.Type
    _drag_mouse(label, kind.MouseButtonPress)
    _drag_mouse(label, kind.MouseButtonRelease)
    assert editor.table_view.selected_keys() == _keys(editor, "translateZ")
    _assert_field_selection(views[2].spin_box, False)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("mode", ["value", "cancel", "draft", "replace_draft"])
def test_field_range_numeric_input(
    editor: ChannelBoxWidget, mode: str
) -> None:
    """縦の範囲選択で下書きを破棄し、選択後に入力した値だけを共有する。"""
    names = ("translateX", "translateY", "translateZ")
    views = _translation_views(editor)
    steps = [view.singleStep() for view in views]
    source = views[0].spin_box
    keys = qt.Qt.Key
    if mode in ("value", "cancel"):
        line = source.findChild(qt.QLineEdit)
    else:
        editor.table_view.select_keys(_keys(editor, names[0]))
        source.setFocus()
        source.selectAll()
        _press_focused(keys.Key_9, "9")
        line = qt.QApplication.focusWidget()
    assert isinstance(line, qt.QLineEdit)
    _drag_field_range(line, views[-1].step_spin_box)
    assert editor.table_view.selected_keys() == _keys(editor, *names)
    for view in views[1:]:
        _assert_field_selection(view.spin_box)
        _assert_field_selection(view.step_spin_box, False)
    assert all(_values(name) == [0, 0] for name in names)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 確定後は更新した値を全選択し、取消・フォーカス移動では解除する
    if mode == "draft":
        editor.filter_combo.setFocus()
        _events()
    else:
        _press_focused(keys.Key_5, "5")
        for view in views[1:]:
            _assert_field_selection(view.spin_box)
        if mode == "cancel":
            _press_focused(keys.Key_Escape)
        else:
            _press_focused(keys.Key_Return, "\r")
            _assert_numeric_focus(editor, names[0])
            assert all(_values(name) == [5, 5] for name in names)
    if mode in ("value", "replace_draft"):
        assert editor.table_view.selected_keys() == _keys(editor, *names)
        for view in views:
            assert view.spin_box.value() == 5
            _assert_field_selection(view.spin_box)
        cmds.undo()
        _events()
    else:
        for view in views[1:]:
            _assert_field_selection(view.spin_box, False)
    assert [view.singleStep() for view in views] == steps
    assert all(_values(name) == [0, 0] for name in names)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_field_range_enter_from_bottom(editor: ChannelBoxWidget) -> None:
    """下から選ぶ場合も、確定ごとに開始欄へ戻り全行を上書きできる。"""
    names = ("translateX", "translateY", "translateZ")
    views = _translation_views(editor)
    _drag_field_range(views[-1].spin_box.lineEdit(), views[0].spin_box)
    keys = qt.Qt.Key
    for key, value in ((keys.Key_5, 5), (keys.Key_6, 6)):
        _press_focused(key, str(value))
        _press_focused(keys.Key_Return, "\r")
        _assert_numeric_focus(editor, names[-1])
        assert editor.table_view.selected_keys() == _keys(editor, *names)
        for name, view in zip(names, views):
            assert _values(name) == [value, value]
            _assert_field_selection(view.spin_box)

    # 文字選択の復元はUndoの履歴に含めない
    cmds.undo()
    _events()
    assert all(_values(name) == [5, 5] for name in names)
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_field_range_arithmetic_columns(editor: ChannelBoxWidget) -> None:
    """加減算で除いた異なる単位の強調を戻し、次の入力をTabで確定する。"""
    first, second, third = _translation_views(editor)
    angle = _row(editor, "rotateX").editor
    assert isinstance(angle, FloatValueStepSpinBox)
    _drag_field_range(first.spin_box.lineEdit(), angle.spin_box)
    _assert_field_selection(angle.spin_box)
    keys = qt.Qt.Key
    _press_focused(keys.Key_Plus, "+")
    _press_focused(keys.Key_Equal, "=")
    _assert_field_selection(second.spin_box)
    _assert_field_selection(angle.spin_box, False)
    _press_focused(keys.Key_Backspace)
    _assert_field_selection(angle.spin_box)
    _press_focused(keys.Key_Equal, "=")
    _press_focused(keys.Key_2, "2")
    _assert_field_selection(angle.spin_box, False)
    _press_focused(keys.Key_Enter, "\r", qt.Qt.KeyboardModifier.KeypadModifier)
    _assert_numeric_focus(editor, "translateX")
    assert _values("translateY") == [2, 2]
    assert _values("rotateX") == [0, 0]
    for view in (first, second, third, angle):
        _assert_field_selection(view.spin_box)

    # そのまま直接入力すると再び角度にも適用し、Tabで移動先だけを選ぶ
    _press_focused(keys.Key_7, "7")
    _assert_field_selection(angle.spin_box)
    _press_focused(keys.Key_Tab, "\t")
    _assert_numeric_focus(editor, "translateY")
    assert editor.table_view.selected_keys() == _keys(editor, "translateY")
    assert _values("translateX") == _values("rotateX") == [7, 7]
    _assert_field_selection(third.spin_box, False)
    _assert_field_selection(angle.spin_box, False)
    cmds.undo()
    _events()
    assert _values("translateY") == [2, 2]
    assert _values("rotateX") == [0, 0]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("retype", [False, True])
def test_field_range_step_input(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch, retype: bool
) -> None:
    """Step欄から値欄へ移動しても、途中のSlider行を除くStepだけを揃える。"""
    names = ("translateX", "gain", "translateY", "translateZ")
    paths = tuple(path for path, _ in _keys(editor, *names))
    monkeypatch.setattr(config, "ATTRIBUTE_PRIORITY_PATHS", paths)
    editor.refresh()
    _events()
    views = _translation_views(editor)
    before = {name: _values(name) for name in names}
    source = views[0].step_spin_box
    if retype:
        source.setValue(0.1)
    steps = [view.singleStep() for view in views]
    line = source.findChild(qt.QLineEdit)
    assert isinstance(line, qt.QLineEdit)
    _drag_field_range(line, views[-1].spin_box)
    assert editor.table_view.selected_keys() == _keys(editor, *names)
    assert source.hasFocus()
    assert [view.singleStep() for view in views] == steps
    slider = _row(editor, "gain").editor
    assert isinstance(slider, FloatSliderSpinBox)
    _assert_field_selection(slider.spin_box, False)
    for view in views:
        _assert_field_selection(view.step_spin_box)
        _assert_field_selection(view.spin_box, False)

    keys = qt.Qt.Key
    _press_focused(keys.Key_0, "0")
    _press_focused(keys.Key_Period, ".")
    _press_focused(keys.Key_1, "1")
    for view in views[1:]:
        _assert_field_selection(view.step_spin_box)
    _press_focused(keys.Key_Return, "\r")
    assert source.hasFocus()
    for view in views:
        assert view.singleStep() == view.step_spin_box.value() == 0.1
        _assert_field_selection(view.step_spin_box)
        _assert_field_selection(view.spin_box, False)
    _assert_field_selection(slider.spin_box, False)
    _assert_values(before)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_field_range_string_input(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """文字欄から上へ選択を広げ、間にある数値欄を変えず文字列だけを編集する。"""
    for node in ("bulkOther", "bulkReference"):
        cmds.addAttr(node, longName="note", dataType="string", keyable=True)
        cmds.setAttr(node + ".note", "abc", type="string")
    names = ("label", "free", "note")
    monkeypatch.setattr(config, "ATTRIBUTE_PRIORITY_PATHS", names)
    editor.refresh()
    _events()
    cmds.flushUndo()
    source = _row(editor, "note").editor
    other = _row(editor, "label").editor
    number = _row(editor, "free").editor
    assert isinstance(source, StringLineEdit)
    assert isinstance(other, StringLineEdit)
    assert isinstance(number, FloatValueStepSpinBox)
    _drag_field_range(source, other)
    assert editor.table_view.selected_keys() == _keys(editor, *names)
    assert source.hasFocus() and source.selectedText() == "abc"
    _assert_field_selection(other)
    _assert_field_selection(number.spin_box, False)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _press_focused(qt.Qt.Key.Key_A, "a")
    _assert_field_selection(other)
    _press_focused(qt.Qt.Key.Key_Return, "\r")
    assert source.hasFocus()
    assert source.selectedText() == other.selectedText() == "a"
    _assert_field_selection(number.spin_box, False)
    assert _values("note") == _values("label") == ["a", "a"]
    assert _values("free") == [1, 3]
    cmds.undo()
    _events()
    assert _values("note") == ["abc", "abc"]
    assert _values("label") == ["bulkOther", "bulkReference"]


def test_field_range_horizontal_drag_keeps_text_selection(
    editor: ChannelBoxWidget,
) -> None:
    """文字を選んだ後に別の行の高さへ動いても属性の選択範囲を広げない。"""
    source = _row(editor, "label").editor
    assert isinstance(source, StringLineEdit)
    source.setFocus()
    source.deselect()
    kind = qt.QEvent.Type
    # 上端へ外れた時も先頭までの文字選択が残るよう、2文字目から始める
    center = source.rect().center()
    start = next(
        x - center.x()
        for x in range(source.width())
        if source.cursorPositionAt(qt.QPoint(x, center.y())) == 1
    )
    _drag_mouse(source, kind.MouseButtonPress, start)
    _drag_mouse(source, kind.MouseMove, start + 30)
    assert source.hasSelectedText()
    _drag_mouse(source, kind.MouseMove, start + 30, -80)
    _drag_mouse(source, kind.MouseButtonRelease, start + 30, -80)
    assert source.hasSelectedText()
    assert editor.table_view.selected_keys() == _keys(editor, "label")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _start_step_ladder(
    editor: ChannelBoxWidget, label: qt.QWidget
) -> ValueLadder:
    """画面端の補正を避け、最初の1 Stepに届く前に横編集を開始する。"""
    origin = label.mapToGlobal(label.rect().center())
    center = editor.screen().availableGeometry().center()
    editor.move(editor.pos() + center - origin)
    _events()
    _drag_mouse(label, qt.QEvent.Type.MouseButtonPress)
    _drag_mouse(label, qt.QEvent.Type.MouseMove, 6)
    popup = editor.findChild(ValueLadder)
    assert isinstance(popup, ValueLadder)
    assert popup.isVisible() and popup.info.isVisible()
    return popup


def test_value_drag_applies_each_display_step_in_one_undo(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """距離の段を切り替えても一時行を再利用し、代表値と増減量をmで示す。"""
    _set("bulkOther.translateX", 100)
    _set("bulkReference.translateX", 300)
    cmds.setAttr("bulkOther.translateY", lock=True)
    cmds.currentUnit(linear="m")
    _events()
    x = _row(editor, "translateX").editor
    y = _row(editor, "translateY").editor
    assert isinstance(x, FloatValueStepSpinBox)
    assert isinstance(y, FloatValueStepSpinBox)
    x.setSingleStep(0.25)
    y.setSingleStep(0.5)
    selected = _keys(editor, "translateX", "translateY")
    editor.table_view.select_keys(selected)
    label = _row(editor, "translateX").name_label
    kind = qt.QEvent.Type
    shift = qt.Qt.KeyboardModifier.ShiftModifier
    created = _record_bulk_drag_rows(editor, monkeypatch)
    cmds.flushUndo()

    # 横編集中に1段上まで逸れても刻みを維持し、静止後の縦移動で初めて段を変える
    popup = _start_step_ladder(editor, label)
    dy = -popup.row_rect(0).height()
    _drag_mouse(label, kind.MouseMove, 20, dy)
    assert _values("translateX") == [1.5, 3.5]
    assert _values("translateY") == [0, 1]
    _drag_mouse(label, kind.MouseMove, 120, dy, modifiers=shift)
    assert (x.spin_box.value(), y.spin_box.value()) == (3.75, 1.5)
    assert popup.info.current_text == "3.75 m"
    assert popup.info.direction == "horizontal"
    wait_ladder_unlock()
    _drag_mouse(label, kind.MouseMove, 120, 0, modifiers=shift)
    _drag_mouse(label, kind.MouseMove, 120, dy, modifiers=shift)
    wait_ladder_unlock()
    _drag_mouse(label, kind.MouseMove, 220, dy, modifiers=shift)
    assert (x.spin_box.value(), y.spin_box.value()) == (6.25, 6.5)
    assert popup.info.current_text == "6.25 m"
    assert popup.info.result_text == "+3.25 m"
    assert (x.singleStep(), y.singleStep()) == (0.25, 0.5)
    assert editor.table_view.selected_keys() == selected
    assert len(created) == 2
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 確定後は一度のUndoで開始値に戻り、Redoで最終結果を復元する
    _drag_mouse(label, kind.MouseButtonRelease, 220, dy, modifiers=shift)
    _assert_bulk_drag_rows_disposed(created)
    cmds.undo()
    _events()
    assert _values("translateX") == [1, 3]
    assert _values("translateY") == [0, 0]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert _values("translateX") == [4.25, 6.25]
    assert _values("translateY") == [0, 6.5]
    cmds.currentUnit(linear="cm")


def test_value_drag_ladder_skips_locked_row_and_shows_applied_delta(
    editor: ChannelBoxWidget,
) -> None:
    """基準がロックされた行を除いても、各行の刻みと操作元の実増分を保つ。"""
    cmds.setAttr("bulkReference.scaleX", lock=True)
    cmds.addAttr("bulkReference.free", edit=True, maxValue=4)
    editor.refresh()
    _events()
    source = _row(editor, "free")
    slider = _row(editor, "gain").editor
    assert isinstance(source.editor, FloatValueStepSpinBox)
    assert isinstance(slider, FloatSliderSpinBox)
    source.editor.setSingleStep(0.5)
    slider.spin_box.setSingleStep(0.25)
    selected = _keys(editor, "scaleX", "free", "gain")
    editor.table_view.select_keys(selected)
    label = source.name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # freeは5刻み、gainは固定の0.25刻みで、代表のfreeだけ上限に達する
    popup = _start_step_ladder(editor, label)
    dy = -popup.row_rect(0).height()
    wait_ladder_unlock()
    _drag_mouse(label, kind.MouseMove, 6, dy)
    wait_ladder_unlock()
    _drag_mouse(label, kind.MouseMove, 16, dy)
    assert editor.table_view.selected_keys() == selected
    assert _values("scaleX") == [1, 1]
    assert _values("free") == [6, 4]
    assert _values("gain") == [1.25, 3.25]
    assert popup.info.current_text == "4"
    assert popup.info.result_text == "+1"
    _key(label, qt.Qt.Key.Key_Escape)
    _drag_mouse(label, kind.MouseButtonRelease, 16, dy)
    assert _values("free") == _values("gain") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_unselected_slider_uses_wheel_step_and_esc(
    editor: ChannelBoxWidget,
) -> None:
    """未選択のSlider行はホイールの刻みで単独編集し、Escで履歴を残さない。"""
    selected = _keys(editor, "free", "gain")
    editor.table_view.select_keys(selected)
    row = _row(editor, "count")
    assert isinstance(row.editor, IntSliderSpinBox)
    row.editor.spin_box.setSingleStep(3)
    label = row.name_label
    kind = qt.QEvent.Type
    _drag_mouse(label, kind.MouseButtonPress)
    _drag_mouse(label, kind.MouseMove, 20)
    assert _values("count") == [7, 9]
    assert _values("free") == _values("gain") == [1, 3]
    _key(label, qt.Qt.Key.Key_Escape)
    _drag_mouse(label, kind.MouseButtonRelease, 20)
    assert _values("count") == [1, 3]
    assert editor.table_view.selected_keys() == selected
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_middle_from_each_start_across_units(
    editor: ChannelBoxWidget,
) -> None:
    """中ドラッグでは整数の丸め前の開始値を使い、異なる単位にも同じ倍率を渡す。"""
    _set("bulkOther.rotateX", -10)
    _set("bulkReference.rotateX", 30)
    _events()
    editor.table_view.select_keys(
        _keys(editor, "rotateX", "free", "count", "enabled")
    )
    label = _row(editor, "free").name_label
    kind = qt.QEvent.Type
    middle = qt.Qt.MouseButton.MiddleButton
    cmds.flushUndo()
    _drag_mouse(label, kind.MouseButtonPress, button=middle)
    _drag_mouse(label, kind.MouseMove, -150, button=middle)
    assert _values("free") == [0.5, 1.5]
    assert _values("count") == [1, 2]
    _drag_mouse(label, kind.MouseMove, 150, button=middle)
    _drag_mouse(label, kind.MouseButtonRelease, 150, button=middle)
    assert _values("free") == _values("count") == [2, 6]
    _assert_numeric_values("rotateX", [-20, 60])
    assert _values("enabled") == [False, True]
    cmds.undo()
    _events()
    assert _values("free") == _values("count") == [1, 3]
    _assert_numeric_values("rotateX", [-10, 30])
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_discards_preview_on_node_switch(
    editor: ChannelBoxWidget,
) -> None:
    """Mayaの選択変更で元の全対象を復元し、新しい行への解放も無視する。"""
    label = _row(editor, "free").name_label
    kind = qt.QEvent.Type
    middle = qt.Qt.MouseButton.MiddleButton
    _drag_mouse(label, kind.MouseButtonPress, button=middle)
    _drag_mouse(label, kind.MouseMove, 150, button=middle)
    assert _values("free") == [2, 6]
    cmds.select("bulkOther", replace=True)
    _events()
    row = _row(editor, "free")
    _drag_mouse(row.name_label, kind.MouseButtonRelease, 150, button=middle)
    assert _values("free") == [1, 3]
    assert isinstance(row.editor, FloatValueStepSpinBox)
    assert row.editor.spin_box.value() == 1


@pytest.mark.parametrize("export", [False, True])
def test_value_drag_cancels_before_file_write(
    editor: ChannelBoxWidget, tmp_path: Path, export: bool
) -> None:
    """確定前に保存・書き出しすると、元の値がシーンにもファイルにも残る。"""
    file = cast(Callable[..., str], cmds.file)
    path = str(tmp_path / "channel_drag.ma")
    label = _row(editor, "free").name_label
    middle = qt.Qt.MouseButton.MiddleButton
    _drag_mouse(label, qt.QEvent.Type.MouseButtonPress, button=middle)
    _drag_mouse(label, qt.QEvent.Type.MouseMove, 150, button=middle)
    assert _values("free") == [2, 6]
    if export:
        file(path, type="mayaAscii", exportAll=True, force=True)
    else:
        file(rename=path)
        file(type="mayaAscii", save=True, force=True)
    assert not editor.value_drag.is_active
    assert _values("free") == [1, 3]
    file(path, open=True, force=True)
    assert _values("free") == [1, 3]


def test_value_drag_deltas_use_editable_order_and_cancel_on_error(
    editor: ChannelBoxWidget,
) -> None:
    """行順が異なっても操作元を先頭にし、入力の不足時は全行を復元する。"""
    controller = editor.controller
    locked, free, angle, gain = _keys(
        editor, "scaleX", "free", "rotateX", "gain"
    )
    cmds.setAttr("bulkReference.scaleX", lock=True)
    _events()
    # 表示の更新を挟まない外部変更でも、開始時の実値を基準にする
    _set("bulkReference.gain", 9)
    cmds.flushUndo()
    assert controller.begin_value_drag(
        (locked, free, angle, gain, free), gain, "step"
    )
    assert controller.value_drag_step_keys() == (gain, free)
    assert controller.preview_value_drag_deltas((3, -0.5)) == 1
    assert _values("gain") == [4, 10]
    assert _values("free") == [0.5, 2.5]
    assert controller.preview_value_drag_deltas((-1, 0)) == -1
    assert _values("gain") == [0, 8]
    assert _values("free") == [1, 3]

    # 操作境界が仮反映と一時Bindingを解放し、次の入力には持ち越さない
    with pytest.raises(ValueError):
        controller.preview_value_drag_deltas((1,))
    assert _values("gain") == [1, 9]
    assert not controller.finish_value_drag()
    with pytest.raises(RuntimeError):
        controller.value_drag_step_keys()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_bounds_and_mode_change(
    editor: ChannelBoxWidget,
) -> None:
    """加減算は個別の上限で止め、倍率は全行で制限し、モード変更で復元する。"""
    _set("bulkReference.gain", 8)
    _events()
    keys = _keys(editor, "free", "gain")
    controller = editor.controller
    cmds.flushUndo()
    assert controller.begin_value_drag(
        keys, keys[0], "step", steps={key: 1.0 for key in keys}
    )
    controller.preview_value_drag(5)
    assert _values("free") == [6, 8]
    assert _values("gain") == [6, 10]
    assert not controller.finish_value_drag(cancel=True)

    # gainが10に達する1.25倍で、制限のないfreeも止まる
    assert controller.begin_value_drag(keys, keys[0], "multiply")
    assert controller.value_drag_factor_range()[1] == 1.25
    controller.preview_value_drag(2.0)
    assert _values("free") == [1.25, 3.75]
    assert _values("gain") == [1.25, 10]
    controller.set_mode("states")
    _events()
    assert _values("free") == [1, 3]
    assert _values("gain") == [1, 8]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_bool_restores_mixed_values_near_origin(
    editor: ChannelBoxWidget,
) -> None:
    """真偽値はShift中も左右10pxで切り替わり、中央で各開始値に戻る。"""
    editor.table_view.select_keys(_keys(editor, "enabled", "mode"))
    label = _row(editor, "enabled").name_label
    kind = qt.QEvent.Type
    _drag_mouse(label, kind.MouseButtonPress)
    _drag_mouse(label, kind.MouseMove, 10)
    assert _values("enabled") == [True, True]
    _drag_mouse(
        label,
        kind.MouseMove,
        -10,
        modifiers=qt.Qt.KeyboardModifier.ShiftModifier,
    )
    assert _values("enabled") == [False, False]
    _drag_mouse(label, kind.MouseMove, -9)
    assert _values("enabled") == [False, True]
    _drag_mouse(label, kind.MouseButtonRelease, -9)
    assert _values("enabled") == [False, True]
    assert _values("mode") == [0, 1]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_enum_moves_in_each_definition_order(
    editor: ChannelBoxWidget,
) -> None:
    """複数Enumは各項目順に動き、操作元が末尾でも他の行は先へ進める。"""
    cmds.select(clear=True)
    for node, initial in (("bulkOther", 0), ("bulkReference", 2)):
        cmds.addAttr(
            node,
            longName="sparse",
            attributeType="enum",
            enumName="A=0:B=2:C=5:D=10",
            keyable=True,
        )
        _set(node + ".sparse", initial)
    cmds.select("bulkOther", "bulkReference", replace=True)
    editor.refresh()
    _events()
    editor.table_view.select_keys(_keys(editor, "mode", "sparse", "enabled"))
    label = _row(editor, "mode").name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    _drag_mouse(label, kind.MouseButtonPress)
    _drag_mouse(label, kind.MouseMove, 10)
    assert _values("mode") == [1, 2]
    assert _values("sparse") == [2, 5]
    _drag_mouse(label, kind.MouseMove, -20)
    assert _values("mode") == _values("sparse") == [0, 0]
    _drag_mouse(label, kind.MouseButtonRelease, 20)
    assert _values("mode") == [2, 2]
    assert _values("sparse") == [5, 10]
    assert _values("enabled") == [False, True]
    cmds.undo()
    _events()
    assert _values("mode") == [0, 1]
    assert _values("sparse") == [0, 2]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_vertical_and_modified_press_keep_selection_gestures(
    editor: ChannelBoxWidget,
) -> None:
    """縦移動から横へ向きを変えた場合と修飾キー押下時は属性選択を優先する。"""
    first = _row(editor, "translateX").name_label
    last = _row(editor, "translateZ").name_label
    dy = (
        last.mapToGlobal(last.rect().center()).y()
        - first.mapToGlobal(first.rect().center()).y()
    )
    kind = qt.QEvent.Type
    _drag_mouse(first, kind.MouseButtonPress)
    _drag_mouse(first, kind.MouseMove, 0, dy)
    _drag_mouse(first, kind.MouseMove, 100, dy)
    _drag_mouse(first, kind.MouseButtonRelease, 100, dy)
    assert editor.table_view.selected_keys() == _keys(
        editor, "translateX", "translateY", "translateZ"
    )
    for view in _translation_views(editor):
        _assert_field_selection(view.spin_box, False)
        _assert_field_selection(view.step_spin_box, False)
    for modifier in (
        qt.Qt.KeyboardModifier.ControlModifier,
        qt.Qt.KeyboardModifier.ShiftModifier,
    ):
        _drag_mouse(last, kind.MouseButtonPress, modifiers=modifier)
        _drag_mouse(last, kind.MouseMove, 30, modifiers=modifier)
        _drag_mouse(last, kind.MouseButtonRelease, 30, modifiers=modifier)
    assert _values("translateX") == _values("translateZ") == [0, 0]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_value_drag_ignores_text_and_numeric_fields(
    editor: ChannelBoxWidget,
) -> None:
    """文字列行や数値の値欄・Step欄を左右に動かしても値の編集を開始しない。"""
    view = _row(editor, "free").editor
    assert isinstance(view, FloatValueStepSpinBox)
    editor.table_view.select_keys(_keys(editor, "free", "label"))
    kind = qt.QEvent.Type
    for source in (
        _row(editor, "label").name_label,
        view.spin_box,
        view.step_spin_box,
    ):
        for button in (
            qt.Qt.MouseButton.LeftButton,
            qt.Qt.MouseButton.MiddleButton,
        ):
            _drag_mouse(source, kind.MouseButtonPress, button=button)
            _drag_mouse(source, kind.MouseMove, 150, button=button)
            _drag_mouse(source, kind.MouseButtonRelease, 150, button=button)
    assert _values("label") == ["bulkOther", "bulkReference"]
    assert _values("free") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_explicit_same_string_value_edits_other_nodes(
    editor: ChannelBoxWidget,
) -> None:
    """基準と同じ文字列の再確定も、入力handlerを通して他ノードへ適用する。"""
    view = _row(editor, "label").editor
    assert isinstance(view, StringLineEdit)
    view.setFocus()
    view.selectAll()
    _key(view, qt.Qt.Key.Key_B, "bulkReference")
    _key(view, qt.Qt.Key.Key_Return)
    assert _values("label") == ["bulkReference", "bulkReference"]


def test_same_enum_item_activation_edits_other_nodes(
    editor: ChannelBoxWidget,
) -> None:
    """同じenum項目の明示選択だけを全対象へ適用し、表示更新では適用しない。"""
    view = _row(editor, "mode").editor
    assert isinstance(view, EnumComboBox)
    view.setCurrentIndex(view.currentIndex())
    assert _values("mode") == [0, 1]
    view.activated.emit(view.currentIndex())
    assert _values("mode") == [1, 1]
    cmds.undo()
    _events()
    assert _values("mode") == [0, 1]


@pytest.mark.parametrize("attribute", ["drawStyle", "probeEnum"])
def test_thousand_joint_enums_apply_once_with_linear_definition_reads(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    attribute: str,
) -> None:
    """千jointの標準・動的enumを一回で編集し、定義取得と一時Bindingを抑える。"""
    nodes = tuple(
        cmds.createNode("joint", name=f"bulkDrawStyle{index}")
        for index in range(1000)
    )
    if attribute == "probeEnum":
        for node in nodes:
            cmds.addAttr(
                node,
                longName=attribute,
                attributeType="enum",
                enumName="A:B:C",
            )
    cmds.setAttr(nodes[-1] + "." + attribute, channelBox=True)
    cmds.select(*nodes, replace=True)
    _events()
    row = _row(editor, attribute)
    view = row.editor
    assert isinstance(view, EnumComboBox)
    assert len(row.row.binding.target_states) == 1
    assert view.currentIndex() == 0
    view.setFocus()
    _events()
    cmds.flushUndo()

    # 時間制限に頼らず、実際のMaya定義問い合わせの二乗増加を早期に検出する
    original_definition = EnumPlugValue.read_definition
    definition_reads = 0
    definition_budget = 40 * len(nodes)

    def query_definition(
        value: EnumPlugValue, *, refresh: bool = False
    ) -> EnumDefinition:
        """定義の実読取りを数え、全件走査の繰り返しを上限で止める。"""
        nonlocal definition_reads
        definition_reads += 1
        assert definition_reads <= definition_budget
        return original_definition(value, refresh=refresh)

    original_create = cast(
        Callable[..., MayaEnumPlugsBinding],
        getattr(editor.controller, "_create_enum_binding"),
    )
    temporary: list[tuple[MayaEnumPlugsBinding, bool, int]] = []

    def create_binding(
        path: str,
        targets: list[str],
        excluded: list[str],
        *,
        monitor: bool = True,
    ) -> MayaEnumPlugsBinding:
        """実際の一時Bindingを保持し、適用回数・対象数・監視指定を確認する。"""
        binding = original_create(path, targets, excluded, monitor=monitor)
        temporary.append((binding, monitor, len(binding.target_states)))
        return binding

    monkeypatch.setattr(EnumPlugValue, "read_definition", query_definition)
    monkeypatch.setattr(
        editor.controller, "_create_enum_binding", create_binding
    )

    # 下キー一回で次項目へ移し、signalの重複適用も検出する
    _key(view, qt.Qt.Key.Key_Down)
    assert len(temporary) == 1
    binding, monitored, target_count = temporary[0]
    assert not monitored
    assert target_count == len(nodes)
    assert binding.is_disposed
    assert 0 < definition_reads <= definition_budget
    assert all(cmds.getAttr(node + "." + attribute) == 1 for node in nodes)
    assert len(row.row.binding.target_states) == 1
    assert not row.row.binding.is_disposed
    _events()

    # 一操作のUndo/Redoで全件を復元し、UI同期が再適用を起こさないことを確認する
    cmds.undo()
    _events()
    assert all(cmds.getAttr(node + "." + attribute) == 0 for node in nodes)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert all(cmds.getAttr(node + "." + attribute) == 1 for node in nodes)
    assert sum(not monitored for _, monitored, _ in temporary) == 1


@pytest.mark.parametrize(
    "operation",
    [
        "enum",
        "align_selected",
        "align_filtered",
        "paste_all",
        "paste_filtered",
        "paste_selected_single",
        "paste_selected_multi",
    ],
)
def test_enum_edit_paths_use_operation_validation(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    """enum入力・混合行揃え・各Paste経路を操作単位の検証へ統一する。"""
    _events()
    memory = _MemoryClipboard()
    monkeypatch.setattr(editor.controller, "_value_clipboard", memory)
    original_apply = controller_module.apply_plugs_values
    policies: list[Literal["per_write", "operation"]] = []

    def apply_and_record(
        edits: Sequence[MayaPlugsValueEdit],
        *,
        edit_session: MayaEditSession | None = None,
        enum_validation: Literal["per_write", "operation"] = "per_write",
    ) -> bool:
        """実適用を維持し、enumを含む要求へ渡した検証方針を記録する。"""
        assert any(isinstance(edit, MayaEnumValueEdit) for edit in edits)
        policies.append(enum_validation)
        return original_apply(
            edits,
            edit_session=edit_session,
            enum_validation=enum_validation,
        )

    monkeypatch.setattr(
        controller_module, "apply_plugs_values", apply_and_record
    )
    paste_name = (
        "apply_scalar_value_transfer"
        if operation == "paste_all"
        else (
            "apply_scalar_value_to_paths"
            if operation == "paste_selected_single"
            else "apply_scalar_value_transfer_to_paths"
        )
    )
    original_paste = cast(
        Callable[..., MayaScalarPasteResult],
        getattr(controller_module, paste_name),
    )

    def paste_and_record(
        *args: object, **kwargs: object
    ) -> MayaScalarPasteResult:
        """公開Paste入口の検証方針を記録し、実際の値適用も行う。"""
        policy = kwargs.get("enum_validation", "per_write")
        if policy == "operation":
            policies.append("operation")
        else:
            assert policy == "per_write"
            policies.append("per_write")
        return original_paste(*args, **kwargs)

    monkeypatch.setattr(controller_module, paste_name, paste_and_record)
    keys = _keys(editor, "free", "mode")
    if operation == "enum":
        enum_keys = _keys(editor, "mode")
        assert editor.controller.apply_enum_values(enum_keys, enum_keys[0], 2)
    elif operation == "align_selected":
        assert editor.controller.align_selected_values(keys)
    elif operation == "align_filtered":
        assert editor.controller.align_filtered_values("keyable")
    else:
        copy_keys = (
            _keys(editor, "mode")
            if operation == "paste_selected_single"
            else keys
        )
        editor.controller.copy_selected_values(copy_keys)
        if operation == "paste_all":
            assert editor.controller.paste_copied_values()
        elif operation == "paste_filtered":
            assert editor.controller.paste_copied_values("keyable")
        else:
            assert editor.controller.paste_copied_values_to_selected(copy_keys)
    assert policies == ["operation"]
    assert _values("mode") == ([2, 2] if operation == "enum" else [1, 1])


def test_scalar_types_edit_all_nodes_and_skip_changed_enum_definition(
    editor: ChannelBoxWidget,
) -> None:
    """bool・整数・文字列も全対象へ適用し、後続enumの定義差は操作時に除外する。"""
    assert editor.controller.apply_bool_values(_keys(editor, "enabled"), True)
    assert _values("enabled") == [True, True]
    assert editor.controller.apply_numeric_values(_keys(editor, "count"), 12)
    assert _values("count") == [12, 12]
    assert editor.controller.apply_string_values(
        _keys(editor, "label"), "same"
    )
    assert _values("label") == ["same", "same"]
    cmds.addAttr("bulkOther.mode", edit=True, enumName="First:Different:Third")
    keys = _keys(editor, "mode")
    assert editor.controller.apply_enum_values(keys, keys[0], 2)
    assert _values("mode") == [0, 2]


@pytest.mark.parametrize(
    "operation", ["numeric", "offset", "bool", "enum", "string", "round"]
)
def test_mixed_selection_prepares_only_edited_types_and_reports_candidates(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    """混在選択で非対応型の全件Bindingを作らず、対象型だけを一回でUndoする。"""
    names = ("free", "count", "enabled", "mode", "label")
    _set("bulkOther.free", 1.26)
    _set("bulkReference.free", 3.76)
    _events()
    keys = _keys(editor, *names)
    before = {name: _values(name) for name in names}
    created = _record_bulk_drag_rows(editor, monkeypatch)
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    cmds.flushUndo()
    controller = editor.controller
    expected = dict(before)
    if operation in ("numeric", "offset"):
        changed_names = ("free", "count")
        if operation == "numeric":
            assert controller.apply_numeric_values(keys, 7)
            expected.update(free=[7, 7], count=[7, 7])
        else:
            assert controller.offset_numeric_values(keys, 1)
            expected.update(free=[2.26, 4.76], count=[2, 4])
    elif operation == "bool":
        changed_names = ("enabled",)
        assert controller.apply_bool_values(keys, False)
        expected["enabled"] = [False, False]
    elif operation == "enum":
        changed_names = ("mode",)
        assert controller.apply_enum_values(keys, _keys(editor, "mode")[0], 2)
        expected["mode"] = [2, 2]
    elif operation == "string":
        changed_names = ("label",)
        assert controller.apply_string_values(keys, "same")
        expected["label"] = ["same", "same"]
    else:
        changed_names = ("free",)
        assert controller.round_selected_values(keys, 1)
        expected["free"] = [1.3, 3.8]
    controller.finish_value_edit()
    assert tuple(row.attribute.name for row in created) == changed_names
    assert all(len(row.binding.target_states) == 2 for row in created)
    assert reports[-1].startswith(
        f"適用候補: {2 * len(changed_names)}属性 / "
        f"対象外: {len(names) - len(changed_names)}件"
    )
    _assert_values(expected)
    cmds.undo()
    _events()
    assert {name: _values(name) for name in names} == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    _assert_values(expected)


def test_numeric_selection_rejects_stale_unsupported_key_before_preparing_rows(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """対象外型でも古いキーは先に拒否し、部分入力や一時行の構築を残さない。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    before = _values("free")
    keys = _keys(editor, "free") + (("missing", "string"),)
    with pytest.raises(RuntimeError, match="属性の構成"):
        editor.controller.apply_numeric_values(keys, 7)
    with pytest.raises(RuntimeError, match="属性の構成"):
        editor.controller.begin_value_drag(keys, keys[0], "multiply")
    assert not created
    assert _values("free") == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_numeric_selection_with_no_matching_types_avoids_all_target_bindings(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """非対応型だけの数値入力は全件の値・enum定義を読まず候補ゼロで終える。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    assert not editor.controller.offset_numeric_values(
        _keys(editor, "enabled", "mode", "label"), 1
    )
    editor.controller.finish_value_edit()
    assert not created
    assert reports[-1].startswith("適用候補: 0属性 / 対象外: 3件")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("operation", ["align", "round"])
def test_filtered_operations_read_display_details_only_from_reference(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    """基準だけに表示条件を問い合わせ、対応先は正式pathと型だけで結ぶ。"""
    _set("bulkOther.free", 1.26)
    _set("bulkReference.free", 3.76)
    _events()
    names = ("free", "count", "enabled", "mode", "label")
    before = {name: _values(name) for name in names}
    original = controller_module.inspect_scalar_attributes
    original_types = controller_module.inspect_scalar_attribute_types
    details: list[str] = []
    types: list[tuple[str, tuple[str, ...]]] = []

    def inspect_details(
        name: str, *, paths: Sequence[str] | None = None
    ) -> tuple[ScalarAttributeInfo, ...]:
        """表示用の詳細取得を記録し、実際の列挙を行う。"""
        details.append(name)
        return original(name, paths=paths)

    def inspect_types(
        name: str, *, paths: Sequence[str] | None = None
    ) -> tuple[ScalarAttributeTypeInfo, ...]:
        """照合用の正式pathを記録し、軽量な列挙を行う。"""
        assert paths is not None
        types.append((name, tuple(paths)))
        return original_types(name, paths=paths)

    created = _record_bulk_drag_rows(editor, monkeypatch)
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    cmds.flushUndo()
    with monkeypatch.context() as patch:
        patch.setattr(
            controller_module, "inspect_scalar_attributes", inspect_details
        )
        patch.setattr(
            controller_module, "inspect_scalar_attribute_types", inspect_types
        )
        if operation == "align":
            assert editor.controller.align_filtered_values("keyable")
            expected = {name: [before[name][-1]] * 2 for name in names}
        else:
            assert editor.controller.round_filtered_values("keyable", 1)
            expected = dict(before, free=[1.3, 3.8])
    assert details == ["|bulkReference"]
    assert len(types) == 1 and types[0][0] == "|bulkOther"
    assert set(types[0][1]) == {row.attribute.path for row in created}
    if operation == "round":
        assert all(
            row.attribute.kind in ("number", "distance", "angle")
            for row in created
        )
        assert reports[-1].startswith(
            f"適用候補: {2 * len(created)}属性 / 対象外: 5件"
        )
    _assert_values(expected)
    cmds.undo()
    _events()
    assert {name: _values(name) for name in names} == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    _assert_values(expected)


@pytest.mark.parametrize("operation", ["align", "round"])
@pytest.mark.parametrize("attribute_count", [1, 2])
def test_filtered_operations_share_nodes_only_for_multiple_rows(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    attribute_count: int,
) -> None:
    """多数ノードの複数行構築だけを共有し、適用前に閉じてUndoRedoを維持する。"""
    names = ("free", "gain")[:attribute_count]
    for node, initial in (("bulkOther", 1.26), ("bulkReference", 3.76)):
        for name in names:
            _set(node + "." + name, initial)
            cmds.setAttr(node + "." + name, keyable=False, channelBox=True)
    editor.refresh()
    _events()
    original_scope = controller_module.shared_scalar_plug_nodes
    original_resolve = controller_module.resolve_float_plug
    original_apply = controller_module.apply_plugs_values
    active = False
    events: list[str] = []
    resolved: dict[str, list[MayaFloatPlug]] = {}
    scope_states: list[bool] = []

    @contextmanager
    def scope() -> Generator[None, None, None]:
        """実際の共有範囲を維持し、構築と書込みの境界を記録する。"""
        nonlocal active
        with original_scope():
            active = True
            events.append("enter")
            try:
                yield
            finally:
                active = False
                events.append("leave")

    def resolve(node_name: str, path: str) -> MayaFloatPlug:
        """属性照合を実行し、同じnodeの各行が参照するwrapperを保持する。"""
        plug = original_resolve(node_name, path)
        resolved.setdefault(node_name, []).append(plug)
        scope_states.append(active)
        return plug

    def apply(
        edits: Sequence[MayaPlugsValueEdit],
        *,
        edit_session: MayaEditSession | None = None,
        enum_validation: Literal["per_write", "operation"] = "per_write",
    ) -> bool:
        """既存の検証・Undoへ入る前に共有が終了したことを要求する。"""
        assert not active
        events.append("apply")
        return original_apply(
            edits, edit_session=edit_session, enum_validation=enum_validation
        )

    monkeypatch.setattr(controller_module, "shared_scalar_plug_nodes", scope)
    monkeypatch.setattr(controller_module, "resolve_float_plug", resolve)
    monkeypatch.setattr(controller_module, "apply_plugs_values", apply)
    cmds.flushUndo()
    if operation == "align":
        assert editor.controller.align_filtered_values("channel_box")
    else:
        assert editor.controller.round_filtered_values("channel_box", 1)
    shared = attribute_count > 1
    assert events == (["enter", "leave", "apply"] if shared else ["apply"])
    assert len(resolved) == 2
    assert all(state == shared for state in scope_states)
    for plugs in resolved.values():
        assert len(plugs) == attribute_count
        if attribute_count > 1:
            assert (plugs[0].node is plugs[1].node) == shared
    wanted: list[object] = [3.76, 3.76] if operation == "align" else [1.3, 3.8]
    _assert_values({name: wanted for name in names})
    cmds.undo()
    _events()
    for name in names:
        assert _values(name) == [1.26, 3.76]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    _assert_values({name: wanted for name in names})
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)


def test_filtered_align_keeps_uniform_values_outside_changed_limits(
    editor: ChannelBoxWidget,
) -> None:
    """同値行は後から制限が狭まっていても再適用せず、他の混在行だけ揃える。"""
    for node in ("bulkOther", "bulkReference"):
        _set(node + ".free", 9)
    cmds.addAttr("bulkOther.free", edit=True, maxValue=5)
    _events()
    cmds.flushUndo()
    assert editor.controller.align_filtered_values("keyable")
    assert _values("free") == [9, 9]
    assert _values("gain") == [3, 3]
    cmds.undo()
    assert _values("free") == [9, 9]
    assert _values("gain") == [1, 3]


@pytest.mark.parametrize("locked", [False, True])
def test_bulk_curve_copy_keeps_enum_targets_without_value_bindings(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    locked: bool,
) -> None:
    """異なる定義のenumをコピーし、Mayaのlock規則・選択順・履歴を保つ。"""
    nodes = ("bulkOther", "bulkReference")
    for index, node in enumerate(nodes):
        cmds.setKeyframe(node, attribute="free", time=1, value=11 + index)
        cmds.setKeyframe(node, attribute="mode", time=1, value=index + 1)
    cmds.addAttr("bulkOther.mode", edit=True, enumName="Other:Second:Third")
    cmds.setAttr("bulkOther.mode", lock=locked)
    _events()
    created = _record_bulk_drag_rows(editor, monkeypatch)
    keys = _keys(editor, "free", "mode")
    before = {name: _values(name) for name in ("free", "mode")}
    cmds.flushUndo()
    assert editor.controller.copy_animation_curves_selected(keys) == (
        3 if locked else 4
    )
    assert not created
    copied = (
        editor.controller._animation_curve_copy  # pyright: ignore[reportPrivateUsage]
    )
    assert copied is not None
    items = copied.clipboard.clipboardItems()
    actual: dict[tuple[int, str], float] = {}
    for curve in copied.curves:
        item = items[curve.item_index]
        assert item.fullAttributeName == curve.path
        assert item.nodeName.lstrip("|") == nodes[curve.node_index]
        actual[(curve.node_index, curve.path)] = (
            controller_module.oma.MFnAnimCurve(item.animCurve).value(0)
        )
    assert actual == {
        (index, name): before[name][index]
        for name in ("free", "mode")
        for index in range(2)
        if not (locked and name == "mode" and index == 0)
    }
    assert {name: _values(name) for name in before} == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("kind", ["doubleLinear", "doubleAngle"])
def test_numeric_unit_mismatch_is_excluded_at_operation_time(
    editor: ChannelBoxWidget, kind: str
) -> None:
    """同じ数値pathでも無単位と距離・角度を混同して適用しない。"""
    cmds.deleteAttr("bulkOther.free")
    cmds.addAttr(
        "bulkOther", longName="free", attributeType=kind, keyable=True
    )
    _set("bulkOther.free", 2)
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 7)
    assert _values("free") == [2, 7]


def test_operation_rechecks_missing_wrong_type_and_locked_targets(
    editor: ChannelBoxWidget,
) -> None:
    """表示後の属性削除・型違い・lockを操作時に判定し、対応対象だけ編集する。"""
    missing = cmds.createNode("network", name="bulkMissing")
    wrong = cmds.createNode("network", name="bulkWrongType")
    cmds.addAttr(wrong, longName="free", attributeType="long", keyable=True)
    cmds.select(missing, wrong, "bulkOther", "bulkReference", replace=True)
    _events()
    cmds.setAttr("bulkOther.free", lock=True)
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 7)
    assert _values("free") == [1, 7]
    assert cmds.getAttr(wrong + ".free") == 0
    cmds.setAttr("bulkOther.free", lock=False)
    cmds.deleteAttr("bulkOther.free")
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 8)
    assert cmds.getAttr("bulkReference.free") == 8
    assert not cmds.objExists("bulkOther.free")


def test_secondary_range_violation_rejects_the_whole_multirow_edit(
    editor: ChannelBoxWidget,
) -> None:
    """基準にない後続の範囲制限も検証し、他の行へ部分適用を残さない。"""
    cmds.addAttr("bulkOther.free", edit=True, minValue=0, maxValue=5)
    cmds.flushUndo()
    with pytest.raises((ValueError, RuntimeError)):
        editor.controller.apply_numeric_values(
            _keys(editor, "gain", "free"), 8
        )
    assert _values("free") == [1, 3]
    assert _values("gain") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_renamed_secondary_node_remains_an_edit_target(
    editor: ChannelBoxWidget,
) -> None:
    """非基準ノードの旧名が再利用されても、選択時の実体だけへ適用する。"""
    selected_ids = editor.controller.node_ids
    renamed = cmds.rename("bulkOther", "bulkRenamed")
    other = cmds.createNode("transform", name="bulkOther", skipSelect=True)
    cmds.addAttr(other, longName="free", attributeType="double", keyable=True)
    _events()
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 7)
    assert editor.controller.node_ids == selected_ids
    assert cmds.getAttr(renamed + ".free") == 7
    assert cmds.getAttr("bulkReference.free") == 7
    assert cmds.getAttr(other + ".free") == 0


def test_selected_instance_path_survives_operations_and_parent_rename(
    editor: ChannelBoxWidget,
) -> None:
    """非DAGと複数のinstanceを混ぜても、実体ごとの初出順と経路を保つ。"""
    first_parent = cmds.createNode("transform", name="bulkFirstParent")
    second_parent = cmds.createNode("transform", name="bulkSecondParent")
    cmds.parent("bulkOther", first_parent)
    cmds.parent("|bulkFirstParent|bulkOther", second_parent, addObject=True)
    dg = cmds.createNode("network", name="bulkNetwork")
    cmds.addAttr(dg, longName="free", attributeType="double", keyable=True)

    # 同じ実体の別経路を最後に加えても基準はbulkReferenceのまま
    selected = "|bulkSecondParent|bulkOther"
    expected = (dg, selected, "|bulkReference")
    selection = om.MSelectionList()
    for name in (*expected, "|bulkFirstParent|bulkOther"):
        selection.add(name)
    om.MGlobal.setActiveSelectionList(selection)
    _events()
    assert editor.controller.node_names == expected
    assert editor.controller.node_ids == tuple(
        cmds.ls(name, uuid=True)[0] for name in expected
    )
    assert editor.controller.representative_node_name == "|bulkReference"
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 7)
    assert editor.controller.node_names == expected
    assert cmds.getAttr(dg + ".free") == 7
    cmds.rename(second_parent, "bulkRenamedParent")
    _events()
    assert editor.controller.apply_numeric_values(_keys(editor, "free"), 8)
    assert editor.controller.node_names[1] == "|bulkRenamedParent|bulkOther"
    assert cmds.getAttr("|bulkFirstParent|bulkOther.free") == 8


@pytest.mark.parametrize("interruption", ["selection", "close"])
@pytest.mark.parametrize(
    "operation", ["numeric", "align_filtered", "round_filtered"]
)
def test_interruption_during_bulk_write_restores_all_old_targets(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    interruption: str,
    operation: str,
) -> None:
    """書込み途中の選択変更・closeで一時Bindingも終了し、部分適用を復旧する。"""
    original = cast(Callable[..., None], cmds.setAttr)
    interrupted = False
    if operation == "round_filtered":
        _set("bulkOther.free", 1.25)
        _set("bulkReference.free", 3.75)
        _events()
    initial = _values("free")

    def set_and_interrupt(*args: object, **kwargs: object) -> None:
        """最初の実書込み直後に、入力を無効化する外部操作を挟む。"""
        nonlocal interrupted
        original(*args, **kwargs)
        if not interrupted:
            interrupted = True
            if interruption == "selection":
                cmds.select("bulkOther", replace=True)
            else:
                editor.controller.dispose()

    monkeypatch.setattr(cmds, "setAttr", set_and_interrupt)
    with pytest.raises((RuntimeError, ExceptionGroup)):
        if operation == "align_filtered":
            editor.controller.align_filtered_values("visible")
        elif operation == "round_filtered":
            editor.controller.round_filtered_values("visible", 1)
        else:
            editor.controller.apply_numeric_values(
                _keys(editor, "free", "gain"), 7
            )
    assert interrupted
    assert _values("free") == initial
    assert _values("gain") == [1, 3]


def test_slider_keeps_live_updates_and_one_undo_for_all_nodes(
    editor: ChannelBoxWidget,
) -> None:
    """Sliderの複数更新を全対象へ反映し、一操作を一回のUndoへまとめる。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    view.slider.setSliderDown(True)
    for value in (20, 30, 40):
        view.slider.setValue(value)
        assert _values("count") == [value, value]
    view.slider.setSliderDown(False)
    _events()
    assert not editor.controller.value_edit_session.is_editing
    cmds.undo()
    _events()
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert _values("count") == [40, 40]


@pytest.mark.parametrize("auto_key", [False, True])
def test_connected_slider_keeps_animation_and_undo_rules(
    editor: ChannelBoxWidget, auto_key: bool
) -> None:
    """一時Bindingでも時間カーブの連続編集とAuto Keyの一操作Undoを維持する。"""
    for node in ("bulkOther", "bulkReference"):
        cmds.setKeyframe(node + ".count", time=1, value=10)
        cmds.setKeyframe(node + ".count", time=10, value=20)
    cmds.currentTime(5)
    cmds.autoKeyframe(state=auto_key)
    editor.refresh()
    _events()
    initial = _values("count")
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    cmds.flushUndo()
    view.slider.setSliderDown(True)
    for value in (30, 40, 50):
        view.slider.setValue(value)
        assert _values("count") == [value, value]
    view.slider.setSliderDown(False)
    cmds.undo()
    _events()
    assert _values("count") == initial
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert all(
        cmds.keyframe(node + ".count", query=True, keyframeCount=True) == 2
        for node in ("bulkOther", "bulkReference")
    )


def test_selection_changes_while_disposing_rows(
    editor: ChannelBoxWidget,
) -> None:
    """入力終了中に選択が変わった場合、変更前の行を一度も再接続しない。"""
    controller = editor.controller
    updates: list[tuple[str, ...]] = []

    def switch_target() -> None:
        """最初の破棄通知でだけ対象を切り替える。"""
        controller.rows_about_to_change.disconnect(switch_target)
        cmds.select("bulkOther", replace=True)

    def remember_targets() -> None:
        """実際に画面へ渡した選択順を記録する。"""
        updates.append(controller.node_names)

    controller.rows_about_to_change.connect(switch_target)
    controller.rows_changed.connect(remember_targets)
    try:
        controller.refresh()
        _events()
        assert updates == [("|bulkOther",)]
        assert _row(editor, "free").row.binding.value == 1
    finally:
        controller.rows_changed.disconnect(remember_targets)


def test_selection_change_discards_old_numeric_draft(
    editor: ChannelBoxWidget,
) -> None:
    """選択変更時は未確定値を旧対象にも新対象にも適用しない。"""
    view = _row(editor, "free").editor
    assert isinstance(view, FloatValueStepSpinBox)
    view.spin_box.setFocus()
    view.spin_box.selectAll()
    _key(view.spin_box, qt.Qt.Key.Key_9, "9")
    cmds.select("bulkOther", replace=True)
    _events()
    assert _values("free") == [1, 3]
    assert _row(editor, "free").row.binding.value == 1
    assert editor.controller.representative_node_name == "|bulkOther"


def test_copy_uses_reference_and_paste_menu_edits_all_targets(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """値Copyの基準一個と、値Pasteの全対象というメニューの対象範囲を維持する。"""
    memory = _MemoryClipboard()
    monkeypatch.setattr(editor.controller, "_value_clipboard", memory)
    editor.table_view.select_keys(_keys(editor, "free"))
    _row(editor, "free").context_menu.copy_selected_values_action.trigger()
    copied = memory.read()
    assert len(copied.nodes) == 1
    assert copied.nodes[0].values[0].value == 3
    _set("bulkReference.free", 6)
    _events()
    row = _row(editor, "free")
    row.context_menu.aboutToShow.emit()
    assert row.context_menu.paste_selected_values_action.isEnabled()
    row.context_menu.paste_selected_values_action.trigger()
    _events()
    assert _values("free") == [3, 3]


def test_align_lock_and_keyframe_menus_keep_all_targets(
    editor: ChannelBoxWidget,
) -> None:
    """混在を常時計測しなくても整列・lock・キー設定を全対象へ実行できる。"""
    row = _row(editor, "free")
    editor.table_view.select_keys(_keys(editor, "free"))
    row.context_menu.aboutToShow.emit()
    assert row.context_menu.align_action.isEnabled()
    row.context_menu.align_action.trigger()
    assert _values("free") == [3, 3]
    editor.controller.set_selected_locked(_keys(editor, "free"), True)
    assert all(
        cmds.getAttr(node + ".free", lock=True)
        for node in ("bulkOther", "bulkReference")
    )
    editor.controller.set_selected_locked(_keys(editor, "free"), False)
    _events()
    assert editor.controller.set_keyframes_selected(_keys(editor, "free")) == 2
    assert all(
        cmds.keyframe(node + ".free", query=True, keyframeCount=True) == 1
        for node in ("bulkOther", "bulkReference")
    )


@pytest.mark.parametrize("operation", ["lock", "display"])
@pytest.mark.parametrize("mode", ["values", "states"])
def test_thousand_node_state_operations_keep_flags_and_one_undo(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    mode: Literal["values", "states"],
) -> None:
    """千対象のlock・表示変更が値を変えず、一回のUndo/Redoで復元する。"""
    nodes = tuple(
        cmds.createNode("transform", name=f"bulkState{index}")
        for index in range(1000)
    )
    cmds.select(*nodes, replace=True)
    _events()
    keys = _keys(editor, "translateX")
    editor.controller.set_mode(mode)
    if mode == "states":
        editor.controller.set_attribute_filter("visible")
    _events()
    created = _record_bulk_drag_rows(editor, monkeypatch)
    cmds.flushUndo()

    if mode == "states":
        row = next(
            row
            for row in editor.row_widgets
            if row.row.attribute.name == "translateX"
        )
        assert isinstance(row, AttributeStateRowWidget)
        button = (
            row.lock_check_box
            if operation == "lock"
            else row.display_buttons["channel_box"]
        )
        button.click()
    elif operation == "lock":
        assert editor.controller.set_selected_locked(keys, True)
    else:
        assert editor.controller.set_selected_display(keys, "channel_box")
    assert not created

    def flags() -> tuple[tuple[bool, bool, bool], ...]:
        """全対象の自身のlock・keyable・channelBox状態を取得する。"""
        return tuple(
            (
                bool(cmds.getAttr(node + ".translateX", lock=True)),
                bool(cmds.getAttr(node + ".translateX", keyable=True)),
                bool(cmds.getAttr(node + ".translateX", channelBox=True)),
            )
            for node in nodes
        )

    applied = (
        (True, True, False) if operation == "lock" else (False, False, True)
    )
    assert flags() == (applied,) * len(nodes)
    assert all(cmds.getAttr(node + ".translateX") == 0 for node in nodes)
    cmds.undo()
    assert flags() == ((False, True, False),) * len(nodes)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert flags() == (applied,) * len(nodes)
    _events()


@pytest.mark.parametrize(
    "operation", ["lock", "display", "key", "layer", "mute"]
)
def test_bulk_menu_operations_keep_different_enum_definitions_without_value_bindings(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """定義が別のenumも従来どおり操作し、値Bindingを作らず一回でUndoする。"""
    cmds.addAttr("bulkOther.mode", edit=True, enumName="Other:Second:Third")
    names = ("bulkOther.mode", "bulkReference.mode")
    layer = ""
    if operation == "mute":
        cmds.setKeyframe(*names, time=1)
    elif operation == "layer":
        layer = cast(str, cmds.animLayer("bulkMenuLayer"))
        root = cast(str, cmds.animLayer(query=True, root=True))
        cmds.animLayer(root, edit=True, selected=False)
        cmds.animLayer(layer, edit=True, selected=True)
    _events()
    keys = _keys(editor, "mode")
    created = _record_bulk_drag_rows(editor, monkeypatch)
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    cmds.flushUndo()
    controller = editor.controller
    if operation == "lock":
        assert controller.set_selected_locked(keys, True)
        assert all(cmds.getAttr(name, lock=True) for name in names)
    elif operation == "display":
        assert controller.set_selected_display(keys, "channel_box")
        assert all(cmds.getAttr(name, channelBox=True) for name in names)
    elif operation == "key":
        assert controller.set_keyframes_selected(keys) == 2
        assert all(
            cmds.keyframe(name, query=True, keyframeCount=True) == 1
            for name in names
        )
    elif operation == "layer":
        assert controller.edit_animation_layers_selected(keys, add=True) == 2
        assert (
            len(
                cast(
                    list[str],
                    cmds.animLayer(layer, query=True, attribute=True),
                )
            )
            == 2
        )
    else:
        assert controller.set_muted_selected(keys, muted=True) == 2
        assert all(cmds.mute(name, query=True) for name in names)
    assert not reports
    assert not created
    assert _values("mode") == [0, 1]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    if operation == "lock":
        assert not any(cmds.getAttr(name, lock=True) for name in names)
    elif operation == "display":
        assert all(cmds.getAttr(name, keyable=True) for name in names)
    elif operation == "key":
        assert not any(
            cmds.keyframe(name, query=True, keyframeCount=True)
            for name in names
        )
    elif operation == "layer":
        assert not cmds.animLayer(layer, query=True, attribute=True)
    else:
        assert not any(cmds.mute(name, query=True) for name in names)


@pytest.mark.parametrize("operation", ["lock", "display"])
@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("mode", ["values", "states"])
def test_bulk_state_targets_report_missing_and_wrong_types(
    editor: ChannelBoxWidget,
    operation: str,
    missing: bool,
    mode: Literal["values", "states"],
) -> None:
    """対応先の欠損と型違いを除外し、状態操作の候補件数を通知する。"""
    keys = _keys(editor, "free")
    editor.controller.set_mode(mode)
    _events()
    cmds.deleteAttr("bulkOther.free")
    if not missing:
        cmds.addAttr(
            "bulkOther", longName="free", attributeType="long", keyable=True
        )
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    cmds.flushUndo()
    if operation == "lock":
        assert editor.controller.set_selected_locked(keys, True)
        assert cmds.getAttr("bulkReference.free", lock=True)
        if not missing:
            assert not cmds.getAttr("bulkOther.free", lock=True)
    else:
        assert editor.controller.set_selected_display(keys, "hidden")
        assert not cmds.getAttr("bulkReference.free", keyable=True)
        if not missing:
            assert cmds.getAttr("bulkOther.free", keyable=True)
    assert reports[-1].startswith("適用候補: 1属性 / 対象外: 1件")
    assert ("対応する属性なし" if missing else "型・単位が異なる") in reports[
        -1
    ]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("operation", ["lock", "display"])
@pytest.mark.parametrize("mode", ["values", "states"])
def test_bulk_state_targets_keep_each_rows_reference_constraint(
    editor: ChannelBoxWidget,
    operation: str,
    mode: Literal["values", "states"],
) -> None:
    """基準で状態変更不可の行全体を除外し、他の行だけを一括変更する。"""
    keys = _keys(editor, "translateX", "free")
    editor.controller.set_mode(mode)
    _events()
    if operation == "lock":
        cmds.setAttr("bulkReference.translate", lock=True)
    else:
        # 定義由来の両Trueは、setAttrでは作れない表示編集不可の状態になる
        cmds.deleteAttr("bulkReference.free")
        definition = om.MFnNumericAttribute()
        attribute = definition.create(
            "free", "free", om.MFnNumericData.kDouble
        )
        definition.keyable = True
        definition.channelBox = True
        selection = om.MSelectionList()
        selection.add("bulkReference")
        om.MFnDependencyNode(selection.getDependNode(0)).addAttribute(
            attribute
        )
    _events()
    reports: list[str] = []
    editor.controller.operation_reported.connect(reports.append)
    cmds.flushUndo()
    if operation == "lock":
        assert editor.controller.set_selected_locked(keys, True)
        assert not cmds.getAttr("bulkOther.tx", lock=True)
        assert all(
            cmds.getAttr(node + ".free", lock=True)
            for node in ("bulkOther", "bulkReference")
        )
    else:
        assert editor.controller.set_selected_display(keys, "hidden")
        assert cmds.getAttr("bulkOther.free", keyable=True)
        assert not any(
            cmds.getAttr(node + ".tx", keyable=True)
            for node in ("bulkOther", "bulkReference")
        )
    assert reports[-1].startswith("適用候補: 2属性 / 対象外: 1件")
    assert "状態を変更できません" in reports[-1]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_thousand_node_nine_attribute_paste_avoids_temporary_view_models(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """九千属性のPasteで入力用ViewModelを作らず全件とUndo/Redoを維持する。"""
    nodes = tuple(
        cmds.createNode("transform", name=f"bulkPaste{index}")
        for index in range(1000)
    )
    paths = tuple(
        f"{group}.{group}{axis}"
        for group in ("translate", "rotate", "scale")
        for axis in ("X", "Y", "Z")
    )
    snapshots = tuple(
        MayaScalarValueSnapshot(
            path,
            (
                "distance"
                if path.startswith("translate")
                else ("angle" if path.startswith("rotate") else "number")
            ),
            2.0,
        )
        for path in paths
    )
    memory = _MemoryClipboard()
    memory.write(MayaScalarValueTransfer((MayaNodeValueSnapshot(snapshots),)))
    monkeypatch.setattr(editor.controller, "_value_clipboard", memory)
    cmds.select(*nodes, replace=True)
    _events()
    before = tuple(
        tuple(cmds.getAttr(node + "." + path) for path in paths)
        for node in nodes
    )
    cmds.flushUndo()
    created_models = 0
    original_init = cast(Callable[..., None], FloatViewModel.__init__)

    def initialize_model(
        model: FloatViewModel, *args: object, **kwargs: object
    ) -> None:
        """処理時間に依存せず、属性ごとのUI用オブジェクト生成を検出する。"""
        nonlocal created_models
        created_models += 1
        assert created_models <= 64
        original_init(model, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(FloatViewModel, "__init__", initialize_model)
        assert editor.controller.paste_copied_values()
        assert created_models == 0
    assert all(
        cmds.getAttr(node + "." + path) == 2
        for node in nodes
        for path in paths
    )
    cmds.undo()
    assert (
        tuple(
            tuple(cmds.getAttr(node + "." + path) for path in paths)
            for node in nodes
        )
        == before
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert all(
        cmds.getAttr(node + "." + path) == 2
        for node in nodes
        for path in paths
    )
    _events()


def _record_bulk_drag_rows(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> list[controller_module.ChannelRow]:
    """一時行だけを記録し、常設行の再生成と区別する。"""
    original = cast(
        Callable[..., controller_module.ChannelRow],
        getattr(editor.controller, "_create_value_row"),
    )
    created: list[controller_module.ChannelRow] = []

    def create(
        attribute: ScalarAttributeInfo,
        targets: list[str],
        excluded: list[str],
        *,
        monitor: bool = True,
    ) -> controller_module.ChannelRow:
        """本来の生成を行い、全対象を持つ一時行だけを保持する。"""
        row = original(attribute, targets, excluded, monitor=monitor)
        if not monitor:
            created.append(row)
        return row

    monkeypatch.setattr(editor.controller, "_create_value_row", create)
    return created


@pytest.mark.parametrize("name", ["free", "count"])
@pytest.mark.parametrize("offset", [False, True])
def test_bulk_numeric_refreshes_all_targets_only_after_input(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    offset: bool,
) -> None:
    """再利用中の全体同期を一回に保ち、各入力で対象全体を更新する。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    keys = _keys(editor, name)
    apply = (
        editor.controller.offset_numeric_values
        if offset
        else editor.controller.apply_numeric_values
    )
    assert apply(keys, 1)
    assert apply(keys, 2)
    binding = created[-1].binding
    store = binding.store
    original_refresh = store.refresh
    calls: list[bool] = []

    def refresh() -> bool:
        """一時Bindingだけの全対象同期を記録する。"""
        calls.append(True)
        return original_refresh()

    monkeypatch.setattr(store, "refresh", refresh)
    assert apply(keys, 3)
    assert len(calls) == 1
    assert _values(name) == ([7, 9] if offset else [3, 3])


@pytest.mark.parametrize("name", ["free", "count"])
def test_bulk_numeric_rechecks_reference_lock_and_reports_current_reason(
    editor: ChannelBoxWidget, name: str
) -> None:
    """基準のlock変更をQt同期前に検出し、解除後は同じ対象へ再入力できる。"""
    controller = editor.controller
    keys = _keys(editor, name)
    assert controller.apply_numeric_values(keys, 4)
    assert controller.apply_numeric_values(keys, 5)
    reports: list[str] = []
    controller.operation_reported.connect(reports.append)
    cmds.setAttr("bulkReference." + name, lock=True)
    assert not controller.apply_numeric_values(keys, 6)
    assert _values(name) == [5, 5]
    assert "ロック" in reports[-1]
    assert not _row(
        editor, name
    ).row.binding.view_model.set_value_command.can_execute
    cmds.setAttr("bulkReference." + name, lock=False)
    assert controller.apply_numeric_values(keys, 7)
    assert _values(name) == [7, 7]
    assert _row(
        editor, name
    ).row.binding.view_model.set_value_command.can_execute


def _assert_bulk_drag_rows_disposed(
    rows: Sequence[controller_module.ChannelRow],
) -> None:
    """Qtの即時・遅延破棄のどちらでも旧行が入力不能か確認する。"""
    assert rows
    assert all(
        not qt.isValid(row.binding) or row.binding.is_disposed for row in rows
    )


def test_bulk_drag_reuses_resolution_and_releases_between_gestures(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ドラッグ内だけ全対象を一度解決し、表示監視とUndoの区切りを保つ。"""
    widget = _row(editor, "count")
    view = widget.editor
    assert isinstance(view, IntSliderSpinBox)
    assert widget.row.binding.target_states[0].input_state is not None
    created = _record_bulk_drag_rows(editor, monkeypatch)
    original = controller_module.inspect_scalar_attribute_types
    inspected: list[str] = []

    def inspect(
        name: str, *, paths: Sequence[str] | None = None
    ) -> tuple[ScalarAttributeTypeInfo, ...]:
        """実際の属性解決だけを数え、キャッシュ利用との違いを固定する。"""
        inspected.append(name)
        return original(name, paths=paths)

    monkeypatch.setattr(
        controller_module, "inspect_scalar_attribute_types", inspect
    )
    view.slider.setSliderDown(True)
    for value in (20, 30, 40):
        view.slider.setValue(value)
        assert _values("count") == [value, value]
        assert len(created) == 1 and len(inspected) == 2
        assert not created[0].binding.is_disposed
        assert all(
            target.input_state is None
            for target in created[0].binding.target_states
        )
    view.slider.setSliderDown(False)
    _assert_bulk_drag_rows_disposed(created)
    assert not editor.controller.value_edit_session.is_editing
    assert widget.row.binding.target_states[0].input_state is not None
    view.slider.setSliderDown(True)
    view.slider.setValue(50)
    assert len(created) == 2 and len(inspected) == 4
    assert created[0].binding is not created[1].binding
    view.slider.setSliderDown(False)
    _assert_bulk_drag_rows_disposed(created)
    cmds.undo()
    _events()
    assert _values("count") == [40, 40]
    cmds.undo()
    _events()
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bulk_drag_rejects_recreated_secondary_attribute(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    bd_channel_box_warnings: list[str],
) -> None:
    """ドラッグ中の属性再作成へ旧対象を接続せず、先行入力を維持する。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    view.slider.setSliderDown(True)
    view.slider.setValue(20)
    cmds.deleteAttr("bulkOther.count")
    cmds.addAttr(
        "bulkOther",
        longName="count",
        attributeType="long",
        minValue=0,
        maxValue=100,
        keyable=True,
    )
    _set("bulkOther.count", 99)
    view.slider.setValue(30)
    assert _values("count") == [99, 20]
    assert len(created) == 1
    _assert_bulk_drag_rows_disposed(created)
    assert not editor.controller.value_edit_session.is_editing
    assert not view.slider.isSliderDown()
    assert "変更できませんでした" in bd_channel_box_warnings[-1]


@pytest.mark.parametrize("operation", ["slider", "value_drag"])
@pytest.mark.parametrize(
    "reason",
    ["mode", "time", "selection", "filter", "close", "hide", "dispose"],
)
def test_bulk_drag_interruption_releases_cached_targets(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    operation: str,
) -> None:
    """画面や操作対象の切替で一時行を破棄し、後続Undoへ操作を混ぜない。"""
    marker = cmds.createNode(
        "network", name="bulkDragUndoMarker", skipSelect=True
    )
    cmds.addAttr(marker, longName="value", attributeType="double")
    cmds.flushUndo()
    created = _record_bulk_drag_rows(editor, monkeypatch)
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    if operation == "value_drag":
        label = _row(editor, "count").name_label
        middle = qt.Qt.MouseButton.MiddleButton
        _drag_mouse(label, qt.QEvent.Type.MouseButtonPress, button=middle)
        _drag_mouse(label, qt.QEvent.Type.MouseMove, 75, button=middle)
        _drag_mouse(label, qt.QEvent.Type.MouseMove, 150, button=middle)
        assert _values("count") == [2, 6]
        assert len(created) == 1
    else:
        view.slider.setSliderDown(True)
        view.slider.setValue(20)
    assert editor.controller.value_edit_session.is_editing
    if reason == "mode":
        editor.controller.set_mode("states")
    elif reason == "time":
        cmds.currentTime(cmds.currentTime(query=True) + 1)
    elif reason == "selection":
        cmds.select("bulkOther", replace=True)
    elif reason == "filter":
        editor.controller.set_attribute_filter("hidden")
    elif reason == "close":
        editor.close()
    elif reason == "dispose":
        editor.controller.dispose()
    else:
        editor.hide()
    _events()
    _assert_bulk_drag_rows_disposed(created)
    assert not editor.controller.value_edit_session.is_editing
    if qt.isValid(view):
        assert not view.slider.isSliderDown()
    _set(marker + ".value", 7)
    cmds.undo()
    _events()
    assert cmds.getAttr(marker + ".value") == 0
    if operation == "value_drag":
        assert not editor.value_drag.is_active
        assert _values("count") == [1, 3]
    else:
        assert _values("count") == [20, 20]


@pytest.mark.parametrize("direct", [False, True])
def test_bulk_drag_rechecks_secondary_lock_and_new_range(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    direct: bool,
    bd_channel_box_warnings: list[str],
) -> None:
    """対象を再利用してもlockと新しい範囲を読み、失敗前の確定値を保つ。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    view.slider.setSliderDown(True)
    view.slider.setValue(20)
    cmds.setAttr("bulkOther.count", lock=True)
    view.slider.setValue(30)
    assert _values("count") == [20, 30]
    cmds.setAttr("bulkOther.count", lock=False)
    view.slider.setValue(40)
    assert _values("count") == [40, 40]
    assert len(created) == 1
    cmds.addAttr("bulkOther.count", edit=True, maxValue=45)
    bd_channel_box_warnings.clear()
    if direct:
        with pytest.raises(ValueError):
            editor.controller.apply_numeric_values(_keys(editor, "count"), 50)
    else:
        view.slider.setValue(50)
        assert not view.slider.isSliderDown()
        assert "変更できませんでした" in bd_channel_box_warnings[-1]
    assert _values("count") == [40, 40]
    _assert_bulk_drag_rows_disposed(created)
    assert not editor.controller.value_edit_session.is_editing
    cmds.undo()
    _events()
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bulk_drag_warns_once_per_gesture_for_unchanged_exclusions(
    editor: ChannelBoxWidget,
    bd_channel_box_warnings: list[str],
) -> None:
    """同じ除外理由はドラッグ中に一度だけ警告し、次の操作では再び知らせる。"""
    cmds.setAttr("bulkOther.count", lock=True)
    value_editor = _row(editor, "count").editor
    assert isinstance(value_editor, IntSliderSpinBox)
    slider = value_editor.slider

    slider.setSliderDown(True)
    slider.setValue(20)
    slider.setValue(30)
    slider.setSliderDown(False)
    assert _values("count") == [1, 30]
    assert len(bd_channel_box_warnings) == 1
    assert "ロック" in bd_channel_box_warnings[0]

    slider.setSliderDown(True)
    slider.setValue(40)
    slider.setSliderDown(False)
    assert _values("count") == [1, 40]
    assert len(bd_channel_box_warnings) == 2
    assert bd_channel_box_warnings[0] == bd_channel_box_warnings[1]


def test_bulk_slider_wheel_reuses_targets_and_keeps_separate_undo(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """wheel三イベントの対象は二回だけ準備し、Undoは個別に維持する。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    view.slider.setFocus()
    _events()
    assert view.slider.hasFocus()
    created = _record_bulk_drag_rows(editor, monkeypatch)
    snapshots: list[list[object]] = []
    for index in range(3):
        event = qt.QtGui.QWheelEvent(
            qt.QPointF(5, 5),
            qt.QPointF(5, 5),
            qt.QPoint(),
            qt.QPoint(0, 120),
            qt.Qt.MouseButton.NoButton,
            qt.Qt.KeyboardModifier.NoModifier,
            qt.Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        qt.QApplication.sendEvent(view.slider, event)
        snapshots.append(_values("count"))
        assert snapshots[-1][0] == snapshots[-1][1]
        assert len(created) == min(index + 1, 2)
        _assert_bulk_drag_rows_disposed(created[:1])
        if index:
            assert not created[-1].binding.is_disposed
        assert not editor.controller.value_edit_session.is_editing
    assert snapshots[0] != [1, 3] and snapshots[1] != snapshots[0]
    for expected in reversed(snapshots[:-1]):
        cmds.undo()
        _events()
        assert _values("count") == expected
    cmds.undo()
    _events()
    assert _values("count") == [1, 3]
    _assert_bulk_drag_rows_disposed(created)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_other_numeric_operation_finishes_cached_drag_before_undo(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """別の増減入力はドラッグのcacheとUndoを閉じてから独立して適用する。"""
    created = _record_bulk_drag_rows(editor, monkeypatch)
    keys = _keys(editor, "count")
    editor.controller.begin_value_edit()
    editor.controller.apply_numeric_values(keys, 20)
    assert editor.controller.offset_numeric_values(keys, 1)
    _assert_bulk_drag_rows_disposed(created)
    assert not editor.controller.value_edit_session.is_editing
    assert _values("count") == [21, 21]
    cmds.undo()
    _events()
    assert _values("count") == [20, 20]
    cmds.undo()
    _events()
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bulk_drag_start_failure_closes_edit_session(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """対象監視の初期登録に失敗しても、未書込みの連続編集を終了する。"""

    def fail_register(
        _registry: controller_module.MayaCallbackRegistry, callback_id: int
    ) -> int:
        """作成済みの実callbackを除いてから登録失敗を再現する。"""
        controller_module.om.MMessage.removeCallback(callback_id)
        raise RuntimeError("test callback registration")

    monkeypatch.setattr(
        controller_module.MayaCallbackRegistry, "register", fail_register
    )
    editor.controller.begin_value_edit()
    with pytest.raises(RuntimeError, match="test callback registration"):
        editor.controller.apply_numeric_values(_keys(editor, "count"), 20)
    assert not editor.controller.value_edit_session.is_editing
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bulk_drag_key_change_never_resolves_replacement_at_old_ancestor_path(
    editor: ChannelBoxWidget,
) -> None:
    """祖先改名後に行を切り替えても、旧pathへ作られた別nodeを編集しない。"""
    parent = cmds.createNode(
        "transform", name="bulkDragParent", skipSelect=True
    )
    cmds.parent("bulkOther", parent)
    cmds.select("|bulkDragParent|bulkOther", "bulkReference", replace=True)
    editor.refresh()
    _events()
    count_keys = _keys(editor, "count")
    gain_keys = _keys(editor, "gain")
    editor.controller.begin_value_edit()
    editor.controller.apply_numeric_values(count_keys, 20)
    cmds.rename(parent, "bulkDragRenamedParent")
    old_parent = cmds.createNode(
        "transform", name="bulkDragParent", skipSelect=True
    )
    replacement = cmds.createNode(
        "transform", name="bulkOther", parent=old_parent, skipSelect=True
    )
    cmds.addAttr(
        replacement, longName="gain", attributeType="double", keyable=True
    )
    _set("|bulkDragParent|bulkOther.gain", 99)
    try:
        editor.controller.apply_numeric_values(gain_keys, 7)
    except RuntimeError:
        # Mayaが選択変更も通知した場合は、旧行を終了して入力を拒否する
        pass
    finally:
        editor.controller.finish_value_edit()
    assert cmds.getAttr("|bulkDragParent|bulkOther.gain") == 99


def _wheel(target: qt.QWidget, *, require_accepted: bool = True) -> None:
    """同じ入力先へフォーカス付きの実wheelイベントを一刻み送る。"""
    target.setFocus()
    assert target.hasFocus()
    event = qt.QtGui.QWheelEvent(
        qt.QPointF(5, 5),
        qt.QPointF(5, 5),
        qt.QPoint(),
        qt.QPoint(0, 120),
        qt.Qt.MouseButton.NoButton,
        qt.Qt.KeyboardModifier.NoModifier,
        qt.Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    qt.QApplication.sendEvent(target, event)
    if require_accepted:
        assert event.isAccepted()


def _assert_numeric_values(name: str, expected: Sequence[float | int]) -> None:
    """数値属性の全対象を、浮動小数点の丸めだけ許容して比較する。"""
    assert all(
        isclose(cast(float, actual), value, abs_tol=1e-9)
        for actual, value in zip(_values(name), expected, strict=True)
    )


def _wheel_targets(editor: ChannelBoxWidget) -> object | None:
    """非公開の保持対象を、不透明な寿命確認用objectとして参照する。"""
    return cast(object | None, getattr(editor.controller, "_bulk_value_cache"))


def _wheel_pending_keys(editor: ChannelBoxWidget) -> object | None:
    """初回入力の候補が中断後に残っていないか確認する。"""
    return cast(
        object | None, getattr(editor.controller, "_bulk_numeric_keys")
    )


def _wheel_timer(editor: ChannelBoxWidget) -> qt.QTimer:
    """保持期限の非公開timerを、Qtの型境界で取り出す。"""
    return cast(qt.QTimer, getattr(editor.controller, "_bulk_value_timer"))


@pytest.mark.parametrize("name", ["free", "count"])
def test_bulk_value_wheel_reuses_targets_and_preserves_relative_undo(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """floatと整数の値欄で差を保ち、三入力を別Undo・Redoで戻す。"""
    view = _row(editor, name).editor
    assert isinstance(view, (FloatValueStepSpinBox, IntSliderSpinBox))
    delta = view.spin_box.singleStep()
    created = _record_bulk_drag_rows(editor, monkeypatch)
    inspected: list[str] = []
    original = controller_module.inspect_scalar_attribute_types

    def inspect(
        node: str, *, paths: Sequence[str] | None = None
    ) -> tuple[ScalarAttributeTypeInfo, ...]:
        """操作対象の照合が三入力目に再実行されないことを数える。"""
        inspected.append(node)
        return original(node, paths=paths)

    monkeypatch.setattr(
        controller_module, "inspect_scalar_attribute_types", inspect
    )
    for index in range(1, 4):
        _wheel(view.spin_box)
        _assert_numeric_values(name, [1 + index * delta, 3 + index * delta])
        assert not editor.controller.value_edit_session.is_editing
    assert len(created) == 2
    assert len(inspected) == 4
    assert not created[-1].binding.is_disposed
    for index in range(2, -1, -1):
        cmds.undo()
        _assert_numeric_values(name, [1 + index * delta, 3 + index * delta])
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for index in range(1, 4):
        cmds.redo()
        _assert_numeric_values(name, [1 + index * delta, 3 + index * delta])
    _events()
    _assert_bulk_drag_rows_disposed(created)


def test_bulk_wheel_reads_current_value_step_and_lock_each_event(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """対象再利用中も外部値・Step・後続lockの変更を次の入力へ反映する。"""
    view = _row(editor, "free").editor
    assert isinstance(view, FloatValueStepSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    _wheel(view.spin_box)
    _wheel(view.spin_box)
    view.spin_box.setSingleStep(2)
    _set("bulkOther.free", 37)
    _wheel(view.spin_box)
    assert cmds.getAttr("bulkOther.free") == 39
    cmds.setAttr("bulkOther.free", lock=True)
    _wheel(view.spin_box)
    assert cmds.getAttr("bulkOther.free") == 39
    cmds.setAttr("bulkOther.free", lock=False)
    _wheel(view.spin_box)
    assert cmds.getAttr("bulkOther.free") == 41
    assert len(created) == 2


@pytest.mark.parametrize("name", ["gain", "count"])
def test_bulk_wheel_revalidates_secondary_range_and_clears_on_failure(
    editor: ChannelBoxWidget, name: str
) -> None:
    """後続だけの範囲違反を毎回検証し、失敗時に全対象と保持期限を解放する。"""
    keys = _keys(editor, name)
    for _ in range(2):
        assert editor.controller.offset_numeric_values(keys, 1)
    before = _values(name)
    cmds.addAttr(f"bulkOther.{name}", edit=True, maxValue=3)
    with pytest.raises(ValueError):
        editor.controller.offset_numeric_values(keys, 1)
    assert _values(name) == before
    assert _wheel_targets(editor) is None
    assert _wheel_pending_keys(editor) is None
    assert not _wheel_timer(editor).isActive()


def test_bulk_wheel_multiple_rows_read_changed_display_units(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """複数型と単位の行でも、保持中の単位変更後に同じ表示差分を加える。"""
    view = _row(editor, "free").editor
    assert isinstance(view, FloatValueStepSpinBox)
    view.spin_box.setSingleStep(1)
    editor.table_view.select_keys(
        _keys(editor, "free", "count", "translateX", "rotateX")
    )
    created = _record_bulk_drag_rows(editor, monkeypatch)
    for _ in range(2):
        _wheel(view.spin_box)
    assert len(created) == 8
    cmds.currentUnit(linear="m", angle="rad")
    before_tx = cast(list[float], _values("translateX"))
    before_rx = cast(list[float], _values("rotateX"))
    _wheel(view.spin_box)
    _assert_numeric_values("translateX", [value + 1 for value in before_tx])
    _assert_numeric_values("rotateX", [value + 1 for value in before_rx])
    _assert_numeric_values("count", [4, 6])
    assert len(created) == 8


def test_bulk_wheel_cache_registration_failure_releases_and_keeps_prior_undo(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """二入力目の監視開始失敗でも、前の単発Undoと対象解放を保つ。"""
    keys = _keys(editor, "count")
    assert editor.controller.offset_numeric_values(keys, 1)

    def fail_register(
        _registry: controller_module.MayaCallbackRegistry, callback_id: int
    ) -> int:
        """実際に作成されたcallbackを解放してから登録失敗を再現する。"""
        controller_module.om.MMessage.removeCallback(callback_id)
        raise RuntimeError("test wheel callback registration")

    monkeypatch.setattr(
        controller_module.MayaCallbackRegistry, "register", fail_register
    )
    with pytest.raises(RuntimeError, match="test wheel callback registration"):
        editor.controller.offset_numeric_values(keys, 1)
    assert _wheel_targets(editor) is None
    assert _wheel_pending_keys(editor) is None
    assert not _wheel_timer(editor).isActive()
    assert _values("count") == [2, 4]
    cmds.undo()
    assert _values("count") == [1, 3]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bulk_wheel_expiry_during_write_defers_target_disposal(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """書込み中に期限通知が再入しても対象を先に破棄せず、独立Undoを保つ。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    _wheel(view.spin_box)
    _wheel(view.spin_box)
    triggered = False

    def expire(message: int, *_args: object) -> None:
        """基準の変更時に、Qt待機処理へ再入した期限通知を再現する。"""
        nonlocal triggered
        if (
            triggered
            or not message & controller_module.om.MNodeMessage.kAttributeSet
        ):
            return
        triggered = True
        _wheel_timer(editor).timeout.emit()
        assert not created[-1].binding.is_disposed

    selection = controller_module.om.MSelectionList()
    selection.add("bulkReference")
    callback = controller_module.om.MNodeMessage.addAttributeChangedCallback(
        selection.getDependNode(0), expire
    )
    try:
        _wheel(view.spin_box)
    finally:
        controller_module.om.MMessage.removeCallback(callback)
    assert triggered
    assert _values("count") == [4, 6]
    _assert_bulk_drag_rows_disposed(created)
    assert _wheel_pending_keys(editor) is None
    cmds.undo()
    assert _values("count") == [3, 5]


def test_bulk_wheel_expires_targets_and_starts_with_single_input_again(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """実timerの期限で監視を解放し、次の単発入力には対象を持ち越さない。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    _wheel(view.spin_box)
    _wheel(view.spin_box)
    _wheel_timer(editor).setInterval(5)
    _wheel_timer(editor).start()
    loop = qt.QtCore.QEventLoop()
    stop = qt.QTimer()
    stop.setSingleShot(True)
    stop.timeout.connect(loop.quit)
    stop.start(25)
    loop.exec()
    assert _wheel_targets(editor) is None
    assert _wheel_pending_keys(editor) is None
    _assert_bulk_drag_rows_disposed(created)
    _wheel_timer(editor).setInterval(500)
    _wheel(view.spin_box)
    assert len(created) == 3
    assert _wheel_targets(editor) is None
    _assert_bulk_drag_rows_disposed(created)
    _wheel(view.spin_box)
    assert len(created) == 4
    assert _wheel_targets(editor) is not None


@pytest.mark.parametrize(
    "reason",
    [
        "rows",
        "nodes",
        "mode",
        "filter",
        "time",
        "undo",
        "hide",
        "close",
        "dispose",
        "refresh",
        "other",
        "scene",
    ],
)
def test_bulk_wheel_idle_targets_release_on_interruption(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    """Undoを開いていない待機中にも、操作条件と画面の切替で監視を解放する。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    _wheel(view.spin_box)
    _wheel(view.spin_box)
    assert _wheel_targets(editor) is not None
    if reason == "rows":
        editor.table_view.select_keys(_keys(editor, "free"))
    elif reason == "nodes":
        cmds.select("bulkOther", replace=True)
    elif reason == "mode":
        editor.controller.set_mode("states")
    elif reason == "filter":
        editor.controller.set_attribute_filter("all")
    elif reason == "time":
        cmds.currentTime(cmds.currentTime(query=True) + 1)
    elif reason == "undo":
        cmds.undo()
    elif reason == "hide":
        editor.hide()
    elif reason == "close":
        editor.close()
    elif reason == "dispose":
        editor.controller.dispose()
    elif reason == "refresh":
        editor.refresh()
    elif reason == "other":
        editor.controller.apply_bool_values(_keys(editor, "enabled"), True)
    else:
        cast(Callable[..., str], cmds.file)(new=True, force=True)
    _events()
    _assert_bulk_drag_rows_disposed(created)
    assert _wheel_targets(editor) is None
    assert _wheel_pending_keys(editor) is None
    assert not _wheel_timer(editor).isActive()
    assert not editor.controller.value_edit_session.is_editing


def test_bulk_wheel_re_resolves_recreated_attribute_between_events(
    editor: ChannelBoxWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    """イベント間の同名再作成は旧Bindingを捨て、新しい現在値から加算する。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    _wheel(view.spin_box)
    _wheel(view.spin_box)
    cmds.deleteAttr("bulkOther.count")
    cmds.addAttr(
        "bulkOther",
        longName="count",
        attributeType="long",
        minValue=0,
        maxValue=100,
        defaultValue=50,
        keyable=True,
    )
    _wheel(view.spin_box)
    assert _values("count") == [51, 6]
    assert len(created) == 3
    _assert_bulk_drag_rows_disposed(created)
    assert _wheel_targets(editor) is None


@pytest.mark.parametrize("prior_inputs", [0, 1, 2])
@pytest.mark.parametrize("part", ["slider", "spin_box"])
def test_bulk_wheel_recreation_during_write_rolls_back_surviving_targets(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    prior_inputs: int,
    part: str,
    bd_channel_box_warnings: list[str],
) -> None:
    """保持した対象の書込み中に同名再作成が起きても、別実体を書き換えない。"""
    view = _row(editor, "count").editor
    assert isinstance(view, IntSliderSpinBox)
    created = _record_bulk_drag_rows(editor, monkeypatch)
    target = view.slider if part == "slider" else view.spin_box
    for _ in range(prior_inputs):
        _wheel(target)
    before = _values("count")
    triggered = False

    def replace(message: int, *_args: object) -> None:
        """基準値の書込み直後に、後続の属性を別実体へ置き換える。"""
        nonlocal triggered
        if (
            triggered
            or not message & controller_module.om.MNodeMessage.kAttributeSet
        ):
            return
        triggered = True
        cmds.deleteAttr("bulkOther.count")
        cmds.addAttr(
            "bulkOther",
            longName="count",
            attributeType="long",
            minValue=0,
            maxValue=100,
            defaultValue=77,
            keyable=True,
        )

    selection = controller_module.om.MSelectionList()
    selection.add("bulkReference")
    node = selection.getDependNode(0)
    callback = controller_module.om.MNodeMessage.addAttributeChangedCallback(
        node, replace
    )
    try:
        _wheel(target, require_accepted=False)
    finally:
        controller_module.om.MMessage.removeCallback(callback)
    assert triggered
    assert _values("count") == [77, before[-1]]
    assert "変更できませんでした" in bd_channel_box_warnings[-1]
    _assert_bulk_drag_rows_disposed(created)
    assert _wheel_targets(editor) is None
    assert not _wheel_timer(editor).isActive()
