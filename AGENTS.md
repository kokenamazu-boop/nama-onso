# AGENTS.md — nama-onso

音素（モーラ）素材作りツール。核は Python、GUI は Tauri＋Python サイドカー
への入れ替え途中（段階1＝音素DB、段階2＝波形は移行済み）。

## 絶対に守ること

- `core.py` / `db.py` / `export_audio.py` / `gui.py` は、タスクが明示しない
  限り変更しない（現行 tkinter 版と新 GUI が同じ核を共有している）
- サイドカー（`sidecar/onso_sidecar.py`）のメソッド名と呼び出し形は固定：
  db系15メソッド＋wave系4メソッド。追加はタスクの明示がある時だけ
- サイドカーの stdout は JSON Lines 専用。ログとエラーは stderr へ
- 変更の締めは `python selftest.py` PASS が必須

## 決まっていること（GUI）

- 構成は1窓タブ（波形／音素DB／音素の選抜／音素錬成。錬成は 2026-12-27 に追加を決定）。別窓にしない
- テーマはライト／ダーク切り替え式。配色は Nama シリーズと切り離してよい
- 波形編集の意味は現行版と一致させる：境界の掴みは画面5px、最小区間5ms、
  キー微調整は ±5ms／Shift ±50ms／Alt ±1ms、境界ドラッグは重なり許可
  （自分の両端のみクランプ）、Undo は候補列スナップショット最大50で
  ドラッグ1ジェスチャ＝1エントリ
- ドラッグアウトは実ファイルパスの形（CrabNebula の drag プラグイン）

## 実行の作法（hub-impl 向け）

- 運用ルールの正は `tasks/README.md`（1バッチ1run、締めは commit＋push、
  作業ツリーをクリーンにして終える、長時間タスクはチェックポイント方式）
- コマンドは1行に1つずつ（連結・パイプは使わない）。HEAD は
  `.git/refs/heads/main` を直接読む（`git rev-parse` は使わない）
- バージョン確認やファイル操作などの実行系は、原則 python の単独
  コマンド経由（subprocess / hashlib / shutil）で行う
