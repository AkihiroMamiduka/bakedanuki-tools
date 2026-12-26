# coding: utf-8
"""専用のMaya本体とstandaloneで応答時間や処理の内訳を測る。"""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build" / "stage49"
OUTPUT_KEY = "BD_STAGE4_MEASURE_DIR"
COUNTS = (1, 100, 1000)
SMALL = 10
RESPONSES = ("continuous", "pause", "step")
OUTLINER_MODES = (
    "outliner",
    "outliner-cycle",
    "outliner-batch",
    "outliner-state",
)


def _revision(root: Path) -> str:
    """利用するパッケージの版を記録し、展開した過去版に親のGit情報を付けない。"""
    if not (root / ".git").exists():
        return f"archive ({root})"
    git = ["git", "-C", str(root)]
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True)
    # ドキュメントと計測スクリプトだけの編集はパッケージの変更に含めない
    changed = subprocess.check_output(
        [
            *git,
            "status",
            "--porcelain",
            "--",
            "bakedanuki/modules",
            "bakedanuki/*/python/**",
            "bakedanuki/*/plug-ins/**",
        ]
    )
    return head.strip() + ("+dirty" if changed else "")


def _launch() -> int:
    """開発用のコードと専用設定を持つMayaを起動し、今回の結果だけを読む。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=("2025", "2026", "2027"))
    parser.add_argument("--tools", type=Path, default=ROOT)
    parser.add_argument(
        "--util", type=Path, default=ROOT.parent / "bakedanuki-util"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--stage6",
        nargs="?",
        const="icon",
        choices=("icon", "combo", "pair", *OUTLINER_MODES),
        help=(
            "形状一覧と連続置換を測る。icon／combo は1,001件で先に使う欄を指定し、"
            "pair は2件のみ。outliner は UFE 項目の表示を比較し、"
            "outliner-cycle は切り替えと復元、outliner-batch は一括・連続置換、"
            "outliner-state は表示と履歴への影響を調べる"
        ),
    )
    mode.add_argument(
        "--stage5",
        choices=(
            "reference",
            "full",
            "connections",
            "frame",
            "cube",
            "cube-detail",
            "replace",
            "replace-detail",
        ),
        help="通常版の選択と内訳、変形と一括置換、接続照会、Maya本体のFキーを検証する",
    )
    mode.add_argument(
        "--scene-idle",
        action="store_true",
        help="標準計測の前に新規シーンの遅延処理を済ませ、待ち時間を別に記録する",
    )
    mode.add_argument("--channel-only", action="store_true")
    mode.add_argument(
        "--ladder",
        choices=("before", "after", "response"),
        help="ラダー導入前後の比較、または連続・静止・段変更後の横移動を測る",
    )
    mode.add_argument(
        "--editor-binding",
        choices=("normal", "detail"),
        help="Cubeの代表を変更または固定し、選択時間と属性行の接続を測る",
    )
    mode.add_argument(
        "--editor-query",
        choices=("normal", "detail"),
        help="Cubeを2,000件登録し、追加・解除・入れ替え時の形状照会を測る",
    )
    mode.add_argument(
        "--editor-drag",
        choices=("normal", "detail"),
        help="1件選択時の左・中ドラッグを初回から15回ずつ測る",
    )
    parser.add_argument(
        "--drag-sequence",
        action="store_true",
        help="標準計測と同じ選択・入力・外部変更を先に行う",
    )
    parser.add_argument(
        "--drag-idle",
        action="store_true",
        help="ドラッグの前にMayaの遅延処理を進め、待ち時間を別に記録する",
    )
    mode.add_argument(
        "--channel-selection",
        choices=("maya", "channel"),
        help="1,000件選択だけをツール未起動またはbdChannelBox表示中に測る",
    )
    parser.add_argument(
        "--selection-detail",
        action="store_true",
        help="1,000件選択の通知と直後のイベント処理を区別して測る",
    )
    mode.add_argument(
        "--visibility",
        action="store_true",
        help="折りたたみ、Fin・Part・WideのON／OFFと描画方式による表示を計測する",
    )
    mode.add_argument(
        "--tabs",
        choices=("keep", "release"),
        help="同じ代表でタブを離れたときの監視の維持と解除を比較する",
    )
    parser.add_argument(
        "--standalone",
        action="store_true",
        help="mayapyとoffscreenのQtで各処理の時間と回数を記録する",
    )
    options = parser.parse_args()
    if options.stage6 in OUTLINER_MODES and options.standalone:
        parser.error("アウトライナの比較には Maya 本体が必要です")
    if options.stage5 == "frame" and options.standalone:
        parser.error("フォーカス範囲の検証にはMaya本体が必要です")
    if options.selection_detail and not options.channel_selection:
        parser.error("--selection-detail には --channel-selection が必要です")
    if not options.editor_drag and (
        options.drag_sequence or options.drag_idle
    ):
        parser.error("ドラッグの追加条件には --editor-drag が必要です")
    if options.drag_idle and options.standalone:
        parser.error("--drag-idle はMaya本体でのみ使用できます")
    if options.scene_idle and options.standalone:
        parser.error("--scene-idle はMaya本体でのみ使用できます")
    version = options.version
    runtime = "standalone" if options.standalone else "maya"
    binary = "mayapy.exe" if options.standalone else "maya.exe"
    maya = Path(f"C:/Program Files/Autodesk/Maya{version}/bin") / binary
    roots = (options.tools.resolve(), options.util.resolve())
    modules = [root / "bakedanuki/modules" for root in roots]
    packages = [
        root / "bakedanuki" / f"bakedanuki-{name}" / "python"
        for root, name in zip(roots, ("tools", "util"), strict=True)
    ]
    for path in (maya, *packages, *modules):
        if not path.exists():
            raise FileNotFoundError(path)

    # 起動中のMayaや通常のMaya.env、ユーザーごとの設定から分離する
    OUTPUT.mkdir(exist_ok=True, parents=True)
    output = Path(tempfile.mkdtemp(prefix=f"{runtime}{version}-", dir=OUTPUT))
    env = os.environ.copy()
    for key in ("QT_QPA_PLATFORM", "BAKEDANUKI_CONFIG_FILE", "PYTHONOPTIMIZE"):
        env.pop(key, None)
    for key, name in (
        ("MAYA_APP_DIR", "prefs"),
        ("MAYA_ENV_DIR", "env"),
        ("MAYA_PROJECT", "project"),
        ("MAYA_SCRIPT_PATH", "scripts"),
    ):
        (output / name).mkdir()
        env[key] = str(output / name)
    env.update(
        MAYA_SKIP_USERSETUP_PY="1",
        MAYA_DISABLE_ADP="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
        PYTHONPATH=os.pathsep.join(map(str, [*packages, ROOT / "scripts"])),
        MAYA_MODULE_PATH=os.pathsep.join(map(str, modules)),
        BAKEDANUKI_UTIL_ROOT=str(roots[1]),
    )
    env[OUTPUT_KEY] = str(output)
    settings = {
        "version": version,
        "runtime": runtime,
        "revisions": {
            "tools": _revision(roots[0]),
            "util": _revision(roots[1]),
        },
        "packages": list(map(str, packages)),
        "channel_only": options.channel_only,
        "scene_idle": options.scene_idle
        or bool(options.ladder and not options.standalone),
        "ladder": options.ladder,
        "editor_binding": options.editor_binding,
        "editor_query": options.editor_query,
        "editor_drag": options.editor_drag,
        "drag_sequence": options.drag_sequence,
        "drag_idle": options.drag_idle,
        "channel_selection": options.channel_selection,
        "selection_detail": options.selection_detail,
        "visibility": options.visibility,
        "tabs": options.tabs,
        "stage5": options.stage5,
        "stage6": options.stage6,
    }
    (output / "run.json").write_text(json.dumps(settings), encoding="utf-8")
    script = Path(__file__).resolve().as_posix()
    if options.standalone:
        env["QT_QPA_PLATFORM"] = "offscreen"
        args = [str(maya), "-B", script, "--worker"]
    else:
        startup = output / "startup.mel"
        call = (
            f"import runpy; runpy.run_path({script!r}, run_name='__stage4__')"
        )
        startup.write_text(f"python({json.dumps(call)});\n", encoding="utf-8")
        args = [
            str(maya),
            "-noAutoloadPlugins",
            "-proj",
            env["MAYA_PROJECT"],
            "-log",
            str(output / "maya.log"),
            "-script",
            str(startup),
        ]

    # 専用プロセスの結果が出た後は、通常終了の待ち時間を別に計る
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    path = output / "result.json"
    with (output / "process.log").open("wb") as log:
        process = subprocess.Popen(
            args,
            cwd=output,
            env=env,
            startupinfo=info,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        print(output, process.pid, flush=True)
        long_run = options.stage5 or options.stage6 in OUTLINER_MODES
        deadline = time.monotonic() + (900 if long_run else 300)
        while (
            process.poll() is None
            and not path.exists()
            and time.monotonic() < deadline
        ):
            time.sleep(1)
        try:
            code = process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=30)
            code = None
    result = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    )
    # 操作の成功とプロセス終了は別に保存する。終了待ちだけ失敗しても測定値は残す
    if not result:
        result = {"success": False, "error": "結果を保存する前に停止しました"}
    result["exit"] = code
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "exit": code,
                "success": result["success"],
                "error": result.get("error"),
                "result": str(path),
            }
        ),
        flush=True,
    )
    return 0 if result.get("success") and code == 0 else 1


def _flush() -> None:
    """操作後のMaya通知、Qtのタイマー、再描画と遅延削除を進める。"""
    from bd_util.ui import qt

    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _exercise(
    meter,
    nodes,
    spin,
    selected,
    attribute,
    *,
    panel=None,
    prepare_drag=False,
    channel=None,
    ladder=None,
):
    """同じ型への切替、件数別の選択、小数欄の連続入力と外部変更を比較する。"""
    from maya import cmds

    def check_selection(targets):
        """選択数と表示基準が新しい対象に切り替わったことを検証する。"""
        actual = tuple(name.rsplit("|", 1)[-1] for name in selected())
        assert actual == tuple(targets), (
            len(actual),
            actual[-1:],
            targets[-1:],
        )
        assert spin().value() == cmds.getAttr(attribute(targets[-1]))

    def alternate(name, first, second):
        """同数の2組を交互に選択し、代表が変わるときは表示の切替も検証する。"""
        cmds.setAttr(attribute(first[-1]), 0.25)
        cmds.setAttr(attribute(second[-1]), 0.75)
        _flush()
        for index in meter.trials:
            targets = (first, second)[index % 2]
            meter.step(name, lambda: cmds.select(targets, replace=True))
            check_selection(targets)
        return targets

    for count in COUNTS:
        active = alternate(
            f"select_{count}", nodes[:count], nodes[1 : count + 1]
        )
        for index in meter.trials:
            value = 1.25 + index * 0.25
            meter.step(f"input_{count}", lambda: spin().setValue(value))
            for node in (active[0], active[-1]):
                assert cmds.getAttr(attribute(node)) == value, (node, value)
            assert spin().value() == value
        for node in active:
            assert cmds.getAttr(attribute(node)) == value, (node, value)

        # 再選択やスクリプトからのUI更新を挟まずに、代表の最新値を読み取る
        for index in meter.trials:
            value = 10.5 + index
            meter.step(
                f"external_{count}",
                lambda: cmds.setAttr(attribute(active[-1]), value),
            )
            assert spin().value() == value, (spin().value(), value)

    if panel is None and channel is None:
        return

    from _stage4_drag import exercise_drags

    # 末尾の本体を固定し、先頭の1件だけを交互に入れ替える
    if panel is not None:
        alternate("same_2", [nodes[0], nodes[2]], [nodes[1], nodes[2]])
    if prepare_drag:
        return
    for count in COUNTS:
        targets = nodes[:count]
        cmds.select(targets, replace=True)
        _flush()
        check_selection(targets)

        def time_step(key, operation):
            """1ジェスチャー内の各区間を同じ件数の別指標に分ける。"""
            meter.step(f"{prefix}{key}_{count}", operation)

        # 試行ごとに先頭をずらし、同じ条件が常に最初になる偏りを避ける
        paths = RESPONSES if ladder == "response" else (None,)
        for trial in meter.trials:
            start = trial % len(paths)
            for path in paths[start:] + paths[:start]:
                prefix = f"{path}_" if path else ""
                exercise_drags(
                    panel if panel is not None else channel,
                    targets,
                    time_step,
                    _flush,
                    ladder=ladder != "before" if ladder else None,
                    response=path,
                )

    if panel is None:
        return
    # シーンと選択先は同じで、登録数による照合コストだけを切り分ける
    panel.editor.remove_controllers(*nodes[SMALL:])
    panel.refresh()
    _flush()
    assert len(panel.editor.entries()) == SMALL
    alternate("small_select_1", nodes[:1], nodes[1:2])


def _exercise_selection(meter, nodes, widget=None) -> None:
    """ツールの有無にかかわらず、同じ1,000件の選択変更だけを繰り返す。"""
    from maya import cmds

    groups = (nodes[:-1], nodes[1:])
    values = (0.25, 0.75)
    for group, value in zip(groups, values, strict=True):
        cmds.setAttr(group[-1] + ".translateX", value)
    _flush()

    for index in meter.trials:
        targets = groups[index % 2]
        meter.step("select_1000", lambda: cmds.select(targets, replace=True))

        # 計測区間の外でMayaの選択順と、対象を切り替えた後の表示を照合する
        assert cmds.ls(selection=True) == targets
        if widget is not None:
            names = widget.controller.node_names
            assert [n.rsplit("|", 1)[-1] for n in names] == targets
            assert _tx_spin(widget).value() == values[index % 2]


def _tx_spin(widget):
    """再利用または再生成されたX移動行から入力欄を取得する。"""
    row = next(
        r for r in widget.row_widgets if r.row.attribute.name == "translateX"
    )
    return row.editor.spin_box


def _run(settings, result, meter):
    """Mayaが起動を終えた後、専用のシーンで2つのツールを順に検証する。"""
    from maya import cmds
    from _stage4_profile import Recorder
    import bd_tools
    import bd_util
    from bd_tools import bd_channel_box

    standalone = settings["runtime"] == "standalone"
    if (
        bool(cmds.about(batch=True)) != standalone
        or cmds.about(version=True) != settings["version"]
    ):
        raise RuntimeError("Mayaのバージョンか実行環境が異なります")
    for module, root in zip(
        (bd_tools, bd_util), settings["packages"], strict=True
    ):
        assert (
            Path(module.__file__).resolve().is_relative_to(root)
        ), module.__file__
    result["version"] = settings["version"]
    result["packages"] = settings["packages"]
    if settings.get("stage5") == "frame":
        from _stage5_editor import exercise_frame

        exercise_frame(result, _flush)
        return

    conditions = result["conditions"] = {
        "scenario": "4-9-7-1" if settings["visibility"] else "4-9-1",
        "version": settings["version"],
        "api_version": cmds.about(apiVersion=True),
        "runtime": settings["runtime"],
        "channel_only": settings["channel_only"],
        "preferences": "fresh",
        "units": ["cm", "deg"],
        "nodes": 2000 if settings["editor_query"] else 1001,
        "selection": {"counts": COUNTS, "order": "sample[i:i+count], i=0,1"},
        "warmup": 2,
        "samples": meter.samples,
        "channel_attribute": "translateX",
    }
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", angle="deg")
    ladder = settings["ladder"]
    if ladder:
        from _stage4_drag import LADDER_DY, LADDER_PAUSE_MS

        result["ladder"] = ladder
        conditions.update(
            scenario="4-11-7",
            drag_origin="screen_center",
            drag_path={
                "left": [6, 16, 26],
                "middle": [150, 300],
                "dy": LADDER_DY,
                "pause_ms": LADDER_PAUSE_MS,
            },
        )
        if ladder == "response":
            conditions.update(
                scenario="4-12-9-1",
                response_order=RESPONSES,
                rotate_each_trial=True,
                split_drag=True,
            )
            conditions["drag_path"].update(
                left=[6, 16, 26, 36, 46],
                middle=[150, 300, 450, 600],
                pauses={"continuous": 0, "pause": 2, "step": 2},
            )
    if not standalone:
        from maya import utils

        # 新規シーンのHumanIKなどのscriptJobをドラッグのUndo検査へ持ち越さない
        utils.processIdleEvents()
        conditions["scene_idle"] = "processIdleEvents"
        if any(settings.get(k) for k in ("scene_idle", "stage5", "stage6")):
            from _stage4_drag import drain_idle_events

            # HumanIKなどの遅延コマンドが残る環境では準備時間を分けて比較する
            conditions["scene_idle"] = "empty_or_512_with_events"
            queue, idle_ms = drain_idle_events(_flush)
            result["scene_trace"] = {"idle_queue": queue, "idle_ms": idle_ms}
            if queue[-1]:
                raise RuntimeError("新規シーンの遅延処理が完了していません")
    # 同じ配置のCubeを大量に描く場合と、置換する2件だけの場合を分ける
    if settings.get("stage6") == "pair":
        conditions["nodes"] = 2
        conditions["selection"]["counts"] = (1,)
    nodes = [
        cmds.createNode("transform", name=f"sample{i:04d}", skipSelect=True)
        for i in range(conditions["nodes"])
    ]
    cmds.select(nodes[-1], replace=True)
    _flush()

    if settings.get("stage6") in OUTLINER_MODES:
        from _stage6_editor import exercise_outliner

        mode = settings["stage6"]
        scenario, warmup, samples = {
            "outliner": ("6-13", 2, 6),
            "outliner-cycle": ("6-13-1", 1, 4),
            "outliner-batch": ("6-13-2", 0, 3),
            "outliner-state": ("6-13-2", 0, 1),
        }[mode]
        conditions.pop("channel_attribute")
        conditions.update(
            scenario=scenario,
            mode=mode,
            selection=nodes[:2],
            warmup=warmup,
            samples=samples,
            installed=cmds.about(installedVersion=True),
        )
        measure = Recorder(_flush, samples, warmup=warmup, split_drag=True)
        records = result.setdefault(mode.replace("-", "_"), {})
        exercise_outliner(nodes, measure, _flush, mode=mode, records=records)
        if mode == "outliner":
            result["outliner"] = measure.report()
        return
    if settings.get("stage6"):
        conditions.pop("channel_attribute")
        conditions.update(
            scenario="6-13", mode=settings["stage6"], warmup=1, samples=3
        )
        _run_editor(settings, result, Recorder(_flush, 3, warmup=1), nodes)
        return
    if settings.get("stage5"):
        conditions.pop("channel_attribute")
        if settings["stage5"] in ("cube", "cube-detail"):
            # 初回を別に残し、内訳の計測時だけ選択通知の登録前から観測する
            detail = settings["stage5"] == "cube-detail"
            meter = Recorder(_flush, 15, split_selection=detail, warmup=0)
            conditions.update(
                scenario="5-16-3",
                mode=settings["stage5"],
                warmup=1,
                samples=meter.samples,
            )
            with meter.profile(editor=True) if detail else nullcontext():
                _run_editor(settings, result, meter, nodes)
            if detail:
                from _stage5_editor import measure_cube_checks

                # UIの計測を終えた同じシーンで、操作候補の判定だけを調べる
                checks = Recorder(lambda: None, meter.samples, warmup=0)
                measure_cube_checks(nodes[: max(COUNTS)], checks)
                result["cube_checks"] = checks.report()
            return
        if settings["stage5"] in ("replace", "replace-detail"):
            conditions.update(
                scenario="5-16-4",
                mode=settings["stage5"],
                selection={"counts": COUNTS, "order": "sample[:count]"},
                replacement_tab=3,
                warmup=1,
                samples=3,
            )
            _run_editor(settings, result, Recorder(_flush, 3, warmup=0), nodes)
            return
        scenario = "5-16-2" if settings["stage5"] == "connections" else "5-15"
        conditions.update(
            scenario=scenario, mode=settings["stage5"], warmup=1, samples=3
        )
        _run_editor(settings, result, Recorder(_flush, 3, warmup=1), nodes)
        return

    # 先行操作には標準計測の試行数を使い、ドラッグの集計に混ぜない
    editor_meter = meter
    if settings["editor_drag"]:
        conditions.update(
            scenario="4-10-7",
            warmup=0,
            drag_detail=settings["editor_drag"] == "detail",
            drag_idle=settings["drag_idle"],
            drag_sequence=settings["drag_sequence"],
            selection={"counts": [1], "order": "sample0000"},
        )
        if not settings["drag_sequence"]:
            conditions.pop("channel_attribute")
            _run_editor(settings, result, meter, nodes)
            return
        meter = Recorder(_flush, 7 if standalone else 5)
    if settings["editor_binding"] or settings["editor_query"]:
        # bdChannelBoxの操作や後片付けを挟まずに専用シーンを使う
        conditions.pop("channel_attribute")
        if settings["editor_query"]:
            conditions.update(
                scenario="4-10-5",
                query_detail=settings["editor_query"] == "detail",
            )
        else:
            conditions.update(
                scenario="4-10-3",
                binding_detail=settings["editor_binding"] == "detail",
            )
        _run_editor(settings, result, meter, nodes)
        return

    selection = settings["channel_selection"]
    if selection:
        result["channel_selection"] = selection
        conditions.update(
            scenario="4-10-1", selection_detail=settings["selection_detail"]
        )
        if settings["selection_detail"]:
            conditions["python_gc"] = "observe"
        conditions["selection"]["counts"] = [1000]
        if selection == "maya":
            _exercise_selection(meter, nodes)
            result["selection"] = meter.report()
            return

    def show_channel_window(show):
        """選択だけの比較ではウィンドウの初期化を計測から外す。"""
        if not selection:
            return meter.step("show", show)
        window = show()
        _flush()
        return window

    def visible(window):
        """起動に成功したウィンドウを測定対象とする。"""
        assert window.isVisible()

    if standalone:
        from bd_tools.bd_channel_box.widget import ChannelBoxWidget

        def show_channel():
            """workspaceControlのないmayapyでは中身のWidgetを直接表示する。"""
            channel = ChannelBoxWidget()
            channel.resize(380, 650)
            channel.show()
            return channel

        widget = show_channel_window(show_channel)
        visible(widget)
    else:
        window = show_channel_window(bd_channel_box.show)
        visible(window)
        widget = window.widget

    if selection:
        _exercise_selection(meter, nodes, widget)
    else:
        _exercise(
            meter,
            nodes,
            lambda: _tx_spin(widget),
            lambda: widget.controller.node_names,
            lambda node: node + ".translateX",
            channel=widget if ladder else None,
            ladder=ladder,
        )
    if standalone:
        widget.dispose()
        widget.close()
        widget.deleteLater()
    else:
        bd_channel_box.dispose()
    _flush()
    assert widget.controller.is_disposed
    if selection:
        result["selection"] = meter.report()
        return
    if settings["editor_drag"]:
        meter.report()
        _run_editor(settings, result, editor_meter, nodes, prepare=meter)
        return
    result["bdChannelBox"] = meter.report()
    if not settings["channel_only"]:
        _run_editor(settings, result, meter, nodes)


def _run_editor(settings, result, meter, nodes, *, prepare=None):
    """通常版Cubeを登録し、初回表示と選択切り替え後の操作を区別する。"""
    from bd_tools import bd_ctrl_shp_editor as tool
    from maya import cmds

    conditions = result["conditions"]
    standalone = settings["runtime"] == "standalone"
    cmds.select(clear=True)
    cmds.loadPlugin("bdUtilNodes.mll", quiet=True)
    for node in nodes:
        cmds.createNode(
            "bdCtrlShp_Cube",
            parent=node,
            name=node + "BDMainShape",
            skipSelect=True,
        )
    _flush()
    if standalone:
        from bd_util.ui import qt

        def show_editor():
            """実際の編集Windowを初期化し、ドックへの接続通知を送る。"""
            window = tool.CtrlShpEditorWindow()
            qt.QWidget.setVisible(window, True)
            window.dock_attached.emit()
            return window

    else:
        show_editor = tool.show
    if (
        settings["editor_binding"]
        or settings["editor_query"]
        or settings["editor_drag"]
    ):
        panel = show_editor()
        _flush()
    else:
        panel = meter.step("show", show_editor)
    assert panel.isVisible()
    panel.editor.add_controllers(*nodes)
    panel.refresh()
    _flush()
    assert len(panel.editor.entries()) == len(nodes)
    assert panel.tabs.currentIndex() == 0
    conditions["editor"] = {
        "shape": "bdCtrlShp_Cube",
        "attribute": "offset1P",
        "tab": panel.tabs.currentIndex(),
        "expanded": {
            key: group.is_expanded()
            for key, group in panel.shape_attributes.groups.items()
        },
    }
    if settings.get("stage6"):
        from _stage6_editor import exercise_shapes

        conditions["replacement"] = exercise_shapes(
            panel,
            nodes,
            meter,
            _flush,
            conditions["selection"]["counts"],
            first="combo" if settings["stage6"] == "combo" else "icon",
        )
    elif settings.get("stage5"):
        from _stage5_editor import exercise_stage5

        exercise_stage5(panel, nodes, meter, _flush, result)
    elif settings["editor_drag"]:
        from _stage4_drag import exercise_drag_start

        if prepare is not None:
            rows = panel.shape_attributes.rows
            _exercise(
                prepare,
                nodes,
                lambda: rows["offset1P"].editor.spin_box,
                panel.selected_controllers,
                lambda node: node + "BDMainShape.offset1P",
                panel=panel,
                prepare_drag=True,
            )
            prepare.report()
        conditions["editor"].update(
            drag_dx={"left": [6, 16], "middle": [150]},
            drag_order=["left", "middle"],
            step=1,
            start_value=2.75,
        )
        if settings["drag_idle"]:
            conditions["drag_idle_policy"] = "empty_or_512_with_events"
        try:
            result["drag_trace"] = exercise_drag_start(
                panel,
                nodes[0],
                meter,
                _flush,
                detail=conditions["drag_detail"],
                idle=conditions["drag_idle"],
            )
        except Exception:
            # Mayaの遅延処理などで履歴検査に失敗した試行は比較には使わない
            result["interrupted_drag"] = meter.report(partial=True)
            raise
    elif settings["editor_query"]:
        from _stage4_query import exercise_query

        conditions["selection"] = exercise_query(panel, nodes, meter, _flush)
    elif settings["editor_binding"]:
        from _stage4_binding import exercise_binding

        conditions["selection"] = exercise_binding(panel, nodes, meter, _flush)
    elif settings["tabs"]:
        from _stage4_tabs import exercise_tabs

        conditions["scenario"] = "4-9-7-3"
        result["tab_policy"] = settings["tabs"]
        conditions["editor"].update(
            exercise_tabs(panel, nodes[0], meter, _flush, settings["tabs"])
        )
    elif settings["visibility"]:
        from _stage4_visibility import exercise_visibility

        conditions["editor"].update(
            exercise_visibility(panel, nodes, COUNTS, meter, _flush)
        )
    else:
        conditions["editor"].update(
            registered=[len(nodes), SMALL],
            same_2=[[0, 2], [1, 2]],
            step=1,
        )
        ladder = settings["ladder"]
        if not ladder:
            conditions["editor"]["drag_dx"] = {
                "left": [6, 16],
                "middle": [150],
            }
        _exercise(
            meter,
            nodes,
            lambda: panel.shape_attributes.rows["offset1P"].editor.spin_box,
            panel.selected_controllers,
            lambda node: node + "BDMainShape.offset1P",
            panel=panel,
            ladder=ladder,
        )
    if standalone:
        panel.dock_closed.emit()
        panel.deleteLater()
    else:
        tool.dispose()
    _flush()
    assert panel.is_disposed
    # 総合比較では、反復3回の前に行った同じ操作の初回も比較する
    result["bdCtrlShpEditor"] = meter.report(
        keep_first=settings.get("stage5") == "full"
        or bool(settings.get("stage6"))
    )


def _start(*, standalone: bool = False) -> None:
    """検証プロセスであることを確認し、アイドル時に計測して結果を保存する。"""
    from _stage4_profile import Recorder
    from maya import cmds, mel

    output = Path(os.environ[OUTPUT_KEY]).resolve()
    prefs = Path(cmds.internalVar(userPrefDir=True)).resolve()
    if output.parent != OUTPUT or not prefs.is_relative_to(output / "prefs"):
        raise RuntimeError("検証用のMaya設定を確認できません")
    settings = json.loads((output / "run.json").read_text(encoding="utf-8"))
    if standalone != (settings["runtime"] == "standalone") or not __debug__:
        raise RuntimeError("計測モードとassertの有効化を確認してください")
    result = {
        "pid": os.getpid(),
        "success": False,
        "revisions": settings["revisions"],
    }
    errors = []

    def record_error(kind, value, trace):
        """Qtのシグナル経由で呼び出し元に戻らない例外を記録する。"""
        errors.append("".join(traceback.format_exception(kind, value, trace)))

    def finish():
        """エラー時も部分結果を残し、起動した検証用Mayaだけを終了する。"""
        previous = sys.excepthook
        sys.excepthook = record_error
        try:
            selection = settings["channel_selection"]
            binding = settings["editor_binding"]
            query = settings["editor_query"]
            drag = settings["editor_drag"]
            dedicated = selection or binding or query or drag
            samples = 15 if dedicated else (7 if standalone else 5)
            detail = settings["selection_detail"]
            response = settings["ladder"] == "response"
            meter = Recorder(
                _flush,
                samples,
                split_selection=detail,
                split_drag=response,
                warmup=0 if drag else 2,
            )
            profile = nullcontext()
            if drag == "detail":
                profile = meter.profile(editor=True, drag=True)
            elif query == "detail":
                profile = meter.profile(editor=True, query=True)
            elif binding == "detail":
                profile = meter.profile(editor=True, binding=True)
            elif detail and selection == "channel":
                profile = meter.profile(editor=False)
            elif (
                standalone
                and not dedicated
                and not response
                and not settings.get("stage5")
                and not settings.get("stage6")
            ):
                profile = meter.profile(
                    editor=not settings["channel_only"],
                    tabs=bool(settings["tabs"]),
                )
            with profile:
                _run(settings, result, meter)
            # 計測用ノードの破棄とMaya自体の終了処理を分ける
            cmds.file(new=True, force=True)
            _flush()
        except Exception:
            errors.append(traceback.format_exc())
        finally:
            sys.excepthook = previous
            result["success"] = not errors
            if errors:
                result["error"] = "\n".join(errors)
            (output / "result.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            if not standalone:
                mel.eval(
                    'evalDeferred -lowestPriority "quit -force -exitCode 0;";'
                )

    from bd_util.ui import qt

    if standalone:
        finish()
    else:
        qt.QTimer.singleShot(
            20000 if settings["version"] == "2027" else 5000, finish
        )


def _standalone() -> None:
    """専用mayapyでQtをstandaloneより先に生成し、終了まで寿命を保つ。"""
    if OUTPUT_KEY not in os.environ:
        raise RuntimeError("計測スクリプトを --standalone で起動してください")
    import maya.standalone
    from bd_util.ui import qt

    app = qt.QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("offscreenのQtが必要です")
    maya.standalone.initialize(name="python")
    try:
        _start(standalone=True)
    finally:
        maya.standalone.uninitialize()


if __name__ == "__main__" and sys.argv[1:] == ["--worker"]:
    _standalone()
elif __name__ == "__main__":
    raise SystemExit(_launch())
elif __name__ == "__stage4__":
    _start()
