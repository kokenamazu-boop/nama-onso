# タスク：tkinter 現行版の小バグ2件の修正＋モーラマージ再現ケースの selftest 移植

ステータス：DONE
対象：gui.py（バグ2件のみ）、selftest.py（ケース追加）
ブランチ：main

## 目的
新 GUI の調査・実装の過程で見つけた現行 tkinter 版の小バグ2件を
直す。あわせて、モーラマージ（090e8ab）の再現ケースを Python 側の
selftest にも入れて、核側の回帰テストとして残す。
名雪の決定（2026-12-08）：バグ2件は直す。

## バグ1：音素DB窓の「非表示も表示」が反転している
- gui.py の DBWindow.refresh（1069行目付近）：
  `hidden = True if self.show_hidden.get() else None`
- db.search の意味は None＝非表示を除く／True＝非表示だけ／
  False＝全部（CLI の --all は False を渡している）
- つまり今は、チェックを入れると「非表示だけ」が表示される
- 直し：チェック時は False を渡す（全部表示）。チェックなしは
  None のまま

## バグ2：並び替えの選択肢に「確認済み」が無い
- gui.py の SORT_CHOICES は10件。db._order_terms は11キー
  （name/midi/length/bank/cons/vowel/prev_vowel/next_cons/
  checked/favorite/song）に対応している
- 直し：SORT_CHOICES に（"確認済み", "checked"）を追加する。
  並びは既存項目の順序を変えず、末尾か ★ の近くに置く

## selftest 移植
- モーラマージの再現ケースは今、gui-tauri/tests/moraMerge.test.ts
  （npm テスト）にだけある。Python 側にも同じ趣旨のケースを
  selftest.py に追加する
- 対象は核の振る舞い：core.align_names_detail の paired 判定と
  core.name_units の合体（候補9件・モーラ8件の「うんざりしてない」
  型の入力で、対応なし候補が前の候補へ合体して8件になること。
  割合の条件（0.8 以上）で合体しないケースも1つ添える）
- npm テスト側のケースはそのまま残す

## 制約
- gui.py の変更は上記2か所だけ。それ以外の現行コードには触らない
- core.py / db.py / curate.py / batch.py / coverage.py /
  export_audio.py は無変更（selftest から読むだけ）

## 完了条件
- バグ1：非表示の行がある素材集で、チェックなし＝非表示を除く／
  チェックあり＝全部、になることを確認する（ヘッドレスで
  db.search への渡し値を検証できればその形でよい）
- バグ2：SORT_CHOICES が11件になり、checked で検索が通る
- python selftest.py PASS（追加ケースを含む）
- npm test / npm run build も従来どおり PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- tkinter 版の実機確認は名雪が行う

## 結果

### 変更点
- `gui.py` バグ1：`DBWindow.refresh` の `hidden` を
  `True if self.show_hidden.get() else None` →
  `False if self.show_hidden.get() else None` に変更（チェックあり＝全部表示）。
- `gui.py` バグ2：`SORT_CHOICES` 末尾に `("確認済み", "checked")` を追加（11件）。
- `selftest.py`：モーラマージ再現ケースを4本追加。
  - `align_names_detail` の paired 判定（9候補／8モーラで `[T]*7+[F,T]`、ratio≈0.889）
  - `name_units` の合体（8件・名前 `うんざりしてない`・結合ユニットの音素 `n,a,a`・範囲 0.6–0.8・注記に「合体」）
  - 連続2スキップが同じ前候補へ合体（音素 `n,a,a,a`・終端 0.9）
  - 割合 0.8 未満（9候補／4モーラ＝0.444）は合体せず9件のまま・注記「モーラ数が合いません」
- 上記以外のファイル（core.py / db.py / curate.py / batch.py / coverage.py / export_audio.py）は無変更。
- npm 側 `gui-tauri/tests/moraMerge.test.ts` はそのまま。

### 確認結果
- `python selftest.py` → PASS（追加ケース含む）
- バグ1 ヘッドレス検証：`DBWindow.__new__` にスタブを付け `refresh` を呼び、
  `db.search` への `hidden` 引数を記録（スタブは記録後に例外）。
  - チェックなし → `hidden=None`
  - チェックあり → `hidden=False`
- バグ2 検証：`SORT_CHOICES` が11件、`checked` キーが1件。実DB（空）で
  `db.search(conn, sort="checked")` が例外なく通る（0件）ことを確認。
- `npm test`（gui-tauri）→ 11 files / 71 tests passed
- `npm run build`（gui-tauri）→ 成功
- tkinter 実機の目視確認は未実施（名雪が行う）。
