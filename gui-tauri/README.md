# なま音素 GUI 試作（段階1 DB窓＋段階2 波形窓＋段階3 一括処理／音素の選抜）

`nama-onso-db-pilot-spec-20261114.md`（段階1）と
`nama-onso-waveform-stage2-spec-20261115.md`（段階2）を、既存の tkinter 版とは
別アプリとして実装したものです。既存の `core.py` / `db.py` / `export_audio.py` /
`gui.py` は変更していません。

## 構成

```text
gui-tauri/
  src/                 React 19 + TS
    tabs/DbTab.tsx     段階1の音素DB窓（既存タブ）
    tabs/WaveTab.tsx   段階2の波形窓（メイン）
    tabs/BatchView.tsx 段階3のフォルダ一括処理（波形タブ内のサブビュー）
    tabs/CurateTab.tsx 段階3の音素の選抜（独立タブ）
    tabs/AlchemyTab.tsx 音素錬成（独立タブ）
    components/WaveView.tsx  wavesurfer.js の波形・リージョン・操作
  src-tauri/           Tauri 2：窓・ダイアログ・サイドカー・音声のasset許可
sidecar/
  onso_sidecar.py      stdin/stdout の JSON Lines サーバー
```

1窓のタブ構成です（U-4）：**波形 / 音素DB / 音素の選抜 / 音素錬成**。
Rust はサイドカーの起動・終了、JSON の往復、ダイアログ、ドラッグ、asset protocol の
許可だけを担当します。検索・整列・保存・書き出しのロジックはサイドカー（＝既存の
Python 関数）側です。

## 動かす

必要なもの：Node.js 20+、Rust（stable）、Python 3.11+、WebView2。
`numpy` は入っていれば書き出しが速くなります（無くても動きます）。

```powershell
cd gui-tauri
npm install
npm run tauri dev
```

初回は Rust のビルドに数分かかります。サイドカーは dev では
`python sidecar/onso_sidecar.py` として起動します。Python の場所は
`NAMA_ONSO_PYTHON`、スクリプトは `NAMA_ONSO_SIDECAR` で変更できます。

## 配布用ビルド（NSIS インストーラー）

配布版はサイドカーを PyInstaller の exe に固めて同梱します。PC 側の Python は不要です。

```powershell
pip install pyinstaller
npm run build:sidecar    # -> src-tauri/binaries/onso_sidecar.exe
npm run tauri build      # -> src-tauri/target/release/bundle/nsis/なま音素_<version>_x64-setup.exe
```

- `build:sidecar` は `sidecar/build_sidecar.py` を呼びます。出力は gitignore 済み。
- 同梱するのはサイドカー本体だけです。`mvt`（mVocalToolkit）と FCPE モデルは
  同梱しません（現行どおり外部依存）。`onnxruntime` も同梱しないため、配布版の
  音程推定は YIN の簡易経路になります（FCPE はソース実行時のみ）。
- インストール後は、アプリと同じフォルダの `onso_sidecar.exe` を Rust 側が起動します
  （`resources` の `binaries/onso_sidecar.exe` → `onso_sidecar.exe` マップ）。
- 起動経路の上書きは従来どおり `NAMA_ONSO_SIDECAR`（`.exe` なら直接起動、
  `.py` なら Python で起動）です。

## 決定済みの未決事項（2026-11-15 名雪）

- **W-1**：asset protocol ＋ HTMLAudioElement（MediaElement）で元WAVをストリーミング再生。
  開いたWAVだけを Rust 側で `asset_protocol_scope().allow_file` に追加します。
- **W-2**：境界ドラッグは現行どおり重なり許可（自分の両端のみクランプ、最小区間5ms）。
- **W-3**：Space は選択候補の再生/停止のみ。全体再生は段階3。
- **W-4**：段階2に DB→波形の接続まで入れる。DB行の「波形で開く」で、元WAV・
  既存素材集の候補列・その区間を波形タブに開きます。

## 画面の要点

### 波形タブ（段階2）
- WAVを開く／起動引数のWAV、歌詞、自動で割り当て、素材集を保存。
- wavesurfer.js 8 の波形＋Regionsプラグイン。peaks はサイドカーの
  `core.build_peak_grid` の min/max を `[min, max, min, max, ...]` に interleave して
  1チャンネルの peaks として渡します。Regions は区間の帯・ラベル表示に使い、
  境界の5px掴み・5ms下限の編集は gui.py と同じ意味を保つため自前のオーバーレイで
  行います（Regions のリサイズハンドル幅や重なり許可の差を避けるため）。
- 候補区間の帯（緑＝確認済み／橙＝要確認）、選択枠、音素ティック、時間グリッド。
- 波形クリックでシーク（境界の5px以内は掴みを優先）、プレイヘッド、
  選択区間の再生・停止・ループ試聴。
- 境界ドラッグ（画面5px掴み、最小区間5ms）、キー微調整
  （←/→ ±5ms、Shift ±50ms、Alt ±1ms）、名前変更、確認済み化。
- Undo/Redo は候補列スナップショット・最大50。ドラッグ1ジェスチャ＝1エントリ。
- 要確認フィルタ、全体表示、ホイール移動、Alt+ホイールのカーソル中心ズーム
  （最小表示幅20ms）、REAPER用RPP書き出し。
- ライト／ダーク切り替え（U-2）。確認済み＝緑／要確認＝橙だけを機能色として残し、
  それ以外は素朴な中性色です。

