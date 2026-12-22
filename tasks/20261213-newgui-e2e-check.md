# タスク：新GUIの裏側を実素材で通し確認する（配布版サイドカー）

ステータス：DONE
対象：確認のみ（新規は `tools/check_newgui_e2e.py` と、このファイルの結果欄）
ブランチ：main

## 目的
新GUIを公開する前に、「開く → 割り当て → 境界直し → 保存 → 音素DB → 書き出し」が
配布版サイドカーで実素材でも通ることを確かめる。画面の見た目と耳の判断は利用者が行うので、
このタスクの対象外。

## 完了の条件
- 下の「やること」すべてに PASS / FAIL / 未確認 と根拠（数値・エラー文）が書かれている
- 成果物を commit＋push し、作業ツリーがクリーン

## やること
項目ごとに結果欄へ書いて commit する（途中で切れても残す）。

- [x] 1. 既存の確認：`python selftest.py`、`python build/pilot-test/test_sidecar.py`、
  `python build/pilot-test/test_wave_sidecar.py`、`gui-tauri` で `npm test` と `npm run build`
  （`npm --prefix gui-tauri test` の形で1行ずつ）
- [x] 2. 配布版との一致：`gui-tauri/src-tauri/target/release/onso_sidecar.exe` が
  現在の `core.py` / `db.py` / `sidecar/` より新しい内容でビルドされているかを、
  日時と git 履歴で確認する。古ければその旨を書く（再ビルドはしない）
