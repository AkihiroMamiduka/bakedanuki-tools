# coding: utf-8
"""撮影設定ファイルと同じ JSON テキストをクリップボードで受け渡す。"""

from __future__ import annotations

from json import JSONDecodeError

from bd_util.maya import ctrl_shp
from bd_util.ui import qt


def _clipboard() -> qt.QtGui.QClipboard:
    """操作した時点のクリップボードを取得する。"""
    return qt.QApplication.clipboard()


def copy_settings(settings: ctrl_shp.IconCaptureSettings) -> None:
    """外部エディタにも貼り付けられるように、識別行を付けずにコピーする。"""
    _clipboard().setText(settings.to_json())


def pasted_settings() -> ctrl_shp.IconCaptureSettings:
    """ファイルの読み込みと同じ規則で貼り付け内容を検証する。"""
    text = _clipboard().text()
    if not text.strip():
        raise ValueError("クリップボードに撮影情報がありません。")
    try:
        return ctrl_shp.IconCaptureSettings.from_json(text)
    except JSONDecodeError as error:
        raise ValueError(
            f"撮影情報のJSONを読み取れません。"
            f"（{error.lineno}行目、{error.colno}文字目）"
        ) from error
    except RecursionError as error:
        raise ValueError("JSONの階層が深すぎます。") from error
