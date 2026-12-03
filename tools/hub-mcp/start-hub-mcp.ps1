# start-hub-mcp.ps1 — nama-onso 窓口「onso-hub-mcp」を手動起動するスクリプト
#
# 正本（リポジトリ）: tools/hub-mcp/start-hub-mcp.ps1
# 配備先（PC側）    : %USERPROFILE%\.onso-hub-mcp\start-hub-mcp.ps1
# 配備は Copy-Item でこのファイルをそのままコピーし、両者を食い違わせない。
#
# 目的: Tailscale のアドレスが「本当に使える」状態になるまで待ってから
#       server.mjs を起動する。
#       2026-11-14 朝と 11-15 朝の失敗は、アドレス未準備のまま node を起動して
#       待ち受けに失敗したのに、$ErrorActionPreference = 'Stop' がネイティブ
#       stderr を握ってログには「=== start ===」しか残らなかった。
#       そのため (1) 待機をアドレスの bind 試験にする (2) 各段を時刻つきで記録する
#       (3) node 起動中は Stop を外し、終了コードと失敗を必ずログへ残す。
#
# 待機の上限: 5 秒間隔で最大 300 秒（1 分ごとに進捗を記録）。超えたら失敗として
#            ログに残し、サーバーは起動せず終了コード 1 で終わる。

$ErrorActionPreference = 'Stop'

function Write-HubLog {
  param(
    [string]$Message,
    [string]$LogPath
  )
  $line = '{0} {1}' -f (Get-Date -Format o), $Message
  Add-Content -LiteralPath $LogPath -Value $line -Encoding Unicode
}

# アドレスがその時点で bind できるかを試す（ポート 0 = 任意の空きポート）。
# Get-NetIPAddress で「付いている」ことだけを見ると、Tailscale の
# インターフェースがまだ待ち受けに使えない早い段階で誤って通過する。
function Test-HubAddressReady {
  param(
    [string]$Address,
    [int]$BindPort = 0
  )
  $listener = $null
  try {
    $ip = [System.Net.IPAddress]::Parse($Address)
    $listener = New-Object System.Net.Sockets.TcpListener($ip, $BindPort)
    $listener.Start()
    return $true
  } catch {
    return $false
  } finally {
    if ($listener) {
      try { $listener.Stop() } catch { }
    }
  }
}

# 使えるようになるまでポーリングで待つ。戻り値: 使えたら $true、上限超過なら $false。
function Wait-HubAddressReady {
  param(
    [string]$Address,
    [int]$IntervalSeconds = 5,
    [int]$MaxSeconds = 300,
    [scriptblock]$Log
  )
  $waited = 0
  $nextNote = 0
  while ($true) {
    if (Test-HubAddressReady -Address $Address) {
      if ($Log) { & $Log ('利用可能: {0} を bind できました（待機 {1} 秒）' -f $Address, $waited) }
      return $true
    }
    if ($waited -ge $MaxSeconds) {
      if ($Log) { & $Log ('上限: {0} 秒待っても {1} を bind できません' -f $MaxSeconds, $Address) }
      return $false
    }
    if ($waited -ge $nextNote) {
      if ($Log) { & $Log ('待機中: {0} が使えるのを待っています（{1}/{2} 秒）' -f $Address, $waited, $MaxSeconds) }
      $nextNote = $waited + 30
    }
    Start-Sleep -Seconds $IntervalSeconds
    $waited += $IntervalSeconds
  }
}

# ------------------------------------------------------------------ 本体 ----

$profileDir = Join-Path $env:USERPROFILE '.onso-hub-mcp'
$envFile = Join-Path $profileDir 'env.ps1'
$logPath = Join-Path $profileDir 'server-console.log'

if (-not (Test-Path -LiteralPath $envFile)) {
  Write-HubLog ('失敗: 設定ファイルがありません: {0}' -f $envFile) $logPath
  exit 1
}

. $envFile

$hostAddress = $env:HUB_MCP_HOST
$port = $env:HUB_MCP_PORT
Write-HubLog ('開始: host={0} port={1} script={2}' -f $hostAddress, $port, $PSCommandPath) $logPath

if ([string]::IsNullOrWhiteSpace($hostAddress)) {
  Write-HubLog '失敗: HUB_MCP_HOST が空です（env.ps1 を確認）' $logPath
  exit 1
}

$logAction = { param($m) Write-HubLog $m $logPath }.GetNewClosure()

$waitInterval = 5
$waitMax = 300
if (-not (Wait-HubAddressReady -Address $hostAddress -IntervalSeconds $waitInterval -MaxSeconds $waitMax -Log $logAction)) {
  Write-HubLog ('失敗: {0} 秒待っても {1} が使えないためサーバーを起動しません（Tailscale 未接続の可能性）' -f $waitMax, $hostAddress) $logPath
  exit 1
}

# サーバーのフォルダは D:\nama-jinriki-prep 固定。
$serverDir = 'D:\nama-jinriki-prep\tools\hub-mcp'
if (-not (Test-Path -LiteralPath (Join-Path $serverDir 'server.mjs'))) {
  Write-HubLog ('失敗: server.mjs が見つかりません（{0}）' -f $serverDir) $logPath
  exit 1
}

# ここから先はネイティブコマンドの stderr でスクリプトを止めない
# （止めると失敗の理由がログに残らない）。
$ErrorActionPreference = 'Continue'

$maxAttempts = 3
$attempt = 0
$exitCode = -1
while ($attempt -lt $maxAttempts) {
  $attempt++
  Write-HubLog ('起動: node server.mjs（{0}/{1} 回目、{2}）' -f $attempt, $maxAttempts, $serverDir) $logPath
  try {
    Push-Location -LiteralPath $serverDir
    & node server.mjs *>> $logPath
    $exitCode = $LASTEXITCODE
  } catch {
    Write-HubLog ('失敗: node server.mjs の実行で例外: {0}' -f $_.Exception.Message) $logPath
    $exitCode = -1
  } finally {
    Pop-Location
  }
  Write-HubLog ('終了: node server.mjs が終了しました（code={0}）' -f $exitCode) $logPath

  if ($exitCode -eq 0) { break }
  if ($attempt -ge $maxAttempts) { break }

  # 待ち受けできずに落ちた場合の保険。アドレスが消えていれば再び待つ。
  if (-not (Wait-HubAddressReady -Address $hostAddress -IntervalSeconds $waitInterval -MaxSeconds 60 -Log $logAction)) {
    Write-HubLog '失敗: 再試行の待機中にアドレスが使えなくなりました' $logPath
    break
  }
  Start-Sleep -Seconds 10
}

exit $exitCode
