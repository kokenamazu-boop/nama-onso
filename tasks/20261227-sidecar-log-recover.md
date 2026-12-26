# タスク：サイドカー終了の理由を記録し、開いていた索引を自動で開き直す

ステータス：NEEDS-REVIEW
対象：`gui-tauri/src-tauri/src/lib.rs`、`gui-tauri/src/`
ブランチ：main

## 目的
2026-12-27 に新GUIで「検索に失敗: サイドカーが終了しました。」が出た。アプリ本体は動作中で
サイドカーだけが終了していた。配布版は stderr を捨てるので理由を追えず、再起動した
サイドカーは開いていた索引を忘れる。理由を残し、操作を続けられるようにする。

## 調査済みの事実
- 配布版 `onso_sidecar.exe` はテストデータで `db.open` → `db.build` → `db.search` が正常。原因は未特定
- `lib.rs`：`spawn_sidecar` は stderr を `eprintln!` するだけ。`read_stdout` は終了コードを捨てる
- `ensure_started` は次の呼び出しで再起動するが、新しいサイドカーは未オープンなので
  `db.search` は「索引が開かれていません」になる
- 画面側の索引オープンは `gui-tauri/src/tabs/DbTab.tsx` の `openFolder`

## 完了の条件
- サイドカーの stderr と終了コードが、日時つきでログファイルに残る
  （置き場はアプリのログ用ディレクトリ。1MB を超えたら古い分を捨てる）
- 失敗の文言にログの場所が分かる案内が出る
- サイドカーを外から終了させた後、次の検索が索引を開き直して成功する
- `npm --prefix gui-tauri test`、`npm --prefix gui-tauri run build`、`python selftest.py` が PASS
- `npm --prefix gui-tauri run tauri build` が通り、`target/release` の exe が更新されている

## やること
- [x] `lib.rs`：stderr をログへ追記し、終了時に終了コードを追記する。起動した時刻も残す
- [x] `lib.rs`：終了時のエラー文にログの場所を含める
- [x] 画面側：サイドカーが終了した後の最初の db 系呼び出しの前に、直前に開いていた
  フォルダを `db.open` で開き直す（起動のたびに一度だけ。失敗したら今のエラー表示）
- [x] 失敗した呼び出し自体は自動で再実行しない（書き込みが二重になるのを避ける）
- [x] 開き直しの判定に画面側のテストを1件以上足す
- [ ] 確認：アプリを起動してサイドカーのプロセスを終了させ、ログに終了コードが残ることと、
  次の検索が通ることを確かめる。画面操作ができなければ「未確認」と書く
- [x] 実行中の Nama Onso があって exe を置き換えられない場合は、終了させずに
  その旨を書く

## やらないこと・変えない所
- `core.py` / `db.py` / `export_audio.py` / `gui.py` を変更しない
- サイドカーのメソッド名・呼び出し形・stdout（JSON Lines 専用）を変えない。`sidecar/` は編集しない
- ログに歌詞や素材の中身を足さない。ログはリポジトリに入れない
- 公開、タグ付け、GitHub Release の操作をしない
- このリポジトリは公開。結果欄に個人のフォルダ名や素材名を書かない

## 見てほしい点
- サイドカーが続けて落ちる場合に、再起動と開き直しが繰り返し続けないこと
- ログに個人のパスが入る場合は、置き場がリポジトリの外であること

## 終わったら
- 結果と確認結果をこのファイルの下に追記してステータスを更新する
- commit して push し、作業ツリーをクリーンにして終える

## 結果

### 変更点
- `gui-tauri/src-tauri/src/lib.rs`
  - `SidecarLog` を追加。置き場は Tauri の `app_log_dir()`（OS のアプリ用ログ
    ディレクトリ、リポジトリ外）の `sidecar.log`。1MB を超える書き込みの前に既存内容を
    捨てる（先頭から消して追記し直す単一ファイル）。
  - 各行にローカル日時（`YYYY-MM-DD HH:MM:SS.mmm`）を付ける。記録内容は起動時刻と
    起動対象・PID、stderr の各行、終了時の終了コード。
  - サイドカー終了時に待機中の呼び出しへ返すエラー文を
    「サイドカーが終了しました（終了コード: N）。ログ: <パス>」に変更。
    起動失敗時のエラー文にもログの場所を付ける。
  - 起動できたプロセスは PID つきでログに残す。
- `gui-tauri/src/lib/sidecarRecovery.ts`（新規）
  - 最後に `db.open` / `db.build` で開いたフォルダと、サイドカー終了後の開き直し待ちを
    持つ純粋な状態ヘルパ。`db.*`（`db.open` を除く）の最初の呼び出しで待ちを1回だけ
    消費してフォルダを返す。`wave.*` などは消費しない。
- `gui-tauri/src/lib/api.ts`
  - `call` の前段で、終了後に最初の `db.*` 呼び出しなら `db.open` を1回だけ実施。
    `db.open` 自体は横取りしない。開き直しが失敗したらそのエラーを返し、元の呼び出しは
    送らない。元の呼び出しの自動再実行もしない。同時呼び出しは同じ開き直しを共有する。
  - `watchSidecarStatus` を追加し、`sidecar://status` の `running:false` で開き直し待ちを
    立てる。
- `gui-tauri/src/App.tsx`：`watchSidecarStatus` を起動時に登録。
- `gui-tauri/src/lib/sidecarRecovery.test.ts`（新規）：開き直し判定のテスト6件。

### 確認結果
- `npm --prefix gui-tauri test`：PASS（12 files / 77 tests、新規6件含む）
- `npm --prefix gui-tauri run build`：PASS
- `python selftest.py`：PASS
- `npm --prefix gui-tauri run tauri build`：PASS。`target/release/nama-onso-db.exe`
  と NSIS バンドルを再生成。実行中の Nama Onso はなかったため終了させていない。
- 実機確認（ログ）：配布版 exe を起動し、サイドカーのプロセスツリーを外から強制終了。
  `sidecar.log` に起動日時・PID・stderr・`sidecar exit: exit code = 1` が残ることを確認。
- 実機確認（次の検索で開き直し）：画面操作の自動化手段がないため**未確認**。
  開き直しの判定はユニットテストで確認済みだが、GUI 上での検索成功は未確認。
- ログはリポジトリ外（`app_log_dir`）に置かれ、コミット対象外。
