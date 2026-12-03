# tasks/

nama-onso（`D:\nama-jinriki-prep`）の作業タスク置き場。
Muse（ハブ）がタスクを作って push し、PC の hub-mcp（`onso-hub-mcp`、ポート 8769）が
`git pull` して hub-impl を起動する。

## 流れ

1. Muse がここにタスクファイルを作って push する（`tasks/YYYYMMDD-<slug>.md`）
2. 利用者が「回して」と言ったら、Muse が hub-mcp の `run_hub_task` で1本だけ起動する
3. OpenCode（hub-impl）が実装・確認・commit・push する
4. Muse が `get_run_status` と GitHub の差分を確認して報告する

手動で回す場合（hub-mcp の対象外の切り分け作業など）は、PC の OpenCode アプリから
hub-impl で直接実行してもよい。

## ファイル名

- `tasks/YYYYMMDD-<slug>.md`
- 1タスク＝1ファイル。大きくしない

## 1バッチ1run

- `run_hub_task` に渡すのは常に1ファイル（1バッチ＝1run）
- 同時実行は1本まで（サーバー側が busy を返す）。複数あるときは Muse が1本ずつ順に起動する
- 1回の run で終わる粒度にタスクを分ける。終わらない場合は次バッチへ分割する

## 実行の合図

- 実行は**利用者が「回して」と言った時だけ**。Muse はタスクを作っても勝手に実行しない
- 失敗したタスクは、利用者が「もう一回」と言えば Muse がそのまま再起動する
  （hub-mcp は実行のたびに `git pull` するため、内容を変えなくても再実行できる）
- 直す場合はタスクファイルを直して push してから再起動する

## ステータス

- `TODO` / `DOING` / `DONE` / `NEEDS-REVIEW`
- 先頭に書く。hub-impl は終わったら結果を追記してステータスを更新する

## 締め（必須）

- 変更は `git commit` して `git push` する
- **作業ツリーをクリーンにして終える**（`git status --porcelain` が空）
- ビルド成果物（`build/`、`_releases/`、`*.exe`）はコミットしない
- 音声素材・DB・書き出し（`*.wav`、`*.db`、`*.csv`、`*.nama-voices.json`、`models/`）は
  リポジトリに入れない（`.gitignore` 済み）
- コミットできない変更を残したまま終えない。残す場合はタスクに理由と場所を書く

## 長時間タスク（チェックポイント方式）

- 区切りごとに結果をタスクファイルまたは作業メモに書き、`commit`＋`push` してから次へ進む
- 途中で時間切れ・中断になっても、最後のチェックポイントから再開できる状態にする
- 再開用のタスクは `tasks/YYYYMMDD-<slug>-resume.md` とし、どこまで済んだかと残りを明記する

## タスクテンプレート

```markdown
# タスク：[一言で何をするか]

ステータス：TODO
対象：
ブランチ：main

## 目的
[なぜやるか、1〜2行]

## やること
- [ ]
- [ ]

## やらないこと
- タスクで指示されていない既存ファイル（core.py / db.py / export_audio.py / gui.py /
  sidecar/ / gui-tauri/）を変更しない
- 音声素材・DB・ビルド成果物をコミットしない
- 未確認のことを推測で埋めない

## 確認方法
python selftest.py
python gui.py   # 目視が必要な場合だけ

## 終わったら
- 結果と確認結果をこのファイルの下に追記する
- commit して push する
- 作業ツリーをクリーンにして終える
```

## ルール

- 最初に `README.md` と `requirements.txt`、対象のソースを読む
- 秘密鍵・パスワード・個人情報・ユーザーの音声素材はタスクやリポジトリに入れない
- 既存の他窓口（8765 Nama／8766 学マス／8767 Steam／8768 AE）のファイル・プロセスに触らない
- 設計書だけを作るタスクは回さない。実装・確認のタスクを `hub-impl` で実行する
