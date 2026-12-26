# タスク：サイドカーがどの操作の途中で終了したかをログに残す

ステータス：DONE
対象：`gui-tauri/src-tauri/src/lib.rs` のみ
ブランチ：main
前提：`tasks/20261227-sidecar-log-recover.md` の実装（`SidecarLog`）が入っている

## 目的
配布版でサイドカーが終了コード 1・エラー出力なしで繰り返し終了する（原因未特定）。
今のログは起動と終了しか残らないので、どの操作の途中だったかを追えない。

## 調査済みの事実（2026-12-27 の `sidecar.log`）
- 02:37:39 準備完了 → 02:37:43 終了、02:37:46 準備完了 → 0.35 秒後に終了。どちらも exit code 1
- 利用者は何も終了させておらず、画面上は落ちていないように見えた（次の呼び出しで再起動）
- テストデータでの検索・試聴 14 件、起動して放置 90 秒は正常

## 完了の条件
- ログに次が日時つきで残る
  - 送った呼び出し：id と method 名
  - 返ってきた応答：id、method 名、ok / error、所要ミリ秒
  - サイドカー終了時：応答待ちだった呼び出しの id と method 名（無ければ「待ちなし」）
  - アプリ側からサイドカーを止めた場合（`shutdown`）：その旨の1行
- params、result、エラー文の中身はログに足さない
- `npm --prefix gui-tauri test`、`npm --prefix gui-tauri run build`、`python selftest.py`、
  `npm --prefix gui-tauri run tauri build` が PASS

## やること
- [x] `lib.rs`：上の4種類の行を `SidecarLog` に書く。`pending` に method 名と開始時刻を持たせる
- [x] ログの書き込み口は1つを共有し、複数スレッドの行が混ざらないようにする
- [x] 確認：ビルドした exe を起動し、呼び出しと応答の行が残ることをログで確かめて閉じる
- [x] 実行中の Nama Onso があって exe を置き換えられない場合は、終了させずにその旨を書く

## やらないこと・変えない所
- `core.py` / `db.py` / `export_audio.py` / `gui.py` / `sidecar/` / `gui-tauri/src/` を変更しない
- サイドカーのメソッド名・呼び出し形・stdout の形式を変えない
- 開き直し・再起動の動きと、画面のエラー文を変えない
- 終了の原因を推測で直さない
- ログ上限 1MB と置き場（`app_log_dir`）は変えない
- 公開、タグ付け、GitHub Release の操作をしない
- このリポジトリは公開。結果欄に個人のフォルダ名や素材名を書かない

## 見てほしい点
- ログを書くことで音素DBの操作が目立って遅くならないこと
- `Inner` のロックを持ったままファイルへ書かないこと

## 終わったら
- 結果と確認結果をこのファイルの下に追記してステータスを更新する
- commit して push し、作業ツリーをクリーンにして終える

## 結果

### 変更点
- `gui-tauri/src-tauri/src/lib.rs` のみ
  - `PendingCall` を追加し、`pending` に送信側・method 名・開始時刻（`Instant`）を持たせた。
  - `AppState` に `OnceLock<SidecarLog>` を持たせ、全スレッドが同じ `SidecarLog`
    （内部の `Arc<Mutex<()>>` で書き込みを直列化）を使うようにした。
  - 次の行を書き込むようにした（すべて日時つき）。
    - 送信：`call sent: id=<id> method=<method>`
    - 応答：`call response: id=<id> method=<method> ok|error elapsed=<ms>ms`
      （対応する待機が無い応答は `method=不明 elapsed=不明`）
    - サイドカー終了時：`sidecar exit pending: id=<id> method=<method>, ...` /
      `sidecar exit pending: 待ちなし`
    - アプリからの停止：`shutdown: stopping sidecar from app`
  - params・result・エラー文の中身は新しいログ行に含めない。
  - ログ書き込みは `Inner` のロックを外してから行う（`route_message` は
    pending を外した後に書き込む。`read_stdout` はロック解放後に書き込む。
    `shutdown` もロック解放後に書き込む）。

### 確認結果
- `npm --prefix gui-tauri test`：PASS（12 files / 77 tests）
- `npm --prefix gui-tauri run build`：PASS
- `python selftest.py`：PASS
- `npm --prefix gui-tauri run tauri build`：PASS。`target/release/nama-onso-db.exe`
  と NSIS バンドルを再生成。実行中の Nama Onso はなかったため終了させていない。
- ビルドした exe の実機確認（`sidecar.log`）：
  - 起動後の自動呼び出しで `call sent: id=1 method=db.open` と
    `call response: id=1 method=db.open ok elapsed=839ms` を確認。
  - 存在しないメソッドの呼び出しで
    `call response: id=2 method=db.__probe__ error elapsed=695ms` を確認
    （ログ行にエラー文の中身は出ていない）。
  - サイドカーが終了コード 1 で落ちた実行で、待機中の呼び出しが
    `sidecar exit pending: id=3 method=db.search, id=4 method=db.search` と残ることを確認。
  - ウィンドウを閉じてアプリを終了した実行で
    `shutdown: stopping sidecar from app` を確認。
- 未確認：待機中の呼び出しが無いときの `sidecar exit pending: 待ちなし` は
  実ログでは確認できなかった（コード上の分岐のみ）。
- 未確認：ログ追加による処理時間の有意な差は before/after の計測をしていない
  （待機ロックを外して書くことはコードで確認）。
- ログはリポジトリ外（`app_log_dir`）に置かれ、コミット対象外。
