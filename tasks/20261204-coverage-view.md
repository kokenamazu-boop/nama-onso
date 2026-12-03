# タスク：段階3 カバレッジ表示

ステータス：TODO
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
