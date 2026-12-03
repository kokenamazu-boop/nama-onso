# タスク：onso-hub-mcp の初回スモーク確認

ステータス：DONE
対象：tasks/results/20261204-bootstrap-smoke.md（新規作成）
ブランチ：main

## 目的
第5窓口（onso-hub-mcp、ポート8769）の初回実働証明。成功条件は
「結果ファイルが commit＋push され、作業ツリーがクリーンなこと」だけ。
製品コードには一切触らない。

## 作業
1. 次の内容で tasks/results/20261204-bootstrap-smoke.md を作る
   - 実行日時
   - リポジトリの HEAD（.git/refs/heads/main を直接読んだ値）
   - python のバージョン
   - node のバージョン
   - core.py / db.py / gui.py / sidecar/onso_sidecar.py が存在することの確認結果
2. このタスクファイルのステータスを DONE にし、結果ファイルへのリンクを追記する
3. commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- HEAD の取得に git rev-parse は使わない（.git/refs/heads/main を読む）
- バージョン確認などの実行系は python の単独コマンド経由を優先する

## 結果

[結果ファイル](results/20261204-bootstrap-smoke.md)
