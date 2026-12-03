# タスク：再生済み区間の波形が見えなくなる問題の修正

ステータス：DONE
対象：gui-tauri/（波形表示まわり）
ブランチ：main

## 目的
段階2 Check 8 の再確認（2026-12-04、名雪の実機）で、プレイヘッドと
再生位置のズレは解消を確認した。残った1件：**再生が進んだ部分の
波形表示が消えて見える**。再生済み区間も、色が変わるだけで波形自体は
見え続けるのが正常な動作なので、これを直す。

## 症状
- ズーム表示で候補を再生すると、再生が通過した部分の波形が見えなくなる
- ズレ（プレイヘッドと音の位置）は前タスク（d38e8c6）で解消済み。
  今回は波形そのものの見え方の問題

## 切り分けの観点
- wavesurfer の `progressColor` が背景色に近い／透明になっていないか。
  再生済み区間は progressColor で描き直されるため、消えた範囲が
  「再生済みの範囲」と一致するなら、これが原因
- 一致しない場合は、ズーム時のキャンバス再描画（タイル）側の問題として
  切り分けること
- ライト／ダーク両テーマで、再生前・再生済みの両方が視認できること

## 制約
- core.py / db.py / export_audio.py / gui.py / sidecar は無変更
- 前タスクの scroll ハンドラ修正（表示開始秒の共有）には触らない

## 完了条件
- 再生済み区間の波形が、ライト／ダーク両方で見え続ける
- npm test / npm run build / npm run tauri build が通る
- python selftest.py が PASS
- このタスクファイルに結果を追記し、ステータスを DONE にする
- commit＋push して、作業ツリーをクリーンにして終える

## 注意
- コマンドは1行に1つずつ書くこと（連結・パイプは使わない）
- 実機の見た目そのものは名雪が再確認する。ここでは設定値と描画の
  仕組みの側から原因を確定させること

## 結果

### 原因
`gui-tauri/src/components/WaveView.tsx` の WaveSurfer 生成オプションで
`progressColor: "transparent"` を指定していた。wavesurfer は再生済み区間を
progressColor で描き直すため、透明指定では再生が通過した範囲の波形だけが
消えていた。消えた範囲が再生済み区間と一致する症状と整合する。

### 変更
- `WaveView.tsx` の `palette()` に再生済み色 `progress` を追加
  - ダーク: `#c3d6d1`（base `#93aaa5` より明るく）
  - ライト: `#3f4f4a`（base `#647570` より濃く）
- `progressColor: "transparent"` → `palette(theme).progress` に変更
- テーマ切替時の `setOptions` でも `progressColor` を更新するようにした

これで再生前（waveColor）と再生済み（progressColor）で色が変わるだけで、
波形は両方とも描画され続ける。ライト／ダークとも背景とのコントラストを
確保している。

### 確認
- `npm test`: PASS（4 files / 20 tests）
- `npm run build`: PASS
- `npm run tauri build`: PASS（`src-tauri/target/release/nama-onso-db.exe`）
- `python selftest.py`: PASS
- 実機での見た目は未確認（名雪が再確認）。コード上の原因と設定値の確認まで。
