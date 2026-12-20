# coding: utf-8
"""専用のMaya本体で属性行の選択・入力・外部変更の応答時間を測る。"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build" / "stage48"
OUTPUT_KEY = "BD_STAGE4_MEASURE_DIR"


def _launch() -> int:
    """開発用のコードと専用設定を持つMayaを起動し、今回の結果だけを読む。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=("2025", "2026", "2027"))
    parser.add_argument("--tools", type=Path, default=ROOT)
    parser.add_argument(
        "--util", type=Path, default=ROOT.parent / "bakedanuki-util"
    )
    parser.add_argument("--channel-only", action="store_true")
    options = parser.parse_args()
    version = options.version
    maya = Path(f"C:/Program Files/Autodesk/Maya{version}/bin/maya.exe")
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
    output = Path(tempfile.mkdtemp(prefix=f"run{version}-", dir=OUTPUT))
    env = os.environ.copy()
    for key in ("QT_QPA_PLATFORM", "BAKEDANUKI_CONFIG_FILE"):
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
        PYTHONPATH=os.pathsep.join(map(str, packages)),
        MAYA_MODULE_PATH=os.pathsep.join(map(str, modules)),
        BAKEDANUKI_UTIL_ROOT=str(roots[1]),
    )
    env[OUTPUT_KEY] = str(output)
    settings = {
        "version": version,
        "packages": list(map(str, packages)),
        "channel_only": options.channel_only,
    }
    (output / "run.json").write_text(json.dumps(settings), encoding="utf-8")
    script = Path(__file__).resolve().as_posix()
    startup = output / "startup.mel"
    call = f"import runpy; runpy.run_path({script!r}, run_name='__stage4__')"
    startup.write_text(f"python({json.dumps(call)});\n", encoding="utf-8")

    # 専用プロセスの結果が出た後は、通常終了の待ち時間を別に計る
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    path = output / "result.json"
    with (output / "process.log").open("wb") as log:
        process = subprocess.Popen(
            [
                str(maya),
                "-noAutoloadPlugins",
                "-proj",
                env["MAYA_PROJECT"],
                "-log",
                str(output / "maya.log"),
                "-script",
                str(startup),
            ],
            cwd=output,
            env=env,
            startupinfo=info,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        print(output, process.pid, flush=True)
        deadline = time.monotonic() + 300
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
    print(json.dumps({"exit": code, **result}), flush=True)
    return 0 if result.get("success") and code == 0 else 1


def _flush() -> None:
    """操作後のMaya通知、Qtのタイマー、再描画と遅延削除を進める。"""
    from bd_util.ui import qt

    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _measure(result, name, operation, check, *, samples=5):
    """応答時間に検証自体を含めず、各回の結果が正しい場合だけ記録する。"""
    readings = []
    warmup = 0 if samples == 1 else 2
    for index in range(warmup + samples):
        start = time.perf_counter()
        value = operation(index)
        _flush()
        elapsed = (time.perf_counter() - start) * 1000
        check(value)
        if index >= warmup:
            readings.append(round(elapsed, 3))
    result[name] = {"median_ms": median(readings), "ms": readings}
    return value


def _exercise(result, nodes, spin, selected, attribute):
    """同じ型への切替、件数別の選択、小数欄の連続入力と外部変更を比較する。"""
    from maya import cmds

    def select(index):
        """同じ件数でも代表と選択順の異なる2組を交互に選ぶ。"""
        targets = nodes[index % 2 : index % 2 + count]
        cmds.select(targets, replace=True)
        return targets

    def check_selection(targets):
        """選択数と表示基準が新しい対象に切り替わったことを検証する。"""
        actual = tuple(name.rsplit("|", 1)[-1] for name in selected())
        assert actual == tuple(targets), (
            len(actual),
            actual[-1:],
            targets[-1:],
        )

    def edit(index):
        """ホイールの増減と区別して、値欄へ絶対値を連続入力する。"""
        value = 1.25 + index * 0.25
        spin().setValue(value)
        return value

    def check_edit(value):
        """先頭と末尾への書込みと、表示値への追従を検証する。"""
        for node in (nodes[0], nodes[count - 1]):
            assert cmds.getAttr(attribute(node)) == value, (node, value)
        assert spin().value() == value

    def external(index):
        """入力欄を経由せずMaya側で代表の属性を変更する。"""
        value = 10.5 + index
        cmds.setAttr(attribute(nodes[count - 1]), value)
        return value

    def check_external(value):
        """再選択せずに代表の最新値を読み取れることを検証する。"""
        assert spin().value() == value, (spin().value(), value)

    for count in (1, 100, 1000):
        _measure(result, f"select_{count}", select, check_selection)
        final = _measure(result, f"input_{count}", edit, check_edit)
        # 連続入力の最後だけ、計測区間の外で中間のノードも漏れなく調べる
        for node in nodes[:count]:
            assert cmds.getAttr(attribute(node)) == final, (node, final)
        _measure(result, f"external_{count}", external, check_external)


def _run(output, settings, result):
    """Mayaが起動を終えた後、専用のシーンで2つのツールを順に検証する。"""
    from maya import cmds
    import bd_tools
    import bd_util
    from bd_tools import bd_channel_box

    if (
        cmds.about(batch=True)
        or cmds.about(version=True) != settings["version"]
    ):
        raise RuntimeError("指定されたバージョンのMaya本体で実行してください")
    for module, root in zip(
        (bd_tools, bd_util), settings["packages"], strict=True
    ):
        assert (
            Path(module.__file__).resolve().is_relative_to(root)
        ), module.__file__
    result["version"] = cmds.about(version=True)
    result["packages"] = settings["packages"]
    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", angle="deg")
    nodes = [
        cmds.createNode("transform", name=f"sample{i:04d}", skipSelect=True)
        for i in range(1001)
    ]
    cmds.select(nodes[-1], replace=True)
    _flush()

    def visible(window):
        """起動に成功したウィンドウを測定対象とする。"""
        assert window.isVisible()

    channel = result["bdChannelBox"] = {}
    window = _measure(
        channel, "show", lambda _: bd_channel_box.show(), visible, samples=1
    )
    widget = window.widget

    def tx_spin():
        """再利用または再生成されたX移動行から入力欄を取得する。"""
        row = next(
            r
            for r in widget.row_widgets
            if r.row.attribute.name == "translateX"
        )
        return row.editor.spin_box

    _exercise(
        channel,
        nodes,
        tx_spin,
        lambda: widget.controller.node_names,
        lambda node: node + ".translateX",
    )
    bd_channel_box.dispose()
    _flush()
    assert widget.controller.is_disposed
    if settings["channel_only"]:
        return

    # 同じ個数の通常版Cubeを用い、登録の時間と選択後の編集を分ける
    from bd_tools import bd_ctrl_shp_editor as tool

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
    shape = result["bdCtrlShpEditor"] = {}
    panel = _measure(shape, "show", lambda _: tool.show(), visible, samples=1)
    panel.editor.add_controllers(*nodes)
    panel.refresh()
    _flush()
    _exercise(
        shape,
        nodes,
        lambda: panel.shape_attributes.rows["offset1P"].editor.spin_box,
        panel.selected_controllers,
        lambda node: node + "BDMainShape.offset1P",
    )
    tool.dispose()
    _flush()
    assert panel.is_disposed


def _start() -> None:
    """検証プロセスであることを確認し、アイドル時に計測して結果を保存する。"""
    from maya import cmds, mel

    output = Path(os.environ[OUTPUT_KEY]).resolve()
    prefs = Path(cmds.internalVar(userPrefDir=True)).resolve()
    if output.parent != OUTPUT or not prefs.is_relative_to(output / "prefs"):
        raise RuntimeError("検証用のMaya設定を確認できません")
    settings = json.loads((output / "run.json").read_text(encoding="utf-8"))
    result = {"pid": os.getpid(), "success": False}
    errors = []

    def record_error(kind, value, trace):
        """Qtのシグナル経由で呼び出し元に戻らない例外を記録する。"""
        errors.append("".join(traceback.format_exception(kind, value, trace)))

    def finish():
        """エラー時も部分結果を残し、起動した検証用Mayaだけを終了する。"""
        previous = sys.excepthook
        sys.excepthook = record_error
        try:
            _run(output, settings, result)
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
            mel.eval(
                'evalDeferred -lowestPriority "quit -force -exitCode 0;";'
            )

    from bd_util.ui import qt

    qt.QTimer.singleShot(
        20000 if settings["version"] == "2027" else 5000, finish
    )


if __name__ == "__main__":
    raise SystemExit(_launch())
elif __name__ == "__stage4__":
    _start()
