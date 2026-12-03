# onso-hub-mcp（薄い自作MCPサーバー）

Nama 側の hub と同じ方式の、小さなMCPサーバーです。
スピキ（Muse）が Tailscale 経由でこのサーバーを叩き、`opencode run --agent hub-impl` を直接起動します。
設計の背景は設計メモ（Muse側の管理文書）を参照してください。

これは nama-onso 専用の第5インスタンス。Nama 側の hub（ポート 8765、`D:\vst開発`）、学マス側（8766、`D:\gakumas-viewer`）、Steam 側（8767、`D:\steam-asset-hub`）、AE 側（8768）とは別プロセス・別ポートで動き、どのファイルも変更しない。

## 道具（4つだけ）

- `ping`：疎通確認
- `run_hub_task`：`tasks/` 配下のタスクファイルを1つ指定して実行開始。`git pull --ff-only` を先にやり、作業ツリーが汚れていたら実行しません。同時実行は1本まで（実行中は busy を返します）。戻り値は `run_id`
- `get_run_status`：`run_id` の状態（running／succeeded／failed／failed_no_result）、終了コード、HEAD の前後、ログ末尾を返します
- `get_worktree_status`：作業ツリーの状態（clean か、変更ファイル一覧、ブランチ、HEAD、origin との差）を読み取り専用で返す。引数なし

任意のコマンドは実行できません。モデルは `commandcode/deepseek/deepseek-v4.1-flash` に固定です（環境変数で変更可）。
成功の判定はウォッチャーと同じで、終了コード0だけでは成功にしません（結果コミットか、タスクの DONE 化が必要です）。

## セットアップ（PC側）

前提：Node.js 20以上、Tailscale にログイン済み。他窓口の hub と並行して動かしてよい（ポートが別）。

```powershell
cd D:\nama-jinriki-prep\tools\hub-mcp
npm install
```

リポジトリの外に設定ファイルを作ります。`%USERPROFILE%\.onso-hub-mcp\env.ps1` の中身は次の形です（HOST は `tailscale ip -4` で確認したこのPCのアドレス）：

```powershell
$env:HUB_MCP_HOST = "<このPCのTailscale IP（100.x.x.x）>"
$env:HUB_MCP_PORT = "8769"
$env:HUB_MCP_ALLOWED_IPS = "100.124.23.9"
```

アクセス制御は、この「待ち受けを Tailscale のアドレスだけにすること」と「呼べる側のアドレスを `HUB_MCP_ALLOWED_IPS` で1台に絞ること」の2つです。`100.124.23.9` はスピキ（Muse）の VM の Tailscale アドレスで、Tailscale のアドレスは承認された端末ごとに割り当てられ、他の端末が偽ることはできません。

## 起動（Phase 1：手動）

```powershell
. $env:USERPROFILE\.onso-hub-mcp\env.ps1
cd D:\nama-jinriki-prep\tools\hub-mcp
npm start
```

起動したら、スピキに「起動した」と伝えてください。スピキが `ping` で疎通を確認します。
止める時は Ctrl+C です。止まっている間は入口が閉じます。

## ログと状態

実行ごとのログと状態JSONは `%USERPROFILE%\.onso-hub-mcp\logs\` に残ります（リポジトリの外）。

## 環境変数

| 名前 | 既定値 | 用途 |
|---|---|---|
| `HUB_MCP_ALLOWED_IPS` | （未設定だと無制限） | 呼べる側の Tailscale アドレス。カンマ区切り |
| `HUB_MCP_HOST` | `127.0.0.1` | 待ち受けるアドレス。Tailscale IP を指定する |
| `HUB_MCP_PORT` | `8769` | ポート |
| `HUB_MCP_REPO_DIR` | `D:\nama-jinriki-prep`（固定） | 対象リポジトリ |
| `HUB_MCP_OPENCODE` | `opencode` | opencode 実行ファイルのパス |
| `HUB_MCP_MODEL` | `commandcode/deepseek/deepseek-v4.1-flash` | 実行モデル |
| `HUB_MCP_LOG_DIR` | `%USERPROFILE%\.onso-hub-mcp\logs` | ログ置き場 |

## 常駐化（Phase 3）

nama-onso 窓口は手動起動が決まり。タスクスケジューラには登録しない（以下の常駐手順は流用しない）。

- **起動スクリプトの正本はこのリポジトリ**: `tools/hub-mcp/start-hub-mcp.ps1`。
  PC 側の `%USERPROFILE%\.onso-hub-mcp\start-hub-mcp.ps1` へは**そのままコピー**する
  （両者を手で別々に直さない）。

  ```powershell
  Copy-Item -LiteralPath D:\nama-jinriki-prep\tools\hub-mcp\start-hub-mcp.ps1 `
            -Destination $env:USERPROFILE\.onso-hub-mcp\start-hub-mcp.ps1 -Force
  ```

- スクリプトは env.ps1 を読み、**Tailscale のアドレスが実際に bind できるまで**
  5 秒間隔・最大 300 秒待ってから `node server.mjs` を起動する
  （`Get-NetIPAddress` で「付いている」だけを見ない。付いていても待ち受けに
  使えない早い段階があるため）。上限を超えたら失敗としてログに残し、
  サーバーは起動せず終了コード 1 で終わる。
- 開始・待機・起動・終了/失敗を**時刻つき**で
  `%USERPROFILE%\.onso-hub-mcp\server-console.log`（UTF-16）へ残す。
  node 起動中は `$ErrorActionPreference` を `Continue` にして、ネイティブ stderr で
  スクリプトが止まり原因が消えることを防ぐ（2026-11-14／11-15 の失敗はこれで
  「=== start ===」以外が残らなかった）。待ち受けに失敗して node が落ちた場合は
  アドレスを再確認して最大3回まで起動を試す。
- 待機部分の単体確認: `tools/hub-mcp/start-hub-mcp.selftest.ps1`
  （正本の AST から関数だけを取り出して検証。サーバーの起動・停止はしない）。

  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\hub-mcp\start-hub-mcp.selftest.ps1
  ```

- 将来常駐させる場合のタスク名案: **NamaHubMcpOnso**（トリガー：ログオン時、実行時間制限なし、
  MultipleInstances は IgnoreNew、`powershell.exe -NoProfile -ExecutionPolicy Bypass
  -WindowStyle Hidden -File "C:\Users\<user>\.onso-hub-mcp\start-hub-mcp.ps1"`）
- 現在はタスクスケジューラへ登録しない。手動起動した窓を閉じる（または Ctrl+C）で止める。
  他窓口のタスクとは独立している。
