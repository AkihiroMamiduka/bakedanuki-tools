# coding: utf-8
"""bdChannelBoxの入力境界・選択追従・寿命のMaya統合検証。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from math import isclose
from typing import cast
import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_util.maya.ui import MayaBoolPlugsBinding, MayaFloatPlugsBinding
from bd_util.ui import (
    BoolCheckBox,
    EnumComboBox,
    FloatSliderSpinBox,
    FloatValueStepSpinBox,
    IntValueStepSpinBox,
    qt,
)

from bd_tools.bd_channel_box.widget import (
    AttributeRowWidget,
    ChannelBoxWidget,
)
from bd_tools.bd_channel_box.controller import (
    ChannelAttributeFilter,
)


@pytest.mark.parametrize("selected", ["keyable", "all"])
@pytest.mark.parametrize("external", [False, True])
def test_value_change_refreshes_only_related_rows(
    editor: ChannelBoxWidget,
    monkeypatch: pytest.MonkeyPatch,
    selected: ChannelAttributeFilter,
    external: bool,
) -> None:
    """表示行数や入力経路にかかわらず、無関係な行の値・状態を読み直さない。"""
    editor.controller.set_attribute_filter(selected)
    _events()
    refreshed: list[str] = []

    def record_refresh(path: str, original: Callable[[], bool]) -> bool:
        """変更通知が出ない無駄な読取りも、Storeの同期入口で検出する。"""
        refreshed.append(path)
        return original()

    for row in editor.row_widgets:
        assert isinstance(row, AttributeRowWidget)
        store = row.row.binding.store
        monkeypatch.setattr(
            store,
            "refresh",
            partial(record_refresh, row.row.attribute.path, store.refresh),
        )
    before = editor.row_widgets
    if external:
        _set_value("channelA.weight", 0.5)
    else:
        view = _row(editor, "weight").editor
        assert isinstance(view, FloatSliderSpinBox)
        view.spin_box.setValue(0.5)
    _events()
    assert set(refreshed) == {"weight"}
    assert editor.row_widgets == before
    assert _row(editor, "weight").row.binding.value == 0.5
    assert cmds.getAttr("channelB.weight") == (0.75 if external else 0.5)


def _new_scene() -> None:
    """fileコマンドの可変flag境界を閉じて、一時sceneを初期化する。"""
    file_command = cast(Callable[..., str], cmds.file)
    file_command(new=True, force=True)


def _set_value(name: str, value: float | bool) -> None:
    """setAttrの値引数だけを補正し、指定scalarへ値を設定する。"""
    set_attr = cast(Callable[[str, float | bool], None], cmds.setAttr)
    set_attr(name, value)


def _events() -> None:
    """遅延同期と削除通知を処理して、最新のUI状態へ進める。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _row(widget: ChannelBoxWidget, name: str) -> AttributeRowWidget:
    """正式な属性名に対応する表示行を返す。"""
    row = next(w for w in widget.row_widgets if w.row.attribute.name == name)
    assert isinstance(row, AttributeRowWidget)
    return row


def _edit_node_name(editor: ChannelBoxWidget, value: str) -> None:
    """名前欄への入力とEnter確定を再現してQt通知を処理する。"""
    line = editor.node_name_edit
    assert line is not None
    line.setText(value)
    line.textEdited.emit(value)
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
        qt.QApplication.sendEvent(line, event)
        assert event.isAccepted()
    _events()


def _open_context_menu(widget: qt.QWidget) -> None:
    """右クリック通知を送り、子Widgetからの伝播も含めてメニューを開く。"""
    position = widget.rect().center()
    event = qt.QtGui.QContextMenuEvent(
        qt.QtGui.QContextMenuEvent.Reason.Mouse,
        position,
        widget.mapToGlobal(position),
    )
    qt.QApplication.sendEvent(widget, event)
    _events()


