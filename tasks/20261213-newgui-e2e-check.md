# タスク：新GUIの裏側を実素材で通し確認する（配布版サイドカー）

ステータス：TODO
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

- [ ] 1. 既存の確認：`python selftest.py`、`python build/pilot-test/test_sidecar.py`、
  `python build/pilot-test/test_wave_sidecar.py`、`gui-tauri` で `npm test` と `npm run build`
  （`npm --prefix gui-tauri test` の形で1行ずつ）
- [ ] 2. 配布版との一致：`gui-tauri/src-tauri/target/release/onso_sidecar.exe` が
  現在の `core.py` / `db.py` / `sidecar/` より新しい内容でビルドされているかを、
  日時と git 履歴で確認する。古ければその旨を書く（再ビルドはしない）
- [ ] 3. 素材の用意：`D:\vst開発-old\jinriki\` の WAV 3本を、リポジトリ外の新しい一時フォルダへ
  コピーする。読みはファイル名（かな）。元ファイルは読み取りだけ
- [ ] 4. `tools/check_newgui_e2e.py` を作り、2 の exe を JSON Lines で起動して、
  一時フォルダのコピーに対して順に実行する。呼び出し形は `sidecar/onso_sidecar.py` を読む
  - `wave.open` → `wave.align`（3本とも。所要秒、候補数、読みのモーラ数との一致）
  - 境界を1か所だけ動かし、確認済みにして `wave.save` → 開き直して値が残ること
  - `wave.export_rpp`
  - `db.build` → `db.search`（件数が保存した候補数と一致）→ `db.set_flags` →
    索引を作り直しても★が残ること
  - `db.export_wavs`（44.1kHz / 24bit / モノラル）、`db.export_csv`
  - 元 WAV の SHA-256 が実行前後で同じこと
- [ ] 5. `batch.run`：同じ3本の別コピーで、一覧だけ（`list_only`）と実行の両方
- [ ] 6. `curate.run`：合成音のテイクを一時フォルダに作って1回（実素材は使わない）
- [ ] 7. 見つけた不具合を「現象 / 再現手順 / 該当ファイル」で列挙する。直さない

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

（未実行）
