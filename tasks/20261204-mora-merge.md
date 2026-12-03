# タスク：モーラ数の食い違い対策（核の自動マージ＋GUIの合体ボタン）

ステータス：DONE（再開待ち：core.py の編集許可を追加済み 582c004。
前回の「未決（実装をブロック）」節は解消済みとして読み飛ばすこと）
対象：core.py（name_units／align_names まわり）、gui-tauri/、
　　　sidecar/onso_sidecar.py（wave_save のピッチ扱いのみ）
ブランチ：main

## 目的
実素材「うんざりしてない」（歌詞8モーラ）で候補が9個でき、余った
候補が前の名前を引き継いで「な・な」と重複命名された（一致89%の
位置合わせ命名）。原因は core.align_names の仕様：対応先のない候補に
「前の名前」を付けるため、過分割が重複命名に化ける。
対策を2つ入れる。名雪が「両方やる」で決定済み（2026-12-04）。

## 対策1：核の自動マージ（core.py）
- 候補数が歌詞モーラ数より多く、位置合わせ命名（一致率0.8以上）が
  成立する場合に限る
- 位置合わせで「対応なし（skip）」になり前の名前を引き継いだ候補は、
  独立した候補にせず、**前の候補へ合体**させる（end を後ろへ伸ばし、
  phonemes と phoneme_starts を連結）
- 合体は name_units の段階（ピッチ計算より前）で行い、合体後の候補の
  ピッチは合体後の区間で1回だけ計算される形にする
- 先頭の候補が対応なしの場合は合体先がないので、そのまま残す
- 対応なしが連続する場合は、同じ前の候補へまとめて合体させる
- 数が合っている時と、歌詞側が候補より多い時の挙動は変えない
- この変更は tkinter 版にも効く（核が共通のため）。それでよい

## 対策2：GUIの合体ボタン（gui-tauri/）
- 波形タブに「次の候補と合体」ボタンを追加する。選択中の候補と
  直後の候補を1つにする（名前は前の候補の名前を引き継ぎ、end は
  後ろの候補の end、phonemes は連結）
- 最後の候補では押せない（無効化）
- Undo は1ジェスチャ＝1エントリ（既存の作法どおり）
- 合体した候補の Hz 表示は、再計算されるまで「—」でよい

## あわせて直す：wave_save のピッチ
- 現行の wave_save は、サイドカー保持のピッチ一覧と候補数が一致
  しないと全候補のピッチを None にする。合体で数が変わると全滅する
- 候補数が一致しない場合は、保存時に各候補のピッチを
  core.unit_pitch で再計算してから make_voicebank に渡すこと

## 制約
- db.py / export_audio.py / gui.py は無変更（core.py は本タスクの
  対象として変更可）
- サイドカーのメソッド名と呼び出し形は維持する

## 完了条件
- 「うんざりしてない」型の過分割ケースで、重複命名（な・な）が
  出ず、候補数と名前が歌詞と一致する（再現ケースを selftest か
  npm test のどちらかに追加して固定する）
- 数が合っている通常ケースの割り当て結果が従来と変わらない
- GUI で合体→保存→開き直しができ、ピッチも保存される
- python selftest.py PASS、npm test / npm run build /
  npm run tauri build が通る
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実素材での最終確認は名雪が行う。ここでは再現ケースの固定まで

## 結果

### 変更点
- `core.py`
  - `align_names_detail(units, lyrics, ...)` を追加し、`align_names` はその
    互換ラッパにした（戻り値 `(names, ratio)` は不変）。追加で「各候補が
    モーラに対応したか」の bool 列を返す。
  - `name_units`：候補数が歌詞モーラ数より多く、位置合わせの一致率が 0.8 以上の
    ときだけ、対応なし（skip）の候補を直前の候補へ合体する。end を後ろへ伸ばし、
    phonemes / phoneme_starts を連結（どちらかの内部タイミングが不完全なら
    phoneme_starts は空にする）。先頭の対応なし候補は合体先がないので残す。
    連続する対応なしは同じ前の候補へまとめて合体。通知文に「余り n 件を
    前の候補に合体」を追記。数が合う場合・歌詞側が多い場合は従来どおり。
- `sidecar/onso_sidecar.py`（`wave_save` のみ）
  - 保持ピッチ数と候補数が一致しないとき、全ピッチを None にせず
    `core.unit_pitch` で各候補を再計算して `make_voicebank` に渡す。
    メソッド名・呼び出し形は不変。
- `gui-tauri/src/lib/wave.ts`
  - `mergeWithNext(units, index)` を追加（前の名前と start を引き継ぎ、
    end は後ろの end、phonemes / phoneme_starts を連結、confidence は checked、
    最後の候補では null）。
- `gui-tauri/src/tabs/WaveTab.tsx`
  - 波形タブに「次の候補と合体」ボタンを追加。最後の候補では無効化。
    合体は Undo 1エントリ（`pushUndo` を1回）。合体後はピッチ配列を空にし、
    表示は `pitchList`（候補数と一致しないとき空）経由で「---」になる。
- テスト
  - `gui-tauri/tests/moraMerge.test.ts`（npm test）：「うんざりしてない」型の
    過分割（9候補/8モーラ）で重複命名が出ず、8候補・名前が歌詞と一致すること、
    連続 skip の合体、数が合う通常ケースが不変であることを python の core を
    通して固定。
  - `gui-tauri/src/lib/wave.test.ts`：`mergeWithNext` の単体テストを追加。

### 確認結果
- `python selftest.py`: PASS（既存ケース。core 変更後も従来結果が不変）
- `npm test`（gui-tauri）: PASS（5ファイル / 26テスト）
- `npm run build`: PASS
- `npm run tauri build`: PASS（`src-tauri/target/release/nama-onso-db.exe` 生成）
- GUI 合体→保存→ピッチ保存の代替確認（ヘッドレス）：`Sidecar.wave_open` 後、
  候補数と不一致のダミーピッチ（3件）を保持した状態で2候補を `wave_save`。
  全滅せず `unit_pitch` で再計算され、保存 JSON に 220.1Hz / 220.0Hz が入ることを確認。
  実 GUI でのクリック操作と開き直しの目視は未実施（名雪の最終確認待ち）。

### 未実施・注意
- `selftest.py` への再現ケース追加は、hub-impl の edit 権限で
  `selftest.py` が拒否（`Permission denied: edit`）されたため行っていない。
  迂回せず、完了条件のもう一方（npm test）に固定した。
  今後 selftest.py にも置く場合は `.opencode/agents/hub-impl.md` の
  permissions に `resource: "selftest.py"` / `effect: allow` の追加が必要。

