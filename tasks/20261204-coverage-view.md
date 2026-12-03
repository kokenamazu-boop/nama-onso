# タスク：段階3 カバレッジ表示

ステータス：DONE
対象：gui-tauri/、sidecar/onso_sidecar.py（coverage.report の追加）
ブランチ：main

## 目的
現行 tkinter 版の「カバレッジ」（coverage.py）を新 GUI へ移植する。
判定と集計は核（coverage.py）のまま変えない。

## 仕様
- サイドカーに coverage.report を1つ追加する。既存メソッド
  （db系15＋wave系4＋batch.run＋curate.run）は変更しない
- 中身は coverage.report(folder, target) の戻りをそのまま返す
- 置き場は音素DBタブ内のサブビュー（一括処理の波形タブ内
  サブビューと同じ切り替えの作法）
- 対象フォルダは音素DBタブで開いている素材集フォルダを引き継ぐ
- 表示：モーラごとの所持状況（ある／ない／個数）の一覧と要約。
  目標テキスト（任意入力）を入れたら、足りないモーラの一覧も出す
- 目標テキストが空の時は所持状況と要約だけ（現行の動きに合わせる）

## 制約
- coverage.py / core.py / db.py / curate.py / batch.py /
  export_audio.py / gui.py は無変更

## 完了条件
- 同じフォルダで CLI（coverage.py）の report と新 GUI の表示の
  元になるデータが一致する
- 目標テキストあり／なしの両方で現行と同じ結果になる
- npm test / npm run build / npm run tauri build が通る
- python selftest.py PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実機の体感確認は名雪が行う

## 結果

### 変更点
- `sidecar/onso_sidecar.py`
  - `coverage.report` を1つ追加（`coverage.report(folder, target)` の戻りをそのまま返す）。
  - 既存メソッド（db系15＋wave系4＋batch.run＋curate.run）は変更なし。
  - モジュール説明の拡張一覧に `coverage.report` を追記。
- `gui-tauri/src/lib/coverage.ts`（新規）
  - `CoverageReport` などの型と、CLI の要約と同じ数え方をする純関数
    （`coverageEntries` / `coverageCounts` / `coverageTarget`）。
  - 集計の判定は持たず、Python の report を読むだけ。
- `gui-tauri/src/lib/coverage.test.ts`（新規）
  - 行順、2件以上／音程ばらつき／両方の件数、目標あり・なしの読み取りを検証。
- `gui-tauri/src/tabs/CoverageView.tsx`（新規）
  - 音素DBタブ内のサブビュー。音素DBで開いているフォルダを受け取り、
    `coverage.report` を呼ぶ。
  - モーラごとの所持（ある／件数／音程幅／長さ）と要約、1件だけのモーラ。
  - 目標テキストが空なら所持状況と要約のみ。入れると「揃った数／必要数」と
    足りないモーラを表示（250ms のデバウンスで再取得）。
- `gui-tauri/src/tabs/DbTab.tsx`
  - 音素DBタブに「音素DB／カバレッジ」のサブタブを追加（波形タブの
    一括処理サブビューと同じ `wave-subtabs`／`wave-subview` の作法）。
  - 既存の一覧・操作はそのまま「音素DB」サブビュー内に移設。
- `gui-tauri/src/styles.css`
  - カバレッジ一覧・要約用のスタイルを追加（`coverage-*`）。

### 確認結果
- `npm test`: 10 files / 66 tests passed（coverage.test.ts 6 tests を含む）
- `npm run build`: `tsc && vite build` 成功
- `npm run tauri build`: 成功（`src-tauri/target/release/nama-onso-db.exe`）
- `python selftest.py`: PASS
- データ一致の確認: 一時フォルダに素材集を2つ作り、`coverage.report(folder, target)`
  とサイドカーの `Sidecar.coverage_report` を target あり／なしで比較し、
  JSON が完全一致することを確認（確認用スクリプトは実行後に削除）。
- GUI 実機の体感確認（表示・操作感）は未実施（名雪の確認待ち）。

