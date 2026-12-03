# start-hub-mcp.selftest.ps1 — 起動スクリプトの待機部分の単体確認
#
# 実行中の hub-mcp サーバーには一切触れない。正本 start-hub-mcp.ps1 の AST から
# 待機まわりの関数だけを取り出して検証する（サーバーの起動・停止はしない）。
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools\hub-mcp\start-hub-mcp.selftest.ps1
#
# 確認する内容:
#   1. 構文（ParseFile でエラー 0）
#   2. 関数 Write-HubLog / Test-HubAddressReady / Wait-HubAddressReady が存在
#   3. 127.0.0.1 は bind でき、TEST-NET-1（192.0.2.1、未割当）は bind できない
#   4. 使えるアドレスでは待機がすぐ true を返し、ログに「利用可能」が残る
#   5. 使えないアドレスでは上限で false を返し、ログに「待機中」「上限」が残る
#   6. ログ各行が ISO 8601 の時刻で始まる

param(
  [string]$ScriptPath = (Join-Path $PSScriptRoot 'start-hub-mcp.ps1')
)

$ErrorActionPreference = 'Stop'
$script:failed = $false

function Assert-True {
  param([bool]$Condition, [string]$Name)
  if ($Condition) {
    Write-Output ('PASS ' + $Name)
  } else {
    Write-Output ('FAIL ' + $Name)
    $script:failed = $true
  }
}

if (-not (Test-Path -LiteralPath $ScriptPath)) {
  Write-Output ('FAIL script not found: ' + $ScriptPath)
  exit 1
}

$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($ScriptPath, [ref]$tokens, [ref]$errors)
Assert-True ((-not $errors) -or ($errors.Count -eq 0)) 'syntax'

foreach ($name in @('Write-HubLog', 'Test-HubAddressReady', 'Wait-HubAddressReady')) {
  $fn = $ast.FindAll({ param($node) ($node -is [System.Management.Automation.Language.FunctionDefinitionAst]) -and ($node.Name -eq $name) }, $true) | Select-Object -First 1
  Assert-True ($null -ne $fn) ('function ' + $name)
  if ($fn) { . ([scriptblock]::Create($fn.Extent.Text)) }
}

Assert-True (Test-HubAddressReady -Address '127.0.0.1') 'bind 127.0.0.1'
Assert-True (-not (Test-HubAddressReady -Address '192.0.2.1')) 'bind 192.0.2.1 fails'

$tmpLog = Join-Path $env:TEMP ('nama-hub-mcp-selftest-' + [System.Guid]::NewGuid().ToString('N') + '.log')
try {
  $notes = New-Object System.Collections.ArrayList
  $sink = { param($m) [void]$notes.Add($m) }.GetNewClosure()

  $watch = [System.Diagnostics.Stopwatch]::StartNew()
  $ready = Wait-HubAddressReady -Address '127.0.0.1' -IntervalSeconds 1 -MaxSeconds 3 -Log $sink
  $watch.Stop()
  Assert-True ($ready -eq $true) 'wait returns true for 127.0.0.1'
  Assert-True ($watch.Elapsed.TotalSeconds -lt 2) 'wait returns promptly'
  Assert-True (($notes -join "`n") -match '利用可能') 'wait logs 利用可能'

  $notes.Clear()
  $watch.Restart()
  $timedOut = Wait-HubAddressReady -Address '192.0.2.1' -IntervalSeconds 1 -MaxSeconds 2 -Log $sink
  $watch.Stop()
  $joined = $notes -join "`n"
  Assert-True ($timedOut -eq $false) 'wait returns false for unavailable address'
  Assert-True ($watch.Elapsed.TotalSeconds -ge 2) 'wait honours the upper bound'
  Assert-True ($joined -match '待機中') 'wait logs 待機中'
  Assert-True ($joined -match '上限') 'wait logs 上限'

  Write-HubLog 'selftest line' $tmpLog
  $line = Get-Content -LiteralPath $tmpLog -Encoding Unicode | Select-Object -First 1
  Assert-True ($line -match '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}') 'log line starts with timestamp'
  Assert-True ($line -match 'selftest line') 'log line keeps the message'
} finally {
  if (Test-Path -LiteralPath $tmpLog) { Remove-Item -LiteralPath $tmpLog -Force }
}

if ($script:failed) { exit 1 }
Write-Output 'SELFTEST OK'
exit 0
