# bakedanuki-tools

`bakedanuki-tools` は、UI から Autodesk Maya を操作し、制作作業を支援する
ユーザー向けツール群です。

再利用可能な Maya 操作や UI 基盤は
[`bakedanuki-util`](https://github.com/AkihiroMamiduka/bakedanuki-util) で管理し、
このリポジトリには各ツールの UI、ユースケース、Maya 操作の組み立てを配置します。

現在は **v0.1.0 / pre-1.0.0 の初期開発段階**です。公開 API は今後変更される
可能性があります。

## Status

- Target: Maya 2025 以降 / Python 3.11.4 以降
- Development verification: Windows / Maya 2025 / 2026 / 2027
- Runtime dependency: `bakedanuki-util`
- Distribution: Maya Module
- Python package: `bd_tools`
- License: MIT

## Repository Relationships

現在の依存方向です。

```text
bakedanuki-tools -> bakedanuki-util
bakedanuki-rig   -> bakedanuki-util
```

将来、rig UI から tools の公開 UI を呼び出す場合は、次の依存を追加できます。

```text
bakedanuki-rig -> bakedanuki-tools -> bakedanuki-util
```

`bakedanuki-tools` から `bakedanuki-rig` は参照しません。この一方向性により、tools を
リグシステムなしでも独立して利用できます。

## Development Layout

開発時は、次のようにリポジトリを sibling として配置します。

```text
bakedanuki_dev/
  bakedanuki-tools/
  bakedanuki-util/
  bakedanuki-rig/   # 必要な場合
```

通常起動する Maya では、各 Maya バージョンの `Maya.env` に tools と util の module
path を登録してください。

```env
MAYA_MODULE_PATH=D:/develop/bakedanuki_dev/bakedanuki-tools/bakedanuki/modules;D:/develop/bakedanuki_dev/bakedanuki-util/bakedanuki/modules;
```

リポジトリ内のテスト、型検査、開発用 Maya launcher は sibling の
`bakedanuki-util` を自動検出します。これらのスクリプトは `Maya.env` を変更しません。

## Initial Setup

Black 用環境と、pytest / Pyright 用の開発ツールを準備します。

```powershell
.\scripts\setup-format.cmd
.\scripts\setup-dev.cmd
```

## bdChannelBox

bool・byte／short／long・float系・enum・stringの値入力、step操作、表示・ロック状態の変更、Mayaへのドッキングに対応しています。
今後の任意の拡張候補は[Roadmap](bakedanuki/bakedanuki-tools/docs/roadmap.md#bdchannelboxの拡張候補)にまとめています。

interactive Mayaでは、上部の`bakedanuki > tools > bdChannelBox`から開けます。
同じ`tools`メニューから「移動・回転をセット（子を維持）」、
「回転をセット（姿勢を維持）」、`bdCtrlShpEditor`も単独で開けます。
各項目はMELコマンドとしてShelfへ登録でき、標準マーキングメニューにも利用できます。
各コマンドは[起動コマンド一覧](bakedanuki/bakedanuki-tools/README.md#shelf-とマーキングメニュー)を参照してください。
各項目には、ツール内の`icon`フォルダに同梱したPNGを設定します。
表示はMayaのPreferences > Interface > Show icons in menusに従います。
画像の配置・差し替え方法は[開発ガイド](bakedanuki/bakedanuki-tools/docs/development.md#tool-icons)を参照してください。
起動時表示のチェックをOFFにすると、次回起動からメニューを自動登録しません。
設定と再有効化の手順は[パッケージのREADME](bakedanuki/bakedanuki-tools/README.md)を参照してください。
そのセッションだけメニューを手動登録する場合は、Script Editorで
`bd_tools.install_menu()`を実行できます。

メニューを使わずに直接開く場合は、MayaのScript Editorで次を実行します。

```python
from bd_tools import bd_channel_box

bd_channel_box.show()
```

初回はMaya右側へドッキングし、タイトル部分のドラッグでfloatingやタブ配置へ変更できます。
終了は `bd_channel_box.close()`、配置のリセットと再表示は `bd_channel_box.reset_layout()` です。

対象objectを抽出した選択リストの末尾ノードを基準に、Channel Box に表示する
bool・byte／short／long・float系・enum・単一typed string属性の
入力欄を表示します。同名・同種の属性を持つ選択ノードへ、編集時だけ値を一括反映します。
画面上部の名前欄では、複数選択中も末尾の基準ノードだけを改名できます。
選択や表示更新では値を揃えません。両側に hard min/max がある属性は Slider 付き、
bool は属性名の右に置く CheckBox です。通常時間カーブとAnimation Layerへの入力は
MayaのAuto Key設定に従い、OFFでは一時値、ONでは現在時刻のキーを追加・更新します。
Driven Keyはキーを変えずに一時値を入力できます。未接続属性は通常の値設定のままです。
整数属性も型固有の範囲とhard limitを守り、時間カーブ・SDK・short／longのLayerへ
同じ方針で入力できます。Maya標準ではbyte属性をLayerへ登録できません。
整数欄の増減幅は1で、float系のStep欄は表示しません。
属性名と値欄の間の帯で、現在キー（赤）・アニメーション中のキーなし（淡い赤）・
Key Altered（淡い桃）・Driven Key（青）・Expression（紫）・
Animation Layer（青緑）・Animation Clip（橙）・Muted（茶）・
Nonkeyable（灰色）も確認できます。pairBlend、constraint、その他の入力接続、
ロックにも専用色を使い、キー設定可能な未接続属性はMayaの通常背景色です。
ロックや未対応の入力接続は表示専用です。対象範囲は[値編集の仕様](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md#アニメーション属性の値編集)を参照してください。
enumはComboBoxで項目名を表示し、整数値と項目名の対応が一致する対象へ一括適用します。
定義不一致の除外理由はtooltipで確認できます。未定義の現在値は自動修正しません。
属性を複数選択すると、数値の直接入力、上下操作、Slider、bool、互換enumを同時に操作できます。
数値の値欄には[四則演算](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md#工程4-7-四則演算入力と倍率編集)も入力できます。
例えば`*=1.5`で選択した各数値を1.5倍にします。
[属性名をドラッグ](bakedanuki/bakedanuki-tools/docs/help/tool/bd-channel-box/index.md#属性名をドラッグして値を変える)すると、
左ボタンで各行のStepに沿って増減し、中ボタンで共通の倍率を掛けられます。
右クリックの「正負を反転する」も使えます。工程4-7-9以降の`bakedanuki-util`が必要です。
Step欄の直接入力と上下操作も、選択中でStep欄を持つ属性へ同じ表示stepを反映します。
変更したStepは正式属性pathと数値種別ごとに保存し、Window再表示とMaya再起動後にも復元します。
属性行または画面余白の右クリックにある「Step設定」から、全属性または選択属性を
それぞれの初期値へ戻せます。Step設定とリセットはsceneとUndo履歴を変更しません。
初期状態では値欄・Step欄・enum欄がフォーカス中の場合だけホイールで値を変更します。
「設定」の「未フォーカス時のホイール編集」で「共通設定」をONにすると、クリック前に
マウスを重ねた欄も変更できます。bdChannelBoxだけで有効にする場合は「ツール個別設定」で
「ON」を選びます。どちらの設定もMaya再起動後に復元します。
Step欄のない行は対象外として通知し、属性値とUndo履歴は変更しません。

上部ComboBoxで「表示・ロック」へ切り替えると、属性名の右側を状態設定へ置き換えます。
非表示の属性も列挙し、Keyable／ChannelBox／HideとLock／Unlockを独立して一括変更できます。
複数属性の選択中は、選択行の`key / ch / hide / lock`をクリックすると、
同じ状態を選択属性すべてへ適用します。左ドラッグのなぞり操作は通過行だけを変更します。
その下のComboBoxで全て／keyable + channelbox／keyable／channelbox／hideを選び、
両モードの表示対象を絞り込めます。フィルター選択はモードごとにWindow内で保持します。
「設定」→「カスタムフィルター管理」からJSON定義ファイルを任意数登録し、
ノード型ごとに使う属性をKeyableなどの表示状態と独立して表示できます。
「プリセットグループ → プリセット → フィルター」の3段階で整理し、全Mode共通の
プリセット行からフィルター一覧を切り替えられます。構成も共有JSONへ保存します。
同じフィルターを共有するプリセット間では、属性定義を共有し、登録順と表示ON/OFFを個別に保持します。
管理画面で新規作成・複製・リネームを行えます。「カスタムフィルター設定」モードからも
新規作成・リネームでき、選択ノードや登録済みノード型の属性と表示順を編集できます。
各段の右端のエクスポートボタンから、選択したグループ・プリセットと参照先一式、
または複数のフィルターを、参照が内部で完結する共有用フォルダーへ出力できます。
未保存変更がある場合は、保存を確認してからエクスポートします。
設定モードの「フィルターの表示順」と「属性をフィルターに含める」は、QToolBoxで切り替えます。
構成・リネーム・属性編集の下書きは、共通の保存・破棄ボタンで扱います。
新規作成・複製はその場で別JSONを作成し、登録の変更を破棄してもそのファイルは残ります。
候補の属性名をCtrl／Shiftクリックまたはドラッグで複数選択し、選択中の行のラジオを押すと
選択した属性をまとめて切り替えられます。選択外の行のラジオはその1行だけを変更します。
上段の表示順一覧もCtrl／Shiftで複数選択でき、選択属性をまとめて一段上下へ移動、
またはまとめて除外できます。
JSONの形式と未定義ノード型の扱いは
[カスタムフィルター](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md#カスタムフィルター)を参照してください。
Attribute SearchはNice Name・属性名・正式pathを、大文字小文字を区別せずAND検索します。
検索欄は初期状態で「全て」の場合だけ表示し、設定メニューから非表示／「全て」の場合のみ／
常時表示を選べます。表示方針はMaya再起動後も復元し、検索文字列自体は保存しません。
値編集行の右クリックから、選択属性やKeyable属性へのキー・ブレイクダウン設定と、
選択属性やChannelBox表示属性のミュート・解除を操作できます。
アニメーションカーブは選択属性／全アニメーション属性をコピーし、
現在時刻からコピー元と同じ属性／選択属性へ貼り付けられます。
カーブの貼り付けはdouble・角度・距離・bool・enum間でも行えます。
選択属性またはKeyable／ChannelBox表示属性の全時間のカーブを削除できます。
編集メニューと属性行の右クリックから、基準ノードの全対応属性または選択属性をコピーできます。
貼り付けはコピー元と同じ正式pathを表示状態で絞るか、選択属性を明示して適用します。
一属性だけのコピー値は互換性のある複数の選択属性へ展開でき、OSクリップボードを介して
別のMayaへも搬送できます。行順や属性のクリック順では対応付けません。
移動・回転属性の右クリックから、独立した
[bdChildCompensatedSet](bakedanuki/bakedanuki-tools/docs/bd_child_compensated_set.md)と
[bdRotationPreservingPose](bakedanuki/bakedanuki-tools/docs/bd_rotation_preserving_pose.md)を
起動できます。現在選択の末尾にある基準ノード1個の値を即時に編集します。
縦スクロールバーは必要時だけ表示し、値編集のstep設定も維持します。
状態の混在表示とMaya標準Undo／Redoへ対応します。

対応する `bakedanuki-util` の値・状態の複数対象Binding、属性列挙、複合View、ドッキング基盤が必要です。
toolsとutilは、組み合わせて動作確認した版を配置してください。
詳細は [bdChannelBox](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md) を参照してください。

bdChannelBoxの **ヘルプ > オンラインヘルプ** から、既定ブラウザーへヘルプのURLを渡せます。
この機能には`bd_util.site`と`bd_util.py.web`を含む対応するutilが必要です。
現在のWeb公開先はHello Worldの段階で、個別ヘルプはまだ公開していません。
公開準備済みの操作説明は[bdChannelBoxの使い方](bakedanuki/bakedanuki-tools/docs/help/tool/bd-channel-box/index.md)を
参照してください。URL生成・配布・公開の役割分担は[ヘルプ連携仕様](bakedanuki/bakedanuki-tools/docs/help_integration.md)に記載しています。

## bdChildCompensatedSet

子の位置・姿勢を維持して移動または回転を設定する、2タブのdockableツールです。
bdChannelBoxを開かずに単独起動できます。
上部の`bakedanuki > tools > 移動・回転をセット（子を維持）`から開くと、
保存されたタブを表示し、保存がない場合は移動タブを表示します。

```python
from bd_tools import bd_child_compensated_set

bd_child_compensated_set.show("translate", "translate")
bd_child_compensated_set.show("rotation", "rotate")
```

設定先、入力空間、子の維持範囲は[仕様](bakedanuki/bakedanuki-tools/docs/bd_child_compensated_set.md)を参照してください。

## bdRotationPreservingPose

現在姿勢を維持しながら回転属性の値を設定するdockableツールです。
上部の`bakedanuki > tools > 回転をセット（姿勢を維持）`からも開けます。

```python
from bd_tools import bd_rotation_preserving_pose

bd_rotation_preserving_pose.show("rotate")
```

設定先と補償先の仕様は[仕様](bakedanuki/bakedanuki-tools/docs/bd_rotation_preserving_pose.md)を参照してください。

## bdCtrlShpEditor

`bakedanuki > tools > bdCtrlShpEditor`から開き、対象のネームスペースを選びます。
Mayaで既存のtransformやjointを選び、ツリーを右クリックして「コントローラー」→「登録」で
追加します。複数行を選び、右クリックの「グループ」→「作成」でまとめると、
Mayaの階層を変えずにリグごとに整理できます。
グループ名をクリックすると、折りたたんだまま配下のコントローラーをMayaでも一括選択できます。
Ctrlクリックで個別の行や子グループを外せます。右クリックではMayaの選択を維持します。

右側の[「形状」タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程3-4-形状タブとホイール編集)で
[全32形状](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-10-全32形状の編集)から
形状タイプを検索・確定すると、選択中のコントローラーに即時反映します。初回は通常版を作成し、
置換時は各親の通常版・変形版を維持します。軸カラー4形状の変形入力はScale専用です。
`None`で通常版・変形版の本体とフォーカスを一緒に削除します。親や登録は維持します。
同じウィンドウで再び形状を選ぶと、[各親の設定と変形入力](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-14-noneとoffを経由した復元)が戻ります。
`visibility`などの管理外の配線も戻すには、削除をUndoしてください。
Mayaでシェイプを追加・削除したり、親を変更したりすると、選び直さずに形状表示が更新されます。

左の[ツリー](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#ツリーのアイコンと色見本)には、
形状アイコン、Draw Overrideの色見本、コントローラー名が並びます。
アイコン右下の青緑の印は変形版を示します。色見本の塗りつぶしはシェイプの色、枠線は親の色です。
行にカーソルを合わせると、形状名と色の設定元、色番号またはRGB値を確認できます。

通常版Cubeでは、形状タイプの下に[9グループ、59項目の形状設定](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-3-形状タブの残り7区画)があります。
例えばTransformの`geoScaleX`で、親のtransformやjointを変えずにシェイプをX方向へ拡縮できます。
複数選択時は最後に選んだコントローラーの値を表示します。
Fin・Part・Wideの詳細を調整するときは、各グループ先頭のチェックをONにしてください。

[「描画」タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-4-描画タブ)では、
TemplateとDrawの2グループで、クリック選択できる部分や線幅、透明度などを調整できます。
`drawStyle`を`Fill`に切り替えると線幅などの3行が隠れ、`Line`に戻すと元の値で再表示されます。
透明度のSliderはドラッグ中も表示に反映され、1回のUndoでドラッグ前の値に戻せます。

[「表示」タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#選択項目のハイライトと表示タブ)では、
本体の色と `Display Type` を設定します。色や表示タイプを変更すると、Draw Override も有効になります。
枠として残し、ビューポートから選ばれないようにしたいときは、色の下で `Template` を選びます。
元に戻すには、左のリストからコントローラーを選んで `Normal` にします。
形状を変更しても色と表示タイプは維持されます。

[「フォーカス」タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#フォーカスタブ)では、
「バウンディングボックスを指定する」をONにします。Offset の先頭で「現在の形状から」を
選び、「取得」を押すと、MayaのFキーで収める範囲を各本体の変形前の大きさと位置に合わせられます。
本体とフォーカスがともに変形版なら、「変形」グループの見出しを右クリックして
「本体の変形設定をコピー」を選べます。全形状の範囲取得には[工程6-6対応のプラグイン](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#bdctrlshpeditor)が必要です。

属性名をCtrlクリックするか、左ボタンで縦にドラッグして[複数選択](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-2-4-属性行の複数選択と右クリックメニュー)できます。
例えばOffsetを2行選んで数値を入力すると、各Cubeの両方の面が同じ値になります。値欄の上下ボタンを
押すと、各面の現在値から操作した行のStep分だけ増減します。選択した行を右クリックすると、
最後に選んだCubeの値に揃えたり、各属性を初期値に戻したりできます。

ツリーにフォーカスがあるときは、**Ctrl＋R**で登録、**Ctrl＋G**でグループ作成、
**Ctrl＋A**で全選択ができます。[ショートカットの一覧](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#右クリックメニュー)は
右クリックメニューでも確認できます。ツリーが空のときは、中央の案内をクリックしてからCtrl＋Rを押します。

中ボタンで行をドラッグすると、挿入ラインの位置や枠で囲まれたグループに移動できます。
選択中の行から始めると選択全体が、未選択の行から始めるとその項目だけが移動します。
閉じたグループの中央で少し待つと、枠が2回点滅して配下を表示します。上下端では自動スクロールします。
同名グループがある場合は、プルダウンで連番と統合の結果を切り替えて確認できます。
移動に成功すると、次回もその方法が選ばれます。
登録済みの行はMayaでの改名、削除、Undoに追従します。
右クリックの「コントローラー」→「解除」で選択したコントローラーをツリーから外せます。
「空グループ」→「全ての空グループを削除」では、現在のリグで削除されるグループの件数と
ロングネームを実行前に確認できます。

**Ctrl＋F**で「フィルター」内の[検索欄](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#2-5-2-検索欄と表示の復元)に移動します。
「全て」で`Arm hand`と入力すると、グループ名とコントローラー名を組み合わせて絞り込めます。
この状態で`Arm`をクリックすると、配下で条件に合うコントローラーだけを[Mayaでも一括選択](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#2-5-3-選択の復元とmayaとの同期)できます。
**Esc**で検索前の開閉状態とスクロール位置に戻ります。
検索しただけなら選択も元に戻り、検索中に選び直した場合はその選択が残ります。
検索中も登録・登録解除、[グループの作成・改名と中ボタンドラッグ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#2-5-4-検索中のグループ操作と移動)ができます。
`Arm`自体を移動すると、検索で隠れている子も一緒に移ります。

検索欄の下で[「コントローラーをリストに表示する」](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#2-5-5-コントローラーの表示切り替え)を
OFFにすると、グループだけを表示して整理できます。Maya上の表示は変わりません。
グループをクリックすると、配下で検索条件に合うコントローラーを一括選択できます。
このとき[全選択](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程2-6-2-全選択とショートカット)でも、
グループに所属していない最上位のコントローラーは選びません。

```python
from bd_tools import bd_ctrl_shp_editor

window = bd_ctrl_shp_editor.show()
print(window.selected_controllers())  # ツリーで選択中の有効なコントローラーの短名
print(window.editor.search_controllers("Arm hand"))  # グループ名と短名を組み合わせて検索
print(window.editor.get_values(*window.selected_controllers(), names="size"))
```

[検索用Python API](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#2-5-1-検索条件とpython-api)は
UIを開かずに`Editor`からも使えます。APIで検索してもMayaの選択やツリーの表示は変わりません。
通常版Cubeは登録名やグループから[属性の照会・一括編集・初期化](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-1-3-editorからの照会と編集)もできます。
各本体の現在値を基準にした[乗除算と正負反転](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-7-四則演算入力と倍率編集)には
`multiply_values()`、`divide_values()`、`negate_values()`を使います。

形状・描画・表示の数値欄では[四則演算と正負反転](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-3-値欄への入力と右クリック操作)が使えます。
例えば2と5の値を持つCubeを選び、値欄に`*=1.5`と入力してEnterを押すと、それぞれ3と7.5になります。
属性行を右クリックして「正負を反転する」を選ぶと、反転できる項目だけ符号を変えます。
[属性名を左ボタンで横にドラッグ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-6-属性名のドラッグ操作)すると、
数値は各行のStepで増減し、Boolは左右でOFF／ON、Enumは項目順に切り替わります。
数値の倍率を調整するときは、属性名を中ボタンで左右にドラッグします。
ボタンを離すとまとめて確定し、ドラッグ中にEscを押すと各Cubeの開始値に戻ります。

`ValueDrag`と`ValueDragEdit`に対応した工程4-7-7以降の`bakedanuki-util`を使用してください。
旧版の`bdUtilCommands.py`をロード済みなら、シーンを保存してMayaを再起動してください。
`bd_util.ui.MiddleDragReorderTreeWidget`には、
自動展開前の点滅と、非表示行を考慮した挿入位置の判定が必要です。
再起動が不要な場合、toolsだけを更新したときは`bd_tools.reload_package()`、utilも更新したときは
`bd_tools.reload_package(reload_util=True)`で反映します。登録はウィンドウを閉じるか、
シーンを切り替えるか、reloadするまで有効です。
[ツリーの操作とPythonの使用例](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#第2段階のツリー管理)も参照してください。

## Verification

日常的な確認です。

```powershell
.\scripts\format.cmd -Check
.\scripts\typecheck.cmd
.\scripts\test-unit.cmd
.\scripts\test-maya2025.cmd
```

整形、型検査、unit test はまとめて実行できます。

```powershell
.\scripts\check.cmd
```

Maya runtime test も含める場合です。

```powershell
.\scripts\check.cmd -IncludeMaya
.\scripts\test-maya-all.cmd
```

## Development Maya Launcher

個人の `Maya.env` を使わずに、tools と util を一時的に有効化して Maya を起動できます。

```powershell
.\scripts\launch-maya2025.cmd
.\scripts\launch-maya2026.cmd
.\scripts\launch-maya2027.cmd
```

環境変数の変更は、起動した Maya process のみに適用されます。

## Distribution

配布時は `bakedanuki-tools` と `bakedanuki-util` の `bakedanuki/` フォルダを、同じ
配布ルートへ重ねて配置します。rig を同梱する場合も同様です。

```text
bakedanuki/
  installer.py
  uninstaller.py
  launchers/
  modules/
    bd_tools.mod
    bd_util.mod
    bd_rig.mod       # rigを同梱する場合
  bakedanuki-tools/
  bakedanuki-util/
  bakedanuki-rig/    # rigを同梱する場合
```

共通の `installer.py` は、この `bakedanuki/modules` を `MAYA_MODULE_PATH` に登録します。
共通の `uninstaller.py` は、現在の Maya の `Maya.env` から同じパスだけを解除します。
同梱した tools・util は次回起動からまとめて無効になります。tools リポジトリでは
これらのスクリプトを複製しません。

## Documentation

- [Development](bakedanuki/bakedanuki-tools/docs/development.md)
- [Architecture](bakedanuki/bakedanuki-tools/docs/architecture.md)
- [bdCtrlShpEditor](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md)
- [ヘルプ連携仕様](bakedanuki/bakedanuki-tools/docs/help_integration.md)
- [Testing](bakedanuki/bakedanuki-tools/docs/testing.md)
- [Reloading](bakedanuki/bakedanuki-tools/docs/reloading.md)
- [Roadmap](bakedanuki/bakedanuki-tools/docs/roadmap.md)
- [AI Agent Guide](AGENTS.md)

## License

MIT License
