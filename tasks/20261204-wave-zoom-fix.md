# タスク：波形タブのズーム時表示バグと境界ドラッグの修正

ステータス：DONE
対象：gui-tauri/（必要なら sidecar/onso_sidecar.py の wave.open 返却内容まで）
ブランチ：main

## 目的
段階2の実素材確認（Check 8、2026-12-04）で出た不具合2件の修正。
割り当てと区間再生そのものは正常で、ズーム表示まわりだけが壊れている。

## 再現手順
1. 8.80秒 / 48000Hz / 2ch の WAV を開く
2. 歌詞を入れて「自動で割り当て」
3. Alt+ホイールでズーム（表示幅2〜3秒程度）
4. 候補を選んで再生する

## 症状
- 症状A：再生した付近の波形表示が消える。あわせてプレイヘッドの位置と
  実際に鳴っている音の位置がズレる（等倍表示では目立たない）
- 症状B：ズーム状態で境界線をドラッグで掴めない（5px判定のはずが
  反応しない／位置が合っていない疑い）

## 切り分けの観点
- peaks の配列長と WAV の長さ・バケット秒の対応が、wavesurfer 側の
  想定（minPxPerSec や peaks の解釈）と合っているか
- ズーム・スクロール時の時刻⇔ピクセル換算が、波形描画・プレイヘッド・
  自前オーバーレイの3か所で同じ式になっているか
- オーバーレイが Regions 等の要素に覆われて pointer イベントを
  受け取れていない可能性

## 制約
- core.py / db.py / export_audio.py / gui.py は無変更
- サイドカーのメソッド名と呼び出し形は維持する（段階1の15メソッドと
  wave系4メソッド）。wave.open の返却内容の修正は可
- 境界の意味は現行どおり：5px掴み、最小区間5ms、重なり許可
  （自分の両端のみクランプ）

## 完了条件
- ズーム状態で再生しても波形表示が消えず、プレイヘッドと再生位置が合う
- ズーム状態で境界ドラッグ（5px掴み・5ms下限）が効く
- npm test / npm run build / npm run tauri build が通る
- python selftest.py が PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実行系の確認は python の単独コマンド経由を優先する

## 結果（2026-12-04、実装前に権限で停止）

### 原因の特定（症状A・Bは同一原因）

`gui-tauri/src/components/WaveView.tsx` の wavesurfer `scroll` ハンドラが、
イベントの第1引数を「スクロールのピクセル数」と誤解している。

wavesurfer.js 8.1.0 の型定義では:

```ts
scroll: [visibleStartTime: number, visibleEndTime: number, scrollLeft: number, scrollRight: number];
```

第1引数は**秒**の表示開始時刻。現状コードは:

```ts
const removeScroll = ws.on("scroll", (pixels) => {
  const current = viewRef.current;
  const pxPerSecond = current.width / Math.max(1e-9, current.span);
  const next = {
    ...current,
    start: clamp(pixels / pxPerSecond, 0, Math.max(0, facts.seconds - current.span)),
  };
  ...
});
```

`visibleStartTime / pxPerSecond` を `start` に入れてしまうため、
`applyView()` 内の `ws.setScroll(...)` や再生時のオートスクロールで
`scroll` が発火するたびに `view.start` がほぼ 0 に壊れる。

- 等倍表示では `start` の上限が 0 なのでクランプに隠れて見えない。
- ズーム時はオーバーレイ（帯・境界・選択枠・プレイヘッド）が
  実際の波形スクロール位置（例: 3秒付近）ではなく 0 秒付近を基準に描かれ、
  再生位置付近の候補帯が `visibleEnd` 外として消える（症状A）。
- `timeAt()` も同じ壊れた `view.start` を使うため、5px 判定の時刻が
  大きくずれて境界を掴めない（症状B）。

### 修正案（最小差分）

`WaveView.tsx` の上記 `scroll` ハンドラを次に置き換えるだけ:

```ts
// wavesurfer: scroll = [visibleStartTime(秒), visibleEndTime, scrollLeft, scrollRight]
const removeScroll = ws.on("scroll", (visibleStartTime) => {
  const current = viewRef.current;
  const next = {
    ...current,
    start: clamp(visibleStartTime, 0, Math.max(0, facts.seconds - current.span)),
  };
  viewRef.current = next;
  setView(next);
  setPlayhead(ws.getCurrentTime());
});
```

波形描画（wavesurfer の minPxPerSec）・プレイヘッド・オーバーレイの
時刻⇔ピクセル換算は、これで同じ「表示開始秒」を共有する。
peaks の配列長・バケット秒対応、Regions の重なりは原因ではないと判断
（peaks は `2*bucket` 点を `duration` に線形対応させており整合）。

### 停止理由

このセッションのエージェント権限（`.opencode/agents/hub-impl.md`）が
`plugins/*` `tasks/*` `tools/*` `hub/*` と一部 `docs/*` のみ編集を許可し、
`gui-tauri/**` への edit / write を拒否する。修正は `gui-tauri/` のため
実施できず、ビルド・Check・commit は未実行。権限に `gui-tauri/*` の
edit allow を追加すれば、上記差分の適用から再開できる。

## 結果（2026-12-04、再実行）

### 変更

- `gui-tauri/src/components/WaveView.tsx` の wavesurfer `scroll` ハンドラを修正。
  - 第1引数を「スクロールのピクセル数」として `pixels / pxPerSecond` していたのを、
    実際の型どおり `visibleStartTime`（表示開始**秒**）としてそのまま `view.start` に
    クランプして入れる形に変更。
  - これで波形（wavesurfer の minPxPerSec／スクロール）・プレイヘッド・自前オーバーレイ
    （帯・境界・選択枠・グリッド）・`timeAt()` が同じ「表示開始秒」を共有する。
- 型定義で確認：`gui-tauri/node_modules/wavesurfer.js/dist/wavesurfer.d.ts:146`
  は `scroll: [visibleStartTime: number, visibleEndTime: number, scrollLeft: number, scrollRight: number];`。
- 上記以外は無変更（core.py / db.py / export_audio.py / gui.py / sidecar は触っていない）。

### 確認結果

- `npm test`（gui-tauri）：PASS（4ファイル / 20テスト）
- `npm run build`（gui-tauri、tsc + vite）：PASS
- `npm run tauri build`（gui-tauri）：PASS
  （`target/release/nama-onso-db.exe` を生成。成果物は未コミット）
- `python selftest.py`（リポジトリ直下）：PASS

### 未確認

- GUI を実際に起動しての目視確認（8.80秒 WAV での再現手順 A/B）は、
  このセッションでは行っていない。修正は型定義とコードの換算一致に基づく。
- 実素材での再生位置一致・5px 掴みの体感確認は未実施。

### ステータス

- DONE
