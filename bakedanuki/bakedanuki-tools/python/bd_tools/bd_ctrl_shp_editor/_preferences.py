# coding: utf-8
"""シーンやリグをまたいで使うエディターの操作設定を読み書きする。"""

from bd_util.maya.ui import get_ui_settings_file
from bd_util.ui import qt

__all__ = ["read_preference", "save_preference"]


def _settings() -> qt.QSettings:
    """Mayaのバージョンごとに分かれたツールの個人設定を開く。"""
    path = get_ui_settings_file("bd_ctrl_shp_editor/preferences/main")
    return qt.QSettings(str(path), qt.QSettings.Format.IniFormat)


def read_preference(name: str, default: str) -> str:
    """指定した操作の前回値を文字列で取得する。"""
    return str(_settings().value(f"preferences/main/{name}", default, str))


def save_preference(name: str, value: str) -> bool:
    """操作の確定時に個人設定を保存し、書き込みの成否を返す。"""
    settings = _settings()
    settings.setValue(f"preferences/main/{name}", value)
    settings.sync()
    return settings.status() == qt.QSettings.Status.NoError
