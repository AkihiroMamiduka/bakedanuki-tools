# coding: utf-8
"""専用プロセスの選択計測がMayaの通知とQtの更新を区別することを検証する。"""

from typing import cast

from maya import cmds

from scripts._stage4_profile import Recorder


def test_channel_selection_profile() -> None:
    """同じ処理を通知中と通知後に計測し、終了後に元の実装へ戻す。"""
    from bd_tools.bd_channel_box import controller, widget
    from bd_util.ui import qt

    def flush() -> None:
        """タイマーによる選択同期と遅延削除を処理する。"""
        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    nodes = [cmds.createNode("transform") for _ in range(3)]
    meter = Recorder(flush, samples=1, split_selection=True)
    original = controller.inspect_node_selection
    try:
        with meter.profile(editor=False):
            panel = widget.ChannelBoxWidget()
            try:
                panel.show()
                flush()
                for index in meter.trials:
                    start = index % 2
                    targets = nodes[start : start + 2]
                    meter.step(
                        "select_2", lambda: cmds.select(*targets, replace=True)
                    )
                    assert panel.controller.node_names == tuple(
                        "|" + name for name in targets
                    )
            finally:
                panel.dispose()
                panel.close()
                panel.deleteLater()
                flush()
    finally:
        cmds.delete(*nodes)
    assert controller.inspect_node_selection is original

    # 選択通知で旧行を破棄し、タイマーで行を再構築するときにも破棄処理を通る
    parts = cast(
        dict[str, dict[str, list[int]]], meter.report()["select_2"]["parts"]
    )
    calls = {key: part["calls"] for key, part in parts.items()}
    assert calls["select.ChannelBoxController._on_selection_changed"] == [1]
    assert calls["events.ChannelBoxController._refresh_pending"] == [1]
    assert calls["select.ChannelBoxController._dispose_rows"] == [1]
    assert calls["events.ChannelBoxController._dispose_rows"] == [1]
    assert calls["events.controller.inspect_node_selection"] == [1]
    assert calls["select.controller.inspect_node_selection"] == [0]
