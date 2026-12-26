# coding: utf-8
"""専用の Maya 本体で形状タイプのホイール操作と Undo／Redo の表示を照合する。

空の新規シーンで Editor を閉じ、選択ツールと原点を映す VP2 を使用する。
グリッド、HUD、選択ハイライトを OFF にし、選択を解除してから
`runpy.run_path(path)["run"]("modelPanel4")` を実行する。Undo 履歴を使用するため
作業中の Maya では実行しない。終了までパネルや Editor を操作しない。
"""

from __future__ import annotations

import ctypes
import hashlib
from collections.abc import Callable, Generator
from typing import cast

from maya import cmds
from maya.api import OpenMaya as om
from maya.api import OpenMayaUI as omui

from bd_tools import bd_ctrl_shp_editor as tool
from bd_util.maya import ctrl_shp
from bd_util.ui import qt

__all__ = ["probe", "run"]


def _check_scene(panel: str) -> None:
    """既存シーンや編集中のウィンドウに対する操作を防ぐ。"""
    cameras = {"|persp", "|top", "|front", "|side"}
    if (
        cmds.about(batch=True)
        or cmds.file(query=True, sceneName=True)
        or set(cmds.ls(assemblies=True, long=True)) - cameras
        or cmds.ls(selection=True)
        or not cmds.undoInfo(query=True, state=True)
        or cmds.workspaceControl(tool.WORKSPACE_CONTROL_NAME, exists=True)
    ):
        raise RuntimeError(
            "Undo が有効な専用の空の新規シーンで Editor を閉じてください。"
        )
    if (
        cmds.modelEditor(panel, query=True, rendererName=True) != "vp2Renderer"
        or cmds.modelEditor(panel, query=True, grid=True)
        or cmds.modelEditor(panel, query=True, headsUpDisplay=True)
        or cmds.modelEditor(panel, query=True, selectionHiliteDisplay=True)
    ):
        raise RuntimeError(
            "VP2 のグリッド、HUD、選択ハイライトを OFF にしてください。"
        )


def _image(panel: str) -> bytes:
    """描画済みの RGBA 画像から比較用のダイジェストを作る。"""
    view = omui.M3dView.getM3dViewFromModelPanel(panel)
    image = om.MImage()
    view.readColorBuffer(image, True)
    width, height = image.getSize()
    if not width or not height or not image.pixels():
        raise RuntimeError(f"{panel} の画像を取得できません。")
    data = ctypes.string_at(image.pixels(), width * height * 4)
    return hashlib.sha256(data).digest()


