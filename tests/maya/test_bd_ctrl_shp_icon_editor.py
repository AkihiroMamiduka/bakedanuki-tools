# coding: utf-8
"""アイコン撮影ツールの起動、撮影対象と構図、完成見本を検証する。"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from math import isclose
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from maya import cmds

from bd_tools._dev.reopen_targets import CTRL_SHP_ICON_EDITOR_REOPEN
from bd_util.ui import qt

if TYPE_CHECKING:
    from maya.api import OpenMaya as om

    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_tools.bd_ctrl_shp_icon_editor import CtrlShpIconEditorWindow
    from bd_util.maya.ctrl_shp import IconCaptureSettings
    from bd_util.maya.ui import ToolMenuBar


class _Viewport(qt.QWidget):
    """standaloneでは作れない専用パネルだけを置き換える。"""

    def __init__(self, parent: qt.QWidget, *, camera: str) -> None:
        """調整用ビューに指定されたカメラを記録する。"""
        super().__init__(parent)
        # 終了時の cleanupModelPanelBar が空の階層を含むパスを受け取らない
        layout = parent.layout()
        assert layout is not None and layout.objectName()
        self.camera = camera
        self.panel = "iconPreviewPanel"
        self.is_disposed = False

    def dispose(self) -> None:
        """モデルパネルが同期的に解放されたことを記録する。"""
        self.is_disposed = True


def _flush() -> None:
    """古いウィンドウのQt破棄通知を処理する。"""
    qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def editor(monkeypatch: pytest.MonkeyPatch) -> Iterator[CtrlShpEditorWindow]:
    """通常の編集画面を作り、テスト終了時に両方のウィンドウを破棄する。"""
    # 先行テストでリロードした後も、メニューと同じモジュールのビューを差し替える
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_tools.bd_ctrl_shp_icon_editor import window as icon_window

    monkeypatch.setattr(icon_window, "ModelEditorWidget", _Viewport)
    main = CtrlShpEditorWindow()
    qt.QWidget.setVisible(main, True)
    main.dock_attached.emit()
    try:
        yield main
    finally:
        icons.dispose()
        main.dock_closed.emit()
        main.deleteLater()
        _flush()


def _enable(bar: ToolMenuBar) -> qt.QAction:
    """通常のメニューバーで開発用の起動項目を有効にする。"""
    assert [a.text() for a in bar.actions() if a.isVisible()] == ["設定"]
    modifier = qt.Qt.KeyboardModifier
    pos = qt.QPoint(3, 3)
    event = qt.QtGui.QContextMenuEvent(
        qt.QtGui.QContextMenuEvent.Reason.Mouse,
        pos,
        bar.mapToGlobal(pos),
        modifier.ControlModifier
        | modifier.AltModifier
        | modifier.ShiftModifier,
    )
    qt.QApplication.sendEvent(bar, event)
    popup = qt.QApplication.activePopupWidget()
    assert isinstance(popup, qt.QMenu)
    try:
        toggle = popup.actions()[-1]
        assert toggle.text() == "開発メニューを表示"
        toggle.trigger()
    finally:
        popup.hide()
    visible = [a for a in bar.actions() if a.isVisible()]
    assert [a.text() for a in visible] == ["設定", "開発"]
    menu = visible[-1].menu()
    assert isinstance(menu, qt.QMenu)
    (launch,) = menu.actions()
    assert launch.text() == "bdCtrlShpIconEditor"
    return launch


def test_menu_and_script_share_one_window(editor: CtrlShpEditorWindow) -> None:
    """通常の編集や表示設定だけではビューを作らず、起動時に1つだけ作る。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    assert not any(
        isinstance(w, _Viewport) for w in qt.QApplication.allWidgets()
    )
    launch = _enable(editor.menu_bar)
    assert not any(
        isinstance(w, _Viewport) for w in qt.QApplication.allWidgets()
    )
    launch.trigger()
    assert CTRL_SHP_ICON_EDITOR_REOPEN in ui.snapshot_open_tools("bd_tools")
    opened = icons.show()
    assert opened.isWindow() and opened.isVisible()
    assert opened.windowTitle() == "bdCtrlShpIconEditor"
    assert opened.viewport.camera == "|persp"
    opened.showMinimized()
    launch.trigger()
    assert not opened.isMinimized()
    assert icons.show() is opened
    views = [
        w for w in qt.QApplication.allWidgets() if isinstance(w, _Viewport)
    ]
    assert views == [opened.viewport]
    assert (
        ui.snapshot_open_tools("bd_tools").count(CTRL_SHP_ICON_EDITOR_REOPEN)
        == 1
    )


def test_action_groups_restore_independently(
    editor: CtrlShpEditorWindow,
) -> None:
    """初回は両方を開き、開き直したときは最後に表示した操作だけを展開する。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons

    preview = icons.show().preview
    qt.QApplication.processEvents()
    assert preview.settings_group.is_expanded()
    assert preview.capture_group.is_expanded()
    for settings_open in (False, True):
        preview.settings_group.set_expanded(settings_open)
        preview.capture_group.set_expanded(not settings_open)
        icons.close()
        preview = icons.show().preview
        qt.QApplication.processEvents()
        assert preview.settings_group.is_expanded() == settings_open
        assert preview.capture_group.is_expanded() != settings_open
        assert preview.copy_button.isVisible() == settings_open
        assert preview.publish_button.isVisible() != settings_open
        assert preview.message.isVisible() and preview.sample[-1].isVisible()


def test_settings_group_keeps_previous_expansion(
    editor: CtrlShpEditorWindow,
) -> None:
    """旧見出しで折りたたんだ状態を「撮影設定」に引き継ぐ。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya.ui import create_ui_state_manager

    action = qt.QAction("撮影情報", editor)
    action.setCheckable(True)
    action.setChecked(False)
    state = create_ui_state_manager("bd_ctrl_shp_icon_editor/preferences")
    state.register_checkable_action("settings_expanded", action)
    assert state.save()

    preview = icons.show().preview
    qt.QApplication.processEvents()
    assert preview.settings_group.toggle_action.text() == "撮影設定"
    assert not preview.settings_group.is_expanded()
    assert preview.capture_group.is_expanded()


