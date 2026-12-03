# タスク：段階3 選抜タブ（音素の選抜）の中身

ステータス：DONE
対象：gui-tauri/、sidecar/onso_sidecar.py（curate.run の追加）
ブランチ：main

## 目的
現行の選抜窓（curate_gui.py、別窓）の機能を、1窓タブ構成の
「音素の選抜」タブ（段階2で置き場だけ確保済み）へ移植する。
選抜の判定ルール（curate.py の Config 閾値、hard_reasons／
take_score／rerecord）は核の資産として変えない。
仕様の下書き（nama-onso-curate-stage3-spec-draft-20261119.md）の
未決 C-1〜C-5 は、名雪が推奨どおりで決定済み（2026-12-04）。

## 決定事項
- C-1：結果表示は現行のステータス＋テキストログを残し、再録候補
  だけ簡易な表を足す（alias ごとの採用／除外の全件表は作らない）
- C-2：閾値の詳細設定と設定ファイル読み込みは GUI に出さない
  （現行踏襲、CLI の --config 専用のまま）
- C-3：テイクの試聴・手動差し替えは入れない
- C-4：進捗ログの間引きは現行踏襲（500件ごとに行追加、200件ごとに
  ステータス更新）
- C-5：完了ログの書き出し一覧に features.csv を足す
  （核が実際に書いているため、実態に合わせる）

## 実装内容（現行 CuratorWindow の機能を全部移植）
- 入力3点：元のWAVフォルダ／oto.ini（任意、未指定時は元フォルダ内を
  自動探索する現行仕様）／出力先フォルダ。初期値は、素材集が開かれて
  いればそのフォルダを元フォルダの初期値にする（現行の挙動）
- 設定：モード3択（two_take 既定／single／keep_usable）、分割点
  （音名テキスト、既定 F#4）、prefix.map 出力チェック（既定 ON）、
  OTO補正チェック（既定 OFF）、音源名（既定 Nama Onso）、作者（空）
- 実行前検証は現行どおり：元フォルダが無ければ止める／出力先が
  空欄なら止める／出力先にファイルがあれば「このツールの管理
  ファイルだけ消して作り直す」旨を確認してから force=True で実行
- 進捗：サイドカーの progress イベント（done／total／name）で
  プログレスバー＋「解析中… done/total」。画面は固まらない
- 結果表示：ステータス「採用 {selected} / 再録候補 {rerecord}
  （エイリアス {aliases}）」、ログ（要約行、再録候補の先頭12件、
  書き出し一覧＝features.csv を含む）、再録候補の簡易表（C-1）、
  「出力フォルダを開く」「selection.csv を開く」ボタン（完了後有効）
- 失敗時：ダイアログ＋ログ「失敗: …」＋ステータス「失敗しました。」
  で止め、アプリは落とさない（現行どおり）
- サイドカーに curate.run を1つ追加する。入力・戻りの形は下書き
  3節の案どおり。段階1・2のメソッド（db系15＋wave系4）は変更しない
- タブ間の行き来で入力欄の内容は保持する
- 冒頭の説明文は現行を維持：「録音したテイク（1ファイル1音節）
  から、使うWAVを選びます。元WAVは変更しません。」

## 制約
- curate.py / curate_gui.py / core.py / db.py / export_audio.py /
  gui.py は無変更（読み取りのみ。直したい点が見つかったら直さず、
  結果にメモとして残すこと）

## 完了条件（Check）
1. 同じ元フォルダ＋同じ設定で、現行 tkinter 版と出力フォルダの
   中身が一致する（ファイル一覧＋ manifest.json の summary と
   alias 内訳、selection.csv／rerecord.csv の中身。生成時刻は除く）
2. モード3種で現行と採用結果が一致する
3. 出力先が空でない時の確認→force 実行で、管理ファイルだけが
   作り直され、無関係なファイルが残る
4. 実行中は進捗が進み画面が固まらない。失敗時は理由が見え、
   タブを閉じずに再実行できる
5. oto.ini 引き継ぎと OTO補正 ON/OFF で、現行と oto.ini の内容が
   一致する
6. python selftest.py PASS。npm test / npm run build /
   npm run tauri build が通る。既存ファイルが無変更
7. このタスクファイルに結果を追記し、ステータスを DONE にする
8. commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実素材での一連の確認（下書き Check 7）は名雪が行う

## 結果（2026-12-04 hub-impl）

### 変更点

- `sidecar/onso_sidecar.py`
  - `curate.run` を1つ追加（既存 db系15＋wave系4＋batch.run は無変更）。params:
    `root` / `out` / `oto` / `fix` / `force` / `mode` / `split_note` /
    `write_prefix_map` / `name` / `author`。
  - `wave.align` / `batch.run` と同じくワーカースレッドで `curate.run` を呼び、
    WAV 1件ごとに `phase: "curate"` の進捗イベント（`done` / `total` / `name`）を出す。
  - 戻り値は `{out, manifest, rerecords}`。per-take の一覧はファイル側
    （selection.csv 等）に任せ、GUI が必要とする summary / 再録候補 / manifest を返す。
  - 入力検証：`root` / `out` が空、`root` がフォルダでない、`mode` が不明なら
    日本語の理由付きで止める（`curate.run` 側の出力先チェックもそのまま）。
