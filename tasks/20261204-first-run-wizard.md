# タスク：段階3 初回ウィザード（案内ビュー）

ステータス：DONE
対象：gui-tauri/
ブランチ：main

## 目的
現行 tkinter 版の初回ウィザード（gui.py の show_wizard）を
新 GUI へ移植する。初めて開く人が、素材集作りの流れを
アプリの中で追えるようにする。

## 仕様
- 初回起動時だけ案内ビューを出す（既読フラグは localStorage、
  テーマ保存と同じ置き場）
- ヘッダー等に「ヘルプ」相当の入口を置き、いつでも開き直せる
- 文面は現行ウィザードを土台に、新 GUI の構成（波形／音素DB／
  音素の選抜のタブ、一括処理とカバレッジの置き場）に合わせて
  書き直す。現行にしかない機能（別窓の説明等）は引きずらない
- 流れ：素材の用意 → 波形タブで割り当て・保存 → 音素DBで探す →
  選抜タブで音源化、の順に短く案内する
- 閉じたら通常画面に戻る。案内を見ずに閉じることもできる

## 制約
- 核とサイドカーは無変更
- 文面の最終確認は名雪が実物を見て行う（ここでは土台まで）

## 完了条件
- 初回だけ自動で出て、2回目以降は出ない。ヘルプから開き直せる
- npm test / npm run build / npm run tauri build が通る
- python selftest.py PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）

## 結果

ステータス：DONE

### 変更点

- `gui-tauri/src/lib/wizard.ts`（新規）
  - 既読フラグ `nama.onso.wizardSeen`（テーマ・最近フォルダと同じ
    localStorage 置き場）と `hasSeenWizard` / `markWizardSeen`
  - 案内の文面データ `WIZARD_STEPS`（素材の用意 → 波形タブで割り当て・
    保存（一括処理に言及）→ 音素DBで探す（カバレッジに言及）→ 選抜タブで
    音源化）。現行ウィザードの mvt 導入 UI・別窓説明は引きずらず、
    項目ごとにタブ名を持たせた
- `gui-tauri/src/components/Wizard.tsx`（新規）
  - 既存 `Modal` を使った案内ビュー。左に全ステップの一覧（クリックで
    移動）、下に選択中ステップの説明。戻る／次へ／はじめる／閉じる。
    外側クリック・Esc でも閉じられる
- `gui-tauri/src/App.tsx`
  - 起動時に既読フラグを見て初回だけ自動表示（表示時点で既読にする）
  - ヘッダー右端に「ヘルプ」ボタンを追加し、いつでも開き直せる
- `gui-tauri/src/styles.css`
  - `.shell-help` とウィザード（`.wizard-*`）のスタイルを追加。
    既存の配色変数を使うのでライト／ダーク両対応
- `gui-tauri/src/lib/wizard.test.ts`（新規）
  - 初回のみ表示・既読後の非表示・storage 例外時の挙動・ステップの
    並びと必須項目を確認（5 tests）

核（`core.py` / `db.py` / `export_audio.py` / `gui.py`）とサイドカーは無変更。

### 確認結果

- `npm test`（gui-tauri）: PASS（11 files / 71 tests。うち wizard 5 tests）
- `npm run build`（gui-tauri）: PASS
- `npm run tauri build`（gui-tauri）: PASS（`nama-onso-db.exe` 生成）
- `python selftest.py`: PASS

### 未確認

- 実画面の目視はしていない（Tauri 実行中の見た目、初回→2回目の
  自動表示切り替え、ヘルプからの再表示）。文面の最終確認は名雪が実物を
  見て行う前提の土台まで。

