# Testing

検証は役割ごとに3層へ分けます。

## Unit Tests

`tests/unit` は Maya standalone を初期化せず、package metadata、純粋な処理、reload
lifecycle などを検証します。

```powershell
.\scripts\test-unit.cmd
```

実行 interpreter は Maya の `mayapy` ですが、テスト自体は Maya scene を必要としません。
package単独importと未使用状態のreloadではutilを読み込まないことを確認します。
メニューのunit testは各ツールの画像定数を差し替え、登録側へそのまま渡すことを確認します。

## 公開ヘルプ連携の検証

`tests/unit/test_help.py`はJSONの型・未知schema・重複・パス・分類、
frozenの`HelpPage`と読み取り専用`PAGES`、初回読込と正規reload、
原稿を含まない配布配置、CWD非依存とutilへの遅延依存を確認します。
`tests/typecheck/help_contract.py`は公開値型・Mapping・APIの戻り値を固定します。

```powershell
.\scripts\test-unit.cmd -k help
```

`tests/maya/test_bd_channel_box_help.py`はメニューの成功・`False`・例外時のMaya警告と属性一覧の高さ、
表示やMode切替時の無起動、scene・選択・値・変更フラグ・既存Undoの維持を確認します。
先行するdockテストがtoolsをreloadするため、ブラウザーの差し替えはfixture内で
現行の`bd_tools.help`を取り直して行います。自動テストでは実ブラウザーを開きません。

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\scripts\test-maya-all.cmd -q --tb=short
```

実Mayaでの画像撮影と手動のメニュー操作には、専用profileの次の入口を使います。
起動した検証用bdChannelBoxで`ヘルプ > オンラインヘルプ`を選択してください。
この工程は実ブラウザーを開くため、通常の自動テストとは分けて実行します。

```powershell
& "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" -B `
    scripts/test_bd_channel_box_maya.py --maya-version 2027 --help-only --timeout 300
```

runnerは一時フォルダーへ`help-main.png`・`help-display-lock.png`・
`help-custom-filter.png`、待機情報`help-ready.json`、起動依頼`browser-open.json`と
操作結果`result.json`を保存します。公開用画像は内容を確認してから
`docs/help/tool/bd-channel-box/images/`の`main.png`・`display-lock.png`・
`custom-filter.png`へ配置します。画像の自動上書きは行いません。

2026-11-08のMaya 2027本体確認では、3モードの撮影、実メニューからの起動依頼
（ページID`bd_channel_box`、`new=2`、戻り値`True`）、scene・選択・Undoの不変と
UI破棄までの成功結果を保存しました。資料は検証フォルダー
`bd-channel-box-maya2027-bf3m88jg`に残しています。検証用Mayaの終了は300秒の
待機上限に達したため、runner全体は終了コード1です。操作成功とプロセス終了を
分けて扱い、後者の原因は未特定です。ブラウザー内の本文表示は未確認です。
WebはHello Worldの段階であり、ページ本文・画像・リンク・検索はWeb公開時に確認します。

同日の自動検証結果は次のとおりです。runtimeはoffscreenで全件を実行し、
各versionの871件にはオンラインヘルプの回帰7件を含みます。

| 検証 | 結果 |
| --- | --- |
| unit | 258件成功 |
| Pyright（Maya 2025 / 2026 / 2027） | 各エラー・型警告0件 |
| Black | 100ファイルの整形確認成功 |
| Maya 2025 runtime | 871件成功 |
| Maya 2026 runtime | 871件成功 |
| Maya 2027 runtime | 871件成功 |
| 公開原稿・画像 | frontmatter、登録原稿とPNG 3枚の参照・実在を確認 |

2026-11-09に公開原稿を`docs/help/tool/bd-channel-box/`へ移動し、
対応表の`source`と検証rootを`docs/help/`へ更新しました。
原稿3配置とサイト基点2通りの組合せでも公開URLが変わらず、原稿を省略した
Maya配布物でもURLを取得できることをunit testで確認しています。
旧`docs/user/`と類似prefix`docs/help-other/`は拒否します。

移動後はunit全264件（うちヘルプ85件）、Pyright、Blackが成功しました。
ヘルプ関連runtimeはMaya 2025 / 2026 / 2027で各7件成功です。
この再検証はヘルプ関連へ絞り、全runtime 871件の結果は上記11月8日の記録を維持します。
原稿・画像4ファイルのSHA256一致と、新配置でのfrontmatter・全画像参照も確認しました。

## Maya Runtime Tests

`tests/maya` は session 開始時に `maya.standalone` を初期化し、Maya API、`bd_tools`、
`bd_util` が同じ環境で利用できることを検証します。

```powershell
.\scripts\test-maya2025.cmd
.\scripts\test-maya2026.cmd
.\scripts\test-maya2027.cmd
.\scripts\test-maya-all.cmd
```

scene 操作、undo、Maya callback、Maya UI adapter を使う機能はこの層にテストを追加します。
`test_tool_icons.py`は独立processで4画像の配置・PNGサイズと、util同時reloadによる
画像module・共通関数の更新を確認します。画像取得だけではツールのUI本体を読み込みません。
QWidgetも同じ入口で検証できるよう、Maya初期化前にQt facadeからQApplicationを作ります。
テストの `qt_application` fixtureはそのsession共通instanceを提供します。
workspaceControl の実表示や Maya 再起動後の復元は `mayapy` だけでは完結しないため、対象
Maya 本体でも操作確認します。

上部メニューの起動hookは、`userSetup.py`を有効にした専用のMaya本体processで
確認します。Maya 2025の例です。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" `
    scripts/test_menu_maya.py --maya-version 2025 `
    --util-root D:\develop\bakedanuki_dev\bakedanuki-util
```

既定の`bakedanuki > tools`にある4項目の表示順・クリック、メニューセット切替、同じ項目の
再登録とreload後の再登録を確認します。各項目のクリックで対応するdockable Windowが
開くことも確認します。専用profileにもユーザー側の
`userSetup.py`を配置し、Module側のhookと両方が実行されたことを確認します。
同じprofileでMayaを順に起動し、初回の個人用`config.toml`作成、チェックOFF後の次回起動では
`bakedanuki`がないこと、共通installerによる再有効化、その次の起動での再表示を
確認します。`nested`の起動では、外部TOMLで指定した既存メニュー配下へ登録し、Pythonの
`postMenuCommand`による遅延生成を先に完了させ、既存項目の末尾へ追加されることを
確認します。実際に親メニューを開いても一度だけのcallbackが再実行されないこと、
reload後の再登録、表示設定の変更、tools所有項目の解除後も親と既存項目が残ることも
確認します。
初回起動時は各ツールのUI本体が未読込みであることも確認します。
4ツールの起動後にtoolsだけをreloadし、開いていたWindowの復元と公開APIの切替を確認します。
初回は標準`menuItemToShelf()`で4項目をShelfへ転送し、自己完結したコマンドと
言語`mel`を照会して`shelf_BakedanukiCommandQA.mel`へ保存します。
次の`shelf`起動では、メニュー自動登録OFFのまま保存ファイルを標準のShelf読込みで
再構築し、4ボタンのクリックで各Windowが表示されることを確認します。
全Windowを閉じてtools・utilをreloadした後も、同じボタンで起動します。
この確認だけを実行する場合は`--phase initial --phase shelf`を指定します。
`--phase tearoff`ではrootとtoolsを実際に切り離し、4ツールの起動、設定チェックの
双方向同期、別ownerの項目維持、最後のowner解除と2種類のreloadでのWindow終了を確認します。
切り離しWindowは`tearoff-root.png`と`tearoff-tools.png`へ保存します。
`nested`でも入れ子のrootとtoolsの切り離しと解除時の終了を確認します。
この2工程だけを実行する場合は`--phase tearoff --phase nested`を指定します。

メニューのunit testやutilの`FakeMenus`は、登録文字列・言語・所有権・再登録処理を
確認します。MELの実行やShelfの保存・再読込み、切り離しWindowの同期・破棄は
Maya本体runnerで確認し、代替コマンドを使うテストだけで完了と判断しません。
新しいツールやメニュー基盤の変更時は、関連する工程をMaya 2025 / 2026 / 2027で実行します。

Mayaが保存したShelfの`.mel`は、リポジトリのUTF-8ファイルと同じ文字コードだと
決めつけないでください。日本語ラベルを含む保存ファイルでも、コマンドと言語はMayaから
照会し、保存後は標準の`loadNewShelf`で実際に読み込んで確認します。
現行runnerの`<function`検出はバイト列で行い、UTF-8としての読込みを前提にしません。

初回起動とreload後には4画像の絶対path・64px PNGの読込みと、標準の
Show icons in menusのON/OFFによる表示変化も確認します。
`icons-startup-*.png`と`icons-reloaded-*.png`を目視確認用に保存します。
同名PNGを赤から青へ上書きし、再登録後の実画像と画像指定の解除も確認します。
さらに独立profileで標準Windowsメニューへの起動時登録を確認します。起動前から
`parent_menu = "MayaWindow|mainWindowMenu"`を設定し、標準項目とその順序を維持して
末尾へ追加されること、再登録・reload・解除で標準callbackとその実行設定を保つことを
検証します。`--phase native`だけでも実行でき、各段階のメニュー画像と項目・callbackの
JSONを`native-*.png`と`native-*.json`へ保存します。
正常終了後は、出力先profileの`menuSetPrefs.mel`にbakedanukiのメニュー項目が
保存されていないことを手動で確認します。従来の
`test_bd_channel_box_maya.py`は`userSetup.py`を読み込まないため、
この起動経路の代用にはなりません。

新しいpackageが同じ共有メニューへ参加するときは、共通の検証profileへ双方のModuleを
配置し、categoryの共有、owner別の項目解除、reload後の重複防止、表示設定OFF時の
起動スキップと明示登録を確認します。

`test_bd_channel_box_order.py`はtransform・jointの優先順、drawOverrideのRGB子、
残りの属性の相対順、両モードと5フィルターの組合せを検証します。
drawOverride内ではoverrideEnabledが先頭になることも確認します。
表示切替でsceneの属性順・値・フラグ・Undoを変更しないことと、別compound内の同名属性や
類似した名前を誤って優先しないことも確認します。

`test_bd_channel_box_selection.py`は複数属性選択と一括入力の入口です。
Ctrl／Shift、選択後の未編集Enter・フォーカス移動での無書込み、同値の明示入力、
複数行・複数ノードの1回Undo、各行の単位変換、全件の範囲検証、編集不可・非数値行の除外、
選択の保持・解除、入力中断、モード変更時の確定、選択属性メニューを検証します。
モード変更時の入力拒否理由の維持と、Maya側のviewport交換後の行構築も回帰対象です。
上下・Slider・bool・互換enum操作とStep設定が選択属性へ適用されること、
Step欄のない行の除外、未選択行の操作がその行だけへ適用されることも確認します。
util側の`tests/maya/ui/test_plugs_value_edits.py`で、複数Bindingをまとめた事前検証と
書込み失敗時の復旧を確認します。toolsとutilの両方を更新し、同じ組合せで検証してください。

OSクリップボードを使うtestが全件実行時に失敗した場合は、失敗したtest単独、関連ファイル、
全件の順に再実行して結果を分けて記録します。Maya versionを順番に実行しても再発する場合が
あり、単独で通過しただけでは全件成功と扱いません。原因が特定できるまでは、競合や実装の
問題のどちらとも断定しません。

## bdCtrlShpEditorの登録・グループ操作・選択と移動

グループ管理は、階層の規則とMaya上の挙動を分けて確認します。

- `tests/unit/test_bd_ctrl_shp_editor_hierarchy.py`は、空グループの採番、共通の親への
  グループ化、親子を含む並び替えと解除を検証します。循環、範囲外の挿入、同名グループの
  衝突で操作を中止したときは、元の階層と順番が残ることも確認します。
- `tests/maya/test_bd_ctrl_shp_editor.py`では、グループ操作がDAG、選択、Undo履歴を
  変えないこと、明示的な一括選択で重複と欠損を除くこと、別のリグや編集インスタンスの
  グループを区別することを検証します。別の名前空間への改名のUndo、欠損行と重なった
  名前の登録解除、リスト外のノードを選択中の並び替えも対象です。
- `tests/typecheck/bd_ctrl_shp_editor_contract.py`は、可変長引数、グループの操作、
  `tree_rows()`の親と項目、`MoveConflict`の指定、`MovePreview`の各候補と
  ロングネーム、コントローラーの登録情報の型を確認します。`selected_controllers()`の
  短名を展開して`Editor.shape_states()`に渡し、`ShapeState`の各プロパティまで型を辿ります。

ウィンドウではPython APIと同じ登録・解除を確認します。
先頭の空欄でルート（`:`）を選べることと、`Root`という名前のネームスペースとの切替を確認します。
ルートと入れ子のネームスペースに同名のtransformを用意し、jointを含む複数選択の同期、
リスト外のノードを選択したときの行選択の維持、改名・削除・Undo／Redoへの追従を検証します。
新規シーンへの切替と、表示更新を予約したまま閉じた場合も確認します。

グループの選択では、直接選んだ行、配下を含む全選択行、Mayaの選択順を照合します。
Ctrlで子や枝を外して戻す操作、個別選択と親の一括選択が重なる場合、折りたたんだ枝をまたぐ
Shift範囲の拡大・縮小も対象です。空グループや欠損だけの枝を選ぶとMayaの選択が残り、
最後の有効な行をCtrlで外すとMayaの選択が空になることを確認します。Mayaからの通知で
グループが勝手に展開されないこと、1回の一括選択を1回のUndoで戻せることも検証します。

ツリーでは複数の行や単独グループを新しい親にまとめ、解除後も登録と順序を保つことを
検証します。「空グループ」→「子に作成」の表示条件、閉じた親への子の追加、選択に応じた
登録先と登録解除の可否も確認します。改名はF2、ダブルクリック、右クリックメニューから
行い、空欄や同名への変更を拒否した場合も元の名前が残ることを確認します。
同じグループ名を使う別リグとの切替、Mayaの選択に応じた親の展開も回帰対象です。
util側の`tests/ui/test_tree.py`でも、矢印のShiftクリック、項目名のクリックで枝が
開閉しないこと、Shift＋下キーの範囲選択を検証します。

右クリックメニューでは、見出しごとの表示順、同じ「解除」の使い分け、選択による有効条件、
未登録のjointをMayaで選択したまま別の行を右クリックして登録できることを確認します。
空グループの一括削除では、ロングネームの更新、空になる親を含めた件数とツリー順、
欠損行や別リグの保持、キャンセル、確認中に同名の別グループへ変わった場合の中止を検証します。
実画面では既定ボタンがNoで、Yesだけが削除を確定することも確認します。

中ボタンドラッグでは、ツリーの並び、直接選んだ項目、編集対象の選択順、Mayaの選択を
それぞれ比較します。左ドラッグの範囲選択、未選択行の単独移動、閉じた親の表示位置、
欠損行を含む枝の移動、同名グループの一括確認、循環の拒否、Escと登録変更による中止も確認します。
util側の`tests/ui/test_middle_drag_reorder_tree.py`では、グループの中央や上下端、通常行、
最下部の空白での挿入位置、カーソルの復元、操作中にツリーが変わった場合を検証します。
自動展開はグループの中央で待つ場合と通過する場合を比較し、スクロール後のドロップでは
現在のカーソル位置にある行を使うこと、確認中の取消でも元の表示に戻ることを検証します。

```powershell
.\scripts\test-unit.cmd -k test_bd_ctrl_shp_editor -q
.\scripts\test-maya-all.cmd -k test_bd_ctrl_shp_editor -q
.\scripts\typecheck.cmd
```

メニューからの起動とreload後の再表示は、Maya本体の`scripts/test_menu_maya.py`で
`--phase initial`を指定して確認します。

### 第3段階の検証計画

