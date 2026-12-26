# タスク：音素DBを「声の明るさ」（フォルマントの高さ）で並べ替える

ステータス：DONE
対象：`sidecar/`、`gui-tauri/src/`、`tools/`
ブランチ：main

> 使えるコマンドは `python`、`npm`、`npx`、`cargo`、`git` など許可されたものだけ。`ls` や `echo` が拒否されても
> 止まらず、ファイル一覧は読み取り機能を使う。コマンドは1行に1つ。

## 目的
同じ母音でも、こもった声と明るい声を並べて選べるようにする。

## 利用者の決定（2026-12-27）
- 指標は「声の明るさ」1本。F1・F2 の別列は作らない

## 完了の条件
- 音素DBの表に「明るさ」列があり、見出しで昇順・降順に並ぶ。測れない候補は常に末尾で「-」
- 合成母音（フォルマントを指定して作った音）で、高い設定ほど値が大きくなるテストが PASS
- 音程だけを変えてフォルマントが同じ合成音では、値の差が小さい（差を結果に数値で書く）
- `python selftest.py`、`npm --prefix gui-tauri test`、`npm --prefix gui-tauri run build` が PASS
- `python sidecar/build_sidecar.py` と `npm --prefix gui-tauri run tauri build` が PASS

## やること
- [x] `sidecar/formant.py`（新規、numpy＋標準ライブラリのみ）：母音区間の中央部を LPC で解析し、
  F1〜F3 の幾何平均（Hz）を返す。無声・短すぎる・推定不能は None
- [x] 母音区間は素材集 JSON の `phoneme_starts` から取る。無ければ区間の後半
- [x] 値は同じ索引 DB の新しいテーブル（sidecar が作る）に保存し、区間が変わった時だけ再計算する。
  `db.build` の後と、未計算の行がある検索の前に計算し、進捗イベントを出す
- [x] `db.search` の結果に `bright` を足し、`sort: "bright"` は sidecar 側で並べる
- [x] 画面：列と並べ替えを追加。列の説明に「同じ母音に絞って比べる」と出す
- [x] 確認と結果の追記

## やらないこと・変えない所
- `core.py` / `db.py` / `export_audio.py` / `gui.py` を変更しない
- サイドカーの既存メソッド名・呼び出し形は変えない（`bright` の追加のみ）
- 元 WAV を書き換えない。依存ライブラリを増やさない
- 非表示・★の動きを変えない
- 公開、タグ付け、Release の操作をしない。公開リポジトリなので素材名・個人のパスを書かない

## 見てほしい点
- 件数が多い時の初回計算の時間（500件で何秒か、合成素材で測る）
- 声が高い素材で値が倍音に引っ張られていないか

## 終わったら
結果を下に追記し、ステータスを更新して commit・push。作業ツリーをクリーンにする。

## 結果

### 変更点
- `sidecar/formant.py`（新規）：母音区間の中央60%を16kHz相当へ間引き、25msフレームのLPC（次数10）で
  F1〜F3を推定し、幾何平均（Hz、小数1桁）を返す。無声（自己相関による有声音判定）・40ms未満・
  フォルマント3本が取れない場合は `None`。母音区間は `phoneme_starts` の最後の母音から取り、
  無い場合は区間の後半を使う。
- `sidecar/onso_sidecar.py`：
  - 同じ索引DBに `unit_brightness` テーブルを作成（sidecar側で `CREATE TABLE IF NOT EXISTS`）。
    `(bank_path, unit_id)` ごとに元WAVパス、母音区間の開始・終了、値を保存。
  - 母音区間または元WAVパスが変わった行だけ再計算。無計算の行は `None` でも保存して再試行しない。
  - `db.build` の後と `db.search` の前に未計算・変更行を計算し、`phase="bright"` の進捗
    イベント（`done` / `total`）を出す。
  - `db.search` の各行に `bright`（数値または `null`）を追加。`sort: "bright"` は sidecar 側で
    並べ替え、昇順・降順とも測れない行を末尾に置く。
  - 既存メソッド名・呼び出し形・stdout形式は変更していない。
- `gui-tauri/src/`：
  - 表に「明るさ」列（`col-bright`）を追加し、見出しクリックで `bright` の昇順・降順。
    値は四捨五入した整数、測れない行は `-`。見出しの説明と表下のヒントに
    「同じ母音に絞って比べる」を表示。
  - 並びの選択肢に「明るさ」を追加。`db.build` / 検索中の `phase="bright"` 進捗を表示。
  - 型 `Row.bright`、`COLUMN_SORT.bright`、`brightLabel` を追加。
- テスト・確認用：
  - `gui-tauri/tests/brightness.test.ts`：合成母音で設定を上げると値が増えること、
    音程だけ変えたときの差が小さいこと、無声・短すぎる区間が `None` になることを確認。
  - `gui-tauri/src/lib/format.test.ts` / `search.test.ts`：明るさラベルと列の対応を追加。
  - `tools/check_formant.py`（新規、合成素材のみ）：sidecarをJSON Linesで動かし、`db.build` の
    進捗、`db.search` の `bright` 追加、昇順・降順で `None` が末尾、未変更区間を再計算しないこと、
    区間変更分だけ再計算することを確認。`ONSO_SIDECAR` でビルド済みexeも指定可能。

### 確認結果
- `python selftest.py`：PASS
- `npm --prefix gui-tauri test`：PASS（13 files / 81 tests）
- `npm --prefix gui-tauri run build`：PASS
- `python sidecar/build_sidecar.py`：PASS（`onso_sidecar.exe` 21.3 MiB）
- `npm --prefix gui-tauri run tauri build`：PASS（exeとNSISバンドルを生成）
- `python tools/check_formant.py`：PASS（ソース版 sidecar／ビルド済みexeの両方）
- 合成母音（フォルマント指定、f0=150 Hz）の明るさ：
  - (800, 1200, 2800) Hz → 1420.7
  - (950, 1450, 3300) Hz → 1687.2
  - (1100, 1650, 3800) Hz → 1898.8
  - 設定を高くすると値が大きくなることを確認。
- フォルマント固定 (800, 1200, 2800) Hz・音程だけ変更：
  - f0=110 Hz → 1417.4 / 150 Hz → 1420.7 / 220 Hz → 1461.5 /
    330 Hz → 1466.0 / 440 Hz → 1474.7 / 587 Hz → 1378.9
  - 110〜440 Hz の最大差は 57.3 Hz（平均の約4.0%）。110〜587 Hz 全体では
    最大差 95.8 Hz（約6.7%）。高い音程では F2 が近い倍音に寄る傾向は残るが、
    明るさの変動は1割未満だった。
- 合成500件（1ファイル・500候補、0.25秒間隔）の初回 `db.build`（索引＋明るさ計算）：
  1.29秒（ソース版）／1.54秒（ビルド済みexe）。
- 未変更区間の2回目の検索で明るさ進捗イベントが出ないこと、区間を変えた2件だけが
  再計算されることを `tools/check_formant.py` で確認。
- 未確認：実機画面での見た目（列幅・見出しクリック・進捗表示）の目視は未実施
  （ビルドと純関数テストのみ）。実声素材での精度・計算時間は未測定（合成素材のみ）。
