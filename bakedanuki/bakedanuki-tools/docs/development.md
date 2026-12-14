# Development

## Requirements

- Windows
- Autodesk Maya 2025 / 2026 / 2027
- Maya 2025 bundled Python 3.11.4 以降を互換性の基準とする
- PowerShell 5.1 以降
- sibling に配置した `bakedanuki-util`

```text
bakedanuki_dev/
  bakedanuki-tools/
  bakedanuki-util/
```

既定配置以外を使う場合、各 script の `-UtilRoot` または process 環境変数
`BAKEDANUKI_UTIL_ROOT` で util の repository root を指定できます。

## Initial Setup

Black 用の通常 Python 環境を準備します。

```powershell
.\scripts\setup-format.cmd
```

既定では `python`、次に sibling の `bakedanuki-util/.venv-format` を作成元として探します。
明示する場合は `-PythonExecutable` または `BAKEDANUKI_FORMAT_PYTHON` を使います。

pytest と Pyright は Maya Python と互換性を揃えるため、repository 内の `.dev-tools/python`
へ target install します。

```powershell
.\scripts\setup-dev.cmd
```

既存環境を明示的に作り直す場合です。

```powershell
.\scripts\setup-format.cmd -ForceRecreate
.\scripts\setup-dev.cmd -ForceRecreate
```

setup script は削除対象がこの repository 内の想定 path と一致することを検証します。

## Daily Commands

```powershell
.\scripts\format.cmd
.\scripts\format.cmd -Check -Diff
.\scripts\typecheck.cmd
.\scripts\test-unit.cmd
.\scripts\test-maya2025.cmd
.\scripts\check.cmd
```

追加の pytest 引数は wrapper からそのまま渡せます。

```powershell
.\scripts\test-unit.cmd -q
.\scripts\test-maya2025.cmd -UtilRoot ..\bakedanuki-util `
    -k test_runtime -q
```

## Maya Module Development

通常利用する Maya では `Maya.env` へ両 repository の module path を設定します。

```env
MAYA_MODULE_PATH=D:/develop/bakedanuki_dev/bakedanuki-tools/bakedanuki/modules;D:/develop/bakedanuki_dev/bakedanuki-util/bakedanuki/modules;
```

一時的な開発環境で Maya を起動する場合は launcher を使います。

```powershell
.\scripts\launch-maya2025.cmd
```

launcher は呼び出し元の `Maya.env` を編集しません。起動する process の
`MAYA_MODULE_PATH` と `PYTHONPATH` の先頭へ tools / util を追加します。

## VS Code

`.vscode/settings.json` は Maya 2025 の `mayapy.exe` を interpreter とし、tools と sibling
util を解析 path に追加します。Black は `.venv-format` の固定 version を使用します。

util を既定以外の場所へ置く場合、command line の `-UtilRoot` は解決できますが、VS Code
の `python.analysis.extraPaths` は workspace 用設定で調整してください。

## Distribution Layout

この repository は共通 installer / uninstaller を所有しません。配布時に tools と util の
`bakedanuki/` を共通 root へ重ね、必要に応じて rig も同梱します。各 repository の
`.mod` が同じ `modules` directory に集まる構成です。

toolsのMaya Module内には`scripts/userSetup.py`を同梱します。
MayaはModuleの`scripts`を探索し、起動時にそのファイルを実行します。
このファイルはinteractive時のメニュー登録をdeferred queueへ予約するだけで、
ユーザー自身の`userSetup.py`やsceneには書き込みません。
共通installerは、確認を得てMaya.envの`MAYA_MODULE_PATH`を設定します。
共通uninstallerは実行元の共有`modules`パスだけを`Maya.env`から解除し、
同梱したpackageを次回起動からまとめて無効にします。
複数のbakedanuki packageを重ねる場合も、それぞれが自分の項目だけを登録します。
将来のrig・physicsなどが共有メニューへ参加する場合は、package固有の`owner`で
`bd_util.maya.ui.register_menu_item()`を呼び、reload前に
`unregister_menu_owner(owner)`で自分の項目を解除します。起動時の遅延登録、
表示設定、設定ファイルの扱いは、util側の
`bakedanuki/bakedanuki-util/docs/ui/README.md`の「共有Mayaメインメニュー」を参照してください。

## Tool Menu Commands

ツール起動項目は`bd_tools/menu.py`で定義し、毎回importして公開`show()`を呼ぶ
自己完結したMEL文字列を`source_type="mel"`で登録します。登録時はツール本体を
読み込まず、クリック時に初めて公開入口を解決します。具体的なコマンドは
[起動コマンド一覧](../README.md#shelf-とマーキングメニュー)を参照してください。

Shelfやマーキングメニューへ保存されたコマンドは、上部メニューを更新しても
書き換わりません。公開module名や`show()`を移動・改名する場合は、旧入口を維持するか、
新しいコマンドと利用者が更新する手順を`CHANGELOG.md`へ記録します。
保存先からはprivate関数、関数オブジェクトの表示、メニューのUI pathを参照させません。

メニューの切り離しはutilの標準機能を使用します。`tearOff`は作成時の指定で、
既存メニューへの`install_menu()`だけでは切り替わりません。変更後は元メニューを
再生成するか、Mayaを再起動します。別ownerが同じrootを使用している場合、
toolsだけを解除・reloadしても共有rootは残るため、Maya再起動で反映してください。
共有root全体をtools側から削除して、他packageのメニューを巻き込まないようにします。

## Tool Icons

各ツールの画像は`python/bd_tools/<tool_name>/icon/<tool_name>.png`に配置します。
現在の4枚は64×64pxのPNGで、黒背景・白文字の仮デザインです。
各ツールの`icon/__init__.py`が`MENU: Final[Path]`を公開し、同梱画像の絶対pathを解決します。
共通処理はutilへ置き、各ツールでは次のように記述します。

```python
from pathlib import Path
from typing import Final