[第3段階「Cubeでの基本操作」](bd_ctrl_shp_editor.md#第3段階-cubeでの基本操作)の工程3-1-1は、
util側の`tests/maya/ctrl_shp`で既存シェイプの認識を検証しました。

工程3-1-2の`Editor.shape_states(*items)`は`tests/maya/test_bd_ctrl_shp_editor.py`で
検証します。実ノードを作成するテストでは、Maya Moduleから`bdUtilNodes`をロードします。

- 個別の登録名と入れ子のグループを重ねて指定し、通常版Cube、変形版Cube、
  FocusBoundingBox、本体がないjointの照会結果と順序を確認します。
  照会前後でシーンのノード一覧、Mayaの選択、Undo履歴が変わらないことも確認します。
- Mayaの相対名モードで別のネームスペースを使用中でも、登録先の同名ノードを照会できること、
  未登録の名前や別リグの項目を拒否することを確認します。外部でのシェイプ追加、親の改名、
  削除による欠損、Undoによる復帰は同じ`Editor`から再照会します。
- 検索中の「全て選択する」でコントローラー行の表示をON／OFFに切り替え、
  `window.selected_controllers()`を渡したときに選択対象だけが結果に含まれることを確認します。

2026-12-17の工程3-1-2では、Maya 2025／2026／2027で対象テストが各106件通過し、
Pyrightは各エラー・型警告0件でした。単体テスト284件とBlackの確認も通過しました。
Maya 2026の`mayapy`では、UIと`bdUtilNodes`を読み込まずにjointを照会できました。

Maya 2025の全件実行では、長い一時パスでのプリセット保存と、Windowsのクリップボードを
使うテストで失敗しました。`QT_QPA_PLATFORM=offscreen`を指定し、`--basetemp`に
`build`直下の短い新規パスを指定して再実行すると、全1,037件が通過しました。

工程3-2の`Editor.preview_shape()`と`Editor.set_shape()`は、登録から作成までを
`tests/maya/test_bd_ctrl_shp_editor.py`で、共通操作をutil側の`tests/maya/ctrl_shp`で検証します。

- 個別指定とグループを重ね、重複と欠損を除いた変更予定と作成結果を照合します。
  既存の通常版CubeのUUID、Mayaの選択、登録位置を維持し、同型の再指定後も作成分だけを
  1回のUndoで取り消し、1回のRedoで再現できることを確認します。
- 未指定、別リグのグループや未登録名の混在、事前確認後のロックで新規作成がないことを確認します。
  ルートと入れ子のネームスペースに同名の親を用意し、指定したリグの親にだけ
  `BDMainShape`の接尾辞を付けた本体が作成されることも確認します。
- util側では、事前確認や変更不要時にプラグインをロードせず、作成時だけ自動ロードすること、
  ロードに失敗してもシーンに変更がないことを確認します。
  同名の子がある場合の連番、リファレンスや未対応の置換・削除の理由、複数エラーの一括報告、
  実行途中での失敗時に作成分を取り消せることを検証します。
- `tests/typecheck/bd_ctrl_shp_editor_contract.py`で`ShapePreview`から対象ごとの`ShapeChange`、
  操作の種類とエラー理由までの型を確認します。

2026-12-17の工程3-2では、Maya 2025／2026／2027の対象テストが各109件通過し、
Pyrightは各エラー・型警告0件でした。単体テスト284件とBlackの確認も通過しました。
Maya 2026の`mayapy`では、UIを開かずに選択中のjointとtransformを登録し、事前確認、
初回のプラグインロード、2件の一括作成、Undo／Redoを確認しました。
さらに128件を含むグループに続けて2回Cubeを指定し、1回のUndoで全ての作成分が消え、
Redoで128件が復元されること、操作前に選択した2件が維持されることを確認しました。

工程3-3以降は次の挙動を検証する予定です。

- **一括操作**　ロック、リファレンス、復元に未対応の構成を含めて削除を試し、該当する
  対象名と理由がまとめて示され、全件が元のまま残ることを確認します。途中失敗時の巻き戻しと、
  一括削除を1回のUndoで取り消し、1回のRedoで再現できることも検証します。
- **削除と復元**　個別に色と形状を変えたCubeで`None`を選びます。Cubeが唯一の子なら
  親と登録位置が残ること、別のshapeが同居する場合は管理対象外のshapeも残ることを確認します。
  リグを切り替えて戻り、再作成で各Cubeの名前、色、形状が復元されることを確認します。
- **Maya本体での選択と同期**　検索中にグループを選んでCtrlで一部を外し、表示OFFでも
  `window.selected_controllers()`の対象だけが変わることを確認します。親の選択、開閉状態、
  スクロール位置を保ち、外部操作やUndo／Redoで`None`・`Cube`・`Mixed`の表示を更新しても
  編集を再実行しないことを確認します。
- **ホイールと設定**　フォーカスの有無と「未フォーカス時のホイール編集」のON／OFFを
  組み合わせ、編集可能時はホイールで`None`からCubeを作成でき、逆方向では削除されない
  ことを確認します。プルダウンで`None`を選ぶと即時削除されること、再起動後に分割位置と
  ホイール設定が復元されることも確認します。

### 工程2-5の検証計画

工程2-5-1の[検索用Python API](bd_ctrl_shp_editor.md#2-5-1-検索条件とpython-api)は
次のテストで検証します。

- `tests/unit/test_bd_ctrl_shp_editor_search.py`で、3つの検索対象、大小文字、空白、語順、
  祖先名と短名にまたがるAND検索、深い階層、空グループと欠損の扱いを確認します。
- `tests/maya/test_bd_ctrl_shp_editor.py`で、リグと親による範囲指定、ツリー順、改名・移動・
  削除・Undoへの追従、検索前後で登録とMayaの選択・Undo履歴が変わらないことを確認します。
- `tests/typecheck/bd_ctrl_shp_editor_contract.py`で、`SearchTarget`と両検索APIの戻り値の型を確認します。

2026-12-16にMaya 2025／2026／2027でエディター関連のテストと型検査を実施しました。
各版の`mayapy`でもガイドの使用例を実行し、エディターのUIモジュールを読み込まずに
左右の手を検索し、左手だけに絞り込めることを確認しました。

工程2-5-2の[検索欄と表示の復元](bd_ctrl_shp_editor.md#2-5-2-検索欄と表示の復元)は
`tests/maya/test_bd_ctrl_shp_editor.py`の`test_tree_search_*`で検証します。

- 検索語や対象を変えても既存の行を使い、0件の案内は行に含めません。Ctrl＋F、Enter、
  Esc、クリアボタン、検索中の開閉を確認します。
- 手動で閉じた枝は通常の更新で開き直さず、改名によって新たに一致した行までの祖先を開きます。
  削除とUndo／Redoで、欠損行の有効状態や検索結果も更新します。
- 検索中に別のリグへ移り、先頭に行を挿入してから解除します。リグごとに通常時の開閉と
  先頭行が戻ること、先頭行を失った場合も以前のスクロール量を使うことを確認します。
- 検索対象を変更して新規シーンとウィンドウの再表示を試し、検索文字列が残らないことを確認します。

2026-12-16にMaya 2025／2026／2027本体のフローティング表示とドッキング表示で検索を確認しました。
Maya 2025では専用の設定フォルダーでMaya自体を再起動し、同名グループの移動方法と検索対象が
それぞれ復元されることも確認しました。

工程2-5-3の[選択の復元とMayaとの同期](bd_ctrl_shp_editor.md#2-5-3-選択の復元とmayaとの同期)も
`test_tree_search_*`で検証します。直接選んだ行、Qtの各行の選択状態、編集対象の順序、
Mayaの選択とUndo履歴を区別して照合します。

- 検索前にCtrlで一部を外し、検索対象を変えて0件にしてから解除します。
  検索だけではMayaに書き戻さず、元の部分選択と順序を復元します。
- 折りたたんだ親の再選択、1行だけ残ったときの再クリック、Ctrlによる部分解除、
  Shiftと左ドラッグによる範囲選択で、検索から外れた行が加わらないことを確認します。
- Mayaで一致行と対象外の行を混ぜた場合は、一致行だけを選択順に反映します。
  選択通知の直後に検索を解除する場合、同じ選択の再通知、未登録のノードだけを追加する場合も検証します。
- 改名・削除とUndo／Redoに合わせて対象を再判定し、リグの切替で同名の別の行を選択しないことを確認します。

2026-12-16にMaya 2025／2026／2027本体で左右6件を選択し、`L_`で絞り込みました。
0件を経て解除すると元の順序で6件に戻り、検索中に親を選び直すと左3件のままになることを確認しました。
左右の手をMayaで選んだ場合は、検索に一致した左手だけが解除後もツリーに残りました。

工程2-5-4の[検索中のグループ操作と移動](bd_ctrl_shp_editor.md#2-5-4-検索中のグループ操作と移動)では、
`test_tree_search_*`とutil側の`tests/ui/test_middle_drag_reorder_tree.py`で次の操作を確認します。

- 右クリックメニューの有効条件、検索に一致しない新規登録、表示中の行だけの登録解除を確認します。
- 異なる親から項目をまとめ、初期名だと検索結果が0件になる場合も入力欄を表示します。
  名前の確定とEscの両方で検索条件を再適用し、Escでは初期名のグループが残ることを確認します。
- 非表示の子を含む枝を移し、移動先で隠れている同名グループも連番付与と再帰統合の候補に含めます。
  移動の確定と、ドラッグや確認の取り消しで、検索解除時の選択を比較します。
- 非表示の兄弟を挟む行間、グループ中央、最終表示行の下、ツリー下部の空白への移動を検証します。
  表示順が変わらない場合は、複数行を選んでいても移動を通知しません。
- 閉じた親にすぐドロップすると、親の名前で検索に新しく一致する子が増えた場合も、
  親を閉じたまま表示対象だけが更新されることを確認します。

2026-12-16にMaya 2025／2026／2027本体で`L_A, R_A, L_B, R_B, L_C, R_C`を`L_`で絞り込み、
`L_C`を`L_A`の下端と`L_B`の上端からそれぞれ同じ挿入ラインへ移しました。どちらも全体の順序が
`L_A, R_A, L_C, L_B, R_B, R_C`になり、元の並びで`L_A`を`L_B`の直前へ移す操作では
順序が変わらないことを確認しました。末尾への追加、自動展開前の2回の点滅、自動スクロール、
Escでの復元、グループ作成とF2での改名後の再検索も確認しました。

工程2-5-5の[コントローラーの表示切り替え](bd_ctrl_shp_editor.md#2-5-5-コントローラーの表示切り替え)は
`tests/maya/test_bd_ctrl_shp_editor.py`の`test_tree_show_controllers_*`と
`test_tree_hidden_controllers_*`で検証します。

- 初期表示と目のアイコンの配置、リグやシーンの切替、再表示時の設定復元を確認します。
  アイコンの描画領域が16×16で、ONとOFFで表示が変わることを検証します。
- グループのみの表示でも、検索条件に合う子の祖先を残し、配下の一括選択とCtrlでの部分解除、
  検索解除時の選択順と開閉状態の復元を確認します。Mayaで個別選択しても親を開かず、
  スクロール位置を維持し、表示を戻すと選択中のコントローラー行が分かることを確認します。
- 非表示の個別選択は登録解除、グループ作成、移動の対象に含めません。グループを選んで
  登録、グループ化、解除、移動した場合は、非表示の子の所属と空グループの判定を照合します。

2026-12-16にMaya 2025／2026／2027本体のフローティング表示とドッキング表示で確認しました。
コントローラーだけを持つ親の展開矢印がOFFで消え、ONに戻すと開いていた枝と閉じていた枝が
それぞれ元の状態に戻りました。Maya 2025では専用の設定フォルダーでMaya自体を再起動し、
表示設定、検索対象、同名グループの移動方法が個別に復元されることも確認しました。

### 工程2-6-1 リストの配置と登録案内（2026-12-16〜17）

`tests/maya/test_bd_ctrl_shp_editor.py`の`test_tree_compact_filter_layout`で「フィルター」の
範囲と配置、入力欄の高さ、矢印を除いた領域に「コントローラー」が収まることを確認します。
`test_tree_empty_registration_message`で登録・解除と空グループの作成・解除を行い、
未登録の案内、検索結果0件、グループだけの表示で0件の場合を区別します。

Maya 2025／2026／2027本体で、フローティング時とドッキング時の表示を確認しました。
検証環境ではネームスペース、検索対象、検索欄はいずれも高さ16pxで、検索対象の幅は78pxです。
文字領域58pxに対して最長の候補は54pxで、検索欄のクリアボタンも表示されました。
メニューでは見出しの文字だけが通常の項目より薄く表示されることを確認しました。

標準のQt環境でエディターのテストが各95件、通常のWindows一時フォルダーと
`QT_QPA_PLATFORM=offscreen`を使った全件実行が各1,026件通過しました。
サンドボックス内の全件実行で発生したbdChannelBoxのプリセット保存などの失敗は、
この環境での再実行では再現していません。単体テスト284件、Black、3バージョンの
Pyrightとutilの`verify.cmd`も通過しました。

#### 共通のGroupBoxへの切り替え（2026-12-17）

「フィルター」を`bd_util.ui.GroupBox`に変更後、Maya 2025／2026／2027本体で同じ画面の
見出しの不透明度を100%と70%に切り替えて比較しました。未登録、登録済み、検索中、
ドッキング時のいずれも、画像の差分はタイトルの文字に収まりました。枠線、背景、入力欄、
目のアイコンとそのラベルには差がありません。変更前後で右クリックメニューの画像も一致しました。

エディターのテストは3バージョンで各95件、単体テストは284件通過しました。
util側では`tests/ui/test_group_box.py`と`tests/ui/test_path_actions.py`で
共通の不透明度、配色変更後の再描画、子ウィジェットへの影響を検証します。

### 工程2-6-2 全選択とショートカット（2026-12-17）

`tests/maya/test_bd_ctrl_shp_editor.py`の次のテストで、
[全選択とショートカット](bd_ctrl_shp_editor.md#工程2-6-2-全選択とショートカット)を確認します。

- `test_tree_menu_actions`で「選択」の位置と9操作のキー表示、無効な項目の表示を確認します。
- `test_tree_shortcuts_*`で空白クリック後の登録、登録解除後のノードの維持、グループの作成・
  改名・解除、展開と折りたたみを確認します。検索欄と改名欄ではCtrl＋Aで文字だけを選択し、
  ツリーの無効な操作やキーの自動リピートで階層が変わらないことを検証します。
- `test_tree_select_all_*`で、メニューとCtrl＋Aの両方から検索中や表示OFF時の全選択を行い、
  選択順、折りたたんだ枝、スクロール位置、欠損行、選択対象がない場合の挙動を確認します。
  空グループだけを選んだときはMayaの選択を維持します。

Maya 2025／2026／2027で、エディターのテストが標準のQt環境と
`QT_QPA_PLATFORM=offscreen`で各103件、単体テストが284件通過しました。
Blackと各バージョンのPyrightも通過しました。

3バージョンのMaya本体でも、未登録時の3行の案内、メニュー右端のキー表示、登録、
グループ操作、全選択を確認しました。折りたたみ時は最上位を含む5件、グループだけの
表示で4件、さらに`R_hand`で検索すると1件がMayaの選択と一致しました。
ドッキング後もCtrl＋Rで登録した行をCtrl＋Shift＋Rで解除でき、シーン上のノードは残りました。

### 工程2-4-3の調整　解決方法の切り替えと自動展開の予告（2026-12-16）

Maya 2025 / 2026 / 2027の実画面で各114項目を確認しました。確認画面でプルダウンを
切り替えると、同じ一覧に移動先が表示され、実行ボタンと統合時の注意文も切り替わります。
手動でウィンドウと列幅を広げた後も、一覧とボタンの位置は変わりません。
別プロセスで同じ検証用プロファイルを開き、最後に実行した統合が初期選択になることと、
連番1件・統合31件の切り替えで縦スクロールの有無による列幅の変化がないことも確認しました。

自動テストではシーンやネームスペースを変えても同じ設定を使い、確認の取り消しや
確認後の移動中止では設定を書き換えないことを検証します。ドラッグ中の枠は実画面で
約15ミリ秒ごとに描画結果を調べ、表示、非表示、表示、非表示、表示の順で展開しました。
util側では待機時間が短い場合の回数調整や、枠が消えている間のドロップも検証します。

単体テスト全279件、Black、3バージョンのPyrightが通過しました。
`test_bd_ctrl_shp_editor.py`は標準のQt環境とoffscreenで各バージョンとも51件が通過しました。
util側の`verify.cmd`も成功し、各バージョンでQtテスト1,324件とMaya UIテスト1,089件が
通過しました。

### 工程2-4-3の同名グループの確認と操作補助（2026-12-16）

自動テストでは、複数の名前が重なった場合の一括確認、連番付与と再帰統合、統合先の
既存の行とCtrlで外した行の選択状態、確認中に同名のグループを作り直した場合の中止を
検証します。ロングネームが画面の幅を超える場合の横スクロールと、既定のキャンセルも対象です。

Maya 2025 / 2026 / 2027の実画面で各111項目を確認しました。`Body / Arm`を`Leg`へ移すと、
連番では`Leg / Arm1`の1件、統合では`Leg / Arm`と配下の`L`と`R`の計3件が表示され、
選んだとおりに移動しました。Enter、Esc、閉じるボタン、キャンセルでは移動しませんでした。
ドラッグ中に閉じたグループにカーソルを置いて2階層を順に展開し、移動先までの経路だけが
開いたままになること、上下端で自動スクロールした後にEscで元の位置に戻ることも確認しました。

当初、Maya 2026では全項目を通過した後の終了時に`0xC0000409`が発生しました。
ドラッグ中のイベント監視を関連ウィジェットに限定し、子メッセージボックスを使わない
確認画面ではその監視を省きました。連番と統合の確認画面をそれぞれ約6秒開いたままにしてから
操作する条件で再検証し、3バージョンとも正常終了しました。

単体テスト全279件、Black、3バージョンのPyrightが通過しました。
Mayaの全件実行は`QT_QPA_PLATFORM=offscreen`で各976件が通過しました。
`test_bd_ctrl_shp_editor.py`の45件は標準のQt環境でも3バージョンすべてで通過しました。
util側の`verify.cmd`も成功し、各バージョンでQtテスト1,313件とMaya UIテスト1,089件が
通過しました。

サンドボックス内で一時フォルダーのパスが長い場合、Maya 2025で`bdChannelBox`の
プリセット準備に失敗しました。pytestの`--basetemp`に短い新規パスを指定して関連24件が
通過することを確認し、全件の検証には通常の一時フォルダーを使いました。

### 工程2-4-2の中ボタンドラッグ（2026-12-15）

Maya 2025 / 2026 / 2027の実画面で各91項目を確認しました。`Body`直下への挿入ラインと、
閉じた`Body`に入れるときの枠を確認しました。`Arm`から左手だけ選択を外し、
Maya側で登録外のノードを選んでから、左腕の行を中ボタンで`Body`に移しました。
`Body`は閉じたままで、展開すると左手を含めた`Arm`が末尾にあり、左手は未選択のままでした。
Mayaの選択、DAG、直前のUndo項目も変わりませんでした。

欠損中の`arm`と同名に`hand`を改名した場合、Undo用に非表示になった登録の分だけ
挿入位置がずれる問題をテストで再現しました。事前確認と移動の両方を修正し、表示どおりに
移動した後、Mayaで改名と削除をUndoすると両方の登録が正しい位置に現れることを確認しました。

単体テスト全279件、Black、3バージョンのPyrightが通過しました。Mayaの全件実行では
`QT_QPA_PLATFORM=offscreen`で各967件が通過しました。上記の挿入位置の修正と
テスト3件の追加後、`test_bd_ctrl_shp_editor.py`は標準のQt環境とoffscreenの両方で
3バージョンとも各39件が通過しました。util側の`verify.cmd`も成功し、各バージョンで
中ボタンドラッグの12件を含むQtテスト1,298件とMaya UIテスト1,089件が通過しました。

### 工程2-4-1の移動結果の事前確認と同名グループの処理（2026-12-15）

単体テストでは、移動先の既存グループを優先し、移動元同士だけで名前が重なる場合には
引数を逆順に渡してもツリー順で先のグループが残ることを確認します。同時に移す別の名前を
避けた採番、確認後の変更を反映した再判定、1,100段の子グループを含む統合も対象です。

Maya 2025 / 2026 / 2027で、欠損した登録を含めて移動してもDAG、選択、Undo履歴が変わらず、
ノード削除をUndoすると移動先で同じ登録が有効になることを確認しました。各バージョンの
`mayapy`で[操作ガイドの例](bd_ctrl_shp_editor.md#移動結果の事前確認と同名グループの処理)も
実行し、エディターのUIを読み込まずに連番1件・統合3件を確認して統合できました。

単体テスト全279件、各バージョンの`test_bd_ctrl_shp_editor.py`各32件、PyrightとBlackが
通過しました。Mayaの対象テストでは`QT_QPA_PLATFORM=offscreen`を指定しました。

### 工程2-3のグループ選択とMayaの同期（2026-12-15）

Maya 2025 / 2026 / 2027の実画面で各74項目を確認しました。折りたたんだまま
`Body`から`Leg`までをShiftクリックで選び、中央の`Arm`をCtrlクリックで外しても、
ほかの2グループの選択と開閉状態が保たれました。`Arm`を単独で選択した後は、
左手だけを外し、さらに右腕のグループを外しても、左腕の選択が残りました。

個別に選んだ右手に親グループを追加した場合も、右手はMayaの選択順の先頭に1回だけ
現れました。Mayaで左右の腕の全件を選び直すと、ツリーではコントローラー行だけが
選択されました。グループの解除、ドック切替、閉じて再表示、reload後の作成も確認しました。

単体テスト271件、Black、3バージョンのPyrightが通過しました。Mayaの全件実行は
`QT_QPA_PLATFORM=offscreen`で各960件が通過しました。空グループが残る場合の解除と、
登録外のノードだけが選択に加わる場合の同期を調整した後、`test_bd_ctrl_shp_editor.py`の
各29件が通常環境とoffscreenの両方で通過しました。

### 工程2-2の右クリックメニューと空グループ削除（2026-12-15）

Maya 2025 / 2026 / 2027の実画面で各56項目を確認しました。4つの見出しと項目の配置、
メニューからの登録・解除、削除で空になる親を含めた5件の表示順、確認画面の初期状態を
確認しました。No、Enter、Esc、閉じる操作では構成が変わらず、Yesで空グループだけが
削除されました。両パッケージのreload後の再表示とグループ作成も確認しました。

Maya 2025の`mayapy`でも、エディターのUIを読み込まずに`can_add_selection()`で
登録の可否を調べ、`empty_groups()`と`Group.long_name`で5件を確認しました。
`remove_empty_groups()`の実行後は、欠損した登録とその親の`Leg / L`、`Leg`が残りました。

単体テスト全271件、3バージョンの`test_bd_ctrl_shp_editor.py`各23件、
3バージョンのPyrightとBlackが通過しました。Mayaの全件実行も
`QT_QPA_PLATFORM=offscreen`で3バージョンとも各954件が通過しました。
util側の`verify.cmd`も成功し、各バージョンでQt 1,286件とMaya UI 1,089件が通過しました。

### 工程2-2の検証結果（2026-12-14）

Maya 2025 / 2026 / 2027の実画面で、各48項目を確認しました。親グループの作成、
右クリックからの改名・空の子グループ作成、子への登録、ツリー全体の開閉、Shiftクリックによる
枝の開閉と範囲選択、グループ解除、ドック切替、閉じて再表示を含みます。
`bd_tools.reload_package(reload_util=True)`で両パッケージを再読み込みした後、
新しいツリーでグループを作成できることも確認しました。

Maya 2027では、標準の`QTreeWidget`でも合成マウスイベントにShiftを指定するだけでは
範囲を選択できませんでした。検証用ウィンドウのスレッドでShiftキーを押した状態も再現し、
先頭行から3行目までを選ぶと、ツリーとMayaで同じ3件が選択されることを確認しました。

Mayaの全件実行は`QT_QPA_PLATFORM=offscreen`で3バージョンとも各949件が通過しました。
開閉状態と改名の検証を追加した後、`test_bd_ctrl_shp_editor.py`は3バージョンとも
各19件が通過しました。単体テスト全268件、3バージョンのPyright、Blackも通過しました。
util側でも`verify.cmd`が成功し、各バージョンでQtとMaya UIの専用テストが
合計2,368件通過しました。

### 工程2-1の検証結果（2026-12-14）

単体テスト全268件（階層操作4件を含む）と、Maya 2025 / 2026 / 2027の
`test_bd_ctrl_shp_editor.py`各15件が通過しました。3バージョンのPyrightとBlackの
チェックも通過しました。Maya 2025の`mayapy`では[使い方](bd_ctrl_shp_editor.md)の
Python例3件を実行し、ツールのUIを読み込まずに登録・並び替え・一括選択を確認しました。

### 第1段階の検証結果（2026-12-14）

Maya 2025 / 2026 / 2027の実画面で、各25項目を確認しました。ルートと別リグの同名行の
切替、リスト外を選んだ後の同じ行の再クリック、改名・削除とUndo、登録解除、ドッキング、
浮動表示への復帰、閉じて再表示、reloadを含みます。メニューの`initial`、`shelf`、
`tearoff`も各バージョンで通過しました。

Windows標準のQt環境での全件実行は、既存のbdChannelBoxのクリップボード関連テストで
失敗・中断しました。Maya 2025での単独再実行では検索欄のテストが通過し、パスのコピーは
2ケース中1件が失敗しました。`QT_QPA_PLATFORM=offscreen`での関連ファイルの再実行は
60件成功・2件失敗、同じ設定での全件実行は3バージョンで各939件が通過しました。
リスト行の生成処理を調整後、エディターの対象テスト各8件と上記の実画面検証を再実行しました。

ルートを空欄で表示する変更後は、切替のテストを加えた各9件が3バージョンで通過しました。
Maya 2025の実画面でも、別のリグからプルダウンの先頭の空欄をクリックして
ルートの登録一覧に戻れることを確認しました。

## bdChannelBoxと独立ツールのMaya本体検証

`scripts/test_bd_channel_box_maya.py`は、末尾ノードを基準にする選択追従と、
現行の揃える・ロックのサブメニュー、Step設定順を検証します。
現行メニューの自動回帰には`tests/maya/test_bd_channel_box*.py`を、独立ツールの
選択追従・値操作・dock lifecycleには`tests/maya/test_bd_transform_set_windows.py`を使用します。

リポジトリ直下から専用runnerを実行します。
`--maya-version` は2025 / 2026 / 2027を
指定でき、`--util-root` を省略すると環境変数またはsiblingのutilを使用します。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -B `
    scripts/test_bd_channel_box_maya.py --maya-version 2025 --timeout 180
```

ドックの背面タブでの休止と前面復帰だけを確認する場合は、`--inactive-tab-only`を追加します。
背面での選択変更、時刻変更、属性追加、Undo／Redoの処理と接続元ロックの定期確認が
止まることを計測し、復帰時に最新の選択・値・属性が一度で表示に反映されることを確認します。
タブ切替を繰り返したときの監視数、フローティング表示、背面での終了も対象です。
`tests/maya/test_bd_channel_box_dock.py`では、復元先をQtのタブに置き換えて背面復元を確認します。
Maya再起動の確認では、別タブを前面にした配置を保存し、再起動後も別タブが前面であることを確認します。
背面中に選択・時刻・属性値を変え、監視登録と行更新が0回であることを確認します。
bdChannelBoxを前面に出すと、監視登録と行更新がそれぞれ1回実行され、現在の状態が表示されます。
前面のままビューポートへフォーカスを移し、選択追従も確認します。

アニメーションの再生・停止に連動した休止を実画面で確認する場合は、`--playback-only`を
追加します。Mayaのフレーム進行と再生中のQtイベント処理を確認したうえで、実際の属性読取りを
`PlugsStore._read_state()`で数えます。`result.json`の`visible_playback_plug_reads`は0、
`visible_playback_stop_row_updates`は1が期待値です。再生開始時の名前欄Bindingの解放は
開始時の処理として数えます。停止中に手動でフレームを移動した場合は値が追従し、背面での停止後は
前面に戻した時点で同期します。

`test_bd_channel_box_dock.py`のスタンドアロンテストは`playingBack`の状態変化を模擬し、
実際のMayaの時刻・選択・コールバック解除を使って検証します。再生中の前面化、停止直後の
再開や背面化、閉じる操作とreloadで保留中の復帰が残らないことを確認できます。

属性行と共通ヘッダーの高さを変更したときは、次の回帰テストを使います。

- `test_bd_channel_box_table_updates.py::test_attribute_rows_match_compact_pitch_and_keep_direct_input`
  で、値編集・表示とロックの行高、大きなフォント、直接入力欄の位置・寸法と値の確定を確認します。
- `test_bd_channel_box_search.py::test_common_header_combines_compact_rows_and_setup_buttons`
  で、共通3行の高さと行間、モード切替、プリセット編集ボタンの収まりを確認します。

実画面ではMayaの環境設定で表示倍率を変更して再起動し、100%と150%で確認します。
同じノードを選択して隣り合う属性行の上端の差を測ります。標準Channel BoxとbdChannelBoxは
100%でともに16論理px、150%でともに24論理pxです。上部3行の行間はどちらの倍率でも2論理pxです。
数値の直接入力、Stepの上下ボタン、Slider、ロック、上部のプルダウンとプリセットの
新規作成・名前変更を実際に操作し、入力中の文字とアイコンの描画も確認します。

名前欄と操作時の警告を検証する場合は、同じコマンドへ`--name-only`を追加します。
名前欄の描画・Enter確定・フォーカスと、外部改名時の警告アイコンを確認します。
正常な値変更、対象の除外、入力の拒否を実行し、警告の件数と属性一覧の高さも確認します。
自動テストでは`bd_channel_box_warnings`がMayaのコマンド出力から`[bdChannelBox]`の警告を採取します。
数値ドラッグのテストでは、同じ除外理由を1回のドラッグにつき1件と数えます。
bdChildCompensatedSetの移動・回転タブと浮動・ドックのサイズを実Mayaで確認する場合は
`--child-set-only`を追加します。Maya再起動後のタブとサイズまで検証する場合は
同じオプションに`--prepare-restart`を付け、出力された検証ディレクトリを
`--restart-from`へ渡してもう一度実行します。
bdRotationPreservingPoseについては`--pose-set-only`で浮動表示、Mayaへの
ドッキングと再利用を確認します。同じオプションで2段階の再起動検証もできます。
接続属性の入力だけを検証する場合は`--connections-only`を追加します。
通常時間キー・SDK・Animation Layerの実画面入力とAuto Key ON／OFF、
tooltip、constraintの入力禁止、Undo／Redo、時刻変更でのSlider終了を確認します。
同じ検証は通常の全工程にも含みます。

共有カスタムフィルターの管理画面と表示・値入力を検証する場合は、
独立した`--custom-filters-only`工程を実行します。

標準属性追加とComboBoxの全件表示だけを確認する場合は、同じrunnerへ
`--standard-options-only`を指定します。標準追加の保存・破棄、前後の合成と重複除外、
25件の全件表示と画面を超える候補のスクロールを実Mayaで確認し、画像を保存します。
`tests/maya/test_bd_channel_box_standard_options.py`は、型別のUI状態・保存・破棄・型削除、
手動登録から除外した属性の標準追加、sceneとUndoの不変を検証します。
モデルと合成は、schema 1/2の読込、schema 3の保存・複製、3条件と前後の全組合せ、
空の手動登録、表示フラグの追従と複数選択の基準を関連unit・Maya testで固定します。

2026-11-01のMaya 2025本体確認では、最小幅340pxの設定、保存・破棄、前後合成と重複除外、
25件の全件表示と1000件の末尾までのスクロールが成功しました。画像は
`64-standard-attribute-controls.png`・`65-combo-popup-all-items.png`・
`66-combo-popup-screen-limit.png`へ保存します。WindowsではQt標準のpopupがタスクバー領域も
使うため、画面端は`screen.geometry()`で検証し、作業領域との差は診断へ残します。
操作とUI破棄の成功結果は保存されましたが、検証用Mayaの終了はプラグイン解放後に
240秒の待機上限へ達しました。runner全体の成功とは区別し、終了処理の原因は未特定です。

同日の自動検証は、toolsのBlack・3 versionのPyright・unit 159件、utilの`verify.cmd`が成功です。
toolsのMaya runtimeは各versionで全855件を実行し、846件が成功しました。残る9件は
MayaがKeyableとChannelBoxを排他的に変更するテストデータと、旧JSON形式の期待値が原因でした。
テストを修正し、追加した分類境界3件と設定UIを含む関連22件を各versionで再実行して全件成功しました。
サンドボックスの一時領域にアクセスできない実行は除き、通常の一時領域で確認しています。

2026-11-01に、利用者から標準属性追加とComboBox全件表示が問題なく動作すること、
コミット・プッシュの完了、今回の拡張を完了とする旨の報告を受けました。
利用者の確認Maya versionと個別の操作条件は未申告です。参照commitはtoolsが`5922438`、
utilが`1c3f0b3c`です。今回の追記は利用者確認と完了状態の記録で、新たなruntime testは実施していません。
開発時の自動検証・専用Maya終了待ちの結果と利用者報告を区別し、機能開発は完了として扱います。
維持事項は[完了記録](bd_channel_box.md#標準属性追加とcombobox全件表示の完了記録)を参照してください。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -B `
    scripts/test_bd_channel_box_maya.py --maya-version 2025 --custom-filters-only --timeout 300
```

検証用の共有JSONを2件作成して登録し、管理画面の一覧・順序変更・ON/OFFと
Attribute Filterへの反映を確認します。非表示属性をJSONの順に表示して値編集・Undoを行い、
定義にないjoint型では`keyable + channelbox`へ戻る案内と表示行を確認します。
同じ工程で設定モードのJSON保存、QToolBoxの切替、候補の所属操作とドラッグ複数選択、
表示順一覧の複数選択・上下移動・除外も実画面で確認します。
ノード未選択での型直接選択と属性順の編集、型固定中の選択変更、20×20アイコンと
属性検索の配置、複製ボタンを含む管理画面も確認して撮影します。新規作成の`fileNew.png`と
型削除の`RS_delete.png`の20×20描画、ComboBox右隣の配置と下書きだけの削除も確認します。上下アイコンの
取得可否を記録し、代替リソースを含めて描画できることを確認します。
表示順一覧の範囲選択はクリックとShift＋下矢印のキー入力を使い、OS側の修飾キー状態に
依存する合成マウス入力を避けます。
設定モードは`tests/maya/test_bd_channel_box_custom_filters.py`で標準5条件、非表示属性の
JSON登録、保存後のCustom表示、sceneとUndo履歴の不変を確認します。
設定画面からの新規作成、`_copy`初期名での全型複製、未保存確認キャンセル時の未作成、
未ロード型を含むノードなしの編集、保存済み候補の除外・再追加も検証します。
QToolBoxのページ切替と選択・検索・スクロール位置の保持、絞り込み候補の範囲選択と所属変更、
スクロール外の候補、候補外の既存pathと別ノード型の保持、0件時の空配列も確認します。
一括操作では保存前に共有JSON・scene・Undoが変わらず、保存後の再読込で反映されることを
確認します。候補数が多い場合も、各候補の変更ごとに画面全体を再構築しないことを確認します。
`test_bd_channel_box_filter_dialog_paths.py`は、新規・追加の初期フォルダーを、各段の現在行と
設定画面の編集対象から取得すること、複数選択・選択解除・読込エラー・親消失を検証します。
保存・破棄で対象が変わった場合も、確定後の現在行を参照することを確認します。
操作位置は確認前の値を引き継ぐこと、作成・改名がutilの配置APIへ同じ起点を渡すことも検証します。
対象なし・親消失時はprefs内の`bd_channel_box/custom_filter/`配下の
`preset_group`・`preset`・`filter`を作成し、消失した共有先は再作成しません。
複製は元JSONのフォルダーと`_copy`初期名を維持します。
共通ヘッダーのMode・プリセット・Attribute Filterの順序と横線、3行のラベル・選択欄の左端を確認します。
幅340／520pxでモード・検索表示を切り替えても列位置を維持し、リサイズに追従することを検証します。
設定時だけプリセットの新規作成・名前変更を同じ行に表示し、全体操作は横線の下に置きます。
Maya本体でも3モードの配置を検証し、`preset-header-*.png`へ保存します。
Maya本体では新規・リネームの4ボタンから実際のモーダル画面を開き、接続モニターごとの
左上・右下で外枠まで収まること、保存画面がQt版であることを確認して撮影します。
設定画面は右寄せの全体保存・破棄・管理、プリセット行とフィルター行の新規作成・名前変更を確認します。
`test_bd_channel_box_presets.py`では、全Mode共通のプリセット行、ON/OFFを含む候補の切替、
構成と属性定義の共通保存・破棄、未保存時の切替取消、複数選択中の現在行に基づく下段表示を確認します。
データ層では相対参照による共有、同一JSONの複数参照、個人設定の選択復元、旧登録の移行を検証します。
三種類とも実ファイル名の大文字小文字が表示へ保たれ、JSONに別の表示名を保存しないことを確認します。
旧filter version 1の読込と明示保存時のversion 2移行、未知形式・重複キーの拒否も検証します。
改名では既知の参照元全件の更新、宛先衝突・外部更新・読取専用時の無変更、
複数ファイルの書込み途中失敗時の復旧と未保存内容の維持を確認します。
管理画面はメニュー・歯車で操作位置付近へ毎回再配置し、表示中・閉じた後も同じWindowと
手動サイズ・行選択・現在行を維持することを確認します。過大サイズは作業領域へ縮小します。
offscreenでは通常画面の外枠と、負座標の仮想画面を検証します。offscreen固有の枠のずれを
避けるため負座標の仮想画面だけは枠なしとし、nativeのタイトルバーを含む補正はMaya本体で確認します。
本体runnerでは実モニターの両端でメニューをクリックし、歯車からの再表示・サイズ保持・
過大Windowの縮小後も、`frameGeometry()`が操作した画面の作業領域内に収まることを検証します。
Maya本体のrunnerで`QR_settings.png`の取得と、アイコン・メニューから同じ管理画面を開き、
未保存編集を維持することを確認します。QToolBox内部のページと候補領域が周囲のWindow配色を
継承することも確認します。
管理ウィンドウの各段の操作と全体操作はMaya本体で指定リソース、20×20のサイズ、順序、tooltipを確認します。
説明ラベルと一覧の間に左寄せで並び、新規作成・複製後も管理画面が開いたまま作成行を選択し、
設定モードの編集対象へ反映することも確認します。
3列のQTreeWidgetはフィルター名・ファイルパス・読込状態とソート無効を検証します。
Maya本体ではWindow幅520／900pxで名前・読込状態の内容幅が変わらず、パス列だけが伸縮して
一覧の右端まで使用することと、パスの左側省略でファイル名が残り、全文をtooltipで確認できることを検証します。
Ctrl／Shiftの行選択と目のアイコンによる表示切替の独立性、連続・非連続選択の上下移動と相対順保持、
端を含む方向の無効化、複数登録の削除後にも元JSONが残ることを確認します。
目のアイコンはONの`ghostingVisible.png`・OFFの`ghostingHidden.png`の描画と、
16×16のアイコン・約20×20のクリック領域、表示状態と操作案内のtooltipを検証します。
選択内の目はON／OFFが混在した非連続選択もクリック行の反対状態へ揃え、
選択外の目は対象1件だけを変え、複数選択集合とcurrentが保たれることを確認します。
名前や余白は通常の行選択になること、Spaceで行選択と表示状態が変わらないことも確認します。
3段の一覧と操作ボタンでSpaceの予約・押下・repeat・解放がignoreされることを検証します。
Maya本体では一覧と操作ボタンへフォーカスを移し、Space長押しで実際のHotboxが表示され、
解放で閉じること、行選択・current・表示設定が変わらないことを確認します。
標準ショートカットから実行されるHotboxの開閉コマンドと表示画像も記録します。
表示切替はプリセットの下書きへ反映され、共通保存後の再表示でも復元されること、
読込エラーと表示ON/OFFが独立していることを検証します。
複製は正常な1件選択でだけ有効とし、複数選択や読込エラーを含む選択では無効であることを確認します。
全て再読込後の登録順・ON/OFFと、再読込・移動・表示切替後の選択集合・currentの維持も検証します。
読込エラーからの復旧は既存のdock testで全て再読込の操作から確認します。
パス全文・エラー理由のtooltipと、登録設定自体の読込・保存失敗だけを別ラベルに表示することも検証します。
registryの一括表示切替・解除・移動は`test_bd_channel_box_custom_filter_registry.py`で境界・相対順・
一括通知と共通保存後の設定復元を確認し、UIとMaya本体でも対応を確認します。
チェック変更と再読込では既存行とcurrentを保持し、Qtの通知処理中に行を破棄しないことも検証します。
名前変更の初期値・取消・空欄・同名、保存前のJSON不変、未保存印、保存・破棄後の表示を検証します。
`test_bd_channel_box_filter_file_dialogs.py`では保存先選択への一本化、実ファイル名からの表示名生成、
衝突時の再選択・取消、改名入力中のOK無効化、保存直前の衝突、同名候補の識別を確認します。
改名成功後は保存済みの定義を再読込なしで引き継ぎ、登録先が孤立しないことも検証します。
ファイル名の変更後も登録順・ON/OFF・各モードの選択・再起動時の値編集の選択が維持されることを
`test_bd_channel_box_filter_preferences.py`とファイル操作の検証で確認します。
型情報取得失敗は常設案内ラベルではなく共通通知へ出ることを確認します。
`test_bd_channel_box_custom_filter_context.py`では、右ボタンの押下・解放・メニュー通知を送り、
選択内の複数選択維持、選択外の単独選択、余白・空一覧での選択維持とメニュー抑止を確認します。
欠落pathを含む除外の下書き反映、保存・破棄、他型とscene・Undoの不変、メニューの終了も検証します。
設定モードのStep抑止とほかのモードの維持、検索のメニュー抑止とCtrl+C／X／V／Zも確認します。
Maya本体の同じrunnerでも右クリックの選択規則・除外・検索の編集キーを実行し、専用メニューを撮影します。
値編集の選択は`test_bd_channel_box_filter_preferences.py`で標準5項目、同名・改名・並べ替え後の
カスタムpath、利用不能・不正設定時の既定復帰、別モードからの独立性を確認します。
`test_bd_channel_box_dock.py`では再表示・配置reset・reloadと既存UI設定の共存を確認します。
Maya本体でも、表示・ロックまたは設定モードから閉じて再表示し、値編集の標準・カスタム選択を
復元する工程を実行します。
候補のCtrl／Shiftクリックと名前ドラッグによる複数選択、選択中・選択外のラジオの
適用範囲、すでにONのラジオによる一括適用を確認します。スクロール外の選択保持と
検索・標準フィルターで隠れた選択の解除、未定義型で同じ状態を再選択した際の
無変更、JSON保存前のscene・Undo不変も確認します。
上段の表示順一覧ではCtrlクリックとShiftによる範囲選択、連続・非連続選択の同時移動、
端での操作禁止、
移動後の選択保持と選択全件の除外を確認します。ノードにないpath、別ノード型の保持、
保存前後のJSONとscene・Undo履歴も確認します。
JSONの新規作成、型・属性順の保持、空定義と未定義型、外部更新時の上書き防止は
`tests/unit/test_bd_channel_box_custom_filter_editor.py`で確認します。

2026-10-23のファイル名連動・QToolBox変更は、Maya 2025／2026／2027の全runtime testが
各657件成功しました。保存済み定義の直接引き継ぎを補強した後も、追加1件を含む関連33件が
全versionで成功しています。最終suiteの収集件数は658件です。unitは79件成功し、
全versionのPyrightはerror・warning 0件、Black checkと`git diff --check`も成功しました。
Maya 2025本体は20工程が成功し、2ページの配置と同名時のOK無効化を画像でも確認しました。
結果は`%TEMP%/bd-channel-box-maya2025-7v56ypze`の`result.json`で、`success: true`・
`error: null`です。操作結果保存後の終了待ちは既知の90秒タイムアウトとなり、runnerは
専用processを終了してcode 1を返しました。操作成功と正常終了を分けて記録します。
Maya 2026／2027本体の画面操作は今回実施していません。

続く背景色・管理アイコンの調整では、Maya 2025／2026／2027の関連test各23件、
全versionのPyright、Black checkが成功しました。Maya 2025本体は21工程が成功し、
Window配色の継承、`QR_settings.png`の描画、未選択時の管理起動、メニューとのWindow共有と
未保存編集の保持を確認しました。結果は`%TEMP%/bd-channel-box-maya2025-3eo3m3j_`です。
`success: true`・`error: null`で、今回はrunner・Mayaとも正常終了し、終了codeは0です。

管理ウィンドウのアイコン化ではMaya 2025／2026／2027の関連test各7件、全versionのPyright、
Black checkが成功しました。Maya 2025本体でも指定7アイコンをすべて取得でき、22工程が成功しました。
全て再読込で登録順・ON/OFF・選択が保たれることと、左寄せの配置も確認しています。
結果は`%TEMP%/bd-channel-box-maya2025-echmk0qy`で、`success: true`・`error: null`です。
操作結果保存後の終了待ちは既知の90秒タイムアウトが再発し、runnerが専用processを終了したため
終了codeは1でした。操作成功とアプリケーションの正常終了を分けて記録します。

2026-10-24の管理一覧の3列化・複数選択では、Maya 2025／2026／2027の全runtime test各673件、
unit 79件、全versionのPyright、Black checkが成功しました。
チェック変更・再読込時に既存行を保持する修正後、
Maya 2025の関連82件も再実行して成功しています。
Maya 2025本体は24工程が成功し、上部の7アイコンと3列一覧、読込エラーの行表示、
複数登録の移動・再読込・解除、表示チェックと選択の維持を確認しました。
保存先選択の戻り値だけを固定して新規作成・複製の完了経路を通し、管理画面が開いたまま
作成行を選択し、設定モードの編集対象へ反映することも確認しました。
画像は`43-custom-filter-manager.png`と`43b-custom-filter-manager-multiple.png`です。
結果は`%TEMP%/bd-channel-box-maya2025-qgwri6hx`で、`success: true`・`error: null`です。
操作結果保存後の終了待ちは既知の120秒タイムアウトとなり、runnerが専用processを停止して
終了code 1を返しました。専用processが残っていないことも確認しています。

続く列幅の自動配分では、Maya 2025／2026／2027の管理画面関連test各3件、全versionのPyright、
Black checkが成功しました。Maya 2025本体は25工程が成功し、Window幅520／900pxで
一覧の表示幅494／874pxを右端まで使用することを確認しました。名前列61px・状態列52pxを保ち、
パス列だけが381pxから761pxへ伸縮しています。パスの省略表示と全文tooltipも確認しました。
結果と画像は`%TEMP%/bd-channel-box-maya2025-s7g1m231`です。
`success: true`・`error: null`で、今回はrunner・Mayaとも正常終了し、終了codeは0です。

目アイコンへの変更では、Maya 2025／2026／2027の全runtime test各678件、unit 79件、
全versionのPyright、Black checkが成功しました。最終的なアイコンと本文の間隔調整後も、
管理画面の関連8件を全versionで再実行して成功しています。
クリックの確定・中断、ドラッグ・grab解除、ダブルクリック、Spaceの長押し、選択・current・
スクロールの保持、登録変更後のパス対応、読込エラーとの独立性と設定復元を検証しました。
Maya 2025本体は26工程が成功し、指定アイコン、クリックとSpaceでの1件切替、複数選択の保持、
ON/OFFのtooltipを確認しました。`43c-custom-filter-eye-toggle.png`で両状態の描画も確認しています。
最終結果は`%TEMP%/bd-channel-box-maya2025-_baxgi7r`で、`success: true`・`error: null`です。
操作後の終了待ちは既知の90秒タイムアウトとなり、runnerが専用processを停止してcode 1を返しました。
操作の成功と本体の正常終了を分けて記録します。

続く目の一括切替・Space専用処理の撤去・パス左側省略の調整では、
Maya 2025／2026／2027の全runtime test各682件、unit 79件、全versionのPyright、
Black checkが成功しました。混在する非連続選択をクリック行の反対状態へ揃えること、
選択外は1件だけを変えること、保存・通知が各一度で完了することと設定復元を確認しました。
標準のSpace入力と長押しでは表示設定を変更しません。
Maya 2025本体も26工程が成功し、一括ON／OFF・選択外の単独切替・選択とcurrentの保持、
状態と対象件数のtooltipを確認しました。520px幅ではパスの左側を省略してファイル名を残し、
900px幅では全文を表示しています。両幅の画像とON／OFFのアイコン描画も確認しました。
結果は`%TEMP%/bd-channel-box-maya2025-jv6to2v7`で、`success: true`・`error: null`です。
操作後の終了待ちは既知の90秒タイムアウトとなり、runnerはcode 1を返しました。
専用process（30272）の終了を確認し、操作結果と終了待ちを分けて記録しています。

さらにSpaceをMayaへ受け流す調整では、Maya 2025／2026／2027の全runtime test各690件、
unit 79件、全versionのPyright、Black checkが成功しました。
一覧と全7操作ボタンでSpaceのShortcutOverride・押下・repeat・解放を受け流し、
行選択・現在行・表示設定を変更せず、ボタンも実行されないことを検証しています。
Maya本体も全versionで各27工程が成功しました。一覧と操作ボタンの両方にフォーカスを移し、
Space長押しで標準HotboxのWindowが表示され、解放で非表示になることを確認しました。
Mayaの割当から`hotBox`と`hotBox -release`が実行され、選択・current・ON/OFFが維持されています。
2025の一覧、2026／2027の操作ボタンから表示したHotboxの保存画像も確認しました。
結果はそれぞれ`%TEMP%/bd-channel-box-maya2025-2lhsws8w`、
`%TEMP%/bd-channel-box-maya2026-u8y2vvdl`、`%TEMP%/bd-channel-box-maya2027-j2vvug8d`で、
全て`success: true`・`error: null`です。各runnerは操作結果の保存後、本体終了待ちで
90秒の実行上限に達してcode 1を返しました。専用processの終了を確認し、操作成功と分けて記録します。

管理画面の操作位置への配置では、Maya 2025／2026／2027の全runtime test各694件、
unit 79件、全versionのPyright、Black checkが成功しました。
本体も各28工程が成功し、2560×1392と1920×1080の2つの作業領域それぞれの両端で、
メニューから開いた外枠が作業領域内へ収まることを確認しました。
歯車から閉じた画面を再表示しても同じWindow・選択・現在行を保持し、900×520のclient寸法を
維持しています。過大サイズは外枠まで含めて2560×1392へ縮小し、保存画像も確認しました。
結果は`%TEMP%/bd-channel-box-maya2025-iv_haz5_`、
`%TEMP%/bd-channel-box-maya2026-_7qsb7k8`、`%TEMP%/bd-channel-box-maya2027-4clp7z_j`で、
全て`success: true`・`error: null`です。操作結果保存後の本体終了待ちは既知のタイムアウトとなり、
各runnerは120秒の実行上限でcode 1を返しました。専用processの終了を確認し、操作成功と分けて記録します。

runnerは別の `maya.exe` を起動し、一時ディレクトリの `MAYA_APP_DIR`、Maya.env探索先、
project、script pathを使用します。通常のMaya.envを書き換えず、起動済みMayaへ接続しません。
PythonのuserSetupは読み込まず、検証用sceneで操作した後に専用processを終了します。
時間切れの場合も、runner自身が起動したprocessだけを終了します。
起動時のdeferred処理が完了した後に検証を開始し、専用sceneのUndoを有効にします。
Qt signal経由の例外も工程名付きで記録し、操作工程を終えても例外が残れば失敗とします。

runnerは、boolのCheckBoxへのSpace入力、floatの文字入力、
Sliderのマウスドラッグ、enumの選択肢表示・マウス選択・飛び番入力、
右クリックのサブメニューからの整列と複数属性のロックを検証します。
右クリックに「表示を更新」がないことと、直接更新が値・Undoを変更しないことも確認します。
各操作の1回Undo、選択追従、close / reopen、utilとtoolsのreloadも検証対象です。
ドッキングからfloatingへの切替、Mayaへのタブ再配置、Maya側のcloseによる破棄も確認します。
step欄のキー入力が値とUndoを変更しないこと、変更後の刻み幅で値入力できること、
値をUndoしてもstepが保持されることも確認します。
ホイールはWindowsの`WM_MOUSEWHEEL`を専用MayaのWindowへ送り、Qtによる自動フォーカス
移動も含めて検証します。通常の値欄・Slider付きの値欄・enum欄でOFF→ON→OFFを切り替え、
OFFかつ未フォーカス時の無書込み、フォーカス後とON時の編集、値欄・Step欄・enum欄から
一覧へのスクロール伝達を確認します。`QApplication.sendEvent()`だけではホイールによる
自動フォーカス取得を再現できないため、この検証の代用にはしません。
上部ComboBoxから値編集と表示・ロックを切り替え、非表示属性の追加によって
Window幅が変わらず、値編集222 pxと設定モードの必要幅の操作欄が収まることを確認します。
設定モードでは`hide`と`lock`の間が他のボタンと同じ6 pxになることも確認します。
縦スクロールバーは必要時だけ表示し、その出入りによる名前列幅・入力列位置の変化は許容します。
既存Hide属性の復帰、key／ch／hideのラジオボタン選択、lock／解除のSpace操作、
表示とロックは混在する対象でも基準だけを示し、独立操作・Undo／Redo、
値とstepの維持も確認します。
両モードで5種類のフィルターを実ComboBoxから選び、モードごとの選択保持、無書込み、
絞り込み中の状態変更による行の除去・Undo／Redoでの再評価を確認します。
jointを選択して両モードの指定32属性とdrawOverrideの配置を確認します。
drawOverrideの先頭はoverrideEnabled、その次はoverrideDisplayTypeです。
属性名のドラッグでTranslate・Rotateの六属性を選び、数値を直接入力し、
両ノードの全対象へ適用されることと1回Undoを確認します。選択属性メニューでのロックとUndo、
選択維持、入力前・入力中・適用後とメニューの表示も確認します。
さらに10ノード・各30個の追加float属性を用いて、Window生成、一括入力、選択切替を
1回ずつ計測します。「keyable」「全て」では同じ属性を2回warm-up後に9回入力し、
遅延同期・描画を含む時間の中央値を`edit_keyable_median_ms`／`edit_all_median_ms`へ保存します。
行数は`edit_keyable_rows`／`edit_all_rows`です。
選択切替も値編集の40行・173行、10ノードの173行、表示・ロックの173行で計測します。
先頭と末尾のノードを交互に代表へ切り替え、10ノードでは選択リストの順序を反転します。
2回のwarm-up後に7回測り、入力行の破棄・再構築・Qt更新を含む中央値と行数を
`selection_<mode>_<filter>_<count>_nodes_median_ms`／`..._rows`へ記録します。
計測値は同時実行中の処理やMayaの環境によって変わるため、
性能保証値や自動判定の閾値には使用しません。

起動時に表示する `output` ディレクトリへ次の資料を残します。

- `result.json`: 成否、操作履歴、実行Maya version、性能計測値、各段階のUndo状態。
- `01-multiple-selection.png`、`02-single-selection.png`、`03-after-reload.png`:
  QtのWindow描画から保存した確認画像。
- `02-node-name-focused.png`: 名前欄へフォーカスした入力外観の確認画像。
  `--name-only`でも閲覧時の`01-multiple-selection.png`と対にして確認する。
- `04-attribute-menu.png`: 初回実装時に属性名を右クリックして開いた操作メニュー。
- `05-docked.png`、`06-floating-content.png`: Maya右側へのドッキングとfloatingの表示。
- `08-enum-popup.png`、`09-enum-selected.png`: enumの選択肢と入力後の表示。
- `10-values-before-mode-switch.png`、`14-values-after-mode-switch.png`:
  モード切替前後の値入力表示。
- `11-state-mode-hidden-attributes.png`、`12-state-mode-locked.png`、
  `13-state-mode-reference.png`: 非表示属性の設定行、ロック中、基準状態の表示。
- `15-values-hidden-filter.png`、`16-states-keyable-filter.png`:
  非表示属性の値編集と、Keyableだけに絞り込んだ状態編集の配置。
- `17-attribute-order-mode-0.png`、`17-attribute-order-mode-1.png`、
  `18-draw-override-mode-0.png`、`18-draw-override-mode-1.png`:
  jointの値編集／表示・ロックでの優先属性とdrawOverrideの配置。
- `25-multi-attribute-selection.png`、`26-multi-attribute-typing.png`、
  `27-multi-attribute-applied.png`: 六属性の選択、一括数値入力中、適用後の表示。
- `28-multi-attribute-menu.png`: 選択属性の操作メニュー。独立したpopupのためメニュー自身を描画して保存する。
- `29-multi-attribute-value-controls.png`: 上下・Slider・bool・enumの複数属性入力後の表示。
- `30-wheel-settings-menu.png`、`31-wheel-setting-off.png`:
  ホイール編集の設定メニューと、OFFを反映した値編集画面。
- `32-clipboard-value-menu.png`: 同一path Pasteと、一つの値を選択属性へ貼る操作を含むメニュー。
- `33-clipboard-filter-menu.png`: 基準nodeの表示状態で同一path Pasteを絞る5項目のメニュー。
- `34-multi-attribute-display-state.png`、`35-multi-attribute-lock-state.png`:
  選択属性へ直接適用した表示状態とlockの結果。
- `36-search-visibility-menu.png`、`37-attribute-search.png`:
  検索欄の3段階表示設定と、正式pathによる検索結果。
- `38-value-field-width.png`: 20文字の未確定文字列を値欄へ表示した幅の確認画像。
  通常行とSlider行の内側幅を検証し、撮影後はsceneへ確定せず元の表示へ戻す。
- `39-input-connection-colors.png`: 現在キー・現在キーなし・その他の入力接続・
  pairBlend・constraint・ロックをMaya本体で描画した画像。
  帯の中央画素と通常背景色、上下1pxの余白を照合する。
- `40-special-input-colors.png`: Driven Key・Expression・Muted・Animation Layer・
  Nonkeyable・Animation Clip・Key Alteredを実接続で描画した画像。
- `41-last-selected-reference.png`: 2ノードの元の選択順を保ち、末尾ノードの名前と値を表示した画像。
- `42-native-reference-0.png`〜`42-native-reference-7.png`: 選択履歴設定のOFF／ONと
  transform・jointの順序変更、再追加、network混在時のMaya標準Channel Boxの実表示。
- `43-custom-filter-manager.png`: 共有JSONを2件登録した管理画面と読込状態。
- `44-custom-filter-hidden-rows.png`: カスタム定義の順に並ぶ非表示属性を含む値編集行。
- `45-custom-filter-undefined-joint.png`: 未定義joint型の代替条件の案内と表示行。
- `46-custom-filter-setup.png`: 設定モードの編集対象、属性2択、表示順、保存操作。
- `47-custom-filter-batch.png`: 属性候補ページの設定画面と、検索候補の一括操作。
- `48-custom-filter-selection.png`: 属性名の縦ドラッグによる複数選択と、選択行の所属操作。
- `49-custom-filter-order-selection.png`: 上段の複数選択と、選択属性の一段移動。
- `result-restart.json`、`clipboard-original.json`: 別Maya processでのOSクリップボード読取り結果と、
  検証後に復元する元のMIME data。
- `progress.json`: 実行中の段階と完了済みの操作。
- `maya-initial.log`、`process-initial.log`、`python-stacks-initial.log`: Mayaの出力と、長時間停止した場合の
  Python stack。

終了codeが0で `result.json` の `success` がTrueでも、保存画像で文字切れ、配置、
入力欄の状態を確認してください。結果が保存されなかった場合は失敗として扱います。
再起動検証では`result-restart.json`が無ければUI復元を確認できていません。
`progress.json`と`maya-*.log`・`process-*.log`・`python-stacks-*.log`を見て、
検証スクリプト開始前のMaya起動段階、操作中、終了待ちのどこで止まったかを区別してください。
以前の成功結果を今回の再起動検証の結果として扱わず、必要な工程を再試行します。

初回のMaya 2025本体検証では、全操作の成功結果とcallback解放を確認した後、
Mayaアプリケーションの終了待ちが180秒でタイムアウトしました。native MELの
deferred quitでも発生しており、終了待ちの原因は未特定です。runnerはこの場合も
成功扱いにせず、結果を表示して専用processだけを停止し、終了code 1を返します。
操作の検証結果とMayaアプリケーションの正常終了は区別して確認してください。

複数属性拡張の初回検証（2026-09-19）では、Maya 2025本体の40工程が2回連続で成功し、
いずれもrunnerの終了code 0で正常終了しました。過去の終了待ちタイムアウトの原因が
解決したとは断定せず、再発時も操作結果と終了結果を分けます。
最終資料は`%TEMP%/bd-channel-box-maya2025-q6i850he`です。
toolsはBlack・Pyright・unit 8件、Maya 2025 / 2026 / 2027のruntime各144件が成功し、
utilの`verify.cmd`も対応3 versionを含めて成功しました。この段落は初回実装時点の記録です。
後続機能を含む利用者の最終確認は2026-09-24に完了しています。現在の件数と結果は
[bdChannelBoxの検証記録](bd_channel_box.md#検証)を参照してください。

### 次回変更時の回帰確認

変更ごとの件数と確認範囲は[bdChannelBoxの検証記録](bd_channel_box.md#検証)を参照します。
変更した仕様に応じて既存testと本体runnerを更新し、次を確認します。

- 基準ノード: 対象objectを抽出した選択リストの末尾を表示し、順序を入れ替えると
  見出し・属性行・値・enum定義・編集可否・接続色・表示状態が一緒に切り替わること。
  component・plug・同一nodeの重複除去と選択履歴設定の維持、未選択・単一・3ノードも確認する。
  選択順変更時は属性選択・古いメニュー・未確定入力を破棄し、sceneへ表示値を書き戻さないこと。
  Maya本体ではtransform・jointの順序変更と再追加を標準Channel Boxの描画に照らし、
  末尾の基準が一致すること。`mainObjectList`は同型の複数対象を返すため、
  照会リストの順序だけで表示nodeを断定しない。network混在時の標準UIの対象も記録する。
  複数ノードのアニメーションカーブCopy/Pasteは、基準優先のBinding順ではなく
  元の選択順でコピー元と貼り付け先を対応させること。
- 選択数: 全モードで49→50→51→49ノードと1000ノードの基準表示を確認し、
  基準以外の属性取得・常設Binding・構成監視を作らないこと。
  設定は基準一個だけを保持し、値編集・表示とロックへ戻ると全選択を保持すること。
  件数はcomponent・plugを除外し、DAG instanceを同一ノードにまとめて数えること。
  Maya本体でも多数選択時の表示と操作の応答性を確かめること。
- ノード名: 複数選択では末尾だけを改名し、衝突時はMayaの確定名を示すこと。
  件数表示は対象ノードが2個以上のときだけ現れ、選択順・件数・tooltipに追従すること。
  Undo／Redo・外部改名・選択切替・ロック状態・削除・Window終了後の監視終了を確認する。
  名前変更後の属性行と右クリック操作が最新名を使うこと。Maya本体では通常Enterと
  テンキーEnterで確定し、先にOutlinerを操作していても名前編集モードへ入らないこと。
  閲覧中は枠なし、フォーカス中とEnter確定後は入力外観、競合した下書きはフォーカスを
  外しても入力外観と警告アイコンを保つこと。確定や取消でアイコンが消えること。
  読み取り専用中はフォーカスしても閲覧外観でコピーでき、
  狭いdock幅でもフォーカス移動によって名前欄の高さ・配置が変わらないこと。
- 属性の複数選択: Ctrl／Shift・属性名ドラッグ・数値欄の縦ドラッグ、属性名だけの選択強調、
  属性名の右内側余白と入力Viewまでのspacing、値・Step・Slider・bool・enum・stringの入力palette維持、
  右クリック時の選択維持／切替、更新・Undo後の残存選択、対象ノード変更時の選択解除。
- 複数属性入力: 数値直接入力と貼付け、Enter／フォーカス移動での確定、Escapeでの取消、
  float値欄・Step欄・Slider付き値欄の初回クリック全選択と再クリック・横ドラッグ、
  単位が異なる行への入力、範囲外の全体拒否、全属性・全ノードを含む1回Undo、
  属性・scene・選択構成が変わった後の古い対象への無書込み。
  上下・Slider・bool・互換enumの選択属性への適用と、未選択行だけの単独操作。
- 選択メニュー: 各属性をそれぞれの基準値へ揃えること、ロック／解除と3種類の表示状態、
  状態操作ではenum定義の不一致を理由にノードを除外しないこと、親ロックを自動解除しないこと。
- 現行の右クリックメニュー: 値編集行のラベル・入力部品から同じメニューを開き、
  選択済みの行は複数選択を維持し、未選択行はその行だけを選ぶこと。
  状態編集行はメニューも選択変更もなく、値編集・表示とロックの余白はStep設定だけを示すこと。
  設定モードではStepを開かず、表示順項目に専用の「除外する」だけを表示すること。
  アニメーション、値の揃え・コピー・ペースト・float系の四捨五入・回転の集約、フリーズ、
  Step設定、ロック・表示の並びを[現行仕様](bd_channel_box.md#選択属性のメニュー)に照らすこと。
  四捨五入は選択範囲と桁数の3階層で、非float行には表示しないこと。
  既存行の表示桁数が候補の上限となり、Mayaの桁数設定は表示更新後に反映すること。
  正負の中間値、距離・角度の表示単位、複数ノードごとの実値、表示外属性、
  編集不可・hard limit、1回Undoと同値時の無Undoを確認すること。
- 回転の集約: rotate／rotateAxis／jointOrientの各XYZ行だけに表示し、Transformには
  Joint専用の子項目を示さないこと。選択した各ノードの回転全体を一度ずつ合成し、
  local matrixを維持して集約先以外をゼロにすること。混在選択、lock・入力接続の除外、
  角度単位、1回Undo、同値時の無Undoを確認すること。
- 値を揃える操作: 「選択属性」は各行の表示ノード値を使い、「全て」と各表示条件は
  表示ノードの属性状態で同じpathを選ぶこと。検索・表示フィルター・行選択で隠れた属性、
  型やenum定義の不一致、編集不可、未丸め値、1回Undo、同値時の無Undo、
  OSクリップボードの維持を確認すること。
- 表示・ロックの選択操作: 選択行のradio・CheckBoxのクリックとキー入力を
  選択属性全体へ適用し、選択外の行は単行操作となること。混在していても基準だけを表示し、
  一回Undo、行の除去の遅延、選択済みの離れた行へなぞり操作が波及しないことも確認する。
- OSクリップボード: Copyが基準nodeの全対応属性または選択属性を、
  未丸め値・型・単位・enum定義付きで保存し、
  sceneとUndoを変更しないこと。Pasteが1個／複数nodeの同一正式pathへ、表示行と行順に依存せず
  非表示属性も適用すること。欠落・型違い・enum定義違い・readonly対象の内部除外、hard limitの
  全体拒否、一回Undo、同値時の無Undo、壊れたdataと未対応versionの無書込みを確認する。
  表示状態で絞るPasteは末尾の基準nodeでpathを決め、他のnodeへ同じpathを適用すること、
  PasteでMayaの警告を出す条件が処理の失敗時に限られることも確認する。
  一属性値だけの場合は選択した複数の同型pathと全選択nodeへ展開し、複数値や型・単位・
  enum定義が異なる対象へ誤って適用しないことも確認する。
  Windowsでは二つのMaya process間でCopy/Pasteし、custom MIMEまたはmarker付きtextが
  OSクリップボードを介して維持されることも確認する。
- 入力・対応型: 選択／更新で無書込み、外部変更の非伝播、混在値への一括入力、1回Undo、編集不可対象の扱い。
- 値同期の負荷: 表示フィルターや入力経路に関わらず、無関係な行の再読取りを発生させない。
  接続・親属性・アニメーションによるdirtyの同期はutilの通知回帰testでも検証する。
- 属性順: transform・jointの指定属性、drawOverride配下、残りの安定順を保ち、
  モード・フィルター・表示更新で順序を揃える。並べ替えでsceneやUndoを変更しない。
- bool: 基準値を二値CheckBoxで表示し、クリック／Spaceで切替、属性名の直後に左詰め。
- enum: 項目名と実整数、飛び番・未定義値、定義不一致の除外・入力停止、同値揃えと選択肢の終了。
- string: 空文字・前後の空白・Unicodeの保持、NULの拒否、同じ基準文字列の明示入力による
  後続値の統一、複数属性・複数nodeへの一括入力と一回Undoを確認する。編集中に基準または
  後続plugの値が外部変更された場合は未確定入力を破棄して基準値を表示し、表示同期と
  その後のフォーカス移動で書き戻さないことを確認する。入力可能なままの状態通知や
  同値再通知では入力を保持し、汎用`StringLineEdit`の既定の競合保持も検証する。
- step: 値／Undoを変更しないこと、型別初期値、選択行への同じ表示stepの反映、
  増減方式と対象ごとの設定維持、Step欄のない行の除外、非フォーカス時のホイールを確認する。
  正式属性pathと数値種別ごとの保存、初期値と同じ項目の非保存、Window再表示・reload・
  Maya再起動・配置reset後の復元、右クリックからの選択属性／画面外を含む全属性リセットも検証する。
- ホイール設定: 初期OFF、値欄・Step欄・enum欄への即時反映、OFF時の未フォーカス入力停止、
  行再構築・Window再表示・Maya再起動後の復元、配置リセット後の維持、scene・Undoへの無書込み。
  通常の値欄・Slider付きの値欄・enum欄の自動フォーカス取得防止、フォーカス後の編集、
  ONへの復帰と再度OFFにした場合の動作、一覧へのスクロール伝達をWindows入力経路で検証する。
- 独立した子維持・姿勢維持ツール: Windowを開いたままMayaの選択を変え、
  末尾の基準ノード1個へ追従すること。選択変更時の未確定入力破棄、対象なし時の入力停止、
  設定先候補とXYZ実値の更新を確認する。各軸のEnter／フォーカス移動による確定、
  ホイール・上下操作の即時反映、残りの軸の未丸め実値維持、各操作のUndo／Redo、
  同値時の無Undoを検証する。各軸のStep変更はscene・Undoへ書かず、
  bdChannelBox本体のStepと連動しないことも確認する。
  子維持の移動・回転は同一dockable Windowの2タブを使い、メニューからのタブ・回転属性選択、
  回転メニューからの初回起動後も未表示の移動タブが初期サイズを保つこと、
  浮動時のタブ別サイズ変更と再起動復元、ドッキング時のドック寸法維持、reloadでの再表示と
  callback解除を確認する。浮動枠と内側controlの寸法差がある状態でも10往復のタブ切替で
  幅・高さが変わらず、タブ切替自体はscene・Undo履歴を変更しないこと。
- 表示・ロック: 既存Hide属性の列挙・復帰、Keyable／ChannelBox／Hide、ロック／解除、
  基準だけの表示と独立操作、1回UndoとRedo、接続済み属性・親ロックの扱い。
  混在マーカーと全対象の変更可能件数を表示せず、lockは基準の二状態だけを示すこと。
  矢印・Spaceの選択、同じ状態の再選択と同状態のなぞりで他ノードへ適用でき、
  全対象が同じならUndoを増やさず、無効なボタンでは書き込まないこと。
  1000ノードの実クリック・なぞりと開始列固定、未通過の選択行不変、途中closeでの中断、
  一括書込み失敗と属性の同名再作成時の復旧を確認する。
  カスタムフィルターのなぞりは通過行だけを通過順で変更し、所属ラジオの即時同期と
  表示順更新の集約、検索候補・選択集合の維持、保存前のJSON・scene・Undo不変を確認する。
- モード切替: sceneとUndoへの無書込み、step保持、古い入力と選択肢の終了、
  enum定義が異なる対象の状態編集、全てフィルターでHide行を維持すること。
- フィルター: 両モードの5分類、初期値とモードごとの保持、基準ノードだけの表示判定、
  状態変更完了後と外部変更・Undo／Redoでの再評価、Hide属性の値編集と従来の操作制限。
  入力途中の数値確定、連続編集のUndo終了、step保持、キーボードでの往復も検証する。
- 属性検索: Nice Name・属性名・正式path、大小文字を無視した空白区切りAND検索、
  5分類との組合せ、両モードとノード変更後の文字列維持、検索によるBindingの無再生成を確認する。
  隠れた属性の選択解除と無復元、結果0件の案内、検索非表示中の条件無効化、scene・Undoへの
  無書込みも検証する。検索欄の非表示／「全て」の場合のみ／常時表示は排他的に選択し、
  表示方針だけをWindow再表示・Maya再起動・配置reset後へ復元する。
- 幅・配置: Sliderあり／なし、最小幅／拡大時、長い属性名、縦スクロール時、ドック／floating。
  QTableView内の既存行Viewが常時表示され、選択の配色と一括入力欄で文字切れ・重なりがないこと。
  上部のMode／Attribute Filter／Attribute Searchが最小幅340 pxにも収まり、各入力欄が揃うこと。
  StepとSliderの幅・開始位置、値欄の文字切れ、不要な右余白を保存画像でも確認する。
  値欄156 pxで`1234.123456789123456`の20文字が収まり、Step／Sliderの60 pxを維持すること。
  行数と長い属性名が増えてもWindow幅を保ち、各モードの操作幅で文字切れ・重なりがないことを確認する。
  縦スクロールバーは必要時だけ表示する。
- lifecycle: 選択切替・close・reloadで古い入力とcallbackを終了し、再表示で重複させない。
  Maya側がviewportを交換した後も現在の親へ行を生成できることを確認する。

対応version、配布構成、Qt / Maya API互換性の変更では3 versionのruntime testを実行します。
workspaceControl、再起動復元、実画面配置の変更では対象Maya本体で確認し、
再起動復元の仕様を変える場合は以下の2段階検証も行います。
Markdownのみの変更は`git diff --check -- <changed-files>`を実行し、runtime testの再実行は不要です。

Windowsの`QT_QPA_PLATFORM=offscreen`ではQtのフォント一覧が空になる場合があります。
toolsのMaya testは、その場合だけWindows標準のSegoe UIを読み込み、9 ptで配置を検証します。
フォントなしの仮の文字幅を製品の配置不具合として扱わないためのtest側の設定です。
読み込み失敗はtestを停止します。製品UIのフォント・幅設定は変更せず、Maya本体でも確認します。

### 性能比較を記録するとき

2026-10-17の多数ノード対応では、toolsのBlack・Pyright・unit 38件と、
Maya 2025／2026のruntime各445件、Maya 2027のruntime 447件が成功しました。
最終レビューで補った数値欄の部分編集・同値貼付けを含む多数ノード用31件も、
3 versionですべて成功しています。通常フィルターの取得対象変更は、
Maya 2025／2026で関連54件を追加確認しました。
utilは`verify.cmd`が成功し、3 versionの型contract、Maya 2025 full pytest、
3 versionのQt／Maya UI互換性検証を完了しました。UIはoffscreenによる自動確認です。
実rig・Maya本体での描画速度や大量キー付きSliderの応答時間は、この結果に含めません。

値編集の操作時構築は`tests/maya/test_bd_channel_box_bulk.py`で検証します。
初期モードと表示名、旧モードキーの拒否、1000ノード選択時に基準以外の属性列挙や
常設Bindingを作らないこと、表示とロックの選択数上限撤廃、
基準の外部変更を他ノードへ転送しないこと、明示的な同値入力、
型・enum定義・属性欠落・lock・範囲の操作時判定、Undo／Redo、Sliderの連続入力、
選択変更による未確定入力の破棄、基準Copyと全対象Paste・整列・状態・キー操作を確認します。
後続の改名、選択したDAG instance経路、書込み途中の選択変更・closeによる部分適用の復旧も
確認します。復旧は選択属性への数値入力と、フィルター対象の整列・丸めの両経路を対象にします。
カスタムフィルター設定は`test_bd_channel_box_custom_filters.py`で1／49／50／1000ノードの
基準だけの属性取得・識別情報保持と、Mayaの選択維持・値編集への全対象復帰を確認します。
非基準の属性追加・改名では再構築せず、基準の属性追加・削除・改名・ノード削除と未選択へ
追従すること、混在選択の基準型変更でも未保存定義と候補外path・別型の定義を保持し、
JSON保存がsceneとUndoに触れないことも確認します。
手動登録順の中ボタンドラッグは`test_bd_channel_box_order_drag.py`で、単一・連続・
非連続選択と選択外の行からの移動、正式pathによる下書き・選択の同期、保存・破棄、
別型とMaya Undoの保護、左ドラッグ選択の維持を確認します。ボタンは除外20×20、
上下の幅20・残り高さの均等配分を、複数のWindow高さで確認します。
挿入先の計算と順序不変時の未保存状態はunit test、挿入線・自動スクロール・取消は
utilの`test_middle_drag_reorder_list.py`で検証します。
Maya本体は`test_bd_channel_box_maya.py --order-drag-only`で操作と表示を確認します。

新規の`CustomFilterRegistry`を使う設定画面のfixtureは、個人設定を一時ディレクトリへ分離し、
`create_group()`→`create_preset()`→`add_paths()`の順に編集対象の構成を用意します。
保存済み状態からの編集を検証する場合は、その構成を`save()`してから操作を始めます。
空のregistryへ直接`add_paths()`すると現在プリセットがなく失敗するため、
ほかのテストの実行順や実ユーザーの登録状態へ依存させないでください。

2026-10-22の基準限定化では、上記を含む関連runtime testをMaya 2025／2026／2027で
各350件、unit testを38件通過しました。Blackと3 versionのPyrightも成功しています。
Maya 2025本体は`test_bd_channel_box_maya.py --custom-filters-only`で13段階の操作に成功し、
1,000ノード選択時の基準型表示・型切替・値編集への全対象復帰・表示とロックの上限・
設定への復帰を確認しました。画像2枚で基準名と型の表示も確認し、専用Mayaの正常終了まで
終了code 0で完了しました。資料は`%TEMP%/bd-channel-box-maya2025-1amldyst`です。
standaloneではpytest cacheの書込み権限警告と、2025／2026の終了時に一時ディレクトリの
System exceptionログが出ています。テストとlauncherの終了codeはいずれも0です。

2026-10-22の表示・ロックの基準表示化と両モードのなぞり対応では、toolsのBlack・
3 versionのPyright・unit 38件、Maya 2025／2026／2027の全runtime test各594件が成功しました。
utilは公式`verify.cmd`が成功し、Maya 2025 full pytestは8475 passed／1007 skipped、
3 versionの型contractと、各versionのQt 1120件・Maya UI 1028件も完了しました。
full pytestで環境別に除外されるUIは、この専用互換性検証で実行しています。
toolsのstandaloneはpytest cacheの書込み権限警告がありますが、各launcherは終了code 0です。
Maya 2025本体ではカスタムフィルターの同列なぞり、1000ノードの状態表示・実クリック・
基準同値の行へのなぞり・一回Undo／Redoを含む15段階の操作結果が成功しました。
保存画像で二状態lock・基準表示・未通過選択行の維持と所属radioの即時同期も確認しました。
資料は`%TEMP%/bd-channel-box-maya2025-ihougs_g`です。機能結果はsuccess=true／error=nullですが、
専用Mayaの終了が180秒以内に完了せず、runnerが専用processを停止して終了code 1を返しました。
正常終了までは確認できておらず、終了待ちの原因は未特定です。

2026-10-23のカスタムフィルター拡張では、toolsの`check.cmd`（unit 40件）、
3 versionのPyright、Maya 2025／2026／2027の全runtime test各602件が成功しました。
utilは公式`verify.cmd`と、新しい型別調査APIの実装を含む3 versionのPyrightが成功しました。
Maya本体でも3 versionで型の直接編集、検索配置、20×20ボタンの操作を確認し、
`nodeGrapherArrowUp.png`・`nodeGrapherArrowDown.png`・`RS_delete.png`をすべて取得できました。
2027の初回検証は合成Shiftクリックの範囲選択で停止したため、runtime testと同じ
クリック＋Shift下矢印の入力で再確認し、操作結果は3 versionともsuccess=true／error=nullです。
資料は`%TEMP%/bd-channel-box-maya2025-daki4y1b`、
`%TEMP%/bd-channel-box-maya2026-q1n62gye`、`%TEMP%/bd-channel-box-maya2027-drxd4ik7`です。
Maya本体の終了待ちは2025／2026で300秒、2027の再確認で90秒の制限時間を超え、
runnerが専用processを停止して終了code 1を返しました。表示・操作の成功と正常終了は区別します。

同日の追加調整では、toolsの`check.cmd`（unit 40件）、3 versionのPyright・Black check、
Maya 2025／2026／2027の全runtime test各620件が成功しました。
新規作成先の自動作成、値編集フィルターの保存・復元と、別モード・既存UI設定からの独立性を
確認しています。standaloneではpytest cacheの書込み権限警告が出ています。
Maya本体では3 versionとも17工程の結果がsuccess=true／error=nullとなり、
`fileNew.png`・`RS_delete.png`を含む4種のアイコン取得、ComboBox隣の配置、型削除後の
下書きとJSONの分離、別モードから再表示した際の標準・カスタム選択の復元を確認しました。
資料は`%TEMP%/bd-channel-box-maya2025-4z2aszac`、
`%TEMP%/bd-channel-box-maya2026-x0j5p0dg`、`%TEMP%/bd-channel-box-maya2027-imppvcxx`です。
設定画面と結果JSONはローカルの`build/custom-filter-preferences-qa-20261023`にも保管しました。
3 versionともMaya本体の終了待ちは90秒でタイムアウトし、runnerが専用processを停止して
終了code 1を返しました。機能確認は成功していますが、本体の正常終了は未確認です。

同日の共通ヘッダーと編集操作の整理では、Maya本体の3 versionとも19工程が
success=true／error=nullでした。モードと検索の表示切替で共通2行の配置が変わらず、
区切り線の下へ検索が配置されること、7種類の指定アイコンの取得と操作順を確認しました。
名前変更ダイアログからの下書き表示・破棄・保存も確認し、結果と設定画面の画像を
ローカルの`build/custom-filter-header-qa-20261023`へ保管しました。
元資料は`%TEMP%/bd-channel-box-maya2025-ntdzpdcr`、
`%TEMP%/bd-channel-box-maya2026-6shaojqf`、`%TEMP%/bd-channel-box-maya2027-jolg9uyz`です。
3 versionとも終了待ちは90秒でタイムアウトし、runnerは専用processを停止して
終了code 1を返しました。機能確認の成功と本体の正常終了は区別します。
toolsの`check.cmd`（unit 40件）、3 versionのPyright、Black check、
Maya 2025／2026／2027の全runtime test各626件も成功しました。
幅340／520での共通ヘッダー配置とリサイズ追従、名前変更の取消・不正名・同名・保存・破棄、
未保存印とラジオなぞりの更新回数、型取得失敗の共通通知を含みます。
standaloneはpytest cacheの書込み権限警告がありますが、テスト結果は成功です。

同日の右クリック整理では、toolsの`check.cmd`（unit 40件）、Black check、3 versionのPyright、
Maya 2025／2026／2027の全runtime test各641件が成功しました。専用の15件には、右クリック時の
選択保持・切替、欠落pathの除外、余白・検索のメニュー抑止、編集キー、保存・破棄、メニュー終了を含みます。
Maya本体も3 versionで20工程がsuccess=true／error=nullとなり、専用メニューを撮影しました。
2026の初回は連続キー入力のCtrl+V期待値で停止したため、runnerでフォーカス移動とclipboard通知を
各入力の間に処理するようにし、再確認で成功しました。ツール本体のキー処理は変更していません。
成功資料は`%TEMP%/bd-channel-box-maya2025-ixighhld`、
`%TEMP%/bd-channel-box-maya2026-jaj73e_w`、`%TEMP%/bd-channel-box-maya2027-ttohjg_5`です。
結果JSONと2025／2026のメニュー画像はローカルの`build/custom-filter-context-qa-20261023`にも保管しました。
standaloneはpytest cacheの書込み権限警告があります。Maya本体はいずれも終了待ちが90秒で
タイムアウトし、runnerは専用processを停止して終了code 1を返しました。操作成功と正常終了は区別します。

1000jointの`drawStyle`は実キー入力一回で全対象を編集し、Undo／Redoで復元することを
確認します。共有enum定義の取得回数が対象数に比例する上限内に収まり、操作時の一時Bindingが
`monitor=False`で作られて確実に破棄されることも検証します。
独立したカスタムenumも1000ノードの実キー入力、Undo／Redo、定義取得回数の線形上限で
検証します。明示入力・選択属性／フィルター対象の値揃え・三つの値Paste APIが、
値編集では`enum_validation="operation"`を使うことを固定します。
操作途中の定義変更と終了時確認による復旧は、utilの
`tests/maya/ui/test_enum_operation_validation.py`で別行・readonly・同値対象も含めて確認します。
lock・表示状態の索引化では、utilの`test_channel_state_binding.py`と`test_callback.py`で
多数対象の照合回数、hash衝突、改名、削除履歴、callback本数と解除時の再入を確認します。
`test_bd_channel_box_bulk.py`では1,000ノードのlock・表示状態変更と一回Undo／Redoを確認します。
値Pasteは1,000ノード×9属性を対象に、入力用ViewModelを生成せず全件へ適用できることと、
一回Undo／Redoを確認します。
Sliderの対象再利用は同ファイルで、解決回数・一時Bindingの寿命、別ドラッグの独立Undo、
途中lock・範囲変更、削除と同名再作成、選択・時刻・画面変更による終了を確認します。
wheelの一イベント一Undoと、常設表示だけがキー状態を追跡することも固定します。
wheelは実Qtイベントで、float・整数の相対値、独立Undo／Redo、三入力目の対象照合省略、
実timerの期限、待機中の中断、Step・外部値・後続lock／範囲変更、同名再作成を確認します。
Sliderのwheel入力種別はutilの`test_slider_wheel_context.py`で開始・終了通知中と例外後を検証します。
`test_bd_channel_box_selection.py`では一括選択のQt通知と独自通知、検索後の再入を確認します。
utilの`test_scalar_paste_lifetime.py`では、軽量削除監視の直接・一括入力、書込み中dispose、
未適用・適用済み・同値対象の削除、監視解除と既定値を確認します。
経過時間そのものをruntime testの固定閾値にせず、属性取得と対象範囲の契約を固定します。

上記の本体runnerは現在の実装を計測します。比較する場合は変更前後で同じMaya version、
ノード数、属性構成、モード、フィルター、表示行数を使い、tools・utilそれぞれのcommitと
未commit差分の有無も記録してください。異なるprocessや負荷条件の単発値を直接比較しません。
反復回数とwarm-up、Qtの遅延更新・削除・描画、GCの扱いを揃え、中央値を比較します。
特に選択切替は`cmds.select()`の呼出しだけでなく、入力行の再構築とQt更新まで含めます。
従来の値編集の反復選択切替benchmarkは最大10ノードです。現在の`--custom-filters-only`は
1000ノードの設定切替・状態表示・クリック・なぞり・Undo／Redoも確認しますが、
全入力方式や実rigの反復性能を保証しません。性能評価では100／500／1000ノードなどの
同一条件に加えて、実際のrigや属性構成でも
構築・一属性入力・Slider連続更新・Undo／RedoとQt同期を分けて計測してください。
無接続の単純transformと、多数のキー・SDK・Animation Layerを持つ対象は別の結果として扱います。
Qt offscreenの参考計測はMaya本体の描画と操作確認を代替しません。

`result.json`、画像、ログは既定では`%TEMP%`配下にあるため、将来の比較資料として使う場合は
消去される前に保管してください。docsには比較条件・結果・検証の制限を残し、
操作成功とrunnerの終了codeを別々に記録します。性能改善時も既存操作の回帰確認は維持します。

多数ノード対応は2026-10-22に利用者の動作確認とpush完了の報告を受け、機能開発を完了しました。
次回の負荷報告ではMaya version、tools／utilのcommit、ノード数・型と階層、モード・フィルター・
表示行数、入力方法・通過行数、接続・キー・Layerの有無を記録し、同じ条件で再現します。
選択取得・行構築・対象解決・実書込み・DG評価・Undo／Redo・Qt同期を分け、
常設callback数と操作後・close後の監視解除も確認してください。
機能ごとの維持事項は[多数ノード対応の開発引き継ぎ](bd_channel_box.md#多数ノード対応の完了記録と開発引き継ぎ)へまとめています。

### Maya再起動による配置復元

一度目の検証で `--prepare-restart` を指定すると、全操作の確認後に新しいWindowを開き、
floatingにしてworkspaceとpreferencesを専用profileへ保存します。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -B `
    scripts/test_bd_channel_box_maya.py --maya-version 2025 --prepare-restart --timeout 180
```

一度目のprocessが終了したことと `result.json` の成功、`prepared-restart.json` の存在を確認し、
表示された `output` を二度目の `--restart-from` に指定します。
終了待ちだけがタイムアウトした場合も、専用processの停止を確認してから実行します。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" -B `
    scripts/test_bd_channel_box_maya.py --maya-version 2025 --restart-from <output> --timeout 180
```

二度目は同じprofileの別processを起動し、`show()` を呼ぶ前にworkspaceControlと入力UIが
自動復元されたことを確認します。floating配置・寸法の復元を確認し、新しいsceneの選択と
一括入力を検証してから終了します。結果は `result-restart.json`、画像は
`07-after-maya-restart.png`、ログは `*-restart.log` に保存し、一度目の結果を残します。
この再起動検証はsceneの保存・復元ではなく、Maya workspaceからのUI復元を対象にします。

独立化後の確認では、bdChildCompensatedSetは新しいworkspaceControl IDで再起動復元まで
成功しました。bdRotationPreservingPoseは通常のドック操作を確認しましたが、
`--prepare-restart`の試行が検証スクリプト実行前のMaya起動段階で止まったため、
新しいIDでの再起動復元結果は未取得です。今後配置復元を変更する際は、この工程も再試行します。

## 値欄の幅拡張の検証（2026-09-30）

値欄160 px・共通入力列226 pxへの変更では、Maya 2025のbdChannelBox関連runtime test
188件、Pyright、Black checkが成功しました。幅280 / 360 / 520 pxで横スクロールがなく、
通常行とSlider行で20文字の文字幅が編集領域内へ収まることを確認しました。

Maya 2025本体では46工程の操作結果が成功し、`38-value-field-width.png`で
`1234.123456789123456`が末尾まで見えることを確認しました。
資料は`%TEMP%/bd-channel-box-maya2025-69fcd5de`です。
ただしMaya本体の終了待ちが180秒でタイムアウトし、runnerは専用processを停止して
終了code 1を返しました。操作と表示の検証成功と、本体の正常終了は区別します。

## 値欄150 pxと表示・ロック行の余白調整（2026-10-01）

値欄150 px、初期Window幅380 px、最小幅340 pxへの調整では、
bdChannelBox関連runtime testがMaya 2025 / 2026 / 2027で各189件、
Pyright、Black checkが成功しました。
表示・ロック行は幅340 / 380 / 520 / 650 pxで属性名が残り、`hide`と`lock`の間も
他のボタン間と同じ6 pxであることを確認しました。

Maya 2025本体の隔離processでは46工程の操作結果が成功し、
`11-state-mode-hidden-attributes.png`で属性名と操作部品の配置を確認しました。
資料は`%TEMP%/bd-channel-box-maya2025-gtgj6mwk`です。
検証用Mayaの終了待ちは150秒でタイムアウトし、runnerは終了code 1を返しました。
表示・操作の成功と本体の正常終了は区別します。

## Tool Icon Checks

アイコンの追加・差し替え後は、配置と実画面をそれぞれ確認します。
以下はrepository rootから実行するMaya 2025の例です。

```powershell
.\scripts\test-maya2025.cmd -UtilRoot ..\bakedanuki-util `
    -k test_tool_icons -q
```

このテストは画像の配置と64×64px PNG、ツールのUIを読み込まないパス取得、
util同時reload後の参照更新を確認します。`-k`でこのテストを選択し、
pytest引数とutilの指定を区別するため`-UtilRoot`も明示します。

Maya本体でアイコンに関係する工程だけを確認する場合は、`initial`を指定します。

```powershell
& "C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" `
    scripts/test_menu_maya.py --maya-version 2025 `
    --util-root ..\bakedanuki-util --phase initial
```

この工程では専用profileを使い、メニュー表示設定ON/OFF、4ツールの起動、reload、
同名PNGの上書きと再登録・画像指定の解除を確認します。
出力先の`icons-startup-on.png`と`icons-reloaded-on.png`は、
文字の読みやすさや余白を目視確認するために利用できます。

現在のテストは`<tool_name>.png`と64×64pxを期待します。画像名を変更した場合は
`test_tool_icons.py`の期待pathを、サイズを変更した場合はこのテストと
`scripts/test_menu_maya.py`の画像サイズ確認を更新します。
Maya 2026／2027ではcommandのversion指定も変更します。
共通のパス解決・メニュー処理・reloadを変更した場合は、この確認に加えて
各repositoryの検証方針に従います。

## Type Contracts

`tests/typecheck` は実行用 pytest ではなく、公開 API の戻り値型と IDE 補完を Pyright で
固定する contract です。

```powershell
.\scripts\typecheck.cmd
.\scripts\typecheck.cmd -MayaVersion 2026
.\scripts\typecheck.cmd -MayaVersion 2027
```

`pyrightconfig.json` は package 本体と tests を strict mode で検査し、Maya stub は sibling
の `bakedanuki-util/typings` を利用します。

Qtの型情報は選択したMayaに同梱されたPySide6から取得するため、version間で差があります。
Maya 2027の`QSplitter.setSizes()`は同梱stubから引数型を取得できないため、
使用箇所で`getattr()`と局所的な`cast(Callable[[list[int]], None], ...)`を使い、
整数リストを受け取るQt APIの境界で型を確定します。
分割領域の設定値と実際のQt呼び出しは同じままです。
同様にMaya 2027の`QTreeWidget.setHeaderLabels()`も引数型が未定義のため、
`getattr()`と局所的な`cast(Callable[[list[str]], None], ...)`で見出し文字列の境界を確定します。
目アイコンとパス省略の描画で使う`QStyleOptionViewItem`の公開データ属性も同梱stubに定義がないため、
用途ごとの局所的なProtocolで使用属性だけを型付けします。
`QLayout.itemAt()`など項目がない場合に`None`を返すAPIは、
戻り値を変数へ受けて存在を確認してから利用します。

## Formatting And Combined Check

```powershell
.\scripts\format.cmd -Check
.\scripts\check.cmd
.\scripts\check.cmd -IncludeMaya
```

通常の `check.cmd` は Black、Pyright、unit test を実行します。`-IncludeMaya` を指定すると
選択した Maya version の runtime test も実行します。

## Test Placement

- Maya を import しないロジックと lifecycle: `tests/unit`
- Maya scene、OpenMaya、Qt / Maya UI adapter: `tests/maya`
- 公開 API の型と補完: `tests/typecheck`

不具合修正では、可能な限り最初に再現テストを追加します。個別ツールの UI test は、その
ツール package と対応が分かる階層へ配置します。

## 共有用エクスポート

`tests/unit/test_bd_channel_box_export.py`は保存済みJSONの依存収集、相対参照、
共有参照の集約、OFFと順序、同名の解消、既存出力の保護、途中失敗時の保護を検証します。
出力先を移設しても、必要な参照が一式の中で解決することを確認します。

`tests/maya/test_bd_channel_box_export.py`は3段の選択条件、
未保存確認・保存失敗・取消、保存時の改名の引継ぎ、フォルダー選択と通知の起点を確認します。
3段×3列×単独・複数選択の右クリックが選択・下段・編集状態を保持する18件、
未保存の改名先のコピーと開く操作の無効化2件、余白の抑止1件も含みます。
完了画面の読み取り専用パス欄は、既存の保存・出力・起点の回帰テストから確認します。
utilの`tests/py/test_explorer.py`はファイル・ディレクトリの振り分け、
不在時の起動抑止とCOM資源の解放を確認します。`tests/ui/test_path_actions.py`は
不在パスの全文コピー、メニュー表示後の対象消失、標準の部分コピーと全文コピーを検証します。
`test_bd_channel_box_export_confirmation.py`は保存確認が日本語の2ボタンだけを持ち、
保存成功以外では編集内容を保持して中止することを確認します。
フォルダー選択の捕捉・初期サイズ・取消と失敗時の監視解除は、utilの
`tests/ui/test_maya_directory_dialog.py`で確認します。外部APIが実行する画面への
配置と、表示後の手動移動の維持は`tests/ui/test_dialog.py`でも確認します。

本体の対象限定検証は次のコマンドで実行できます。

```powershell
.\.venv-format\Scripts\python.exe -B scripts/test_bd_channel_box_maya.py --maya-version 2025 --util-root ../bakedanuki-util --exports-only --timeout 150
```

2026・2027にも対応します。右端のアイコンと余白、3種類の出力、フィルターの複数選択、
実際の保存確認の取消・保存、Maya標準フォルダー選択の初期サイズと配置、
出力先の連番と移設後の参照を確認します。日本語と空白を含むフォルダーのパスを
上部の`Look In:`へ貼り付け、Enterでの移動、現在パスのコピー、一覧のダブルクリックで
移動した後のパス更新も検証します。検証前のクリップボードは終了時に復元します。
3一覧のパスメニューと完了画面の標準Ctrl+C・パスメニューも実際に開き、画像と結果を保存します。
検証用の一式・結果・画像は、通常の設定から分離した`%TEMP%/bd-channel-box-maya<version>-.../`
へ保存します。通常の`--custom-filters-only`にもこの工程を含めます。

### 検証記録（2026-10-25）

unit testは125件、3 versionのPyrightとBlack checkが成功しました。
toolsのruntimeは2025／2026で既存753件が成功し、最終構成の追加23件も
対象限定の再実行で成功しました。2027はoffscreenで全776件が成功しました。
追加23件は保存確認8件と、管理画面の選択・保存・改名追跡15件です。

2025／2026の初回全件実行には、追加テスト側の失敗を各3件含みました。
2025は廃止した配置構造テスト、2026は初期fixtureと通知文言の確認による失敗です。
配置はMaya本体の実座標と画像で確認し、残る追加テストは修正後に再実行しています。
このため2025／2026は、全件実行と最終追加分の再実行を組み合わせた結果です。

2027の初回Windows標準backend全件実行は、既存の整数値コピー・貼り付けで1件失敗しました。
単独1件、関連47件、offscreen全776件の順に再実行して成功しています。
OSクリップボードでの失敗原因は未確定で、Windows標準backendの全件成功とは扱いません。
pytest cacheの書込権限警告は非失敗です。

utilの`verify.cmd`も成功し、Maya 2025の総合テストは8486件成功・1040件skip、
3 versionそれぞれのQt UIは1153件、Maya UIは1035件成功しました。

Maya本体は3 versionとも17工程が成功しました。各段の右端アイコンと伸縮余白、
3種類の出力、フィルターの複数選択、保存確認の取消・保存、Qt版フォルダー選択、
出力先の連番と移設後の参照を確認し、代表画像も目視確認しました。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-vbqg9ggf` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2026 | `bd-channel-box-maya2026-ooyo6z9k` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2027 | `bd-channel-box-maya2027-6de37db1` | 操作結果保存後の終了待ちtimeout、終了code 1 |

3 versionとも`result.json`は`success: true`／`error: null`です。
runnerが起動した専用processは停止し、残存していないことを確認しました。
操作・配置の成功と、Maya本体の正常終了は分けて記録します。
終了時の根因と今回の変更との関連は未確定で、通常環境での正常終了まで
検証済みとは扱いません。

### 削除確認の補足文言の整理（2026-10-27）

参照元0件は「更新する参照元ファイル（0件）」と空の一覧で示し、
重複する説明文とグループ登録情報の更新を説明する補足文を削除しました。
登録整理の処理は維持します。
Maya 2025の関連UIテスト17件、Pyright、Black、`git diff --check`が成功しました。

### 削除確認の対象別参照元表示（2026-10-26）

対象別の参照元は削除予定の生成時に確定し、直接参照していて実際に書き換える共有JSONだけを
表示します。共有する親は各対象へ表示し、書換え予定全体では一回にまとめます。
単体テストでは共有・異なる親・未参照対象・プリセットグループ・順序の保持を確認します。
Maya UIテストではコンボの切替に伴う参照元と件数・0件の空一覧・全文ツールチップを確認し、
確認対象を切り替えた後もOKは元の全件を削除、Cancelは全ファイルを保持することを検証します。
実Mayaの`--file-operations-only`でも、3階層で複数対象の確認切替と取消、
全件数を表示する確定ボタン、参照元0件の空一覧を確認します。

追加した単体6件を含むunit全135件、Maya 2025・2026・2027の関連runtime各36件が成功しました。
3バージョンのPyright、Black、`git diff --check`も通過しています。今回はtoolsだけを変更し、
`bd_tools.reload_package()`で反映します。実画面の結果保存先は次のとおりです。

| Maya | `%TEMP%`内の確認ディレクトリ |
| --- | --- |
| 2025 | `bd-channel-box-maya2025-9faxno6f` |
| 2026 | `bd-channel-box-maya2026-sblapmss` |
| 2027 | `bd-channel-box-maya2027-jdvilsnu` |

上表の3バージョンとも`result.json`は`success: true`／`error: null`です。
確認切替・参照元一覧・全件削除・取消の操作は成功しましたが、
検証用Mayaの終了待ちは全てtimeoutとなり、runnerの終了codeは1です。
実画面の操作成功とMaya本体の正常終了は分けて扱います。

### 管理JSONの実ファイル移動・削除とパス選択統一（2026-10-26）

`test_bd_channel_box_file_operations.py`と`test_bd_channel_box_file_operation_ui.py`で、
3階層の複数移動・削除、全共有親の参照更新、相対参照の再計算、OFFと順序の維持、
同じフォルダーへの移動、同名衝突、読取専用、壊れたJSON、確認後の外部変更、
保存確認の取消・失敗・変更残存・改名後の対象追跡、編集対象の解除を検証します。
途中のファイル削除と個人設定確定を失敗させ、ファイル・メモリー・個人設定の復元を確認します。
状態列のエラー色は選択時のpaletteと再読込後の解除も検査します。
単体の実削除復元と、外部再作成・外部更新を保護して復元不能箇所を報告する検証は
`tests/unit/test_bd_channel_box_file_delete.py`に置きます。

toolsのunitは129件、Maya 2025・2026・2027の全runtimeは各824件を通過しました。
追加した読取専用・衝突・編集解除4件を含む対象29件も全3バージョンで通過しています。
3バージョンのPyright、Black、両リポジトリの`git diff --check`を確認しました。
utilは最終の`verify.cmd`が成功し、Maya 2025 full pytest 8495件と、全3バージョンの
Qt UI各1170件・Maya UI各1035件を通過しました。

実Mayaの`--dialogs-only`は新規作成・追加・複製・移動と設定モードの新規作成を開き、
Maya標準の編集可能なアドレス欄、共通寸法、画面端への配置と取消を確認します。
操作数増加に合わせ、全操作の配置確認は先頭モニターの両端で行います。
汎用Qtの上書き確認の配置は引き続き全モニターで確認します。
`--file-operations-only`は一時JSONだけで、全3段のアイコンと配置、複数移動、
キャンセルが既定の削除確認、実削除、子ファイルの維持と全親参照更新を確認します。
全3バージョンで実画面の操作結果を確認しました。Maya本体の終了待機が時間切れになる場合は、
`result.json`の操作結果とrunnerの終了コードを分けて記録します。

| Maya | `%TEMP%`内の最終確認ディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-zebvu0f9` | 操作成功後の終了待ちtimeout、code 1 |
| 2026 | `bd-channel-box-maya2026-fe0_vbln` | 操作成功後、Maya終了時のstack trace、code 1 |
| 2027 | `bd-channel-box-maya2027-0m3hl2hv` | 操作成功後の終了待ちtimeout、code 1 |

上表の`result.json`はいずれも`success: true`／`error: null`です。
2026の終了ログにはArnoldのunload後のstack traceがありますが、原因と今回の変更との関連は
未確定です。通常環境でのMayaの正常終了まで確認済みとは扱いません。

```powershell
.\.venv-format\Scripts\python.exe -B scripts/test_bd_channel_box_maya.py --maya-version 2026 --util-root ../bakedanuki-util --dialogs-only --timeout 180
.\.venv-format\Scripts\python.exe -B scripts/test_bd_channel_box_maya.py --maya-version 2027 --util-root ../bakedanuki-util --file-operations-only --timeout 90
```

### Maya標準の保存先選択と初期サイズの直接指定（2026-10-25）

unit 125件、Maya 2025／2026／2027の全runtime test各778件、
3 versionのPyright、Black checkと差分検査が成功しました。
runtimeは`QT_QPA_PLATFORM=offscreen`で実行しています。
pytest cacheの書込権限警告は非失敗です。

utilの`verify.cmd`も成功しました。Maya 2025の総合テストは8486件成功・1049件skip、
3 versionそれぞれのQt UIは1162件、Maya UIは1035件成功です。
Qt UIにはMaya標準画面の捕捉・解除7件と、外部実行の配置2件を追加しています。

Maya本体では3 versionとも18工程が成功しました。初期1200×650と画面内配置、
Windows形式で日本語・空白を含むパスの貼り付け、Enterでの移動と現在パスのコピー、
一覧から移動した後のパス更新、既存の出力・保存・取消・移設後の参照を確認しました。
代表画像も目視確認しています。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-ugnto6cn` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2026 | `bd-channel-box-maya2026-kfro52sl` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2027 | `bd-channel-box-maya2027-64o9dsko` | 操作結果保存後の終了待ちtimeout、終了code 1 |

3 versionとも`result.json`は`success: true`／`error: null`です。
操作成功とMaya本体の正常終了は分けて扱います。終了待ちの原因は未確定です。
runnerが起動した専用processは停止し、残存していないことを確認しました。

初回の2026／2027検証では、プログラムによる貼り付け直後のEnterで選択が確定し、
パス移動の工程が失敗しました。貼り付けをCtrl+Vのキー経路へ変更し、
非同期のパス補完更新を待ってからEnterを送る検証手順で、3 versionとも成功しています。
製品側はMaya標準のパス操作を変更していません。

### 一覧と完了画面のパス操作の追加検証

unit 125件、Maya 2025／2026／2027の全runtime各799件が成功しました。
全件検証後のQt境界の型調整についても、3 versionで関連46件ずつを再実行して成功しています。
3 versionのPyright、Black checkと差分検査も成功しました。
runtimeはoffscreenで実行し、pytest cacheの書込権限警告は非失敗です。

utilの`verify.cmd`は成功しました。Maya 2025総合8495件成功・1053件skip、
3 versionそれぞれのQt UI 1166件、Maya UI 1035件成功です。
新規の共通処理は3 versionとも実装ファイルを直接指定したstrict型検査にも成功しています。

Maya本体は3 versionとも19工程が成功し、3一覧のパスメニュー、選択の維持、
標準のパス入力とコピー、完了画面の読み取り専用欄・Ctrl+C・全文コピーを確認しました。
Mayaのstyleは`QMenu.addSection()`の文字を省略したため、
操作不能な見出しと区切り線を共通部品にし、修正後の代表画像も目視確認しています。
最終の型調整後には2026本体でも再確認しました。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-5x02na7s` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2026 | `bd-channel-box-maya2026-i2ppfisr` | 操作結果保存後の終了待ちtimeout、終了code 1 |
| 2027 | `bd-channel-box-maya2027-v3p55k_q` | 操作結果保存後の終了待ちtimeout、終了code 1 |

3 versionとも`result.json`は`success: true`／`error: null`です。
操作成功とMaya本体の正常終了は分けて扱い、終了待ちの原因は未確定です。
検証用processが残存していないことを確認しました。

Windows ExplorerはMaya 2025 standaloneから共通APIを実行し、
日本語・空白・カンマを含むファイルが親フォルダー内で選択されることと、
`.json`で終わる名前のディレクトリも中身が開くことをShellの実状態で確認しました。
一時パスは`%TEMP%/bd-path-explorer-0fbed2d441a242b19d7743d1395ee867`です。
検証用Explorer Windowだけを終了しています。

## プリセット対応の検証記録（2026-10-24）

- unit testは102件成功。
- Maya 2025／2026／2027の全runtime testは各725件成功。
- 全体検証後、部分列選択も一括操作対象へ含める調整を行い、各versionで
  管理・プリセット・dockの関連49件を再確認して成功。
- 3 versionのPyright、Black checkと`git diff --check`は成功。
- Maya本体は3 versionとも32工程成功。全Modeのプリセット切替、3段の選択連動、
  共通保存・破棄、共有参照の改名更新、Hotboxと画面内配置を含む。

本体検証の`result.json`と保存画像は、次の一時ディレクトリにあります。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-ldq8gj_e` | 終了code 0 |
| 2026 | `bd-channel-box-maya2026-k64qobp7` | 結果保存後の終了待ちがタイムアウト、終了code 1 |
| 2027 | `bd-channel-box-maya2027-p5vi63po` | 結果保存後の終了待ちがタイムアウト、終了code 1 |

3 versionとも操作結果は`success: true`／`error: null`です。
2026／2027はrunnerが起動した専用processだけを停止し、残存していないことを確認しました。
機能の操作成功と、Maya本体の正常終了は分けて記録します。
unit／runtime testのpytest cache書込権限警告は非失敗です。utilと利用者の設定は変更していません。

### 共通操作の右寄せと初期フォルダーの調整

同日の追加調整では、Maya 2025／2026／2027で関連37件ずつ、unit 102件、
3 versionのPyright・Black check・差分検査が成功しました。
関連37件には、現在行・編集対象から初期パスを取得する追加18件を含みます。
複数選択、選択解除、読込エラー、親消失、破棄で消える登録の再確認を扱います。

Maya 2025本体でも32工程が成功し、共通アイコンの右端配置を座標と保存画像で確認しました。
操作結果は`success: true`／`error: null`で、結果・画像は
`%TEMP%/bd-channel-box-maya2025-j5hdci0d`にあります。
結果保存後の終了待ちは既知のタイムアウトとなり、runnerの終了codeは1です。
runnerが起動した専用processを停止したことを確認しています。

### 新規作成・リネーム画面の起点配置

同日の追加調整では、unit 102件、Maya 2025／2026／2027の全runtime test各748件、
3 versionのPyright、Black checkが成功しました。
未保存確認の前に起点を記録し、確認後にカーソル位置が変わっても保存画面へ引き継ぐこと、
リネーム取消で変更が残らないことを含みます。

util側の`verify.cmd`も成功しました。Maya 2025の総合テストは8479件成功・1017件skip、
3 versionそれぞれのQt UIは1130件、Maya UIは1028件成功です。
追加した配置・保存先選択の10件は各versionのQt UI検証に含みます。
公開型契約の3 version検証、新規API実装の3 version型検査、Blackと差分検査も成功しました。

Maya本体は3 versionとも33工程が成功しました。プリセット・フィルターの
新規作成・リネームの4画面を、2台のモニターの左上・右下で開く計16通りを検証し、
タイトルバーを含む外枠が作業領域内に収まることを確認しました。
Qt版の保存先選択画面と、リネーム画面の保存画像も確認しています。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-zyy25vxc` | 結果保存後の終了待ちがタイムアウト、終了code 1 |
| 2026 | `bd-channel-box-maya2026-nrnmk4z8` | 結果保存後の終了待ちがタイムアウト、終了code 1 |
| 2027 | `bd-channel-box-maya2027-8a_xlcgq` | 結果保存後の終了待ちがタイムアウト、終了code 1 |

3 versionとも`result.json`は`success: true`／`error: null`です。
runnerが起動した専用processは停止し、残存していないことを確認しました。
機能の操作成功と、Maya本体の正常終了は分けて記録します。
runtime testのpytest cache書込権限警告は非失敗です。
今回は共通UI基盤も変更するため、utilとtoolsを両方更新し、
`bd_tools.reload_package(reload_util=True)`で読み直します。

### 確認・通知・JSON追加の起点配置

`tests/maya/test_bd_channel_box_dialog_placement.py`は、管理画面の3段の追加が
未保存確認前の起点を維持すること、キーボード操作時の部品基準、複製失敗時の
通知の起点を検証します。既存の保存・破棄・キャンセルと名前変更の回帰テストも
共通ダイアログAPIを通して確認します。

Maya本体の対象限定検証は、通常の設定・sceneから分離した一時環境で実行できます。

```powershell
.\.venv-format\Scripts\python.exe -B scripts/test_bd_channel_box_maya.py --maya-version 2025 --util-root ../bakedanuki-util --dialogs-only
```

`--maya-version`は2026・2027にも対応します。未保存確認、エラー通知、3段の追加、
プリセット・フィルターの新規作成と名前変更の9画面を、各モニターの左上・右下で
開きます。外枠が作業領域に収まり、起点を中心とした画面端補正位置にあることを確認し、
画像と結果を`%TEMP%/bd-channel-box-maya<version>-.../`へ保存します。
Qt内部の上書き確認も各モニターの左上・右下で別途開き、外枠と起点を検査・撮影し、
Noで取り消した後に元JSONのbytesが変わっていないことを確認します。
Yes・No両方の戻り値とファイルの維持は、utilの`tests/ui/test_dialog.py`でも検証します。

2026-10-24の検証では、unit 102件、Maya 2025／2026／2027の全runtime各753件、
3 versionのPyright、Black、差分検査が成功しました。utilの`verify.cmd`も成功しました。
runtimeのpytest cache書込権限警告は非失敗です。

本体は各versionで17工程が成功し、2台のモニターで通常9画面×4配置と
標準上書き確認×4配置の計40通りを確認しました。代表画像も目視確認しています。

| Maya | `%TEMP%`内のディレクトリ | runnerの終了 |
| --- | --- | --- |
| 2025 | `bd-channel-box-maya2025-e2dccdgk` | 終了code 0 |
| 2026 | `bd-channel-box-maya2026-f3xkis_l` | 操作結果保存後のnative終了時にstack trace、終了code 1 |
| 2027 | `bd-channel-box-maya2027-vkqutgrf` | 操作結果保存後の終了待ちtimeout、終了code 1 |

3 versionとも`result.json`は`success: true`／`error: null`です。
2027はrunnerが起動した専用processを停止し、2025／2026も含め残存していないことを確認しました。
操作・配置の成功と、Maya本体の正常終了は分けて記録します。
終了時の根因と今回の変更との関連は未確定です。通常環境での正常終了まで
検証済みとは扱いません。

マウス配置のQAでは、プログラムによる`button.click()`の前にマウス解放eventを送ります。
`click()`だけではマウスeventが発生せず、直前のファイル画面内のキー入力判定が残るためです。
2026初回でこの不足を検出し、実クリックのevent経路を補ってから再検証しました。

## プリセット行の配置変更（2026-10-27）

Maya 2025の関連runtime testは6件成功しました。幅340／520pxでの共通3行の順序・列位置、
設定時だけ表示する編集アイコン、検索欄の表示切替、リサイズ追従を確認しています。
プリセット切替時の候補同期、共通保存・破棄と未保存確認の保存・キャンセルも検証しました。
Pyrightはエラー・警告0件、Black checkと`git diff --check`は成功です。
runtime testにはpytest cache書込み権限の非失敗警告が出ています。

Maya 2025本体の`--custom-filters-only`は38工程の操作確認に成功しました。
結果は`%TEMP%/bd-channel-box-maya2025-_7yg74b9/result.json`の
`success: true`／`error: null`です。3モードの`preset-header-*.png`も目視確認し、
プリセット行の位置と設定時の新規作成・名前変更の配置を確認しました。
結果保存後の終了待ちは300秒でタイムアウトし、runnerの終了codeは1です。
runnerが起動した専用processを停止したことを確認し、操作成功と正常終了を分けて記録します。
今回の変更ではutilと保存形式を変更せず、2026／2027の再検証は実施していません。

## 利用者確認と開発完了（2026-10-27）

利用者から、プリセット行の配置変更が想定どおりに動作し、pushが完了したとの報告を受けました。
直前までのエクスポート、パス操作、Maya標準パス選択、移動・削除、削除確認も確認・push済みです。
利用者の確認Maya versionと個別の操作条件は未申告です。
参照commitはtoolsが`9b3cce9`、utilが`004473bc`です。

合意済みの機能範囲は完了として通常利用へ移行します。この記録追記では実装を変更せず、
新たなruntime test・Maya本体検証も実施していません。上記の直近の自動検証と本体確認、
過去の各version検証、今回の利用者報告を組み合わせた記録で、最新HEADの全version全件成功を示すものではありません。
既知の検証process終了待ちは保守課題として残し、機能の未実装とは分けて扱います。

## 属性行とStep欄のtooltip整理（2026-10-27）

値編集・表示ロックの属性行は説明tooltipを生成せず、float・整数のStep欄の操作説明は
tools側で解除します。utilの共通部品と、アイコン・メニュー・管理画面の補助tooltipは変更しません。
既存の接続色、enum未定義値と入力可否、時間キー・SDK・Layerの保存方針、
状態変更、Step増減、Undoと操作時の通知を維持します。

Maya 2025の関連runtime testは28件成功しました。説明を表示していた既存テストを更新し、
属性名・接続色帯・値入力・表示ボタン・lock・float／整数Step欄のtooltipが空であることと、
接続色・入力・通知・Step操作・Undoを確認しています。Pyrightはエラー・警告0件、
Black checkと`git diff --check`も成功しました。

本体の`--connections-only`初回実行は、起動後の進行・結果記録を生成できず120秒で中止しました。
資料は`%TEMP%/bd-channel-box-maya2025-szcpe5tx`です。
起動条件を変えて再実行したMaya 2025本体は6工程の操作確認に成功し、
`%TEMP%/bd-channel-box-maya2025-561x6p74/result.json`は`success: true`／`error: null`です。
時間キー・SDK・Layerの入力とAuto Key、接続行とStep欄のtooltip設定、時刻移動での操作終了を確認しました。
再実行も結果保存後の終了待ちは120秒でタイムアウトし、runnerの終了codeは1です。
両実行で起動した専用processは停止済みです。操作成功とMayaの正常終了を分けて記録します。
今回の変更はtoolsだけで、2026／2027の再検証は実施していません。
