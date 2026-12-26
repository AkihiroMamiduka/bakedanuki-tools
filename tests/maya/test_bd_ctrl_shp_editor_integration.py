# coding: utf-8
"""同じ複数親の編集について、ウィンドウと単独のEditorの結果を照合する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, Editor, Group
from bd_util.maya.ctrl_shp import ControllerSettings, _build
from bd_util.ui import FloatValueStepSpinBox, qt

_scene = cast(Callable[..., str], cmds.file)
_PARENTS = ("arm", "hand")
_Y = "deformScaleY"
_State = dict[str, ControllerSettings]


def _events() -> None:
    """シーンの変更通知、タブの再照会、遅延削除を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def rig() -> Iterator[tuple[Editor, Group]]:
    """親ごとに範囲と変形元が異なる本体を、UIを開かずに用意する。"""
    _scene(new=True, force=True)
    try:
        editor = Editor()
        group = editor.create_group("Arms")
        inputs = editor.deform_inputs()
        parents = (("arm", "joint", 3), ("hand", "transform", 5))
        for name, kind, size in parents:
            cmds.createNode(kind, name=name, skipSelect=True)
            driver = cmds.createNode(
                "transform", name=name + "Driver", skipSelect=True
            )
            editor.add_controllers(name, parent=group)
            editor.set_shape(name, shape_type="Cube", deformable=True)
            editor.set_values(name, values={"offset1P": size})
            inputs.connect(
                name, destination="deformMatrix", source=driver + ".matrix"
            )
            inputs.connect(
                name, destination="deformScale", source=driver + ".scale"
            )
        inputs.set_type(group, deform_type=1)
        editor.set_focus(group, enabled=True)
        cmds.select(*_PARENTS, replace=True)
        cmds.flushUndo()
        yield editor, group
    finally:
        _scene(new=True, force=True)


def _capture(editor: Editor) -> _State:
    """親の選択順と子の順序も実際のDAGで確認して、両役の設定を返す。"""
    assert tuple(cmds.ls(selection=True)) == _PARENTS
    state = editor.capture_settings(*_PARENTS)
    assert tuple(state) == _PARENTS
    for name, pair in state.items():
        shapes = [s.name for s in (pair.focus, pair.main) if s is not None]
        assert (cmds.listRelatives(name, shapes=True) or []) == shapes
    return state


def _api_history(
    editor: Editor, group: Group, shape_type: str
) -> list[_State]:
    """グループへの一括操作ごとに結果を記録し、Undoで初期状態へ戻す。"""
    main = editor.deform_inputs()
    focus = editor.deform_inputs(role="focus")
    history = [_capture(editor)]
    for edit in (
        lambda: main.set_mode(group, group="deformScale", mode="components"),
        lambda: main.disconnect(group, destination=_Y),
        lambda: editor.set_deformable(group, role="focus", deformable=True),
        lambda: editor.fit_focus(group),
        lambda: editor.copy_deformation_to_focus(group),
        lambda: editor.set_focus(group, enabled=False),
        lambda: editor.set_shape(group, shape_type=None),
        lambda: editor.set_shape(group, shape_type=shape_type),
        lambda: editor.set_focus(group, enabled=True),
        lambda: focus.reconnect(group, destination=_Y),
    ):
        edit()
        history.append(_capture(editor))

    # OFF、Noneを経てフォーカスだけ再接続し、本体は手動切断を維持する
    for name, size in zip(_PARENTS, (3, 5), strict=True):
        box = name + "BDFocusBBShape."
        assert cmds.getAttr(box + "offset1P") == size
        assert cmds.isConnected(name + "Driver.scaleY", box + _Y)
        assert cmds.isConnected(name + "Driver.matrix", box + "deformMatrix")
        main_y = name + "BDMainShape." + _Y
        assert not cmds.connectionInfo(main_y, isDestination=True)
        assert cmds.getAttr(main_y) == 1.0

    for expected in reversed(history[:-1]):
        cmds.undo()
        assert _capture(editor) == expected
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    return history