@pytest.mark.parametrize(
    ("name", "surface"),
    [
        ("translateX", "value"),
        ("translateX", "value_text"),
        ("translateX", "step"),
        ("translateX", "step_text"),
        ("weight", "value"),
        ("weight", "slider"),
        ("visibility", "editor"),
        ("mode", "editor"),
    ],
)
def test_attribute_input_opens_row_context_menu(
    editor: ChannelBoxWidget, name: str, surface: str
) -> None:
    """入力部品の種類にかかわらず属性メニューを開き、値は変更しない。"""
    row = _row(editor, name)
    target = cast(qt.QWidget, row.editor)
    if surface in ("value", "value_text", "step", "step_text", "slider"):
        view = row.editor
        assert isinstance(view, (FloatSliderSpinBox, FloatValueStepSpinBox))
        if surface in ("value", "value_text"):
            target = view.spin_box
        elif surface == "slider":
            assert isinstance(view, FloatSliderSpinBox)
            target = view.slider
        else:
            assert isinstance(view, FloatValueStepSpinBox)
            target = view.step_spin_box
        if surface.endswith("_text"):
            line_edit = target.findChild(qt.QLineEdit)
            assert line_edit is not None
            target = line_edit
    cmds.flushUndo()
    _open_context_menu(cast(qt.QWidget, target))
    assert row.context_menu.isVisible()
    assert all(
        action.text() != "表示を更新" for action in row.context_menu.actions()
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    row.context_menu.close()


@pytest.fixture
def editor(qt_application: qt.QApplication) -> Iterator[ChannelBoxWidget]:
    """異なる値を持つ2ノードを、値を揃えずに表示する。"""
    assert qt_application is not None
    auto_key = bool(cmds.autoKeyframe(query=True, state=True))
    cmds.autoKeyframe(state=False)
    _new_scene()
    for name, value in (("channelA", 0.25), ("channelB", 0.75)):
        cmds.createNode("transform", name=name)
        cmds.addAttr(
            name,
            longName="weight",
            attributeType="double",
            minValue=0,
            maxValue=1,
            keyable=True,
        )
        _set_value(f"{name}.weight", value)
        cmds.addAttr(
            name,
            longName="mode",
            attributeType="enum",
            enumName="Off:Preview:Final",
            keyable=True,
        )
    _set_value("channelB.visibility", False)
    cmds.addAttr("channelA", longName="lowerOnly", minValue=0, keyable=True)
    cmds.addAttr("channelA", longName="shown", attributeType="double")
    cmds.setAttr("channelA.shown", channelBox=True)
    cmds.addAttr("channelA", longName="hidden", attributeType="double")
    cmds.addAttr(
        "channelA", longName="integer", attributeType="long", keyable=True
    )
    cmds.select("channelB", "channelA", replace=True)
    cmds.flushUndo()
    widget = ChannelBoxWidget()
    widget.show()
    _events()
    yield widget
    widget.dispose()
    widget.close()
    widget.deleteLater()
    _events()
    _new_scene()
    cmds.autoKeyframe(state=auto_key)


def test_selection_and_refresh_only_read_values(
    editor: ChannelBoxWidget,
) -> None:
    """選択直後・再描画・未編集確定が値とUndo履歴を変更しない。"""
    row = _row(editor, "weight")
    assert isinstance(row.editor, FloatSliderSpinBox)
    assert not row.row.binding.is_mixed
    assert row.editor.spin_box.value() == 0.25
    row.editor.spin_box.setFocus()
    row.editor.spin_box.editingFinished.emit()
    editor.mode_combo.setFocus()
    editor.refresh()
    _events()
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_last_selected_node_drives_rows_and_alignment(
    editor: ChannelBoxWidget,
) -> None:
    """選択リスト末尾を表示基準にして、同じノード群の逆順も反映する。"""
    assert editor.controller.node_names == ("|channelB", "|channelA")
    assert editor.controller.representative_node_name == "|channelA"
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelA"
    assert _row(editor, "lowerOnly")

    # 対象ノードを変えずに順序だけを入れ替え、末尾の値と行を読む
    old_binding = _row(editor, "weight").row.binding
    cmds.select("channelA", "channelB", replace=True)
    _events()
    assert old_binding.is_disposed
    assert editor.controller.node_names == ("|channelA", "|channelB")
    assert editor.controller.representative_node_name == "|channelB"
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelB"
    assert "lowerOnly" not in {
        row.row.attribute.name for row in editor.row_widgets
    }
    row = _row(editor, "weight")
    assert row.row.target_names == ("|channelB",)
    assert isinstance(row.editor, FloatSliderSpinBox)
    assert row.editor.spin_box.value() == 0.75
    visibility = _row(editor, "visibility").editor
    assert isinstance(visibility, BoolCheckBox)
    assert not visibility.isChecked()

    # 明示的な揃える操作では末尾ノードの未丸め値を他対象へ適用する
    cmds.flushUndo()
    row.context_menu.align_action.trigger()
    assert cmds.getAttr("channelA.weight") == 0.75
    assert cmds.getAttr("channelB.weight") == 0.75
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_selection_count_badge_tracks_edit_targets(
    editor: ChannelBoxWidget,
) -> None:
    """件数表示は編集対象ノードだけを数え、名前欄と選択順に追従する。"""
    badge = editor.selection_count_label
    assert badge.isVisible()
    assert badge.text() == "2 ノード"
    assert badge.focusPolicy() == qt.Qt.FocusPolicy.NoFocus
    assert editor.node_name_edit is not None
    assert editor.header_layout.indexOf(editor.node_name_edit) < (
        editor.header_layout.indexOf(badge)
    )
    assert badge.toolTip() == editor.node_name_edit.toolTip()
    assert "|channelB\n|channelA" in badge.toolTip()

    # 基準を保ったまま対象数を変えても、表示名と件数を更新する
    cmds.createNode("transform", name="channelC")
    cmds.select("channelB", "channelC", "channelA", replace=True)
    _events()
    assert editor.controller.representative_node_name == "|channelA"
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelA"
    assert badge.isVisible()
    assert badge.text() == "3 ノード"
    assert "|channelB\n|channelC\n|channelA" in badge.toolTip()

    editor.mode_combo.setCurrentIndex(1)
    _events()
    assert badge.isVisible()
    assert badge.text() == "3 ノード"

    cmds.select("channelA", replace=True)
    _events()
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelA"
    assert not badge.isVisible()

    cmds.select(clear=True)
    _events()
    assert editor.node_name_edit is None
    assert editor.header_label.text() == "ノードを選択してください"
    assert not badge.isVisible()


def test_last_object_ignores_trailing_component_and_plug(
    editor: ChannelBoxWidget,
) -> None:
    """末尾のcomponentとplugを除き、最後のobjectを基準にする。"""
    cmds.select("channelA", "channelB", replace=True)
    _events()
    assert editor.controller.representative_node_name == "|channelB"
    mesh = cast(list[str], cmds.polyCube(name="selectionTailMesh"))[0]
    selection = om.MSelectionList()
    for item in (
        "channelB",
        "channelA",
        mesh + ".vtx[0]",
        "channelB.weight",
    ):
        selection.add(item)
    om.MGlobal.setActiveSelectionList(selection)
    _events()
    assert editor.controller.node_names == ("|channelB", "|channelA")
    assert editor.controller.representative_node_name == "|channelA"
    assert editor.selection_count_label.text() == "2 ノード"
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelA"
    row = _row(editor, "weight")
    assert isinstance(row.editor, FloatSliderSpinBox)
    assert row.editor.spin_box.value() == 0.25


def test_empty_selection_clears_representative(
    editor: ChannelBoxWidget,
) -> None:
    """object選択を解除したら基準ノードと表示行を消す。"""
    cmds.select(clear=True)
    _events()
    assert editor.controller.node_names == ()
    assert editor.controller.representative_node_name is None
    assert editor.header_label.text() == "ノードを選択してください"
    assert editor.node_name_edit is None
    assert not editor.row_widgets


def test_node_name_edit_changes_only_last_selected_node_and_updates_actions(
    editor: ChannelBoxWidget,
) -> None:
    """名前欄は末尾だけを改名し、再構築後の行操作も新しい名前を使う。"""
    line = editor.node_name_edit
    assert line is not None
    cmds.flushUndo()

    _edit_node_name(editor, "renamedChannel")

    assert editor.node_name_edit is line
    assert line.text() == "renamedChannel"
    assert cmds.objExists("|renamedChannel")
    assert cmds.objExists("|channelB")
    assert editor.controller.node_names == ("|channelB", "|renamedChannel")
    assert editor.controller.representative_node_name == "|renamedChannel"
    _row(editor, "weight").context_menu.align_action.trigger()
    assert cmds.getAttr("channelB.weight") == 0.25
    assert cmds.getAttr("renamedChannel.weight") == 0.25


def test_node_name_appearance_tracks_focus_conflict_and_read_only(
    editor: ChannelBoxWidget,
) -> None:
    """名前欄だけ、閲覧・入力・競合・読み取り専用の外観を切り替える。"""
    line = editor.node_name_edit
    assert line is not None
    native_height = line.minimumHeight()
    assert "palette(window)" in line.styleSheet()
    cmds.flushUndo()

    line.setFocus()
    _events()
    assert line.hasFocus()
    assert line.styleSheet() == ""
    line.setText("draftName")
    line.textEdited.emit("draftName")
    cmds.rename("channelA", "externalName")
    _events()
    assert line.hasConflict()

    editor.mode_combo.setFocus()
    _events()
    assert not line.hasFocus()
    assert line.styleSheet() == ""
    assert line.text() == "draftName"
    assert cmds.objExists("|externalName")

    line.setFocus()
    line.setText("externalName")
    line.textEdited.emit("externalName")
    _events()
    assert not line.hasConflict()
    editor.mode_combo.setFocus()
    _events()
    assert "palette(window)" in line.styleSheet()
    assert line.minimumHeight() == native_height

    cmds.lockNode("externalName", lock=False, lockName=True)
    editor.refresh()
    _events()
    assert line.isReadOnly()
    line.setFocus()
    _events()
    assert "palette(window)" in line.styleSheet()


def test_node_name_edit_shows_maya_collision_name_and_tracks_undo(
    editor: ChannelBoxWidget,
) -> None:
    """同名衝突・Undo／Redo・外部改名を同じ名前欄へ反映する。"""
    line = editor.node_name_edit
    assert line is not None
    cmds.flushUndo()

    _edit_node_name(editor, "channelB")
    assert editor.node_name_edit is line
    assert line.text() == "channelB1"
    assert editor.controller.representative_node_name == "|channelB1"
    cmds.undo()
    _events()
    assert editor.node_name_edit is line
    assert line.text() == "channelA"
    assert editor.controller.representative_node_name == "|channelA"
    cmds.redo()
    _events()
    assert editor.node_name_edit is line
    assert line.text() == "channelB1"

    cmds.rename("channelB1", "externalChannel")
    _events()
    assert editor.node_name_edit is line
    assert line.text() == "externalChannel"
    assert "|externalChannel" in line.toolTip()


def test_node_name_draft_is_discarded_when_selection_changes(
    editor: ChannelBoxWidget,
) -> None:
    """選択切替のフォーカス移動で旧基準ノードに下書きを書き込まない。"""
    line = editor.node_name_edit
    assert line is not None
    view_model = line.view_model
    line.setText("uncommittedName")
    line.textEdited.emit("uncommittedName")
    cmds.flushUndo()

    cmds.select("channelB", replace=True)
    _events()

    assert view_model.is_disposed
    assert editor.node_name_edit is not line
    assert editor.node_name_edit is not None
    assert editor.node_name_edit.text() == "channelB"
    assert cmds.objExists("|channelA")
    assert not cmds.objExists("|uncommittedName")


def test_node_name_external_edit_conflict_and_lock(
    editor: ChannelBoxWidget,
    bd_channel_box_warnings: list[str],
) -> None:
    """外部改名中は入力を保持し、ロック中は名前を読み取り専用にする。"""
    line = editor.node_name_edit
    assert line is not None
    conflict_action = next(
        action
        for action in line.actions()
        if action.objectName() == "nodeNameConflictAction"
    )
    assert not conflict_action.isVisible()
    line.setText("draftName")
    line.textEdited.emit("draftName")

    cmds.rename("channelA", "externalName")
    _events()
    assert editor.node_name_edit is line
    assert line.text() == "draftName"
    assert line.hasConflict()
    assert conflict_action.isVisible()
    assert "Enter" in line.toolTip() and "Escape" in line.toolTip()
    assert "外部で変更" in line.accessibleDescription()
    assert not bd_channel_box_warnings
    line.editingFinished.emit()
    assert cmds.objExists("|externalName")
    _edit_node_name(editor, "draftName")
    assert cmds.objExists("|draftName")
    assert not line.hasConflict()
    assert not conflict_action.isVisible()
    assert "|draftName" in line.toolTip()
    assert "外部で変更" not in line.accessibleDescription()

    cmds.lockNode("draftName", lock=False, lockName=True)
    editor.refresh()
    assert line.isReadOnly()
    cmds.lockNode("draftName", lock=False, lockName=False)
    editor.refresh()
    assert not line.isReadOnly()


def test_supported_types_flags_and_view_selection(
    editor: ChannelBoxWidget,
) -> None:
    """OR条件・scalar子・対応型・hard両側範囲でViewを選べる。"""
    names = {w.row.attribute.name for w in editor.row_widgets}
    assert {"translateX", "rotateY", "scaleZ", "visibility", "shown"} <= names
    assert {"hidden", "translate"}.isdisjoint(names)
    assert isinstance(_row(editor, "integer").editor, IntValueStepSpinBox)
    assert isinstance(_row(editor, "visibility").editor, BoolCheckBox)
    value_step = _row(editor, "lowerOnly").editor
    slider = _row(editor, "weight").editor
    assert isinstance(value_step, FloatValueStepSpinBox)
    assert isinstance(slider, FloatSliderSpinBox)
    assert value_step.width() == slider.width()
    for spin_box in (value_step.spin_box, slider.spin_box):
        assert spin_box.minimumWidth() == spin_box.maximumWidth() == 156
        line_edit = spin_box.findChild(qt.QLineEdit)
        assert isinstance(line_edit, qt.QLineEdit)
        margins = line_edit.textMargins()
        text_width = line_edit.fontMetrics().horizontalAdvance(
            "1234.123456789123456"
        )
        assert text_width + margins.left() + margins.right() + 4 <= (
            line_edit.contentsRect().width()
        )
    assert (
        value_step.step_spin_box.minimumWidth()
        == value_step.step_spin_box.maximumWidth()
        == 60
    )
    slider_layout = slider.layout()
    value_step_layout = value_step.layout()
    assert isinstance(slider_layout, qt.QHBoxLayout)
    assert isinstance(value_step_layout, qt.QHBoxLayout)
    assert slider_layout.itemAt(0).widget() is slider.spin_box
    assert slider_layout.itemAt(1).widget() is slider.slider
    assert value_step_layout.itemAt(0).widget() is value_step.spin_box
    assert value_step_layout.itemAt(1).widget() is value_step.step_spin_box
    assert value_step.step_spin_box.x() == slider.slider.x()


@pytest.mark.parametrize("with_slider", [False, True])
def test_input_columns_stay_compact_at_right_edge(
    editor: ChannelBoxWidget, with_slider: bool
) -> None:
    """Sliderの有無や画面幅によらず補助欄の幅と全入力の右端を揃える。"""
    if not with_slider:
        for node in ("channelA", "channelB"):
            cmds.setAttr(f"{node}.weight", keyable=False, channelBox=False)
        editor.refresh()
        _events()

    # 画面を広げてもStep・Sliderや入力後方の余白へ幅を配分しない
    for width in (340, 380, 520):
        editor.resize(width, 600)
        _events()
        assert editor.scroll_area.horizontalScrollBar().maximum() == 0
        for row in editor.row_widgets:
            assert isinstance(row, AttributeRowWidget)
            view = row.editor
            assert view.width() == 222
            assert view.x() + view.width() == row.width()
            assert (
                row.input_indicator.x()
                == row.name_label.x() + row.name_label.width()
            )
            assert row.input_indicator.width() == 6
            assert (
                view.x()
                == row.input_indicator.x() + row.input_indicator.width()
            )
            if isinstance(view, BoolCheckBox):
                assert view.text() == ""
                assert not view.isTristate()
                continue
            if isinstance(view, EnumComboBox):
                assert view.count() == 3
                continue
            assert isinstance(
                view,
                (
                    FloatSliderSpinBox,
                    FloatValueStepSpinBox,
                    IntValueStepSpinBox,
                ),
            )
            assert view.spin_box.select_all_on_mouse_focus()
            auxiliary = (
                view.slider
                if isinstance(view, FloatSliderSpinBox)
                else view.step_spin_box
            )
            if isinstance(view, (FloatValueStepSpinBox, IntValueStepSpinBox)):
                assert view.step_spin_box.select_all_on_mouse_focus()
            assert view.spin_box.x() == 0
            assert view.spin_box.width() == 156
            assert auxiliary.x() == view.spin_box.width() + 6
            assert auxiliary.width() == 60
            assert auxiliary.x() + auxiliary.width() == view.width()


def test_enter_does_not_activate_context_actions(
    editor: ChannelBoxWidget,
) -> None:
    """数値確定のEnterが更新・揃えるを実行せず、入力行を維持する。"""
    dialog = qt.QDialog()
    layout = qt.QVBoxLayout(dialog)
    layout.addWidget(editor)
    dialog.show()
    _events()
    row = _row(editor, "weight")
    assert isinstance(row.editor, FloatSliderSpinBox)
    spin_box = row.editor.spin_box
    spin_box.setFocus()
    event = qt.QtGui.QKeyEvent(
        qt.QEvent.Type.KeyPress,
        qt.Qt.Key.Key_Return,
        qt.Qt.KeyboardModifier.NoModifier,
    )
    qt.QApplication.sendEvent(spin_box, event)
    _events()
    assert _row(editor, "weight") is row
    assert not row.row.binding.is_disposed
    assert cmds.getAttr("channelB.weight") == 0.75
    editor.setParent(None)
    dialog.close()
    dialog.deleteLater()


def test_numeric_input_updates_all_targets_with_one_undo(
    editor: ChannelBoxWidget,
) -> None:
    """数値を変更したときだけ一括適用し、Undoで各元値を復元する。"""
    view = _row(editor, "weight").editor
    assert isinstance(view, FloatSliderSpinBox)
    view.spin_box.setValue(0.6)
    assert cmds.getAttr("channelA.weight") == 0.6
    assert cmds.getAttr("channelB.weight") == 0.6
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_bool_input_and_explicit_alignment(
    editor: ChannelBoxWidget,
) -> None:
    """チェックの切替と明示的な揃える操作を、表示更新から分離する。"""
    row = _row(editor, "visibility")
    assert isinstance(row.editor, BoolCheckBox)
    assert isinstance(row.row.binding, MayaBoolPlugsBinding)
    assert row.editor.isChecked()
    assert not row.row.binding.is_mixed
    assert cmds.getAttr("channelB.visibility") is False
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 基準のチェックから一括変更し、Undoで各ノードの元値へ戻す
    row.editor.click()
    assert cmds.getAttr("channelA.visibility") is False
    assert cmds.getAttr("channelB.visibility") is False
    cmds.undo()
    _events()
    row = _row(editor, "visibility")
    assert isinstance(row.editor, BoolCheckBox)
    assert row.editor.isChecked()
    assert cmds.getAttr("channelA.visibility") is True
    assert cmds.getAttr("channelB.visibility") is False
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    row.context_menu.align_action.trigger()
    assert cmds.getAttr("channelA.visibility") is True
    assert cmds.getAttr("channelB.visibility") is True
    row.editor.click()
    assert cmds.getAttr("channelA.visibility") is False
    assert cmds.getAttr("channelB.visibility") is False


@pytest.mark.parametrize("surface", ["attribute", "background"])
def test_context_menus_omit_refresh_and_direct_refresh_only_reads_values(
    editor: ChannelBoxWidget, surface: str
) -> None:
    """行と余白のメニューに更新はなく、直接再読込は値とstepを保つ。"""
    _value_step(editor, "translateX").setSingleStep(0.01)
    row = _row(editor, "weight")
    if surface == "attribute":
        target = row.name_label
        menu = row.context_menu
    else:
        target = editor.table_view.viewport()
        assert target is not None
        menu = editor.context_menu
    _open_context_menu(target)
    assert menu.isVisible()
    assert all(action.text() != "表示を更新" for action in menu.actions())
    if surface == "background":
        assert [action.text() for action in menu.actions()] == ["Step設定"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    menu.close()
    editor.refresh()
    _events()
    assert _row(editor, "weight") is row
    assert _value_step(editor, "translateX").singleStep() == 0.01
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_context_alignment_preserves_unrounded_value_and_one_undo(
    editor: ChannelBoxWidget,
) -> None:
    """メニューを開くだけでは変更せず、明示操作で未丸めの代表値へ揃える。"""
    value = 0.123456789
    _set_value("channelA.weight", value)
    _events()
    cmds.flushUndo()
    row = _row(editor, "weight")
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setDecimals(3)
    _open_context_menu(row.name_label)
    assert row.context_menu.isVisible()
    assert row.context_menu.align_action.isEnabled()
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    row.context_menu.close()
    row.context_menu.align_action.trigger()
    _events()
    assert cmds.getAttr("channelA.weight") == value
    assert cmds.getAttr("channelB.weight") == value
    assert row.context_menu.align_action.isEnabled()
    row.context_menu.align_action.trigger()
    assert not row.name_label.text().startswith("• ")
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.weight") == value
    assert cmds.getAttr("channelB.weight") == 0.75
    assert not _row(editor, "weight").name_label.text().startswith("• ")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_selection_change_closes_attribute_menu(
    editor: ChannelBoxWidget,
) -> None:
    """メニューを開いたまま選択が変わっても、旧対象の操作を残さない。"""
    row = _row(editor, "weight")
    old_binding = row.row.binding
    menu = row.context_menu
    _open_context_menu(row.name_label)
    assert menu.isVisible()
    cmds.select("channelB", replace=True)
    _events()
    assert not qt.isValid(old_binding) or old_binding.is_disposed
    assert _row(editor, "weight") is row
    assert qt.isValid(menu) and not menu.isVisible()
    assert cmds.getAttr("channelB.weight") == 0.75


def test_external_change_does_not_propagate(
    editor: ChannelBoxWidget,
) -> None:
    """Mayaからの値変更は表示だけへ反映し、別ノードへ転送しない。"""
    _set_value("channelA.weight", 0.9)
    _events()
    row = _row(editor, "weight")
    assert row.row.binding.value == 0.9
    assert not row.row.binding.is_mixed
    assert cmds.getAttr("channelB.weight") == 0.75


def test_selection_switch_stops_old_binding(
    editor: ChannelBoxWidget,
) -> None:
    """選択を切り替えた直後に旧入力を無効化し、新しい代表へ切り替える。"""
    old = _row(editor, "weight").row.binding
    assert isinstance(old, MayaFloatPlugsBinding)
    cmds.select("channelB", replace=True)
    assert old.is_disposed
    with pytest.raises(RuntimeError):
        old.set_value(0.1)
    _events()
    assert editor.controller.node_names == ("|channelB",)
    assert _row(editor, "weight").row.binding.value == 0.75
    assert cmds.getAttr("channelA.weight") == 0.25


def test_visibility_flag_and_attribute_removal_refresh_rows(
    editor: ChannelBoxWidget,
) -> None:
    """channelBox切替と属性削除・Undoに追従して行を再構築する。"""
    cmds.setAttr("channelA.hidden", channelBox=True)
    _events()
    assert _row(editor, "hidden")
    cmds.deleteAttr("channelA.weight")
    _events()
    assert "weight" not in {r.row.attribute.name for r in editor.row_widgets}
    cmds.undo()
    _events()
    assert _row(editor, "weight").row.binding.value == 0.25


def test_locked_secondary_is_reported_and_excluded(
    editor: ChannelBoxWidget,
    bd_channel_box_warnings: list[str],
) -> None:
    """後続lockは操作時に除外し、残りの対応属性だけを更新する。"""
    cmds.setAttr("channelB.weight", lock=True)
    _events()
    row = _row(editor, "weight")
    assert row.row.binding.writable_count == 1
    assert row.name_label.toolTip() == ""
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setValue(0.5)
    assert cmds.getAttr("channelA.weight") == 0.5
    assert cmds.getAttr("channelB.weight") == 0.75

    assert "ロック" in bd_channel_box_warnings[-1]
    assert "channelB" in bd_channel_box_warnings[-1]


def test_dispose_prevents_selection_updates(
    editor: ChannelBoxWidget,
) -> None:
    """終了後は選択変更によって入力Bindingが再生成されない。"""
    editor.dispose()
    cmds.select(clear=True)
    _events()
    assert editor.controller.is_disposed
    assert not editor.controller.rows


def test_range_rejection_warns_and_leaves_all_targets_unchanged(
    editor: ChannelBoxWidget,
    bd_channel_box_warnings: list[str],
) -> None:
    """他対象の狭い範囲で拒否した入力をMayaへ警告し、部分適用を残さない。"""
    cmds.addAttr("channelB.weight", edit=True, maxValue=0.8)
    editor.refresh()
    view = _row(editor, "weight").editor
    assert isinstance(view, FloatSliderSpinBox)
    view.spin_box.setValue(0.9)
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75
    assert "変更できませんでした" in bd_channel_box_warnings[-1]


def test_selection_change_finishes_drag_undo(
    editor: ChannelBoxWidget,
) -> None:
    """選択変更でドラッグを終了し、選択Undoと値Undoを混ぜない。"""
    binding = _row(editor, "weight").row.binding
    assert isinstance(binding, MayaFloatPlugsBinding)
    view_model = binding.view_model
    owner = qt.QObject(editor)
    view_model.begin_edit(owner)
    binding.set_value(0.4)
    binding.set_value(0.6)
    cmds.select("channelB", replace=True)
    _events()
    assert binding.is_disposed
    cmds.undo()
    _events()
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.weight") == 0.25
    assert cmds.getAttr("channelB.weight") == 0.75


@pytest.mark.parametrize("auto_key", [False, True])
def test_animated_representative_follows_auto_key(
    editor: ChannelBoxWidget, auto_key: bool
) -> None:
    """キー付き代表の保存をAuto Keyへ従わせ、未接続の後続は通常編集する。"""
    cmds.setKeyframe("channelA.weight", time=1, value=0.2)
    cmds.setKeyframe("channelA.weight", time=10, value=0.8)
    cmds.currentTime(10)
    cmds.autoKeyframe(state=auto_key)
    _events()
    binding = _row(editor, "weight").row.binding
    assert isinstance(binding, MayaFloatPlugsBinding)
    assert isclose(binding.value, 0.8, rel_tol=0, abs_tol=1e-12)
    assert binding.view_model.set_value_command.can_execute
    row = _row(editor, "weight")
    assert row.context_menu.align_action.isEnabled()
    assert row.name_label.toolTip() == ""
    description = binding.target_states[0].edit_description
    assert description is not None and "Auto Key" in description
    assert isinstance(row.editor, FloatSliderSpinBox)
    cmds.flushUndo()
    row.editor.spin_box.setValue(0.5)
    assert binding.value == 0.5
    assert cmds.getAttr("channelA.weight") == 0.5
    assert cmds.getAttr("channelB.weight") == 0.5
    assert cmds.keyframe("channelA.weight", query=True, valueChange=True) == [
        0.2,
        0.5 if auto_key else 0.8,
    ]
    assert not cmds.listConnections("channelB.weight", source=True)
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.weight") == 0.8
    assert cmds.getAttr("channelB.weight") == 0.75
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_missing_and_incompatible_attributes_are_excluded(
    editor: ChannelBoxWidget,
    bd_channel_box_warnings: list[str],
) -> None:
    """同名でも型・単位が異なる属性は対象から除き、理由を表示する。"""
    cmds.deleteAttr("channelB.weight")
    cmds.addAttr(
        "channelB",
        longName="weight",
        attributeType="doubleAngle",
        keyable=True,
    )
    _events()
    row = _row(editor, "weight")
    assert row.row.binding.target_count == 1
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setValue(0.5)
    assert "型・単位" in bd_channel_box_warnings[-1]
    assert cmds.getAttr("channelB.weight") == 0
    cmds.deleteAttr("channelB.weight")
    _events()
    row = _row(editor, "weight")
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setValue(0.6)
    assert "対応する属性なし" in bd_channel_box_warnings[-1]


def _value_step(widget: ChannelBoxWidget, name: str) -> FloatValueStepSpinBox:
    """指定した属性行から値とstepの複合Viewを返す。"""
    view = _row(widget, name).editor
    assert isinstance(view, FloatValueStepSpinBox)
    return view


@pytest.mark.parametrize(
    "name,step,mode,increment",
    [
        ("translateX", 1, "multiplicative", 1),
        ("rotateY", 15, "additive", 15),
        ("scaleZ", 1, "multiplicative", 1),
        ("lowerOnly", 1, "multiplicative", 1),
    ],
)
def test_step_defaults_by_attribute_kind(
    editor: ChannelBoxWidget,
    name: str,
    step: float,
    mode: str,
    increment: float,
) -> None:
    """単位種別に応じたstepと、step欄自身の増減幅を設定する。"""
    view = _value_step(editor, name)
    assert view.singleStep() == view.step_spin_box.value() == step
    assert view.step_spin_box.stepMode() == mode
    assert view.step_spin_box.singleStep() == increment
    assert view.step_spin_box.toolTip() == ""
    view.step_spin_box.stepUp()
    assert view.singleStep() == (step * 10 if mode == "multiplicative" else 30)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("kind", ["double", "doubleLinear", "doubleAngle"])
@pytest.mark.parametrize("operation", ["up", "wheel"])
def test_slider_value_step_defaults_and_undo(
    editor: ChannelBoxWidget,
    kind: str,
    operation: str,
) -> None:
    """角度Slider値欄を1刻みにし、他型と一回UndoRedoを維持する。"""
    original_unit = str(cmds.currentUnit(query=True, angle=True))
    try:
        cmds.currentUnit(angle="deg")
        initial = {"channelA": 2.125, "channelB": 4.375}
        for node, value in initial.items():
            cmds.addAttr(
                node,
                longName="sliderStepTest",
                attributeType=kind,
                minValue=-100,
                maxValue=100,
                keyable=True,
            )
            _set_value(node + ".sliderStepTest", value)
        editor.refresh()
        _events()
        view = _row(editor, "sliderStepTest").editor
        assert isinstance(view, FloatSliderSpinBox)
        step = 1.0 if kind == "doubleAngle" else 0.1
        assert view.spin_box.singleStep() == step
        assert _value_step(editor, "rotateY").singleStep() == 15
        view.spin_box.setFocus()
        _events()
        assert view.spin_box.hasFocus()
        cmds.flushUndo()

        # 値欄の上下と実際のwheel通知を、一回の相対入力として確認する
        if operation == "up":
            view.spin_box.stepUp()
        else:
            qt.QApplication.sendEvent(
                view.spin_box,
                qt.QtGui.QWheelEvent(
                    qt.QPointF(5, 5),
                    qt.QPointF(5, 5),
                    qt.QPoint(),
                    qt.QPoint(0, 120),
                    qt.Qt.MouseButton.NoButton,
                    qt.Qt.KeyboardModifier.NoModifier,
                    qt.Qt.ScrollPhase.NoScrollPhase,
                    False,
                ),
            )
        _events()
        for node, value in initial.items():
            assert isclose(
                cast(float, cmds.getAttr(node + ".sliderStepTest")),
                value + step,
            )
        cmds.undo()
        _events()
        for node, value in initial.items():
            assert isclose(
                cast(float, cmds.getAttr(node + ".sliderStepTest")), value
            )
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        cmds.redo()
        _events()
        for node, value in initial.items():
            assert isclose(
                cast(float, cmds.getAttr(node + ".sliderStepTest")),
                value + step,
            )
        assert cmds.undoInfo(query=True, redoQueueEmpty=True)
    finally:
        cmds.currentUnit(angle=original_unit)
        _events()


@pytest.mark.parametrize("kind", ["double", "doubleLinear", "doubleAngle"])
@pytest.mark.parametrize("bounded", [False, True])
def test_radius_override_respects_slider_priority(
    editor: ChannelBoxWidget,
    kind: str,
    bounded: bool,
) -> None:
    """radiusは型より優先し、Sliderのある行は元の構成を維持する。"""
    cmds.addAttr(
        "channelA", longName="radius", attributeType=kind, keyable=True
    )
    if bounded:
        cmds.addAttr("channelA.radius", edit=True, minValue=0, maxValue=10)
    _events()
    view = _row(editor, "radius").editor
    if bounded:
        assert isinstance(view, FloatSliderSpinBox)
    else:
        assert isinstance(view, FloatValueStepSpinBox)
        assert view.singleStep() == 0.1
        assert view.step_spin_box.stepMode() == "multiplicative"
        assert view.step_spin_box.suffix() == ""
    assert not view.spin_box.isUnitVisible()
    assert view.spin_box.suffix() == ""


def test_step_survives_value_undo_refresh_and_selection(
    editor: ChannelBoxWidget,
) -> None:
    """混在値へ同じ増減量を加えてUndoし、stepは再構築を越えて保持する。"""
    _set_value("channelB.scaleX", 2)
    _events()
    cmds.flushUndo()
    view = _value_step(editor, "scaleX")
    view.step_spin_box.setValue(0.1)
    assert cmds.getAttr("channelA.scaleX") == 1
    assert cmds.getAttr("channelB.scaleX") == 2
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    view.spin_box.stepUp()
    assert isclose(float(cmds.getAttr("channelA.scaleX")), 1.1)
    assert isclose(float(cmds.getAttr("channelB.scaleX")), 2.1)
    cmds.undo()
    _events()
    assert cmds.getAttr("channelA.scaleX") == 1
    assert cmds.getAttr("channelB.scaleX") == 2
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert _value_step(editor, "scaleX").singleStep() == 0.1
    editor.refresh()
    assert _value_step(editor, "scaleX").singleStep() == 0.1
    assert _value_step(editor, "scaleY").singleStep() == 1
    cmds.select(clear=True)
    _events()
    cmds.select("channelB", replace=True)
    _events()
    assert _value_step(editor, "scaleX").singleStep() == 0.1


def test_step_cache_is_separate_by_kind_and_window(
    editor: ChannelBoxWidget,
) -> None:
    """同名でも型が変われば既定値を使い、新規Windowは前回のstepを引き継がない。"""
    _value_step(editor, "shown").setSingleStep(0.01)
    cmds.deleteAttr("channelA.shown")
    cmds.addAttr(
        "channelA", longName="shown", attributeType="doubleAngle", keyable=True
    )
    _events()
    assert _value_step(editor, "shown").singleStep() == 15
    _value_step(editor, "translateX").setSingleStep(10)
    other = ChannelBoxWidget()
    try:
        assert _value_step(other, "translateX").singleStep() == 1
    finally:
        other.dispose()
        other.deleteLater()
        _events()


def test_step_tracks_display_units_without_converting_numeric_step(
    editor: ChannelBoxWidget,
) -> None:
    """単位文字を省略したまま表示値を換算し、stepの数値を維持する。"""
    original = str(cmds.currentUnit(query=True, linear=True))
    _set_value("channelA.translateX", 100)
    _events()
    view = _value_step(editor, "translateX")
    before = view.spin_box.value()
    view.setSingleStep(2.5)
    try:
        cmds.currentUnit(linear="m")
        _events()
        view = _value_step(editor, "translateX")
        assert view.singleStep() == view.step_spin_box.value() == 2.5
        assert view.step_spin_box.suffix() == view.spin_box.suffix() == ""
        assert isclose(
            view.spin_box.value(),
            view.view_model.presentation.to_display(
                view.view_model.value.value
            ),
        )
        assert cmds.getAttr("channelA.translateX") == view.spin_box.value()
        editor.refresh()
        assert _value_step(editor, "translateX").singleStep() == 2.5
    finally:
        cmds.currentUnit(linear=original)
        _events()
    assert _value_step(editor, "translateX").spin_box.value() == before
