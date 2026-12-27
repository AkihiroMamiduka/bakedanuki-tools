# coding: utf-8
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import bd_tools


def test_package_metadata() -> None:
    """Python packageが公開するmetadataを確認する。"""
    assert bd_tools.__version__ == "0.1.0"
    assert "reload_package" in bd_tools.__all__
    assert "register_reload_disposer" in bd_tools.__all__


def test_maya_module_version_matches_python_package() -> None:
    """Maya Module定義とPython packageのmetadataを照合する。"""
    # Maya Module定義のheaderからpackage情報を取り出す
    repository_root = Path(__file__).resolve().parents[2]
    module_path = repository_root / "bakedanuki" / "modules" / "bd_tools.mod"
    module_header = module_path.read_text(encoding="utf-8").splitlines()[0]
    marker, module_name, module_version, package_root = module_header.split()

    # 配布定義とPython packageの名前・version・相対pathを一致させる
    assert marker == "+"
    assert module_name == "bd_tools"
    assert module_version == bd_tools.__version__
    assert package_root == "../bakedanuki-tools"


def test_package_import_keeps_ui_dependencies_unloaded() -> None:
    """起動予約の前にpackageを読み込んでもutilやMayaを読み込まない。"""
    script = """
import sys
import bd_tools
from bd_tools import bd_ctrl_shp_icon_editor

assert "show" in dir(bd_ctrl_shp_icon_editor)
assert "bd_tools.bd_ctrl_shp_icon_editor.ui" not in sys.modules
assert "bd_tools.bd_ctrl_shp_icon_editor.window" not in sys.modules
assert not any(
    name == prefix or name.startswith(prefix + ".")
    for name in sys.modules
    for prefix in ("bd_util", "maya", "PySide6")
)
"""
    completed = subprocess.run(
        [sys.executable, "-B", "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )
    assert completed.returncode == 0, completed.stderr