def _choose(combo: qt.QComboBox, index: int) -> None:
    """表示中の候補をユーザーが確定したときの通知を送る。"""
    assert combo.isVisible() and combo.isEnabled()
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def _ui_edits(
    window: CtrlShpEditorWindow, shape_type: str
) -> Iterator[Callable[[], None]]:
    """同じ手順を、タブ切り替え後の各ウィジェットから順に実行できるようにする。"""
    window.tabs.setCurrentIndex(3)
    _events()
    yield lambda: _choose(window.deform_panel.mode_combo, 1)
    yield window.deform_panel.rows[_Y].button.click

    window.tabs.setCurrentIndex(4)
    _events()
    tab = window.focus_tab
    yield tab.deformable_check.click
    yield tab.fit_button.click
    menu = tab.deform_group.create_context_menu()
    actions = {item.text(): item for item in menu.actions()}
    yield actions["本体の変形設定をコピー"].trigger
    yield tab.check.click

    window.tabs.setCurrentIndex(0)
    _events()
    yield lambda: _choose(window.shape_combo, 0)
    combo = window.shape_combo
    yield lambda: _choose(combo, combo.findText(shape_type))
    window.tabs.setCurrentIndex(4)
    _events()
    yield tab.check.click
    row = tab.deform_panel.rows[_Y]
    assert row.button.isEnabled() and row.button.text() == "接続"
    yield row.button.click


@contextmanager
def _window() -> Generator[CtrlShpEditorWindow, None, None]:
    """2件の親を登録して選択し、試験後に選択監視とウィンドウを破棄する。"""
    window = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(window, True)
        window.dock_attached.emit()
        window.editor.add_controllers(*_PARENTS)
        window.refresh()
        cmds.select(*_PARENTS, replace=True)
        _events()
        yield window
    finally:
        window.dock_closed.emit()
        window.deleteLater()
        _events()


@pytest.mark.parametrize("shape_type", ("Cube", "Circle"))
def test_ui_matches_group_edits_and_history(
    rig: tuple[Editor, Group], shape_type: str
) -> None:
    """UIと単独のEditorで配線、設定、選択、各操作のUndo単位が揃う。"""
    editor, group = rig
    editor.set_shape(group, shape_type=shape_type)
    cmds.flushUndo()
    history = _api_history(editor, group, shape_type)
    with _window() as window:
        assert _capture(window.editor) == history[0]
        cmds.flushUndo()

        # UI独自の編集や表示同期による余分なUndo履歴も検出する
        edits = _ui_edits(window, shape_type)
        for edit, expected in zip(edits, history[1:], strict=True):
            edit()
            _events()
            assert window.selected_controllers() == _PARENTS
            assert _capture(window.editor) == expected
        for expected in reversed(history[:-1]):
            cmds.undo()
            _events()
            assert _capture(window.editor) == expected
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        for expected in history[1:]:
            cmds.redo()
            _events()
            assert _capture(window.editor) == expected
        assert cmds.undoInfo(query=True, redoQueueEmpty=True)


@pytest.mark.parametrize("shape_type", ("Cube", "Circle"))
def test_restore_retry_after_reconnection_failure(
    rig: tuple[Editor, Group], monkeypatch: pytest.MonkeyPatch, shape_type: str
) -> None:
    """再接続後に失敗しても選択と退避情報を維持し、再試行だけが履歴に残る。"""
    editor, group = rig
    editor.set_shape(group, shape_type=shape_type)
    editor.set_deformable(group, role="focus", deformable=True)
    editor.fit_focus(group)
    editor.copy_deformation_to_focus(group)
    before = _capture(editor)
    with _window() as window:
        cmds.flushUndo()
        _choose(window.shape_combo, 0)
        _events()
        empty = _capture(window.editor)
        for pair in empty.values():
            assert pair.main is None and pair.focus is None

        # 実際に本体とフォーカスの配線を戻した直後に、一度だけ失敗させる
        restored: list[_State] = []
        reconnect = cast(Callable[..., object], _build.reconnect_shapes)

        def fail(*args: object, **kwargs: object) -> None:
            """再接続後の実体を記録し、コマンドの巻き戻しを発生させる。"""
            reconnect(*args, **kwargs)
            restored.append(_capture(window.editor))
            raise RuntimeError("再接続後の復元失敗テスト")

        with monkeypatch.context() as patch:
            patch.setattr(_build, "reconnect_shapes", fail)
            index = window.shape_combo.findText(shape_type)
            _choose(window.shape_combo, index)
            _events()
        assert restored == [before]
        assert window.selected_controllers() == _PARENTS
        assert window.shape_combo.currentText() == "None"
        assert _capture(window.editor) == empty

        # 選択をやり直さずに再試行し、削除と再作成の2操作だけを往復する
        _choose(window.shape_combo, index)
        _events()
        assert window.shape_combo.currentText() == shape_type
        assert _capture(window.editor) == before
        for action in (cmds.undo, cmds.redo):
            for expected in (empty, before):
                action()
                _events()
                assert window.selected_controllers() == _PARENTS
                assert _capture(window.editor) == expected
            if action is cmds.undo:
                assert cmds.undoInfo(query=True, undoQueueEmpty=True)
            else:
                assert cmds.undoInfo(query=True, redoQueueEmpty=True)


