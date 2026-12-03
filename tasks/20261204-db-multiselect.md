# タスク：音素DBの複数選択＋一括操作

ステータス：DONE
対象：gui-tauri/（音素DBタブ）、必要なら sidecar/onso_sidecar.py
　　　（db.set_flags のまとめ渡し）
ブランチ：main

## 目的
音素DBの整理作業を速くする。名雪の決定（2026-12-04）：
複数選択は Ctrl／Shift 対応で入れる。

## 仕様
- 選択：通常クリック＝1行選択、Ctrl+クリック＝追加／解除、
  Shift+クリック＝範囲選択（OS の表作法どおり）
- 一括操作の対象：★の切替（付ける／外す）、非表示／戻す、タグ付け
  （既存のタグ入力の作法に合わせる）
- 名前変更・試聴・波形で開く・元のフレーズを開くは単一行のまま
- 選択中の件数を表示する（「n 件選択中」）
- 検索条件や並び替えを変えたら選択は解除する
  （見えていない行への誤爆防止）
- 受け側は既存の db.set_flags を本線とし、件数が多い時は1回の
  呼び出しでまとめて渡せる形にする。メソッドの追加や形の変更が
  必要なら、その範囲に限ってよい（既存の呼び出し形は壊さない）

## 制約
- 核（core/db/curate/batch）は無変更
- 仮想スクロールの既存実装と両立させる（全行 DOM 描画にしない）

## 完了条件
- Ctrl／Shift の選択が効き、一括操作が選択行全部に反映される
- 検索・並び替えの変更で選択が解除される
- npm test（選択ロジックのテストを追加）/ npm run build /
  npm run tauri build が通る。python selftest.py PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実機の体感確認は名雪が行う

## 結果

### 変更点
- `gui-tauri/src/lib/selection.ts`（新規）：クリック選択のロジックを関数化。
  - 通常クリック＝1行、Ctrl/Cmd＝追加・解除、Shift＝アンカーからの範囲、
    Ctrl+Shift＝既存選択に範囲追加。Shift 後のアンカーは維持。
  - `selectedRows()` で表示順の選択行を返す。
- `gui-tauri/src/lib/selection.test.ts`（新規）：上記の選択ロジックのテスト6件。
- `gui-tauri/src/tabs/DbTab.tsx`
  - 行クリックを `clickSelection` に置換（Ctrl/Shift 対応は既存挙動を踏襲）。
  - 検索条件の変更（`patchFilters`）と検索・並び替え（`runSearch`）で選択を解除。
    フラグ・タグ・名前変更後の再検索は `keepSelection` で、まだ表示されている行だけ選択維持。
  - アクションバーに「n 件選択中」を表示。
  - ★切替／非表示／タグ付けは `targetRows()`（＝選択全行、なければアクティブ行）に一括適用。
    `db.set_flags` に `rows` をまとめて1回で渡す（サイドカーは既存の複数行対応をそのまま使用、変更なし）。
  - タグ付け：`TagDialog` を追加。空文字でタグ外し。Undo（flags エントリ）に載せる。
  - 名前変更は仕様どおり単一行のみ（モーダルに選んだ行を保持）。試聴・波形で開く・
    元のフレーズを開くも従来どおり単一行（アクティブ行）。
- `gui-tauri/src/components/Dialogs.tsx`：`TagDialog` を追加（RenameDialog と同じ作法）。
- `gui-tauri/src/styles.css`：アクションバー内の選択件数ピルの余白調整（`.actionbar .sel-count`）。
- `core.py` / `db.py` / `export_audio.py` / `gui.py` / `sidecar/` は無変更。

### 確認結果
- `npm test`（gui-tauri）: 8ファイル / 49テスト PASS（selection.test.ts 6件を含む）
- `npm run build`（gui-tauri）: PASS
- `npm run tauri build`（gui-tauri）: PASS（release exe 生成まで確認）
- `python selftest.py`: PASS
- 実機の体感確認（マウス操作での Ctrl/Shift 選択、タグ付けの見え方）は未実施。名雪の確認待ち。
