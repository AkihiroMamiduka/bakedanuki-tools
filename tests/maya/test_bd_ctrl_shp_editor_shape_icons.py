# coding: utf-8
"""形状一覧と形状タイプの操作が本体の状態と一致することを確認する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.ui import STANDARD_ATTRIBUTE_EDITOR_WIDTH, qt


def _events() -> None:
    """Maya の変更通知とレイアウトの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@contextmanager
def _open_window() -> Generator[CtrlShpEditorWindow, None, None]:
    """表示時に個人設定を復元し、閉じるときに保存して監視を終了する。"""
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        widget.editor.add_controllers("arm", "hand")
        widget.refresh()
        _events()
        yield widget
    finally:
        if not widget.is_disposed:
            widget.dock_closed.emit()
        widget.deleteLater()
        _events()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """未選択の親を2つ登録し、テストの前後でシーンを初期化する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.createNode("transform", name="arm", skipSelect=True)
        cmds.createNode("joint", name="hand", skipSelect=True)
        with _open_window() as widget:
            yield widget
    finally:
        scene(new=True, force=True)


def _check(window: CtrlShpEditorWindow, label: str) -> None:
    """両方の選択表示と、各候補を確定できるかどうかを照合する。"""
    _events()
    combo = window.shape_combo
    assert (combo.currentText() or combo.placeholderText()) == label
    for index, (name, button) in enumerate(
        window.shape_icons.buttons.items(), start=1
    ):
        assert combo.itemText(index) == name
        assert button.isChecked() == (label == name), name
        assert button.isEnabled() == combo.is_selectable(index), name


def test_icon_grid_and_both_shape_versions(
    window: CtrlShpEditorWindow,
) -> None:
    """未選択から作成し、通常版と変形版を維持して全形状を確定する。"""
    group = window.shape_icons
    buttons = group.buttons
    assert group.is_expanded() and not group.isVisible()

    # カテゴリ順の32形状だけを並べ、削除用のNoneは形状タイプの先頭だけに置く
    names = ctrl_shp.editable_shape_names()
    combo = window.shape_combo
    assert len(names) == 32 and names[0] == "Line" and names[-1] == "Gear"
    assert tuple(buttons) == names
    assert tuple(combo.shape_at(i) for i in range(combo.count())) == (
        None,
        *names,
    )
    _check(window, "")
    assert not any(button.isEnabled() for button in buttons.values())

    # 属性欄を表示しても全ボタンが8列4行で収まる
    cmds.select("arm", "hand", replace=True)
    _check(window, "None")
    assert group.isVisible()
    buttons["Cube"].click()
    window.editor.set_deformable("hand", deformable=True)
    _check(window, "Cube")
    assert window.tabs.width() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
    positions: list[tuple[int, int]] = []
    for name, button in buttons.items():
        assert button.isVisible() and name in button.toolTip()
        assert button.iconSize() == qt.QSize(32, 32)
        assert button.focusPolicy() == qt.Qt.FocusPolicy.ClickFocus
        assert not button.icon().isNull()
        assert group.content_widget.rect().contains(button.geometry())
        positions.append((button.y(), button.x()))
    assert len({x for _, x in positions}) == 8
    assert len({y for y, _ in positions}) == 4
    assert positions == sorted(set(positions))

    # 選択済みのアイコンをもう一度押しても選択が外れず履歴も増えない
    cmds.flushUndo()
    buttons["Cube"].click()
    _check(window, "Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 全形状を一覧の画像と照合し、変形版だけ右下に印が付くことを確かめる
    for name, button in buttons.items():
        button.click()
        _check(window, name)
        ordinary = button.icon().pixmap(16, 16).toImage()
        assert not ordinary.isNull()
        for i, prefix in enumerate(("", "Deformable")):
            label = prefix + name
            row = window.controller_tree.topLevelItem(i)
            assert row.toolTip(0).splitlines()[1] == label
            body = ("armBDMainShape", "handBDMainShape")[i]
            assert cmds.nodeType(body) == "bdCtrlShp_" + label
            image = row.icon(0).pixmap(32, 16).toImage()
            assert image.size() == qt.QSize(32, 16)
            if i == 0:
                assert image.copy(0, 0, 16, 16) == ordinary, label
            else:
                assert image.copy(0, 0, 16, 8) == ordinary.copy(0, 0, 16, 8)
                assert image.copy(0, 0, 8, 16) == ordinary.copy(0, 0, 8, 16)
                assert image.copy(8, 8, 8, 8) != ordinary.copy(8, 8, 8, 8)


def test_refresh_icon_preserves_filtered_tree_and_category(
    window: CtrlShpEditorWindow,
) -> None:
    """選択中の通常版と検索対象外の変形版だけを更新し、印と色見本を保つ。"""
    editor = window.editor
    editor.set_shape("arm", shape_type="Cube")
    editor.set_shape("hand", shape_type="Cube", deformable=True)
    # standaloneではインデックスの色を取得できないため、RGBを直接設定する
    editor.set_values(
        "hand",
        values={
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColorB": 1.0,
        },
    )
    cmds.createNode("transform", name="armGuide", skipSelect=True)
    editor.add_controllers("armGuide", parent=editor.create_group("Guide"))
    editor.set_shape("armGuide", shape_type="Circle")
    cmds.select("arm", replace=True)
    window.refresh()
    _check(window, "Cube")

    # カテゴリ表示で通常版を選び、別形状の枝は閉じておく
    group = window.shape_icons
    group.category_action.trigger()
    window.search_edit.setText("arm")
    _events()
    tree = window.controller_tree
    arm, hand, folder = (tree.topLevelItem(i) for i in range(3))
    folder.setExpanded(False)
    assert hand.isHidden() and not folder.isHidden()
    before = hand.icon(0).pixmap(32, 16).toImage()
    assert before.pixelColor(25, 8).alpha()
    tooltip = hand.toolTip(0)
    other = folder.child(0).icon(0).cacheKey()
    buttons = group.buttons
    keys = {name: button.icon().cacheKey() for name, button in buttons.items()}
    cmds.flushUndo()

    # ファイルを変更せず、配布画像とは異なる単色の画像を渡す
    image = qt.QImage(64, 64, qt.QImage.Format.Format_RGBA8888)
    color = qt.QColor("#347eba")
    image.fill(color)
    window.refresh_icon("Cube", image)
    _check(window, "Cube")
    assert group.category_action.isChecked() and group.is_expanded()
    cube = buttons["Cube"]
    assert group.categories.current_index() == 2 and cube.isVisible()
    updated = cube.icon().pixmap(32, 32).toImage()
    assert updated.pixelColor(0, 0) == color
    changed = [
        name
        for name, button in buttons.items()
        if button.icon().cacheKey() != keys[name]
    ]
    assert changed == ["Cube"]
    assert window.search_edit.text() == "arm" and hand.isHidden()
    assert arm.isSelected() and tree.selection() == ("arm",)
    assert cmds.ls(selection=True) == ["arm"]
    assert not folder.isExpanded()
    assert folder.child(0).icon(0).cacheKey() == other
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 検索を解除しても変形版には右下の印と元の色見本が残る
    window.search_edit.clear()
    group.list_action.trigger()
    _events()
    assert not hand.isHidden() and hand.toolTip(0) == tooltip
    ordinary = arm.icon(0).pixmap(32, 16).toImage()
    marked = hand.icon(0).pixmap(32, 16).toImage()
    assert ordinary.pixelColor(0, 0) == marked.pixelColor(0, 0) == color
    assert ordinary.pixelColor(12, 12) == color
    assert marked.pixelColor(12, 12) == before.pixelColor(12, 12) != color
    assert marked.copy(18, 1, 14, 14) == before.copy(18, 1, 14, 14)
    assert cube.icon().pixmap(32, 32).toImage() == updated

    # 更新後に別の行でCircleを使っても既存の画像を共有する
    editor.set_shape("arm", shape_type="Circle")
    _check(window, "Circle")
    assert arm.icon(0).cacheKey() == other


def test_refresh_icon_before_first_row(window: CtrlShpEditorWindow) -> None:
    """一覧が非表示で対象行がなくても、後から登録する両版に新画像を使う。"""
    group = window.shape_icons
    assert not group.isVisible()
    image = qt.QImage(64, 64, qt.QImage.Format.Format_RGBA8888)
    color = qt.QColor("#d73961")
    image.fill(color)
    window.refresh_icon("Circle", image)
    assert not group.isVisible()

    # 更新時にツリーのキャッシュになかった形状を、通常版と変形版で追加する
    editor = window.editor
    for name in ("left", "right"):
        cmds.createNode("transform", name=name, skipSelect=True)
    editor.add_controllers("left", "right")
    editor.set_shape("left", shape_type="Circle")
    editor.set_shape("right", shape_type="Circle", deformable=True)
    cmds.select("left", "right", replace=True)
    window.refresh()
    _check(window, "Circle")
    assert group.isVisible() and group.list_action.isChecked()
    button = group.buttons["Circle"]
    assert button.icon().pixmap(32, 32).toImage().pixelColor(0, 0) == color
    for index in (2, 3):
        row = window.controller_tree.topLevelItem(index)
        icon = row.icon(0).pixmap(32, 16).toImage()
        assert icon.pixelColor(0, 0) == color
        assert (icon.pixelColor(12, 12) != color) == (index == 3)


def test_only_shape_type_stays_fixed_when_scrolling(
    window: CtrlShpEditorWindow,
) -> None:
    """低い画面でも一覧と属性を一緒に送り、形状の変更後も表示位置を保つ。"""
    window.resize(640, 238)
    cmds.select("arm", replace=True)
    _check(window, "None")
    combo = window.shape_combo
    group = window.shape_icons
    panel = window.shape_attributes
    view = panel.viewport()
    bar = panel.verticalScrollBar()
    fixed = combo.mapTo(window, qt.QPoint())
    assert panel.isAncestorOf(group) and not panel.isAncestorOf(combo)
    assert bar.maximum() > 0 and panel.horizontalScrollBar().maximum() == 0

    # 本体がなくても最終行のアイコンまで送り、その位置で作成できる
    position = bar.maximum()
    bar.setValue(position)
    gear = group.buttons["Gear"]
    assert view.rect().contains(gear.mapTo(view, gear.rect().center()))
    gear.click()
    _check(window, "Gear")
    assert bar.value() == position
    assert panel.horizontalScrollBar().maximum() == 0

    # 一覧の見出しを含めて上へ送り、Axisが先頭に来ても形状タイプは動かない
    bar.setValue(0)
    axis = panel.groups["Axis"]
    top = group.mapTo(view, qt.QPoint()).y()
    shift = axis.mapTo(view, qt.QPoint()).y()
    assert shift >= top + group.height()
    bar.setValue(shift)
    assert group.mapTo(view, qt.QPoint()).y() == top - shift
    assert axis.mapTo(view, qt.QPoint()).y() == 0
    assert combo.mapTo(window, qt.QPoint()) == fixed

    # 属性がなくなると一覧の末尾まで戻り、固定の選択欄と一覧は引き続き使える
    combo.setCurrentIndex(0)
    combo.activated.emit(0)
    _check(window, "None")
    assert bar.value() == bar.maximum() == position
    assert combo.mapTo(window, qt.QPoint()) == fixed
    assert group.isVisible() and not axis.isVisible()


def test_group_actions_keep_shape_icons_independent(
    window: CtrlShpEditorWindow,
) -> None:
    """同じ領域でも一覧と属性グループの一括開閉を互いに分離する。"""
    cmds.select("arm", replace=True)
    _check(window, "None")
    group = window.shape_icons
    group.buttons["Cube"].click()
    _check(window, "Cube")
    axis = window.shape_attributes.groups["Axis"]
    axis.collapse_all()
    assert group.is_expanded() and not axis.is_expanded()
    group.set_expanded(False)
    axis.expand_all()
    assert not group.is_expanded() and axis.is_expanded()


def test_category_grid_reuses_icons_and_keeps_cell_positions(
    window: CtrlShpEditorWindow,
) -> None:
    """カテゴリを順に開き、一覧と同じ大きさのまま各形状を左詰めにする。"""
    cmds.select("arm", replace=True)
    _check(window, "None")
    group = window.shape_icons
    categories = group.categories
    assert group.list_action.isChecked() and not categories.isVisible()
    buttons = group.buttons.copy()
    cells = [button.geometry() for button in list(buttons.values())[:8]]
    cmds.flushUndo()
    group.category_action.trigger()
    _check(window, "None")
    # スクロール領域へ新しいグリッドの高さが伝わるまで処理する
    _events()
    assert not group.list_action.isChecked() and categories.isVisible()
    assert categories.current_index() == 0
    labels = [categories.button(i).text() for i in range(8)]
    assert labels == [
        "1D",
        "2D",
        "3D",
        "円弧",
        "矢印2D",
        "矢印3D",
        "軸カラー",
        "その他",
    ]
    positions = [categories.button(i).geometry() for i in range(8)]
    assert len({rect.x() for rect in positions}) == 4
    assert len({rect.y() for rect in positions}) == 2
    height = group.height()
    for index, category in enumerate(ctrl_shp.shape_categories()):
        categories.button(index).click()
        _check(window, "None")
        assert categories.current_index() == index
        assert group.height() == height
        assert [categories.button(i).geometry() for i in range(8)] == positions
        visible = tuple(k for k, b in buttons.items() if b.isVisible())
        assert visible == category.shape_names
        for column, name in enumerate(category.shape_names):
            assert buttons[name].geometry() == cells[column]

    # 表示形式やカテゴリを変えただけではシーンと履歴に影響しない
    group.list_action.trigger()
    _check(window, "None")
    assert group.buttons == buttons and not categories.isVisible()
    assert all(button.isVisible() for button in buttons.values())
    assert ctrl_shp.main_shape("arm") is None
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_categories_follow_shape_and_targets_but_keep_manual_browsing(
    window: CtrlShpEditorWindow,
) -> None:
    """手動の閲覧は維持し、形状確定、選択変更、履歴操作ではカテゴリを同期する。"""
    window.editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.select("arm", replace=True)
    _check(window, "Cube")
    group = window.shape_icons
    combo = window.shape_combo
    categories = group.categories
    group.category_action.trigger()
    _events()
    assert categories.current_index() == 2
    cmds.flushUndo()
    categories.button(1).click()
    window.refresh()
    _check(window, "Cube")
    assert group.buttons["Circle"].isVisible()
    assert not group.buttons["Cube"].isVisible()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 同じ形状を選び直すときも表示中のカテゴリに左右されない
    combo.activated.emit(combo.currentIndex())
    _check(window, "Cube")
    assert categories.current_index() == 2
    categories.button(7).click()
    cmds.select("hand", replace=True)
    _check(window, "Cube")
    assert categories.current_index() == 2
    categories.button(1).click()
    group.buttons["Circle"].click()
    _check(window, "Circle")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    row = window.controller_tree.topLevelItem(1)
    assert row.toolTip(0).splitlines()[:2] == ["hand", "Circle"]
    cmds.undo()
    _check(window, "Cube")
    assert categories.current_index() == 2
    cmds.redo()
    _check(window, "Circle")
    assert categories.current_index() == 1

    # 混在と削除では選択表示だけを外し、閉じた一覧も確定時に追従する
    categories.button(5).click()
    cmds.select("arm", "hand", replace=True)
    _check(window, "Mixed")
    assert categories.current_index() == 5
    combo.setCurrentIndex(0)
    combo.activated.emit(0)
    _check(window, "None")
    assert categories.current_index() == 5
    group.set_expanded(False)
    combo.setCurrentIndex(combo.findText("Gear"))
    combo.activated.emit(combo.currentIndex())
    _check(window, "Gear")
    assert not group.is_expanded() and categories.current_index() == 7
    group.set_expanded(True)
    assert group.buttons["Gear"].isVisible()


def test_shape_display_menu_and_preference(
    window: CtrlShpEditorWindow,
) -> None:
    """見出し、アイコン、余白、カテゴリで表示を切り替え、再起動後も復元する。"""
    cmds.select("arm", replace=True)
    _check(window, "None")
    group = window.shape_icons
    header = next(
        b
        for b in group.children()
        if isinstance(b, qt.QToolButton)
        and b.defaultAction() is group.toggle_action
    )
    for widget, action in (
        (header, group.category_action),
        (group.buttons["Line"], group.list_action),
        (group.content_widget, group.category_action),
        (group.categories.button(1), group.list_action),
        (header, group.category_action),
    ):
        point = qt.QPoint(1, 1)
        event = qt.QtGui.QContextMenuEvent(
            qt.QtGui.QContextMenuEvent.Reason.Mouse,
            point,
            widget.mapToGlobal(point),
        )
        qt.QApplication.sendEvent(widget, event)
        _events()
        menu = qt.QApplication.activePopupWidget()
        assert isinstance(menu, qt.QMenu)
        assert [a.text() for a in menu.actions()[-6:]] == [
            "表示形式",
            "一覧表示",
            "カテゴリ表示",
            "選択項目のハイライト",
            "アクティブビュー",
            "全てのビュー",
        ]
        assert action in menu.actions() and not action.isChecked()
        action.trigger()
        menu.close()
        _events()
        assert not qt.isValid(menu) and action.isChecked()
        assert (
            group.list_action.isChecked() != group.category_action.isChecked()
        )

    group.set_expanded(False)
    window.dock_closed.emit()
    with _open_window() as reopened:
        restored = reopened.shape_icons
        assert restored.category_action.isChecked()
        assert not restored.list_action.isChecked()
        assert not restored.is_expanded()
        restored.set_expanded(True)
        _check(reopened, "None")
        assert restored.categories.isVisible()


def test_icons_follow_external_selection_and_protection(
    window: CtrlShpEditorWindow,
) -> None:
    """部分置換の結果と履歴を反映し、変更禁止のボタンからは適用しない。"""
    buttons = window.shape_icons.buttons
    window.editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.select("arm", "hand", replace=True)
    _check(window, "Cube")
    cmds.addAttr("armBDMainShape", longName="keep", attributeType="bool")
    _events()
    cmds.flushUndo()
    buttons["Circle"].click()
    _check(window, "Mixed")
    assert cmds.objExists("armBDMainShape.keep")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    assert not buttons["Circle"].isEnabled() and buttons["Gear"].isEnabled()
    cmds.undo()
    _check(window, "Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _check(window, "Mixed")

    # 選択通知の処理前に押しても、選択から外れた親には適用しない
    cmds.select("arm", replace=True)
    buttons["Gear"].click()
    _check(window, "Cube")
    assert not any(b.isEnabled() for b in buttons.values())
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    cmds.select("hand", replace=True)
    _check(window, "Circle")
    cmds.delete("handBDMainShape")
    _check(window, "None")


@pytest.mark.parametrize("tab", (3, 4), ids=("deform", "focus"))
def test_hidden_shape_choices_follow_selection_and_protection(
    window: CtrlShpEditorWindow, tab: int
) -> None:
    """変形・フォーカスの表示中も選択と保護理由を追い、形状に戻って照合する。"""
    editor = window.editor
    editor.set_shape("arm", shape_type="Cube")
    editor.set_shape("hand", shape_type="Circle", deformable=True)
    editor.set_focus("arm", "hand", enabled=True)
    cmds.select("hand", replace=True)
    _check(window, "Circle")
    window.tabs.setCurrentIndex(tab)
    combo = window.shape_combo

    # 代表を変えずにarmを加え、ロックされた本体を残せる候補だけを許可する
    cmds.lockNode("armBDMainShape", lock=True)
    try:
        cmds.select("arm", "hand", replace=True)
        _check(window, "Mixed")
        assert window.tabs.currentIndex() == tab and not combo.isVisible()
        assert [
            combo.itemText(i)
            for i in range(combo.count())
            if combo.is_selectable(i)
        ] == ["Cube"]
        assert "ロック" in combo.toolTip()
    finally:
        cmds.lockNode("armBDMainShape", lock=False)

    # 追加属性ならarmだけを除外し、handの削除と別形状への置換を許可する
    cmds.addAttr("armBDMainShape", longName="keep", attributeType="bool")
    _check(window, "Mixed")
    assert window.tabs.currentIndex() == tab and not combo.isVisible()
    assert combo.is_selectable(0)
    assert combo.is_selectable(combo.findText("Gear"))
    assert not combo.is_selectable(combo.findText("Circle"))
    assert "keep" in combo.toolTip() and "ロック" not in combo.toolTip()

    window.tabs.setCurrentIndex(0)
    _check(window, "Mixed")
    assert combo.isVisible() and combo.is_selectable(0)
    assert not window.shape_icons.buttons["Circle"].isEnabled()
    assert window.shape_icons.buttons["Gear"].isEnabled()


def test_icons_follow_combo_when_collapsed(
    window: CtrlShpEditorWindow,
) -> None:
    """一覧を閉じたまま変更し、再展開時に実際の形状を示す。"""
    cmds.select("arm", replace=True)
    _check(window, "None")
    combo = window.shape_combo
    group = window.shape_icons
    for label in ("Triangle", "None"):
        group.set_expanded(False)
        index = combo.findText(label)
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        _events()
        assert not group.is_expanded() and not group.content_widget.isVisible()
        group.set_expanded(True)
        _check(window, label)

    group.set_expanded(False)
    window.dock_closed.emit()
    with _open_window() as reopened:
        assert not reopened.shape_icons.is_expanded()
        assert not reopened.shape_icons.content_widget.isVisible()