from bd_util.py.path import resolve_relative_path

MENU: Final[Path] = resolve_relative_path(__file__, "bd_channel_box.png")
```

`__file__`で基準位置を明示するため、呼び出し元の自動調査や作業フォルダに依存しません。
`base_file`と`relative_path`のキーワード指定にも対応し、`sub/file.png`のように
サブフォルダを含む相対パスも指定できます。共通関数は画像以外のリソースにも利用できます。
画像の存在確認と読み込みはメニュー登録側へ任せます。
画像名を変える場合は、そのツールの`MENU`と
`tests/maya/test_tool_icons.py`の期待pathを同時に更新します。
配布時はPythonファイルと一緒に`icon`フォルダも同梱してください。

メニュー定義は登録時に各ツールの`icon.MENU`を読み込み、
utilの`register_menu_item(icon_path=...)`へ渡します。
`import bd_tools`だけではutilを読み込みませんが、アイコン情報の取得にはutilが必要です。
ツールの親packageは軽量な入口とし、公開関数・Window classは初回の属性参照時に読み込みます。
`icon.MENU`と`dir()`による候補の取得だけではUI本体を読み込みません。
公開APIの型は型検査時に明示し、既存の補完と呼出し方を維持します。`Maya.env`や`.mod`へ
画像探索pathを追加する必要はありません。このAPIを含むutilとtoolsを一緒に更新します。
表示はPreferences > Interface > Show icons in menusに従い、toolsは設定を変更しません。
画像が欠けている、画像ではない、または破損している場合は警告し、文字だけで起動できます。

### 変更の反映

MayaのScript Editorで`import bd_tools`を実行し、変更内容に応じて反映します。

| 変更内容 | 反映方法 |
| --- | --- |
| 同じファイル名のPNGを差し替えた | `bd_tools.install_menu()`で画像を読み直して再登録する |
| 画像名・`MENU`・toolsのPythonコードを変更した | `bd_tools.reload_package()`で定数と参照を更新する |
| utilのパス解決やメニュー処理も変更した | `bd_tools.reload_package(reload_util=True)`で依存順に更新する |

メニュー未登録の状態でreloadした場合は、必要に応じて`bd_tools.install_menu()`を呼びます。
reloadは、登録されていたメニューだけを復元します。
画像の自動監視は行いません。Maya標準のメニューからShelfへの転送では、同じPNGと
MELコマンドを引き継ぎます。Shelfボタンの作成・保存は利用者がMaya標準の操作で行います。

仮アイコンは指定の改行と文字の縦横比を維持し、文字ブロックの長い方向で
外周に2〜3px程度の黒い余白が残るように拡大しています。

### 新しいツールへ追加するとき

1. `<tool_name>/icon/<tool_name>.png`と`icon/__init__.py`を配置し、
   上の例に従って`MENU: Final[Path]`と`__all__ = ["MENU"]`を公開します。
2. ツールの親packageから`icon`を公開します。既存ツールと同様に、
   パス取得だけではそのツールのUI本体を読み込まない構成にします。
3. `bd_tools/menu.py`の`install_menu()`内で画像情報を読み込み、
   そのツールをimportして公開`show()`を呼ぶMEL文字列と`icon.MENU`を登録項目へ追加します。
   `source_type="mel"`を維持し、上記の[登録方針](#tool-menu-commands)に従います。
4. `tests/typecheck/tool_icons_contract.py`、`tests/maya/test_tool_icons.py`、
   `tests/unit/test_menu.py`、`scripts/test_menu_maya.py`の対象一覧と期待値を更新します。
   Maya本体runnerの`_TOOL_LABELS`と`_TOOL_PACKAGES`はメニューと同じ順に揃えます。
   runnerはこの一覧から各ツールの画像、起動コマンド、reload後のWindowを確認します。

配布物にPNGが含まれることと、縮小されたメニュー上での見え方も確認します。
検証入口と画像サイズを変更する際の注意点は、
[Tool Icon Checks](testing.md#tool-icon-checks)を参照してください。
