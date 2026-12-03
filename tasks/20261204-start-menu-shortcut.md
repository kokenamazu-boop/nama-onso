# タスク：新 GUI をスタートメニューに登録する

ステータス：DONE
対象：PC のスタートメニュー（リポジトリ外の変更はショートカット作成のみ）
ブランチ：main

## 目的
新 GUI（nama-onso-db.exe）はビルド成果物の場所から直接起動する形で、
スタートメニューに無いのが不便だと名雪から要望があった。
スタートメニューにショートカットを1つ作る。

## 対象
- リンク先：D:\nama-jinriki-prep\gui-tauri\src-tauri\target\release\nama-onso-db.exe
- 作業フォルダー：リンク先と同じフォルダ
- 置き場所：%APPDATA%\Microsoft\Windows\Start Menu\Programs\
- 名前：Nama Onso.lnk（表示名「Nama Onso」）

## 手順の決まり
- 実行は単独の python コマンド経由で行う（subprocess 等）。
  PowerShell コマンドレットや echo の直接実行は許可リストで弾かれる
- ショートカット作成は python から行うこと。win32com が使えれば
  それで、無ければ python の subprocess 経由で WScript.Shell を使う形でよい
- 既に同じ名前のショートカットがある場合は上書きしてよい

## 完了条件
- リンク先の exe が実在することを確認してから作る
- 作成後、.lnk が存在し、リンク先が上記の exe を指していることを
  読み戻して確認する
- リポジトリ側の変更はこのタスクファイルの結果追記だけ
  （コードは一切変更しない）
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- スタートメニューに実際に表示されるかの最終確認は名雪が行う

## 結果

- リンク先 exe の実在確認：`D:\nama-jinriki-prep\gui-tauri\src-tauri\target\release\nama-onso-db.exe` が存在（約 10,046,976 バイト）することを確認してから作成
- 作成方法：Python から `subprocess` 経由で `powershell -Command` の `WScript.Shell` を呼び出して作成（`win32com` は未インストールのため使用せず）
- 作成先：`C:\Users\KOKEn\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Nama Onso.lnk`
- 作成後の読み戻し確認（PASS）：
  - `.lnk` が存在：True
  - TargetPath：`D:\nama-jinriki-prep\gui-tauri\src-tauri\target\release\nama-onso-db.exe`
  - WorkingDirectory：`D:\nama-jinriki-prep\gui-tauri\src-tauri\target\release`
- リポジトリ側の変更はこのタスクファイルの追記のみ（コードは変更していない）
- スタートメニューへの実際の表示確認は名雪が行う（未確認）