def probe(
    panel: str, *, immediate: bool = False
) -> Generator[int, None, dict[str, int]]:
    """実際の形状選択欄を連続操作し、全形状の復帰を調べる。

    Args:
        panel: 表示中のモデルパネル名。
        immediate: 連続置換の終点を描画する前に最初の Undo を実行する。

    Yields:
        Maya に制御を戻して描画や UI の更新を待つミリ秒数。

    Returns:
        基準画像数、連続置換中の描画回数、Undo と Redo の一致件数、
        削除直後の Undo の一致件数。
    """
    _check_scene(panel)
    names = ctrl_shp.editable_shape_names()
    frames = 0

    def rendered(*_: object) -> None:
        """対象ビューの描画完了通知を数える。"""
        nonlocal frames
        frames += 1

    def capture() -> Generator[int, None, bytes]:
        """置換前の同期更新を除き、操作後のフレームを待つ。"""
        before = frames
        yield 220
        for _ in range(100):
            if frames > before:
                return _image(panel)
            yield 50
        raise RuntimeError(f"{panel} の描画が完了しませんでした。")

    window = tool.show()
    parent = cmds.createNode(
        "transform", name="bdWheelProbe#", skipSelect=True
    )
    parent_id = cmds.ls(parent, uuid=True)
    combo = window.shape_combo

    def wheel(delta: int) -> None:
        """形状タイプにホイール1ノッチ分の入力を送る。"""
        point = combo.rect().center()
        event = qt.QtGui.QWheelEvent(
            qt.QPointF(point),
            qt.QPointF(combo.mapToGlobal(point)),
            qt.QPoint(),
            qt.QPoint(0, delta),
            qt.Qt.MouseButton.NoButton,
            qt.Qt.KeyboardModifier.NoModifier,
            qt.Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        qt.QApplication.sendEvent(combo, event)
        if not event.isAccepted():
            raise AssertionError("ホイール入力が受理されませんでした。")

    def verify(index: int) -> str:
        """選択・子の数・型・UI を照合し、その段階の UUID を取得する。"""
        name = names[index]
        expected = ctrl_shp.shape_definition(name).deformable_node_type
        shapes = cmds.listRelatives(parent, shapes=True, fullPath=True) or []
        if (
            cmds.ls(selection=True) != [parent]
            or len(shapes) != 1
            or cmds.nodeType(shapes[0]) != expected
            or combo.currentText() != name
        ):
            raise AssertionError(f"{name} の選択・型・UI が一致しません。")
        return cmds.ls(shapes[0], uuid=True)[0]

    callback = omui.MUiMessage.add3dViewPostRenderMsgCallback(panel, rendered)
    try:
        # 画面配置を安定させ、空の親を基準に表示抜けも検出する
        yield 800
        background = _image(panel)
        ctrl_shp.set_shape(parent, shape_type=names[0], deformable=True)
        cmds.select(parent, replace=True)
        window.editor.add_controllers(parent)
        window.refresh()
        combo.set_wheel_editing_without_focus(True)
        reference: list[bytes] = []
        for index, name in enumerate(names):
            if index:
                wheel(-120)
            image = yield from capture()
            verify(index)
            if image == background:
                raise AssertionError(f"{name} の基準画像が背景と同じです。")
            reference.append(image)

        # 先頭に戻す操作の終点も、固定時間だけで次へ進めない
        for _ in names[1:]:
            wheel(120)
        if (yield from capture()) != reference[0]:
            raise AssertionError(f"先頭の {names[0]} に戻れませんでした。")

        # 同一の呼び出しで連続置換し、途中に試験側から描画を挟まない
        ids = [verify(0)]
        start = frames
        for index in range(1, len(names)):
            wheel(-120)
            ids.append(verify(index))
        result = {"references": len(names), "burst_frames": frames - start}
        if not immediate and (yield from capture()) != reference[-1]:
            raise AssertionError(f"連続置換後の {names[-1]} が異なります。")

        # 履歴1段ごとに元の実体と単独表示の画像が両方戻ることを調べる
        for label, action, indices in (
            ("undo", cmds.undo, range(len(names) - 2, -1, -1)),
            ("redo", cmds.redo, range(1, len(names))),
        ):
            for index in indices:
                action()
                actual = yield from capture()
                step = f"{label} {names[index]}"
                if verify(index) != ids[index]:
                    raise AssertionError(f"{step} の UUID 不一致")
                if actual != reference[index]:
                    raise AssertionError(f"{step} の画像不一致")
            result[label] = len(indices)

        # 表示済みの本体を削除し、削除が描画に反映される前に戻す
        window.editor.set_shape(parent, shape_type=None)
        if cmds.listRelatives(parent, shapes=True):
            raise AssertionError("None で本体が削除されていません。")
        cmds.undo()
        if (yield from capture()) != reference[-1] or verify(-1) != ids[-1]:
            raise AssertionError("削除直後の Undo で本体が復帰しません。")
        result["delete_undo"] = 1
        return result
    finally:
        om.MMessage.removeCallback(callback)
        tool.dispose()
        if cmds.ls(parent, uuid=True) == parent_id:
            cmds.delete(parent)


def run(panel: str, *, immediate: bool = False) -> None:
    """スクリプトエディタから検証を開始し、完了時に件数を表示する。"""
    steps = probe(panel, immediate=immediate)
    single_shot = cast(
        Callable[[int, Callable[[], None]], None],
        getattr(qt.QTimer, "singleShot"),
    )

    def advance() -> None:
        """通知を処理できるように次の段階をタイマーに渡す。"""
        try:
            delay = next(steps)
        except StopIteration as done:
            print(done.value)
        else:
            single_shot(delay, advance)

    advance()