def test_close_and_reopen_before_deferred_delete(
    editor: CtrlShpEditorWindow,
) -> None:
    """スクリプトで直接開き、閉じた直後に新しい画面を開いても登録を保つ。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    first = icons.show()
    first.resize(540, 640)
    first.close()
    assert first.is_disposed
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    second = icons.show()
    assert first is not second and not second.is_disposed
    _flush()
    assert not qt.isValid(first) and qt.isValid(second)
    assert second.size() == qt.QSize(540, 640)
    assert CTRL_SHP_ICON_EDITOR_REOPEN in ui.snapshot_open_tools("bd_tools")
    icons.close()
    assert second.is_disposed
    icons.dispose()
    _flush()
    assert not qt.isValid(second)
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    assert not editor.is_disposed


def test_reopen_only_live_windows(editor: CtrlShpEditorWindow) -> None:
    """リロード時は新しい画面を再表示し、Qtから破棄されたものは開かない。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    first = icons.show()
    registered = ui.snapshot_open_tools("bd_tools")
    assert CTRL_SHP_ICON_EDITOR_REOPEN in registered
    icons.dispose()
    assert first.is_disposed
    ui.reopen_tools((CTRL_SHP_ICON_EDITOR_REOPEN,))
    second = icons.show()
    assert second is not first and not second.is_disposed
    second.deleteLater()
    _flush()
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    assert not editor.is_disposed


@pytest.fixture
def captures(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[str, IconCaptureSettings]]:
    """実画面が必要な撮影処理だけを代替し、パネル名と撮影条件を記録する。"""
    from bd_util.maya import ctrl_shp

    recorded: list[tuple[str, IconCaptureSettings]] = []

    def capture(panel: str, settings: IconCaptureSettings) -> qt.QImage:
        """配布画像と見分けられる単色の見本を返す。"""
        recorded.append((panel, settings))
        image = qt.QImage(64, 64, qt.QImage.Format.Format_RGBA8888)
        image.fill(qt.QColor("#347eba"))
        return image

    monkeypatch.setattr(ctrl_shp.icon_capture, "capture_preview", capture)
    return recorded


@pytest.fixture
def set_projected_length(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[float], None]:
    """実画面が必要な投影だけを代替し、ビュー上の長辺を指定できるようにする。"""
    length = 200.0

    def set_length(value: float) -> None:
        """次の計測で使う投影長辺をピクセルで指定する。"""
        nonlocal length
        length = value

    def ratio(
        path: om.MDagPath, camera: om.MDagPath, panel: str, width: float
    ) -> float:
        """調整用ビューと撮影対象が渡されたことを確認し、線幅の割合を返す。"""
        assert path.fullPathName() == "|rig|arm|body"
        assert camera.fullPathName() == "|persp|perspShape"
        assert panel == "iconPreviewPanel"
        return width / length

    monkeypatch.setattr(
        "bd_util.maya.ctrl_shp.icon_capture._line_width.camera_ratio", ratio
    )
    return set_length


@pytest.fixture
def source_window(
    monkeypatch: pytest.MonkeyPatch,
    captures: list[tuple[str, IconCaptureSettings]],
) -> Iterator[CtrlShpIconEditorWindow]:
    """通常版、先頭にフォーカスのある変形版、対象外の親を用意する。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_tools.bd_ctrl_shp_icon_editor import window as icon_window

    monkeypatch.setattr(icon_window, "ModelEditorWidget", _Viewport)
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        cmds.createNode("transform", name="rig")
        cmds.createNode("transform", name="branch", parent="rig")
        cmds.createNode("transform", name="hand", parent="branch")
        cmds.createNode("bdCtrlShp_Circle", name="ring", parent="hand")
        cmds.createNode("joint", name="arm", parent="rig")
        cmds.createNode("bdCtrlShp_FocusBoundingBox", name="box", parent="arm")
        cmds.createNode("bdCtrlShp_DeformableCube", name="body", parent="arm")
        cmds.createNode("transform", name="driver")
        cmds.connectAttr("driver.matrix", "body.deformMatrix")
        yield icons.show()
    finally:
        icons.dispose()
        _flush()
        scene(new=True, force=True)


def _enter(window: CtrlShpIconEditorWindow, text: str) -> None:
    """撮影対象のノード名を手入力して確定する。"""
    line = window.source_picker.line_edit
    line.setText(text)
    line.editingFinished.emit()


def _settle() -> None:
    """撮影の予約を処理し、重複していないか確認できるまで待つ。"""
    loop = qt.QtCore.QEventLoop()
    stop = qt.QTimer()
    stop.setSingleShot(True)
    stop.timeout.connect(loop.quit)
    stop.start(450)
    loop.exec()


@pytest.fixture
def clipboard(monkeypatch: pytest.MonkeyPatch) -> qt.QtCore.QMimeData:
    """OSのクリップボードを変更せず、コピーしたテキストを次の画面へ渡す。"""
    from bd_tools.bd_ctrl_shp_icon_editor import _sharing

    data = qt.QtCore.QMimeData()
    monkeypatch.setattr(_sharing, "_clipboard", lambda: data)
    return data


@pytest.fixture
def warnings(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """モーダルダイアログを表示せず、入力や取得に失敗した理由を記録する。"""
    messages: list[str] = []

    def warn(*args: object) -> qt.QMessageBox.StandardButton:
        """警告本文を保存してダイアログを閉じる。"""
        messages.append(str(args[2]))
        return qt.QMessageBox.StandardButton.Ok

    monkeypatch.setattr(qt.QMessageBox, "warning", warn)
    return messages


def test_sharing_requires_source(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """本体の指定・削除・Undo・指定解除に合わせて共有操作を切り替える。"""
    preview = source_window.preview
    buttons = preview.copy_button, preview.paste_button, preview.load_button
    assert not any(button.isEnabled() for button in buttons)
    _enter(source_window, "arm")
    assert all(button.isEnabled() for button in buttons)
    cmds.delete("body")
    qt.QApplication.processEvents()
    assert not any(button.isEnabled() for button in buttons)
    cmds.undo()
    qt.QApplication.processEvents()
    assert all(button.isEnabled() for button in buttons)
    _enter(source_window, "")
    assert not any(button.isEnabled() for button in buttons)


def test_copy_and_paste_after_reopen(
    source_window: CtrlShpIconEditorWindow,
    clipboard: qt.QtCore.QMimeData,
    captures: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """更新待ちでも最新値をコピーし、別の画面で本体とカメラを一緒に戻す。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons

    notices: list[str] = []

    def notify(button: qt.QPushButton, text: str) -> None:
        """コピーしたボタンに表示する通知を記録する。"""
        assert button is source_window.preview.copy_button
        notices.append(text)

    monkeypatch.setattr(source_window, "_notify", notify)
    _enter(source_window, "arm")
    source_window.refresh_preview()
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    scalar("body.rootSize", 0.75)
    scalar("body.drawStyle", 1)
    scalar("|persp.rotateY", 70)
    settings = source_window.capture_settings()
    assert settings.attributes["drawStyle"] == 1
    cmds.flushUndo()
    source_window.preview.copy_button.click()
    assert notices == ["撮影設定をコピーしました"]
    assert clipboard.text() == settings.to_json()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    icons.close()

    # 変形版をコピーし、通常版に貼り付けても撮影設定は同じ
    cmds.createNode("transform", name="other")
    cmds.createNode("bdCtrlShp_Cube", name="otherShape", parent="other")
    scalar("otherShape.rootSize", 0.5)
    scalar("|persp.rotateY", -10)
    reopened = icons.show()
    _enter(reopened, "other")
    before = reopened.capture_settings()
    captures.clear()
    reopened.preview.paste_button.click()
    assert not warnings
    assert captures == [(reopened.viewport.panel, settings)]
    assert not reopened.preview.sample[-1].pixmap().isNull()
    assert cmds.getAttr("otherShape.drawStyle") == 1
    actual = reopened.capture_settings()
    assert actual.attributes == settings.attributes
    assert isclose(actual.azimuth, settings.azimuth, abs_tol=1e-6)
    assert isclose(actual.elevation, settings.elevation, abs_tol=1e-6)
    assert isclose(actual.roll, settings.roll, abs_tol=1e-6)
    cmds.undo()
    assert reopened.capture_settings() == before
    assert cmds.getAttr("otherShape.drawStyle") == 0


