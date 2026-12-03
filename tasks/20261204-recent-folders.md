# タスク：最近使ったフォルダの履歴

ステータス：DONE
対象：gui-tauri/
ブランチ：main

## 目的
フォルダを選び直す手間を減らす。名雪の要望（2026-12-04）。

## 仕様
- 対象の入口：音素DBの素材集フォルダ、一括処理のフォルダ、
  選抜タブの元フォルダ／出力先
- 役割ごとに最近使ったフォルダを覚える（上限8件、新しい順、
  重複は先頭へ繰り上げ）
- フォルダ欄のそばに候補（ドロップダウン等）を出し、選ぶと
  そのフォルダが入る。直接入力と参照ボタンの既存の使い方は
  壊さない
- 保存先はテーマと同じ localStorage でよい
- 実在しないフォルダは候補に出さない（表示時に確認する）

## 制約
- 核とサイドカーは無変更

## 完了条件
- 各入口で履歴が残り、候補から選べる
- npm test（履歴の追加・重複繰り上げ・上限のテストを追加）/
  npm run build / npm run tauri build が通る
- python selftest.py PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実機の体感確認は名雪が行う

## 結果

ステータス：DONE

### 変更点
- `gui-tauri/src/lib/recent.ts`（新規）：役割ごとの履歴の純関数。
  `pushRecent`（新しい順・重複は先頭へ・上限8）、`readRecent`/`writeRecent`
  （壊れたJSONと重複も掃除）、`recordRecent`、`existingRecent`（実在確認）。
  保存先は theme と同じ localStorage（`nama.onso.recent.<role>`）。
- `gui-tauri/src/lib/recent.test.ts`（新規）：追加・重複繰り上げ・上限・
  役割分離・壊れたJSON・実在フィルタのテスト。
- `gui-tauri/src/components/RecentFolders.tsx`（新規）：フォルダ欄のそばに
  出す「履歴」ドロップダウン。選択でフォルダ欄へ反映し、実在しないものは
  表示時に除外。`recordRecent` の通知で自動更新する。
- `gui-tauri/src/lib/api.ts` / `gui-tauri/src-tauri/src/lib.rs`：
  フォルダ実在確認用の `path_exists` コマンドを追加（`is_dir` のみ。
  サイドカーのメソッドは増やしていない）。
- `gui-tauri/src/tabs/DbTab.tsx`：素材集フォルダの開く／索引作成時に履歴へ記録し、
  入力欄のそばに履歴を追加。直接入力・参照ボタンはそのまま。
- `gui-tauri/src/tabs/BatchView.tsx`：一括処理フォルダ選択時に履歴へ記録。
  フォルダ表示のそばに履歴を追加し、選ぶと一覧を読み直す。
- `gui-tauri/src/tabs/CurateTab.tsx`：選抜タブの元フォルダ／出力先で
  参照・実行時に履歴へ記録し、各欄のそばに履歴を追加。
- `gui-tauri/src/styles.css`：`.recent-select` の見た目だけ追加。

### 確認結果
- `npm test`：9ファイル / 60テスト PASS（recent の11テストを含む）
- `npm run build`：PASS（tsc + vite）
- `npm run tauri build`：PASS（release exe 生成）
- `python selftest.py`：PASS
- 実機でのドロップダウンの体感確認（表示位置など）は未実施。名雪の確認待ち。
- 核（`core.py` / `db.py` / `export_audio.py`）とサイドカーは無変更。