def test_partial_replacement_can_retry_and_edit_after_rollback(
    rig: tuple[Editor, Group], monkeypatch: pytest.MonkeyPatch
) -> None:
    """保護対象を含む置換に失敗しても代表の行と接続を戻し、再試行できる。"""
    editor, group = rig
    editor.set_shape(group, shape_type="Circle")
    editor.set_values(group, values={"offset2": 3.5})
    cmds.addAttr("armBDMainShape", longName="keep", attributeType="bool")
    before = _capture(editor)
    reconnect = cast(Callable[..., object], _build.reconnect_shapes)
    replaced: list[str] = []

    def fail(*args: object, **kwargs: object) -> None:
        """代表を置換して入力を接続した後、操作を中止する。"""
        reconnect(*args, **kwargs)
        node_type = cmds.nodeType("handBDMainShape")
        assert isinstance(node_type, str)
        replaced.append(node_type)
        raise RuntimeError("部分置換の巻き戻しテスト")

    with _window() as window:
        combo = window.shape_combo
        panel = window.shape_attributes
        index = combo.findText("Cube")
        cmds.flushUndo()
        with monkeypatch.context() as patch:
            patch.setattr(_build, "reconnect_shapes", fail)
            _choose(combo, index)
            _events()
        assert replaced == ["bdCtrlShp_DeformableCube"]
        assert _capture(window.editor) == before
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert combo.currentText() == "Circle"
        assert panel.controller_names == _PARENTS
        assert "offset2P" not in panel.rows
        field = panel.rows["offset2"].editor
        assert isinstance(field, FloatValueStepSpinBox)
        assert field.spin_box.value() == 3.5

        # 選択はそのままで代表だけを置換し、Undo／Redo後の共通欄から編集する
        _choose(combo, index)
        _events()
        updated = _capture(window.editor)
        assert cmds.objExists("armBDMainShape.keep")
        assert updated["arm"] == before["arm"]
        assert combo.placeholderText() == "Mixed"
        assert "offset2P" in panel.rows and "offset2" not in panel.rows
        cmds.undo()
        _events()
        assert _capture(window.editor) == before
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        cmds.redo()
        _events()
        assert _capture(window.editor) == updated
        field = panel.rows["offset1P"].editor
        assert isinstance(field, FloatValueStepSpinBox)
        field.spin_box.stepBy(1)
        _events()
        assert cmds.getAttr("armBDMainShape.offset1P") == 4.0
        assert cmds.getAttr("handBDMainShape.offset1P") == 6.0
        cmds.undo()
        _events()
        assert _capture(window.editor) == updated


def test_connected_extra_attribute_keeps_shared_wiring(
    rig: tuple[Editor, Group],
) -> None:
    """3親のうち接続済みの追加属性を持つ親だけを保護し、共有配線を残す。"""
    editor, group = rig
    cmds.createNode("transform", name="wrist", skipSelect=True)
    editor.add_controllers("wrist", parent=group)
    editor.set_shape("wrist", shape_type="Cube", deformable=True)
    editor.set_focus("wrist", enabled=True)
    cmds.addAttr("handBDMainShape", longName="keepMe", attributeType="bool")
    source = "armDriver.visibility"
    extra = "handBDMainShape.keepMe"
    first = "armBDMainShape.visibility"
    last = "wristBDMainShape.visibility"
    cmds.connectAttr(source, extra)
    cmds.connectAttr(source, first)
    cmds.connectAttr(first, last)
    protected = ("handBDMainShape", "handBDFocusBBShape")
    uuids = cmds.ls(*protected, uuid=True)
    before = editor.capture_settings(group)
    cmds.flushUndo()

    # 置換対象同士の配線は戻し、共有する上流から保護対象への配線も保つ
    editor.set_deformable(group, deformable=False)
    assert [s.deformable for s in editor.shape_states(group)] == [
        False,
        True,
        False,
    ]
    assert cmds.isConnected(source, first) and cmds.isConnected(first, last)
    assert cmds.isConnected(source, extra)
    after = editor.capture_settings(group)
    cmds.undo()
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.capture_settings(group) == after

    # Noneでは追加属性のない側のフォーカスも同じ親なら削除しない
    editor.set_shape(group, shape_type=None)
    assert not cmds.listRelatives("arm", shapes=True)
    assert not cmds.listRelatives("wrist", shapes=True)
    assert cmds.ls(*protected, uuid=True) == uuids
    assert cmds.isConnected(source, extra)
    cmds.undo()
    assert editor.capture_settings(group) == after
    assert cmds.isConnected(source, first) and cmds.isConnected(first, last)
    cmds.redo()
    assert not cmds.objExists(first) and not cmds.objExists(last)
    assert cmds.isConnected(source, extra)