def test_load_existing_settings_on_each_click(
    source_window: CtrlShpIconEditorWindow,
    captures: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """変形版から通常版と共通のファイルを毎回読み直し、初期値も復元する。"""
    from bd_util.maya import ctrl_shp

    _enter(source_window, "arm")
    path = tmp_path / "icon_capture_settings.json"
    monkeypatch.setattr(
        ctrl_shp.ShapeDefinition, "icon_capture_settings_path", path
    )
    # Fillの設定を読み込んだ後、描画指定のない従来のJSONでLineに戻す
    fill = ctrl_shp.IconCaptureSettings(
        "Cube", 25, 10, attributes={"rootSize": 0.75, "drawStyle": 1}
    )
    for settings in (fill, ctrl_shp.IconCaptureSettings("Cube", 40, 15)):
        path.write_text(settings.to_json(), encoding="utf-8")
        captures.clear()
        source_window.preview.load_button.click()
        assert not warnings
        assert captures == [(source_window.viewport.panel, settings)]
        actual = source_window.capture_settings()
        assert actual.attributes == settings.attributes
        assert isclose(actual.azimuth, settings.azimuth, abs_tol=1e-6)
        assert path.read_text(encoding="utf-8") == settings.to_json()
        assert cmds.isConnected("driver.matrix", "body.deformMatrix")
    assert cmds.getAttr("body.drawStyle") == 0
    cmds.undo()
    assert source_window.capture_settings().attributes == fill.attributes


@pytest.fixture
def saves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> list[tuple[str, IconCaptureSettings]]:
    """実際の開発ファイルに触れず、保存対象と書き込み内容を記録する。"""
    from bd_util.maya import ctrl_shp

    recorded: list[tuple[str, IconCaptureSettings]] = []

    def root(shape_type: str) -> Path:
        """テスト用のディレクトリを開発環境として返す。"""
        return tmp_path

    def save_settings(shape_type: str, settings: IconCaptureSettings) -> Path:
        """保存を受け付けた形状のパスを返す。"""
        recorded.append((shape_type, settings))
        return tmp_path / shape_type / "icon_capture_settings.json"

    capture = ctrl_shp.icon_capture
    monkeypatch.setattr(capture, "development_root", root)
    monkeypatch.setattr(capture, "save_settings", save_settings)
    return recorded


def test_save_current_settings(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    captures: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
) -> None:
    """更新待ちの最新値を検証して保存し、対象の切り替えにも追従する。"""
    preview = source_window.preview
    button = preview.save_button
    assert button.text() == "保存する" and not button.isEnabled()
    _enter(source_window, "arm")
    assert button.isEnabled()
    source_window.refresh_preview()
    current = preview.current[-1].pixmap().cacheKey()

    # 変形版の編集結果を通常版と共通の撮影設定に渡す
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    scalar("body.rootSize", 0.75)
    scalar("body.drawStyle", 1)
    scalar("|persp.rotateY", 45)
    settings = source_window.capture_settings()
    captures.clear()
    cmds.flushUndo()
    button.click()
    assert captures == [(source_window.viewport.panel, settings)]
    assert saves == [("Cube", settings)]
    assert settings.attributes == {"rootSize": 0.75, "drawStyle": 1}
    assert preview.current[-1].pixmap().cacheKey() == current
    assert source_window.capture_settings() == settings
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    _enter(source_window, "hand")
    button.click()
    assert saves[1:] == [("Circle", source_window.capture_settings())]
    assert not warnings
    _enter(source_window, "")
    assert not button.isEnabled()


def test_line_width_copy_paste_and_save(
    source_window: CtrlShpIconEditorWindow,
    set_projected_length: Callable[[float], None],
    captures: list[tuple[str, IconCaptureSettings]],
    clipboard: qt.QtCore.QMimeData,
    saves: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """読込時は元の線幅を復元し、見本と保存には現在のビューの割合を使う。"""
    from bd_util.maya import ctrl_shp

    preview = source_window.preview
    mode = preview.line_width_mode
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    _enter(source_window, "arm")
    mode.setCurrentIndex(1)
    set_projected_length(200)
    scalar("body.drawWidth", 57)
    preview.copy_button.click()
    copied = ctrl_shp.IconCaptureSettings.from_json(clipboard.text())
    assert copied.line_width_ratio == 57 / 200
    assert copied.attributes == {"drawWidth": 57}

    # 別の表示倍率で貼り付けると保存時の割合で事前確認し、現在の割合で撮り直す
    mode.setCurrentIndex(0)
    scalar("body.drawWidth", 10)
    set_projected_length(300)
    source_window.refresh_preview()
    captures.clear()
    preview.paste_button.click()
    _settle()
    assert not warnings
    assert mode.currentIndex() == 1 and cmds.getAttr("body.drawWidth") == 57
    actual = source_window.capture_settings()
    assert actual.line_width_ratio == 57 / 300
    assert [settings for _, settings in captures] == [copied, actual]

    # 自動更新待ちの線幅も新しい割合とともに保存し、従来のJSONでは変更しない
    scalar("body.drawWidth", 12)
    preview.save_button.click()
    ((name, saved),) = saves
    assert name == "Cube" and saved.line_width_ratio == 12 / 300
    assert saved.attributes == {"drawWidth": 12}
    path = tmp_path / "icon_capture_settings.json"
    legacy = ctrl_shp.IconCaptureSettings("Cube", 25, 10)
    path.write_text(legacy.to_json(), encoding="utf-8")
    monkeypatch.setattr(
        ctrl_shp.ShapeDefinition, "icon_capture_settings_path", path
    )
    preview.load_button.click()
    assert not warnings
    assert mode.currentIndex() == 0 and cmds.getAttr("body.drawWidth") == 12
    assert source_window.capture_settings().line_width_ratio is None


def test_line_width_after_failed_projection(
    source_window: CtrlShpIconEditorWindow,
    set_projected_length: Callable[[float], None],
    captures: list[tuple[str, IconCaptureSettings]],
    clipboard: qt.QtCore.QMimeData,
    saves: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """適用後に投影できない場合は保存を止め、古い見本を残さず再試行できる。"""
    from bd_util.maya import ctrl_shp

    preview = source_window.preview
    _enter(source_window, "arm")
    source_window.refresh_preview()
    settings = ctrl_shp.IconCaptureSettings(
        "Cube", 30, 20, attributes={"drawWidth": 20}, line_width_ratio=0.1
    )
    clipboard.setText(settings.to_json())

    def invalid(*_args: object) -> float:
        """調整カメラの前方に本体を投影できない状況を再現する。"""
        raise ValueError("本体の境界を投影できません")

    with monkeypatch.context() as patch:
        patch.setattr(
            "bd_util.maya.ctrl_shp.icon_capture._line_width.camera_ratio",
            invalid,
        )
        preview.paste_button.click()
        assert cmds.getAttr("body.drawWidth") == 20
        assert preview.line_width_mode.isVisible()
        assert preview.sample[-1].pixmap().isNull()
        assert "投影できません" in preview.message.text()
        preview.save_button.click()
        assert not saves and "投影できません" in warnings[-1]

    # 同じ割合で読み直せる場合は事前撮影した見本だけで完結する
    set_projected_length(200)
    captures.clear()
    preview.paste_button.click()
    _settle()
    assert captures == [(source_window.viewport.panel, settings)]
    assert not preview.sample[-1].pixmap().isNull()


def _check_file_buttons(
    window: CtrlShpIconEditorWindow, *, enabled: bool
) -> None:
    """設定保存と再撮影の3操作がすべて同じ状態かを確認する。"""
    preview = window.preview
    assert preview.save_button.isEnabled() == enabled
    assert preview.recapture_button.isEnabled() == enabled
    assert preview.publish_button.isEnabled() == enabled


def test_distribution_disables_only_file_updates(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    clipboard: qt.QtCore.QMimeData,
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """開発版を確認できない場合も見本の比較と設定の共有を利用できる。"""
    from bd_util.maya import ctrl_shp

    def unavailable(shape_type: str) -> Path:
        """配布先に生成スクリプトがない状態を再現する。"""
        raise ValueError("生成スクリプトがありません。")

    preview = source_window.preview
    with monkeypatch.context() as patch:
        patch.setattr(ctrl_shp.icon_capture, "development_root", unavailable)
        _enter(source_window, "arm")
        _check_file_buttons(source_window, enabled=False)
        assert "開発用の bakedanuki-util" in preview.save_button.toolTip()
        preview.save_button.click()
        source_window.refresh_preview()
        assert not preview.sample[-1].pixmap().isNull()
        assert preview.paste_button.isEnabled()
        assert preview.load_button.isEnabled()
        preview.copy_button.click()
        assert clipboard.text() == source_window.capture_settings().to_json()
        assert not saves and not warnings

    # 対象を変更したら更新可否を改めて確認する
    _enter(source_window, "hand")
    _check_file_buttons(source_window, enabled=True)


def test_save_failure_preserves_scene(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """撮影失敗と保存失敗のどちらでも警告し、シーンの設定と履歴を保つ。"""
    from bd_util.maya import ctrl_shp

    def failed_preview(panel: str, settings: IconCaptureSettings) -> qt.QImage:
        """撮影範囲を超えた条件を再現する。"""
        raise RuntimeError("見切れています。")

    def failed_save(shape_type: str, settings: IconCaptureSettings) -> Path:
        """環境確認後にファイルを更新できなくなった場合を再現する。"""
        raise OSError("書き込みに失敗しました。")

    _enter(source_window, "arm")
    before = source_window.capture_settings()
    button = source_window.preview.save_button
    cmds.flushUndo()
    with monkeypatch.context() as patch:
        patch.setattr(ctrl_shp.icon_capture, "capture_preview", failed_preview)
        button.click()
        assert not saves
        assert len(warnings) == 1 and "見切れ" in warnings.pop()
    monkeypatch.setattr(ctrl_shp.icon_capture, "save_settings", failed_save)
    button.click()
    assert len(warnings) == 1 and "書き込み" in warnings.pop()
    assert source_window.capture_settings() == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.fixture
def retakes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """初回のCircleだけ失敗する代替コマンドを使い、撮影対象を記録する。"""
    from bd_util.maya import ctrl_shp

    if Path(sys.executable).name.lower() != "mayapy.exe":
        pytest.skip("子プロセスにはmayapyを使用します。")
    requested: list[str] = []

    def command(shape_type: str) -> tuple[str, ...]:
        """実際の非同期起動と終了通知を通して成功・失敗を確認する。"""
        fail = shape_type == "Circle" and shape_type not in requested
        requested.append(shape_type)
        script = "import time; time.sleep(0.2)"
        if fail:
            script += "; raise SystemExit('capture failed')"
        return (
            sys.executable,
            "-I",
            "-S",
            "-X",
            "utf8",
            "-c",
            script,
            "--maya",
            "2025",
            "--publish",
            shape_type,
        )

    monkeypatch.setattr(ctrl_shp.icon_capture, "publish_command", command)
    return requested


def _wait_for_retake(window: CtrlShpIconEditorWindow) -> None:
    """再撮影中もQtのイベントを処理し、最大10秒でボタンの復帰を確認する。"""
    _check_file_buttons(window, enabled=False)
    loop = qt.QtCore.QEventLoop()
    poll = qt.QTimer()
    timeout = qt.QTimer()
    timeout.setSingleShot(True)

    def check() -> None:
        """再撮影の完了通知が届いたら待機を終える。"""
        if window.preview.recapture_button.isEnabled():
            loop.quit()

    poll.timeout.connect(check)
    timeout.timeout.connect(loop.quit)
    poll.start(20)
    timeout.start(10000)
    loop.exec()
    poll.stop()
    timeout.stop()
    _check_file_buttons(window, enabled=True)


def _write_icon(path: Path, color: str, size: int = 64) -> None:
    """撮影結果の代わりに、テスト専用の単色PNGを同じパスへ書く。"""
    image = qt.QImage(size, size, qt.QImage.Format.Format_RGBA8888)
    image.fill(qt.QColor(color))
    assert image.save(str(path))


@pytest.fixture
def cube_icon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Cubeの画像だけを差し替え、実際の配布ファイルは変更しない。"""
    from bd_util.maya import ctrl_shp

    path = tmp_path / "icon.png"
    _write_icon(path, "#112233")
    paths = {
        name: ctrl_shp.shape_definition(name).icon_path
        for name in ctrl_shp.shape_names()
    }

    def icon_path(definition: ctrl_shp.ShapeDefinition) -> Path:
        """通常版と変形版の両方で同じ一時ファイルを参照する。"""
        return path if definition.name == "Cube" else paths[definition.name]

    monkeypatch.setattr(
        ctrl_shp.ShapeDefinition, "icon_path", property(icon_path)
    )
    return path


def test_update_reloads_only_current_icon(
    source_window: CtrlShpIconEditorWindow,
    editor: CtrlShpEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    cube_icon: Path,
) -> None:
    """同じパスのPNGが変わると、上段の3サイズと別画面のボタンも変わる。"""
    _enter(source_window, "arm")
    preview = source_window.preview
    source_window.refresh_preview()
    assert (
        preview.current[-1].pixmap().toImage().pixelColor(0, 0).name()
        == "#112233"
    )
    keys = [label.pixmap().cacheKey() for label in preview.sample]
    other = editor.shape_icons.buttons["Circle"].icon().cacheKey()
    settings = source_window.capture_settings()
    cmds.flushUndo()

    # 撮影中は元の画像を維持し、正常終了時だけ上段を入れ替える
    preview.publish_button.click()
    _write_icon(cube_icon, "#aabbcc")
    assert (
        preview.current[-1].pixmap().toImage().pixelColor(0, 0).name()
        == "#112233"
    )
    _wait_for_retake(source_window)
    assert saves == [("Cube", settings)] and retakes == ["Cube"]
    for label in preview.current:
        assert label.pixmap().toImage().pixelColor(0, 0).name() == "#aabbcc"
    assert [label.pixmap().cacheKey() for label in preview.sample] == keys
    icon = editor.shape_icons.buttons["Cube"].icon()
    assert icon.pixmap(32, 32).toImage().pixelColor(0, 0).name() == "#aabbcc"
    assert editor.shape_icons.buttons["Circle"].icon().cacheKey() == other
    assert not warnings and source_window.capture_settings() == settings
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_receives_update_after_capture_window_closed(
    source_window: CtrlShpIconEditorWindow,
    editor: CtrlShpEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    cube_icon: Path,
) -> None:
    """撮影画面を先に閉じても、編集画面だけで配布画像の更新を受け取れる。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_tools._shared.ctrl_shp_icons import icon_updates

    _enter(source_window, "arm")
    source_window.preview.recapture_button.click()
    icons.close()
    _flush()
    assert not qt.isValid(source_window)
    _write_icon(cube_icon, "#dd8322")

    # 撮影画面の再表示や手動の更新を行わずに、画像の到着を待つ
    loop = qt.QtCore.QEventLoop()
    timeout = qt.QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    icon_updates.changed.connect(loop.quit)
    try:
        timeout.start(10000)
        loop.exec()
    finally:
        timeout.stop()
        icon_updates.changed.disconnect(loop.quit)
    assert not warnings and not saves and retakes == ["Cube"]
    icon = editor.shape_icons.buttons["Cube"].icon()
    assert icon.pixmap(32, 32).toImage().pixelColor(0, 0).name() == "#dd8322"


def test_invalid_result_preserves_last_image(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    cube_icon: Path,
) -> None:
    """生成成功後に不正なサイズの画像を読んでも、古い表示と再試行を保つ。"""
    _enter(source_window, "arm")
    preview = source_window.preview
    old = [label.pixmap().cacheKey() for label in preview.current]
    preview.recapture_button.click()
    _write_icon(cube_icon, "#556677", 32)
    _wait_for_retake(source_window)
    assert len(warnings) == 1 and "64px" in warnings.pop()
    assert [label.pixmap().cacheKey() for label in preview.current] == old
    _write_icon(cube_icon, "#778899")
    preview.recapture_button.click()
    _wait_for_retake(source_window)
    assert not saves and not warnings and retakes == ["Cube", "Cube"]
    assert (
        preview.current[-1].pixmap().toImage().pixelColor(0, 0).name()
        == "#778899"
    )


def test_recapture_keeps_saved_settings_and_new_source(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
) -> None:
    """保存済みの構図で撮影中に別の本体を選んでも、その対象を維持する。"""
    _check_file_buttons(source_window, enabled=False)
    _enter(source_window, "arm")
    _check_file_buttons(source_window, enabled=True)
    preview = source_window.preview
    preview.recapture_button.click()
    _check_file_buttons(source_window, enabled=False)

    # 対象を変えて見本を更新しても、進捗は元の形状名のまま表示する
    _enter(source_window, "hand")
    source_window.refresh_preview()
    assert preview.message.text() == "Cube を再撮影中…"
    _check_file_buttons(source_window, enabled=False)
    current = [label.pixmap().cacheKey() for label in preview.current]
    preview.publish_button.click()
    _wait_for_retake(source_window)
    assert [label.pixmap().cacheKey() for label in preview.current] == current
    assert retakes == ["Cube"] and not saves and not warnings
    assert source_window.capture_settings().shape_type == "Circle"
    assert "方位角" in preview.message.text()


def test_publish_requires_save_and_allows_retry(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """保存失敗では撮影せず、撮影失敗では保存した設定で再試行できる。"""
    from bd_util.maya import ctrl_shp

    def fail(shape_type: str, settings: IconCaptureSettings) -> Path:
        """保存先への書き込み失敗を再現する。"""
        raise OSError("保存先が読み取り専用です。")

    _enter(source_window, "hand")
    preview = source_window.preview
    with monkeypatch.context() as patch:
        patch.setattr(ctrl_shp.icon_capture, "save_settings", fail)
        preview.publish_button.click()
        assert not saves and not retakes
        assert len(warnings) == 1 and "読み取り専用" in warnings.pop()

    # 新しい設定を保存した後の撮影失敗では、保存だけが完了している
    settings = source_window.capture_settings()
    old = [label.pixmap().cacheKey() for label in preview.current]
    preview.publish_button.click()
    assert saves == [("Circle", settings)]
    _wait_for_retake(source_window)
    assert retakes == ["Circle"]
    assert [label.pixmap().cacheKey() for label in preview.current] == old
    assert len(warnings) == 1 and "capture failed" in warnings[0]
    assert preview.recapture_button.text() in warnings[0]
    assert "Circle" in warnings[0] and "保存しました" in warnings.pop()

    # 再試行では同じ設定を重複して保存しない
    preview.recapture_button.click()
    _wait_for_retake(source_window)
    assert retakes == ["Circle", "Circle"] and not warnings
    assert [label.pixmap().cacheKey() for label in preview.current] != old
    assert saves == [("Circle", settings)]


def test_failed_to_start_releases_buttons(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """起動失敗では終了通知を待ち続けず、同じ形状を再試行できる。"""
    from bd_util.maya import ctrl_shp

    def missing(shape_type: str) -> tuple[str, ...]:
        """コマンド取得直後に実行ファイルが消えた状況を作る。"""
        return (str(tmp_path / "missing.exe"), shape_type)

    _enter(source_window, "arm")
    button = source_window.preview.recapture_button
    with monkeypatch.context() as patch:
        patch.setattr(ctrl_shp.icon_capture, "publish_command", missing)
        button.click()
        if not button.isEnabled():
            _wait_for_retake(source_window)
    assert not saves and len(warnings) == 1 and "Cube" in warnings.pop()
    button.click()
    _wait_for_retake(source_window)
    assert retakes == ["Cube"] and not warnings


def test_close_during_retake_ignores_late_error(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
) -> None:
    """再撮影中に閉じた画面へのエラー通知を、新しい画面にも表示しない。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons

    _enter(source_window, "hand")
    source_window.preview.recapture_button.click()
    icons.close()
    _flush()
    assert not qt.isValid(source_window)
    reopened = icons.show()
    _enter(reopened, "arm")
    _wait_for_retake(reopened)
    assert retakes == ["Circle"] and not warnings and not saves
    assert reopened.capture_settings().shape_type == "Cube"


def test_reload_during_retake(
    source_window: CtrlShpIconEditorWindow,
    saves: list[tuple[str, IconCaptureSettings]],
    retakes: list[str],
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
    cube_icon: Path,
) -> None:
    """開発リロード後は新しいクラスで再表示した画面にも成功した画像が届く。"""
    import bd_tools
    from bd_util.maya import ui

    # リロード後に自動で再表示される画面にも代替パネルを使う
    monkeypatch.setattr(ui, "ModelEditorWidget", _Viewport)
    _enter(source_window, "arm")
    source_window.preview.recapture_button.click()
    bd_tools.reload_package()
    from bd_tools import bd_ctrl_shp_icon_editor as icons

    try:
        _flush()
        assert not qt.isValid(source_window)
        reopened = icons.show()
        _enter(reopened, "arm")
        _write_icon(cube_icon, "#abcdef")
        _wait_for_retake(reopened)
        updated = reopened.preview.current[-1].pixmap().toImage()
        assert updated.pixelColor(0, 0).name() == "#abcdef"
        assert retakes == ["Cube"] and not warnings and not saves
    finally:
        icons.dispose()
        _flush()


def test_rejected_settings_keep_scene_and_preview(
    source_window: CtrlShpIconEditorWindow,
    clipboard: qt.QtCore.QMimeData,
    warnings: list[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """解析・形状照合・ファイル取得・事前撮影で失敗しても元の見本と履歴を保つ。"""
    from bd_util.maya import ctrl_shp

    _enter(source_window, "arm")
    source_window.refresh_preview()
    preview = source_window.preview
    image = preview.sample[-1].pixmap().cacheKey()
    before = source_window.capture_settings()
    cmds.flushUndo()

    def unchanged(expected: str = "") -> None:
        """各操作で警告が1回だけ出て、変更が残っていないことを確認する。"""
        assert len(warnings) == 1
        message = warnings.pop()
        assert message and expected in message
        assert source_window.capture_settings() == before
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert preview.sample[-1].pixmap().cacheKey() == image

    for text, expected in (
        ("", "クリップボードに撮影設定がありません"),
        ("{", "撮影設定のJSONを読み取れません"),
        (ctrl_shp.IconCaptureSettings("Circle", 30, 20).to_json(), "Circle"),
    ):
        clipboard.setText(text)
        preview.paste_button.click()
        unchanged(expected)
    monkeypatch.setattr(
        ctrl_shp.ShapeDefinition,
        "icon_capture_settings_path",
        tmp_path / "missing.json",
    )
    preview.load_button.click()
    unchanged()

    def fail(panel: str, settings: IconCaptureSettings) -> qt.QImage:
        """有効な撮影設定でも画面に収まらない場合を再現する。"""
        raise RuntimeError("形状が画面からはみ出しています。")

    monkeypatch.setattr(ctrl_shp.icon_capture, "capture_preview", fail)
    manual = ctrl_shp.IconCaptureSettings("Cube", 55, 20, line_width_ratio=0.1)
    clipboard.setText(manual.to_json())
    preview.paste_button.click()
    unchanged()
    assert preview.line_width_mode.currentIndex() == 0


def test_pick_source_and_read_current_settings(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """親を選択しても本体を表示し、取得時の静的設定だけを読み取る。"""
    picker = source_window.source_picker
    cmds.select("arm", replace=True)
    cmds.flushUndo()
    picker.button.click()
    assert picker.line_edit.text() == "body"
    assert source_window.source is not None
    assert source_window.capture_settings().shape_type == "Cube"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 自動調整では形状の編集に追従し、変形入力、線幅、表示色は含めない
    set_scalar = cast(Callable[[str, float], None], cmds.setAttr)
    set_scalar("body.rootSize", 2.5)
    set_scalar("body.drawWidth", 57)
    set_scalar("body.overrideColor", 6)
    assert source_window.capture_settings().attributes == {"rootSize": 2.5}
    assert cmds.isConnected("driver.matrix", "body.deformMatrix")
    assert cmds.ls(selection=True) == ["arm"]


def test_line_width_mode_follows_style(
    source_window: CtrlShpIconEditorWindow,
    set_projected_length: Callable[[float], None],
    captures: list[tuple[str, IconCaptureSettings]],
) -> None:
    """Lineでだけ線幅を選択でき、Fillの間は設定を保ったまま線幅を無視する。"""
    mode = source_window.preview.line_width_mode
    assert not mode.isVisible()
    _enter(source_window, "arm")
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    scalar("body.drawWidth", 57)
    source_window.refresh_preview()
    qt.QApplication.processEvents()
    assert mode.isVisible() and mode.currentText() == "自動調整"
    assert captures[-1][1].line_width_ratio is None

    # 本体の投影長辺から求めた割合で、属性を変えずに見本を更新する
    set_projected_length(200)
    captures.clear()
    mode.setCurrentIndex(1)
    _settle()
    assert mode.currentText() == "ビューポートに合わせる"
    ((panel, manual),) = captures
    assert panel == source_window.viewport.panel
    assert manual.line_width_ratio == 57 / 200
    assert manual.attributes == {"drawWidth": 57}

    scalar("body.drawStyle", 1)
    _settle()
    assert not mode.isVisible()
    fill = captures[-1][1]
    assert fill.attributes == {"drawStyle": 1}
    assert fill.line_width_ratio is None
    captures.clear()
    scalar("body.drawWidth", 12)
    _settle()
    assert not captures

    # 再びLineにすると変更後の線幅で表示し、指定解除時には欄を隠す
    scalar("body.drawStyle", 0)
    _settle()
    assert mode.isVisible() and mode.currentIndex() == 1
    assert captures[-1][1].line_width_ratio == 12 / 200
    _enter(source_window, "")
    assert not mode.isVisible()


def test_line_width_preview_follows_view(
    source_window: CtrlShpIconEditorWindow,
    set_projected_length: Callable[[float], None],
    captures: list[tuple[str, IconCaptureSettings]],
) -> None:
    """画角・ビューの寸法・本体の線幅の各変更で現在の割合を撮り直す。"""
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    scalar("body.drawWidth", 10)
    _enter(source_window, "arm")
    set_projected_length(100)
    source_window.preview.line_width_mode.setCurrentIndex(1)
    source_window.refresh_preview()
    qt.QApplication.processEvents()
    captures.clear()

    def check_ratio(expected: float) -> None:
        """各操作で最新の条件を使った再撮影が1回だけ行われることを確認する。"""
        _settle()
        ((_, settings),) = captures
        assert settings.line_width_ratio == expected
        captures.clear()

    set_projected_length(150)
    scalar("|persp|perspShape.focalLength", 50)
    check_ratio(10 / 150)
    set_projected_length(200)
    source_window.resize(source_window.width() + 100, source_window.height())
    check_ratio(10 / 200)
    scalar("body.drawWidth", 20)
    check_ratio(20 / 200)


def test_source_type_above_viewport(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """指定欄とビューの間に、取得元の実際のノード型を中央揃えで表示する。"""
    label = source_window.source_type_label
    assert (
        not label.text() and not source_window.preview.copy_button.isEnabled()
    )
    _enter(source_window, "arm")
    qt.QApplication.processEvents()
    assert label.text() == "bdCtrlShp_DeformableCube"
    assert label.alignment() & qt.Qt.AlignmentFlag.AlignHCenter
    assert label.isVisible() and source_window.preview.copy_button.isEnabled()
    picker = source_window.source_picker
    assert picker.mapTo(source_window, qt.QPoint()).y() < label.y()
    assert label.y() + label.height() <= source_window.viewport.y()
    _enter(source_window, "hand")
    assert label.text() == "bdCtrlShp_Circle"


def test_preview_status_and_group_layout(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """ビュー直下の1行に撮影方向を示し、比較画像の下で操作を2列に揃える。"""
    from bd_util.ui import HorizontalSeparator

    _enter(source_window, "arm")
    source_window.refresh_preview()
    qt.QApplication.processEvents()
    preview = source_window.preview
    message = preview.message
    assert message.alignment() & qt.Qt.AlignmentFlag.AlignHCenter
    assert message.mapTo(source_window, qt.QPoint()).y() == (
        source_window.viewport.geometry().bottom() + 1 + 5
    )
    (divider,) = (
        w for w in preview.children() if isinstance(w, HorizontalSeparator)
    )
    headings = [
        w
        for w in preview.children()
        if isinstance(w, qt.QLabel) and w.text().endswith("px")
    ]
    assert [label.text() for label in headings] == ["16px", "32px", "64px"]
    assert message.geometry().bottom() < divider.y()
    assert divider.geometry().bottom() < min(label.y() for label in headings)
    assert divider.isVisible() and divider.width() == message.width()
    assert preview.sample[-1].geometry().bottom() < preview.settings_group.y()
    assert preview.settings_group.toggle_action.text() == "撮影設定"
    assert "クリップボードの撮影設定" in preview.paste_button.toolTip()
    assert preview.capture_group.toggle_action.text() == "撮影"

    # 操作ボタンを表示順に確認し、グループ間で列の位置がずれないことを確認する
    rows = (
        (preview.copy_button, preview.paste_button),
        (preview.save_button, preview.load_button),
        (preview.recapture_button, preview.publish_button),
    )
    assert [(left.text(), right.text()) for left, right in rows] == [
        ("コピーする", "貼り付ける"),
        ("保存する", "既存の設定を取得する"),
        ("保存済みの設定で撮影", "設定を保存して撮影"),
    ]
    bottom = preview.settings_group.y()
    for left, right in rows:
        assert left.x() == preview.copy_button.x()
        assert right.x() == preview.paste_button.x()
        assert abs(left.width() - right.width()) <= 1
        top = left.mapTo(preview, qt.QPoint()).y()
        assert top == right.mapTo(preview, qt.QPoint()).y() > bottom
        bottom = top + left.height()

    # クリップボードとファイルの操作を2列にまたがる横線で区切る
    content = preview.settings_group.content_widget
    (line,) = (
        w for w in content.children() if isinstance(w, HorizontalSeparator)
    )
    assert line.isVisible() and line.frameShape() == qt.QFrame.Shape.HLine
    assert line.geometry().left() == preview.copy_button.geometry().left()
    assert line.geometry().right() == preview.paste_button.geometry().right()
    assert preview.copy_button.geometry().bottom() < line.y()
    assert line.geometry().bottom() < preview.save_button.y()
    preview.settings_group.set_expanded(False)
    assert not line.isVisible() and preview.publish_button.isVisible()
    assert divider.isVisible()
    preview.settings_group.set_expanded(True)
    qt.QApplication.processEvents()

    # 進捗や複数行のエラーでもビューと見本の間隔を変えない
    position = message.geometry()
    divider_position = divider.geometry()
    reason = "画像を取得できません。\n" + "詳細" * 50
    preview.set_busy("Cube")
    preview.clear_sample(reason)
    qt.QApplication.processEvents()
    assert message.text() == "Cube を再撮影中…"
    assert message.geometry() == position
    assert divider.geometry() == divider_position
    preview.set_busy(None)
    qt.QApplication.processEvents()
    assert message.toolTip() == reason and "\n" not in message.text()
    assert message.geometry() == position


def test_preview_uses_relative_camera_and_single_capture(
    source_window: CtrlShpIconEditorWindow,
    captures: list[tuple[str, IconCaptureSettings]],
) -> None:
    """親から見た撮影方向と形状差分で1度撮影し、配布画像と3サイズで比較する。"""
    from bd_util.maya import ctrl_shp

    _enter(source_window, "arm")
    set_vector = cast(Callable[[str, float, float, float], None], cmds.setAttr)
    set_vector("|persp.rotate", 0, 70, 0)
    set_vector("rig.translate", 50, 20, -10)
    set_vector("rig.rotate", 0, 10, 0)
    set_vector("arm.rotate", 0, 35, 0)
    cast(Callable[[str, float], None], cmds.setAttr)("body.rootSize", 0.75)
    settings = source_window.capture_settings()
    assert isclose(settings.azimuth, 25, abs_tol=1e-6)
    assert isclose(settings.elevation, 0, abs_tol=1e-6)
    assert isclose(settings.roll, 0, abs_tol=1e-6)
    assert settings.attributes == {"rootSize": 0.75}

    # 表示中の専用パネルで撮影し、同じ画像から3サイズを作る
    captures.clear()
    source_window.refresh_preview()
    assert captures == [(source_window.viewport.panel, settings)]
    preview = source_window.preview
    qt.QApplication.processEvents()
    for current, sample in zip(preview.current, preview.sample):
        assert current.x() == sample.x()
        assert current.y() + current.height() <= sample.y()
    for labels in (preview.current, preview.sample):
        assert [label.pixmap().size() for label in labels] == [
            qt.QSize(size, size) for size in (16, 32, 64)
        ]
    expected = qt.QPixmap(str(ctrl_shp.icons.CUBE)).toImage()
    assert preview.current[-1].pixmap().toImage() == expected
    for label in preview.sample:
        assert label.pixmap().toImage().pixelColor(0, 0).name() == "#347eba"


def test_auto_preview_after_adjustments(
    source_window: CtrlShpIconEditorWindow,
    captures: list[tuple[str, IconCaptureSettings]],
) -> None:
    """カメラ・親・属性を連続編集しても、最後の状態だけを自動撮影する。"""

    # 操作グループを両方閉じたままでも自動更新は続く
    source_window.preview.settings_group.collapse_all()
    _enter(source_window, "arm")
    _settle()
    assert len(captures) == 1
    scalar = cast(Callable[[str, float], None], cmds.setAttr)
    for name, value in (
        ("|persp.rotateY", 35.0),
        ("rig.rotateZ", 10.0),
        ("body.rootSize", 0.5),
    ):
        captures.clear()
        scalar(name, value / 2.0)
        scalar(name, value)
        _settle()
        assert captures == [
            (source_window.viewport.panel, source_window.capture_settings())
        ]

    # Draw Styleだけを変更しても見本を更新し、Lineは初期値として省略する
    for style in (1, 0):
        captures.clear()
        scalar("body.drawStyle", style)
        _settle()
        ((panel, settings),) = captures
        assert panel == source_window.viewport.panel
        assert settings.attributes.get("drawStyle") == (1 if style else None)

    # 自動調整では線幅や画角を変えても、同じ向きなら再撮影しない
    captures.clear()
    scalar("body.drawWidth", 57)
    scalar("|persp.translateX", 10.0)
    scalar("|persp|perspShape.focalLength", 50)
    source_window.resize(source_window.width() + 100, source_window.height())
    _settle()
    assert not captures
    scalar("body.rootSize", 0.8)
    _enter(source_window, "")
    _settle()
    assert not captures


def test_preview_failure_and_recovery(
    source_window: CtrlShpIconEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """撮影失敗時は古い見本だけを消し、再撮影で画像を復元する。"""
    from bd_util.maya import ctrl_shp

    def fail(panel: str, settings: IconCaptureSettings) -> qt.QImage:
        """表示領域不足を再現する。"""
        raise RuntimeError("撮影領域が不足しています。")

    _enter(source_window, "hand")
    source_window.refresh_preview()
    preview = source_window.preview
    assert all(not label.pixmap().isNull() for label in preview.sample)
    with monkeypatch.context() as patch:
        patch.setattr(ctrl_shp.icon_capture, "capture_preview", fail)
        source_window.refresh_preview()
    assert "撮影領域" in preview.message.text()
    assert all(label.pixmap().isNull() for label in preview.sample)
    assert all(not label.pixmap().isNull() for label in preview.current)
    source_window.refresh_preview()
    assert "撮影領域" not in preview.message.text()
    assert all(not label.pixmap().isNull() for label in preview.sample)

    # 未指定に戻した後は両方の画像を残さない
    _enter(source_window, "")
    assert not source_window.source_type_label.text()
    assert not source_window.preview.copy_button.isEnabled()
    assert all(label.pixmap().isNull() for label in preview.current)
    assert all(label.pixmap().isNull() for label in preview.sample)


def test_drop_parent_uses_nearest_body(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """選択とは異なる親をドロップし、先の枝の深い本体より浅い本体を選ぶ。"""
    _enter(source_window, "ring")
    assert source_window.capture_settings().shape_type == "Circle"
    cmds.select("hand", replace=True)
    picker = source_window.source_picker
    data = qt.QtCore.QMimeData()
    data.setText("|rig")
    action = qt.Qt.DropAction.CopyAction
    button = qt.Qt.MouseButton.MiddleButton
    modifier = qt.Qt.KeyboardModifier.NoModifier
    enter = qt.QtGui.QDragEnterEvent(
        qt.QPoint(2, 2), action, data, button, modifier
    )
    qt.QApplication.sendEvent(picker, enter)
    assert enter.isAccepted() and picker.node_name == "ring"
    drop = qt.QtGui.QDropEvent(
        qt.QtCore.QPointF(2, 2), action, data, button, modifier
    )
    qt.QApplication.sendEvent(picker, drop)
    assert drop.isAccepted() and picker.node_name == "body"
    assert cmds.ls(selection=True) == ["hand"]


def test_invalid_source_preserves_previous_until_cleared(
    source_window: CtrlShpIconEditorWindow, warnings: list[str]
) -> None:
    """無効な指定には1回ずつ案内を出し、空入力のときだけ対象を解除する。"""
    _enter(source_window, "hand")
    original = source_window.source
    assert original is not None
    for name in ("box", "driver", "notFound"):
        _enter(source_window, name)
        assert source_window.source == original
        assert source_window.source_picker.line_edit.text() == "ring"
        assert source_window.source_type_label.text() == "bdCtrlShp_Circle"
    _enter(source_window, "")
    assert len(warnings) == 3 and all("bdCtrlShp" in m for m in warnings)
    assert source_window.source is None
    with pytest.raises(ValueError):
        source_window.capture_settings()


def test_source_follows_body_through_undo(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """指定後の改名と削除を追跡し、Undoで同じ実体の設定を再び取得する。"""
    _enter(source_window, "arm")
    original = source_window.source
    assert original is not None
    cmds.rename("body", "renamed")
    qt.QApplication.processEvents()
    assert source_window.source_picker.node_name == "renamed"
    cmds.delete("renamed")
    qt.QApplication.processEvents()
    assert source_window.source is None
    assert not source_window.source_type_label.text()
    assert not source_window.preview.copy_button.isEnabled()
    with pytest.raises(ValueError):
        source_window.capture_settings()
    cmds.undo()
    qt.QApplication.processEvents()
    assert source_window.source == original
    assert source_window.source_type_label.text() == "bdCtrlShp_DeformableCube"
    assert source_window.preview.copy_button.isEnabled()
    assert source_window.capture_settings().shape_type == "Cube"
