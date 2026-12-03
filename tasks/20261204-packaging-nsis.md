# タスク：同梱・配布（サイドカー同梱＋NSIS インストーラー）

ステータス：DONE
対象：gui-tauri/（tauri.conf.json とバンドル設定）、
　　　sidecar の同梱ビルド手順
ブランチ：main

## 目的
新 GUI を配布できる形にする。名雪の決定（2026-12-04）：
- 配布形は NSIS インストーラー（Nama Hub と同じ形）
- U-3 は「サイズは気にしない（動けばよい）」で決定済み

## 実装内容
- Python サイドカーを PyInstaller で固め、Tauri のバンドル
  （externalBin またはリソース）に同梱する。アプリは同梱
  サイドカーを起動する形にし、PC 側の Python 環境に依存しない
- mvt（mVocalToolkit）や FCPE 等の外部道具は同梱しない
  （現行どおり外部依存のまま。その旨を結果に明記する）
- tauri.conf.json の bundle.active を有効化し、NSIS
  インストーラーを生成する。製品名は「なま音素」、
  スタートメニューへの登録はインストーラー側で行う
- アプリアイコンはテーマ統一タスクの Hub 風タイルに合わせる
  （このタスクの時点で未実施なら、既存アイコンで進めて結果に残す）

## 制約
- 核（core/db/curate/batch/coverage）とサイドカーのメソッド・
  挙動は無変更（同梱のための起動経路の変更は可）

## 完了条件
- インストーラーが生成できる（npm run tauri build で NSIS が出る）
- インストールした状態で、Python 環境に依存せずアプリが起動し、
  サイドカーとの通信（db.open 等の基本動作）が成立する
  （ヘッドレスで確認できる範囲でよい。実機の最終確認は名雪）
- インストーラーの実測サイズを結果に記録する
- npm test / python selftest.py PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 署名はしない（現行の Hub と同じく未署名でよい）

## 結果

### 変更点

- `sidecar/build_sidecar.py`（新規）
  - サイドカーを PyInstaller の onefile exe に固めるビルドスクリプト。
    出力は `gui-tauri/src-tauri/binaries/onso_sidecar.exe`（gitignore 済み）。
  - 解析パスにリポジトリ直下を追加し、`core` / `db` / `curate` / `batch` /
    `coverage` / `export_audio` を同梱。numpy は同梱。
  - `onnxruntime` / `tensorflow` / `keras` / `torch` / `scipy` / `matplotlib` /
    `h5py` / `pandas` / `PIL` / `grpc` / `lz4` / `fsspec` / `tkinter` /
    `tkinterdnd2` は同梱しない（外部依存のまま）。
- `gui-tauri/src-tauri/src/lib.rs`
  - サイドカーの起動経路を `SidecarProgram`（同梱 exe / dev の Python スクリプト）
    に整理。探索順は `NAMA_ONSO_SIDECAR`（`.exe` は直接、`.py` は Python）→
    同梱 exe（resource_dir / exe と同じフォルダの `onso_sidecar.exe`、
    `binaries/`、`sidecar/`）→ リポジトリの `sidecar/onso_sidecar.py`。
  - 同梱 exe の作業ディレクトリは exe の親、dev の Python はリポジトリ直下。
  - `pilot_paths` のドラッグ用アイコンを、チェックアウトが無い配布版では
    exe と同じフォルダの `drag-preview.png` にフォールバック。
  - メソッド名・呼び出し形・stdout の JSON Lines は無変更。
- `gui-tauri/src-tauri/tauri.conf.json`
  - `productName` を「なま音素」に変更（インストーラー名・スタートメニュー名）。
  - `bundle.active = true`、`targets = ["nsis"]`。
  - `bundle.resources` で `binaries/onso_sidecar.exe` → `onso_sidecar.exe`、
    `icons/drag-preview.png` → `drag-preview.png` をインストール先直下へ配置。
  - `bundle.windows.nsis.installMode = "currentUser"`。
- `gui-tauri/package.json`
  - `npm run build:sidecar`（`python ../sidecar/build_sidecar.py`）を追加。
- `gui-tauri/.gitignore`
  - `src-tauri/binaries/` を追加。
- `gui-tauri/README.md`
  - 「試作ではインストーラーを作らない」記述を削除し、配布用ビルド手順
    （`npm run build:sidecar` → `npm run tauri build`）と同梱範囲を追記。

### 同梱・非同梱

- 同梱：サイドカー exe（Python 本体・stdlib・numpy を含む）、ドラッグ用アイコン。
- 非同梱（現行どおり外部依存）：`mvt`（mVocalToolkit）とそのモデル、
  FCPE モデル `fcpe.onnx`。
- あわせて `onnxruntime` も同梱しないため、配布版の音程推定は YIN の簡易経路に
  なる（ソース実行では onnxruntime があれば FCPE を使う）。FCPE はタスクの
  「外部道具は同梱しない」に合わせた判断。

### アイコン

- テーマ統一タスク（2026-12-04）は DONE だが、アプリのアイコンファイル
  （`src-tauri/icons/*`）は更新されていなかった。タスクの指示どおり、
  このタスクでは既存アイコン（`icon.ico` / `32x32.png` / `128x128.png` /
  `128x128@2x.png`）でインストーラーを生成した。Hub 風タイルへの差し替えは
  別タスクで行う必要がある。

### 実測サイズ

- サイドカー exe：21,445,975 バイト（20.45 MiB）
- NSIS インストーラー：23,595,242 バイト（22.50 MiB）
  - `gui-tauri/src-tauri/target/release/bundle/nsis/なま音素_0.2.0_x64-setup.exe`

### 確認結果（すべて PASS）

- `python sidecar/build_sidecar.py`：PASS（exe 生成）
- `npm test`：PASS（11ファイル / 71テスト）
- `npm run build`：PASS
- `python selftest.py`：PASS
- `npm run tauri build`：PASS（NSIS インストーラー生成、Rust の警告なし）
- 同梱 exe のヘッドレス確認：PASS
  - PyInstaller 版 `onso_sidecar.exe` を、PATH から Python を除いた環境変数で起動し、
    stdin へ JSON Lines を送信。`db.open`（リポジトリの `nama-phonemes.db`）と
    `db.search` が応答した。
- アプリ起動のヘッドレス確認：PASS
  - `target/release/nama-onso-db.exe` を PATH から Python を除いた環境で起動し、
    同梱 `onso_sidecar.exe` が子プロセスとして起動することを確認（PyInstaller
    onefile の親子2プロセス）。確認後に両方終了。
- NSIS スクリプト（`target/release/nsis/x64/installer.nsi`）で確認：
  - `INSTDIR` 直下へ `onso_sidecar.exe` と `drag-preview.png` を配置
  - `CreateShortcut` でスタートメニューに「なま音素」を登録
  - アンインストール時に両ファイルを削除
- インストーラーとアプリの署名：未実施（タスクどおり未署名）。

### 未確認（名雪の実機確認待ち）

- インストーラーを実際に実行してのインストール・アンインストール
  （このタスクでは生成のみ。インストーラーは実行していない）。
- インストール後の GUI 操作（全タブ）とドラッグアウトの実機確認。
- クリーンな Windows（Python 未導入）での起動確認。
- アイコンの見た目（既存アイコンのまま）。
- 配布版で FCPE を使いたい場合の扱い（現状は YIN フォールバック）。