### 波形タブ内：フォルダ一括処理（段階3）
- 波形タブのサブビュー切り替え（「波形編集」／「フォルダ一括処理」、独立タブにしない）。
- フォルダ選択で対象 WAV と件数を表示。歌詞モード（auto／name／stem／txt）だけ出し、
  区切り文字は CLI のまま（B-2）。
- 既存 JSON の上書き（force）は既定 OFF。ON にすると実行前に確認ダイアログを出す（B-1）。
- 実行はサイドカーの `batch.run`（スレッド＋`phase: "batch"` の進捗イベント）。
  ファイルごとに「n/N・今のファイル・状態」を出し、画面は固まらない。
- 終了後は OK／失敗／スキップ・units・note の一覧と、フォルダ内
  `batch-report.tsv`（`batch.write_report` の出力そのまま）を表示する。
- 一覧は同じ `batch.run` の `list_only` を使う（追加メソッドは `batch.run` の1つだけ）。

### 音素の選抜タブ（段階3）
- 現行の選抜窓（`curate_gui.py`）をタブへ移植。判定ルールは `curate.py` のまま。
- 入力3点（元のWAV／oto.ini（任意）／出力先）、モード3択、分割点、prefix.map、
  OTO補正、音源名・作者。元フォルダの初期値は、素材集が開かれていればそのフォルダ。
- 出力先にファイルがあるときは、実行前に「管理ファイルだけ消して作り直す」確認を出す。
- 実行はサイドカーの `curate.run`（スレッド＋`phase: "curate"` の進捗イベント、
  `done` / `total` / `name`）。ログは500件ごと、ステータスは200件ごとに更新（C-4）。
- 結果はステータス＋テキストログ＋再録候補の簡易表（C-1）。書き出し一覧には
  `features.csv` も含める（C-5）。「出力フォルダを開く」「selection.csv を開く」は完了後に有効。
- 閾値の詳細設定・設定ファイル読み込み・試聴／手動差し替えは GUI に出さない（C-2 / C-3）。
- タブを切り替えても入力欄は保持する。

### 音素DBタブ（段階1）
- フォルダ・索引・書き出しメニュー、絞り込み、仮想スクロールの10列表。
- 検索結果・並びは `db.search` と一致。★・非表示・別名・重複整理・Undo/Redo。
- 試聴（WebAudio）、REAPER／エクスプローラーへのドラッグ準備。
- 追加：選択行を波形タブで開く（W-4）。

### 音素錬成タブ
- かな1モーラを入力して `alchemy.candidates` を呼び、子音側・母音側の候補
  （発音・音程・明るさ・長さ・★）を並べる。素材フォルダは音素DBで開いているもの。
- 候補は `db.preview` で試聴、選んだ2つは `alchemy.preview` で合成・試聴し、
  `alchemy.save` で `<素材フォルダ>/alchemy/` に保存する。クロスフェード長は 5〜60ms。
- 保存後に「索引を更新」（`db.build`）で音素DBの検索に反映する。
- 試聴は常に前の音を止めてから再生し、重ならない。

## 確認用

```powershell
# 段階1のDB窓プロトコル（検索一致・フラグ保持・書き出し一致）
python build\pilot-test\test_sidecar.py

# 段階2の波形プロトコル（align一致・保存JSON一致・RPP一致）
python build\pilot-test\test_wave_sidecar.py

# 核に手を入れていないことの確認
python selftest.py

# 画面側のロジック
cd gui-tauri
npm test
npm run build
```

`build/pilot-test/` は gitignore された作業用フォルダで、合成した素材集を作って
上記チェックに使います（リポジトリに音声は入りません）。

### 試作時点の実測（合成素材）

- 150素材集 × 30候補 = 4,500件：索引 約1.4秒、検索（全件）約100ms
  （サイドカー単体 約70ms＋IPC）。表のDOM行は常に約24行だけ。
- 12秒WAV＋歌詞4モーラ：`wave.align` 約17秒（mvt、モデル準備済み）。進捗イベントで
  「音素を推定中」「ピッチ n/N」を表示し、画面は固まりません。
- 180秒 / 44.1kHz / ステレオ（31MB）：`wave.open`（facts＋peaks 203,539点）約3.0秒。
  波形は全表示から20ms付近までズームでき、表示キャンバスは可視分の8〜12枚だけ。
- 波形は12秒で全表示、20ms付近までズーム可能。wavesurfer 8 のマルチキャンバスで
  描画されます。ループ・プレイヘッド・クリックシークを確認済み。
- 実素材での一連（開く→割り当て→境界直し→保存）の体感確認は名雪側でお願いします。

## 現行 tkinter 版との違い・見つけた点

- 「非表示も表示」は `db.search(hidden=false)`（非表示も含める）として実装しました。
  現行 `DBWindow.refresh` は `hidden=True` を渡しており、非表示だけを表示します。
- `db.search` の `display` は音素からかなを引き直すため、別名 `あA3` が `あ` に戻ります。
  波形タブは候補名をそのまま表示し、DBタブは `name != raw_name` のとき別名を優先します。
  ドラッグ名・書き出し名は現行どおり `display` です。
- 並べ替えに `確認済み` を追加しました（`db._order_terms` の11種に合わせるため）。
- `db.duplicates` の返す行に `note` / `ms` がないため、サイドカー側で表示用の値を足しています。
- 段階1の15メソッドは変更していません。段階2で追加したのは
  `wave.open` / `wave.align` / `wave.save` / `wave.export_rpp`、段階3で追加したのは
  `batch.run` と `curate.run`、音素錬成で追加したのは `alchemy.candidates` /
  `alchemy.preview` / `alchemy.save` です。