- [x] 3. 素材の用意：`D:\vst開発-old\jinriki\` の WAV 3本を、リポジトリ外の新しい一時フォルダへ
  コピーする。読みはファイル名（かな）。元ファイルは読み取りだけ
- [x] 4. `tools/check_newgui_e2e.py` を作り、2 の exe を JSON Lines で起動して、
  一時フォルダのコピーに対して順に実行する。呼び出し形は `sidecar/onso_sidecar.py` を読む
  - `wave.open` → `wave.align`（3本とも。所要秒、候補数、読みのモーラ数との一致）
  - 境界を1か所だけ動かし、確認済みにして `wave.save` → 開き直して値が残ること
  - `wave.export_rpp`
  - `db.build` → `db.search`（件数が保存した候補数と一致）→ `db.set_flags` →
    索引を作り直しても★が残ること
  - `db.export_wavs`（44.1kHz / 24bit / モノラル）、`db.export_csv`
  - 元 WAV の SHA-256 が実行前後で同じこと
- [x] 5. `batch.run`：同じ3本の別コピーで、一覧だけ（`list_only`）と実行の両方
- [x] 6. `curate.run`：合成音のテイクを一時フォルダに作って1回（実素材は使わない）
- [x] 7. 見つけた不具合を「現象 / 再現手順 / 該当ファイル」で列挙する。直さない

## やらないこと・変えない所
- `core.py` / `db.py` / `export_audio.py` / `gui.py` / `sidecar/` / `gui-tauri/` のソースを変更しない
- インストーラーの再ビルド、公開、タグ付け、GitHub Release の操作をしない
- 音声素材・DB・書き出し・`*.nama-voices.json` をリポジトリに入れない
- このリポジトリは公開。結果欄に素材の読み・ファイル名を書かず、「素材1〜3」と呼ぶ
- 削除は自分が作った一時フォルダの中だけ

## 見てほしい点
- 配布版は音程推定が YIN の簡易経路。候補の音程が欠ける・明らかに外れる（1オクターブなど）件数
- `wave.align` の所要時間と、進捗イベントが出ているか
- 日本語のファイル名・パスで失敗しないか

## 結果

### 変更点

- `tools/check_newgui_e2e.py`（新規・確認用ツールのみ。核／サイドカー／GUI は無変更）
  - 配布版 `gui-tauri/src-tauri/target/release/onso_sidecar.exe` を JSON Lines で起動し、
    引数 `--source` のフォルダから WAV を先頭3本（ファイル名順）コピーして
    リポジトリ外の一時フォルダで通し確認する。`--keep` で一時フォルダを残す
    （既定は終了時に自分の一時フォルダだけ削除）。終了コード 0=全 PASS / 1=失敗あり。
  - 出力に素材のファイル名・読みは出さず `mat1`〜`mat3` と呼ぶ（本結果では素材1〜3）。
    元 WAV は読み取りのみで SHA-256 を実行前後で比較。
  - 確認項目：`wave.open` → `wave.align`（所要秒・候補数・モーラ数・進捗イベント・
    音程の欠け/オクターブ疑い/推定元）→ 1境界を -8ms 移動＋`checked` → `wave.save` →
    `wave.open(load_bank=True)` で永続確認 → `wave.export_rpp` →
    `db.build`（進捗・件数）→ `db.search` → 移動境界/確認済みの DB 反映 →
    `db.set_flags`（★）→ mtime を進めて強制再索引 → ★残存 →
    `db.export_wavs`（件数・44.1kHz/24bit/モノラル）→ `db.export_csv`（件数・ヘッダ）→
    `batch.run`（`list_only` と実行）→ `curate.run`（合成テイク11本のみ）。
- 既存ファイルの変更なし（`core.py` / `db.py` / `export_audio.py` / `gui.py` /
  `sidecar/` / `gui-tauri/` は未編集。ビルドも再実行していない）。

### 1. 既存の確認（すべて PASS）

- `python selftest.py`：PASS
- `python build/pilot-test/test_sidecar.py`：PASS（`all sidecar checks passed`）
- `python build/pilot-test/test_wave_sidecar.py`：PASS（`all waveform sidecar checks passed`。
  このとき `wave.align took 38.1s for 4 units`、source.wav は 12.0 秒 48kHz ステレオ 16bit）
- `npm --prefix gui-tauri test`：PASS（Test Files 11 passed、Tests 71 passed）
- `npm --prefix gui-tauri run build`：PASS（`tsc && vite build`、`built in 763ms`）

### 2. 配布版 exe とソースの新旧（PASS：exe は現行ソースより新しい）

- `gui-tauri/src-tauri/target/release/onso_sidecar.exe`
  - サイズ 21,445,975 バイト、mtime `2026-12-04 06:54:34`
  - SHA-256 `77841209b6f46e45cc11accd194a082115800ade9f892367ea358dbdb93af687`
  - `build/sidecar-dist/onso_sidecar.exe` も同じ mtime・同じ SHA-256
- 現行ソースの最終変更（git 履歴）
  - `core.py`：`090e8ab` 2026-12-04 04:43:36
  - `db.py`：`60a9438` 2026-10-31 17:22:34
  - `batch.py` / `curate.py` / `coverage.py` / `export_audio.py` / `appenv.py`：`472c5c0` 2026-12-04 05:21:43
  - `sidecar/onso_sidecar.py`：`f355866` 2026-12-04 06:19:09（現行ソースで最新）
  - 作業ツリーのソース mtime も最新が 2026-12-04 06:16:49（`sidecar/onso_sidecar.py`）
- 判定：exe のビルド時刻 06:54:34 は現行ソースの最終変更 06:19:09 より後。
  exe の方が古いということはない（再ビルド不要）。
- 補足：exe の後のコミット `c2c800e`（2026-12-04 07:00:44）は
  `sidecar/build_sidecar.py` 追加と `gui-tauri/` の配布設定のみで、
  `core.py` / `db.py` / `sidecar/onso_sidecar.py` を含む実行時ソースは変更していない。

### 3. 素材の用意（PASS）

- `D:\vst開発-old\jinriki\` の WAV のうちファイル名順の先頭3本を選び、
  リポジトリ外の一時フォルダ（`%TEMP%\nama-e2e-*`）へコピーした。元ファイルは読み取りのみ。
- 素材1：2.80 秒・48000Hz・2ch・24bit・読みモーラ数 16
- 素材2：4.40 秒・48000Hz・2ch・24bit・読みモーラ数 13
- 素材3：3.525 秒・48000Hz・2ch・24bit・読みモーラ数 8
- 読みはファイル名の拡張子を除いた部分（かな）。素材名・読みはここには書かない。

### 4. 配布版 exe での通し確認（`python tools/check_newgui_e2e.py --source D:\vst開発-old\jinriki`）

合計：チェック 81 件、PASS 81、FAIL 0、不具合 0。サイドカー終了コード 0、
stderr に Traceback なし（2 行）。

#### wave.open → wave.align（PASS）

| | 素材1 | 素材2 | 素材3 |
|---|---|---|---|
| `wave.open` seconds | 2.800 | 4.400 | 3.525 |
| SHA-256（open が返す値＝元 WAV） | 一致 | 一致 | 一致 |
| ピーク本数 | 11200 | 17600 | 14098 |
| `wave.align` 所要 | 10.4 秒 | 10.6 秒 | 10.6 秒 |
| 候補数 | 16 | 13 | 8 |
| 読みのモーラ数 | 16 | 13 | 8 |
| 候補数＝モーラ数 | 一致 | 一致 | 一致 |
| 進捗イベント | align 1 回＋pitch 16 回 | align 1 回＋pitch 13 回 | align 1 回＋pitch 8 回 |
| warn の有無 | なし | なし | なし |

- 3本とも `wave.align` の前に phase=align イベントが1回、各候補ごとに phase=pitch
  イベントが1回ずつ出た（候補数と同数）。候補数は読みのモーラ数と一致。
- 音程（配布版は YIN の簡易経路）：
  - 素材1：候補16中 欠け4（母音なしの候補 2／母音ありで欠け 2：長さ 0.070s・0.120s）、
    推定元 yin 12、midi 中央値 70.89、中央値から 10 半音以上離れた候補 0
  - 素材2：候補13中 欠け2（母音なし 1／母音ありで欠け 1：長さ 0.140s）、
    推定元 yin 11、midi 中央値 63.96、10 半音以上 0
  - 素材3：候補8中 欠け2（母音なし 2／母音ありで欠け 0）、
    推定元 yin 6、midi 中央値 73.21、10 半音以上 0
  - 合計：欠け 8/37 のうち母音なし（cl 等、仕様上ピッチなし）5、
    母音ありで欠け 3（素材1の2件・素材2の1件、いずれも 0.070〜0.140 秒の短い候補）。
    fcpe の推定元は 0 件（配布版に onnxruntime は同梱されないため）。
    オクターブ外れ疑い（中央値±10半音以上、簡易判定）は 0 件。

#### 境界の移動 → `wave.save` → 開き直し（PASS）

- 素材1：候補列の中央の候補の start を 1.3100 → 1.3020 秒に移動し `checked` へ。
  `wave.save` の pending=15、`wave.open(load_bank=True)` で start=1.3020・`checked` が残存、
  他の候補は `auto` のまま。
- 素材2：start 2.3500 → 2.3420、pending=12、再オープン後も 2.3420・`checked` が残存。
- 素材3：start 1.6200 → 1.6120、pending=7、再オープン後も 1.6120・`checked` が残存。

#### `wave.export_rpp`（PASS）

- 3本とも `<REAPER_PROJECT` で始まるファイルが生成された
  （素材1：1451 バイト、素材2：1337 バイト、素材3：954 バイト）。

#### 音素DB（PASS）

- `db.build`：進捗（phase=index）2 イベント、banks=3、units=37（保存した候補数の合計 16+13+8=37）。
- `db.search`：37 件（保存した候補数と一致）。
  移動した境界と `checked` が各行に残っていることを3本とも確認
  （素材1 start=1.302 / end=1.47、素材2 start=2.342 / end=2.49、素材3 start=1.612 / end=2.44）。
- `db.set_flags`（favorite=True）：changed=1、`db.search(favorite=True)` で 1 件（対象行）。
- 索引の作り直し：3つの `.nama-voices.json` の mtime を未来へ進めて `db.build` を再実行。
  banks=3・skipped=0（3本とも再索引）、検索件数 37 のまま、`favorite=True` も 1 件で★が残存。
- `db.export_wavs`：書き出し 37 件／ファイル 37 個、全 37 個が 44100Hz・24bit・モノラル。
- `db.export_csv`：37 行、ヘッダ先頭 `name,phonemes,cons,vowel,prev_vowel,next_cons`。

#### 元 WAV の不変（PASS）

- 元フォルダの WAV 3本の SHA-256 は実行前後で同一。
- 一時フォルダへコピーした WAV（align 用・batch 用）の SHA-256 も実行前後で同一。
- 一時フォルダは確認後に削除（`--keep` で残した2回分とも削除済み）。

### 5. `batch.run`（PASS）

- 同じ3本の別コピー（素材集 JSON なし）に対して実行。
- `list_only`：total=3、ファイル一覧が3本のコピーと一致。
- 実行：total=3、ok=3、failed=0、skipped=0、所要 31.9 秒。
  phase=batch の done イベント 3 回、`batch-report.tsv` 生成あり。

### 6. `curate.run`（PASS：合成テイクのみ、実素材は不使用）

- 一時フォルダに合成テイク 11 本（`selftest.py` と同じ合成パターン、44.1kHz 16bit モノラル）を作成。
- mode=`two_take` で 1 回実行：aliases=6、selected=12、rejected=2、rerecords=1、
  `out\wav` のコピー 9 個、phase=curate の進捗イベント 11 回、所要 1 秒未満（表示 0.0 秒）。
- 合成テイクの SHA-256 は実行前後で同一。

### 7. 見つけた不具合

- なし（FAIL 0 件、ISSUE 0 件）。「現象 / 再現手順 / 該当ファイル」で列挙するものはない。
- 参考所見（不具合とは判定しない）：
  - 配布版の音程は全候補 YIN（`source: "yin"`）。母音ありの候補で音程が欠けたのは
    素材1の 2 件（0.070 秒・0.120 秒）と素材2の 1 件（0.140 秒）で、いずれも短い区間。
    素材3は母音なしの 2 件のみ欠け。オクターブ外れ疑いは 0 件。
  - 日本語のファイル名・パス（コピー先の WAV、`.nama-voices.json`、`_音素ラベル.rpp`、
    batch のレポート、書き出し WAV/CSV）で失敗・文字化けによるエラーは出なかった。

### 未確認（このタスクの対象外）

- GUI の画面表示・操作・耳での良し悪し（利用者確認）。
- インストーラー／配布アプリ本体（`nama-onso-db.exe`）からの起動（サイドカー exe を
  JSON Lines で直接起動して確認した。GUI 経由の確認はしていない）。
- FCPE 経路の音程（配布版 exe には同梱されず、配布版では YIN のみ）。