- `gui-tauri/src/tabs/CurateTab.tsx`（新規）
  - 「音素の選抜」タブの中身。入力3点（元WAV／oto.ini（任意）／出力先）、
    モード3択（two_take 既定）、分割点（既定 F#4）、prefix.map（既定 ON）、
    OTO補正（既定 OFF）、音源名（既定 Nama Onso）・作者。
  - 元フォルダの初期値は、DBタブが保存している素材集フォルダ
    （`nama.onso.dbpilot.folder`）を、空欄のときだけ入れる。
  - 実行前検証：元フォルダ／出力先が空なら止める。出力先が空でない場合は
    `curate.run` の「出力先が空ではありません」を受けて確認モーダルを出し、
    確認後に `force=true` で再実行する。
  - 進捗：`phase: "curate"` を購読し、`done/total` のバーと
    「解析中… done/total」。ログは500件ごと、ステータスは200件ごと＋完了時（C-4）。
  - 結果：ステータス「採用 .. / 再録候補 ..（エイリアス ..）」、要約行、
    再録候補の先頭12件、書き出し一覧（`features.csv` を含む、C-5）、
    再録候補の簡易表（優先度／エイリアス／種類／理由／目標、C-1）。
    「出力フォルダを開く」「selection.csv を開く」は完了後に有効。
  - 失敗時：ログに「失敗: …」、ステータス「失敗しました。」、
    理由をモーダルで表示し、閉じてそのまま再実行できる。
  - タブは `hidden` で保持されるため、タブを往復しても入力欄は消えない。
- `gui-tauri/src/lib/curate.ts` / `curate.test.ts`（新規）
  - モードのラベル・値（curate_gui.MODES と同順）、ステータス／要約／
    書き出し一覧の文言、進捗の間引き（500/200）、force 確認の判定。
    単体テスト7件。
- `gui-tauri/src/lib/types.ts` / `api.ts` / `dialogs.ts`
  - `CurateSummary` / `CurateRerecord` / `CurateManifest` / `CurateResult`。
  - 進捗イベントに `name` を追加（`done` は boolean | number）。
  - `openPath`（フォルダ／ファイルをOSで開く）と `chooseOto`（ini 選択）を追加。
- `gui-tauri/src-tauri/src/lib.rs`
  - `open_path` コマンドを追加（結果の「出力フォルダを開く」「selection.csv を開く」用）。
  - `curate.run` を長時間メソッド（1800秒）に追加。
- `gui-tauri/src/App.tsx` / `styles.css` / `README.md`
  - 置き場だけだったタブを `CurateTab` に差し替え。選抜画面の見た目と説明を追加。

保護ファイル（`curate.py` / `curate_gui.py` / `core.py` / `db.py` /
`export_audio.py` / `gui.py`）は `git diff` に含まれない（無変更）。

### 確認結果

- Check 1（現行と同じ出力）: 合成テイク11件で、`curate.run` を直接呼んだ出力と
  サイドカー経由の出力を比較。two_take / single / keep_usable の3モードで
  ファイル一覧・全ファイルのバイトが一致（`manifest.json` は `generated_at` を除いて一致）。
  oto.ini 引き継ぎ（未指定＝元フォルダ内の oto.ini）も一致。
- Check 2（モード3種）: 上記3モードの summary / rerecords が直接実行と一致。
- Check 3（force）: 出力先に無関係な `keep-me.txt` と古い `wav/old/stale.wav` を置いた状態で、
  force なしは「出力先が空ではありません」で解析前に停止。force ありは管理ファイル
  （`wav/` と CSV・oto.ini 等）だけを作り直し、`keep-me.txt` は残り、古い `wav/` は消えた。
- Check 4（進捗・失敗）: WAV 1件ごとに `phase: "curate"` イベントが出て、
  `done` が 1..N、`total` が N、`name` が WAV 名と一致。存在しない元フォルダは
  理由付きで失敗し、同じサイドカープロセスでそのまま再実行できた。
  ※ 実画面で「固まらない」体感と失敗モーダルの目視は未実施（名雪側でお願いします）。
- Check 5（oto.ini / OTO補正）: oto.ini を渡した場合と OTO補正 ON/OFF の
  両方で、`oto.ini` のバイトが直接実行と一致。
- Check 6: `python selftest.py` PASS。`npm test` 39件 PASS。
  `npm run build` PASS。`npm run tauri build` PASS
  （`gui-tauri/src-tauri/target/release/nama-onso-db.exe`）。保護ファイル無変更。
- Check 7 / 8: 本ファイルに追記し、commit＋push して作業ツリーをクリーンにする。

### メモ

- 検証スクリプトを `build/pilot-test/` に置こうとしたが、実行環境の権限で
  `build/` への書き込みが拒否された（`Permission denied: edit`）。同じ内容を
  一時的に `tools/verify_curate.py` に置いて実行し、確認後に削除した
  （リポジトリには残していない）。`build/pilot-test/` に恒久版を置く場合は、
  hub-impl に `build/` への書き込み権限を付ける必要がある。
- `curate.py` / `curate_gui.py` を読み直したが、判定ルール側で直すべき点は
  見当たらなかった（変更なし）。
