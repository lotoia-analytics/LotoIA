# Instala no Windows a busca do resultado da Lotofacil direto na Caixa.
# Nao precisa de administrador. Guia: docs/ops/BUSCA_CAIXA_COMPUTADOR.md
# Texto sem acentos de proposito: o PowerShell do Windows le arquivos sem BOM em outra codificacao.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:LOCALAPPDATA 'LotoIA'
$task = 'LotoIA - Resultado da Caixa'
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# A chave nasce e fica neste computador. So o resumo dela (SHA-256) e mostrado.
$keyFile = Join-Path $dir 'chave.txt'
if (-not (Test-Path $keyFile)) {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $newKey = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    [IO.File]::WriteAllText($keyFile, "X-LotoIA-Key: $newKey`n")
}
$key = ([IO.File]::ReadAllText($keyFile) -replace '^X-LotoIA-Key:', '').Trim()
$sha = [Security.Cryptography.SHA256]::Create()
$code = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($key)) | ForEach-Object { $_.ToString('x2') })

$script = @'
# Pergunta ao LotoIA qual concurso falta, busca na Caixa e entrega. Roda a cada 10 minutos.
param(
    [string]$Api = 'https://intuitive-gratitude-production.up.railway.app/internal/resultado-oficial',
    [string]$Caixa = 'https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil',
    [string]$Curl = 'curl.exe'
)
$dir = $PSScriptRoot
$keyFile = Join-Path $dir 'chave.txt'
$result = Join-Path $dir 'resultado.json'
$answer = Join-Path $dir 'resposta.json'
$log = Join-Path $dir 'registro.txt'

function Write-Log([string]$text) {
    if ((Test-Path $log) -and (Get-Item $log).Length -gt 200KB) { Remove-Item $log }
    Add-Content -Path $log -Value ((Get-Date -Format 'dd/MM/yyyy HH:mm:ss') + ' ' + $text)
}

function Get-Wanted {
    $status = & $Curl -s -m 30 -o $answer -w '%{http_code}' -H "@$keyFile" $Api
    if ($status -ne '200') { Write-Log "LotoIA respondeu $status"; return 0 }
    return [int]((Get-Content -Raw $answer | ConvertFrom-Json).concurso)
}

for ($i = 0; $i -lt 5; $i++) {
    $wanted = Get-Wanted
    if ($wanted -le 0) { break }
    $status = & $Curl -s -m 30 -o $result -w '%{http_code}' `
        -A 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36' `
        -H 'Accept: application/json, text/plain, */*' -H 'Accept-Language: pt-BR,pt;q=0.9' `
        -H 'Origin: https://loterias.caixa.gov.br' -H 'Referer: https://loterias.caixa.gov.br/lotofacil' `
        "$Caixa/$wanted"
    if ($status -ne '200') { Write-Log "Concurso ${wanted}: a Caixa respondeu $status"; break }
    $status = & $Curl -s -m 60 -o $answer -w '%{http_code}' -H "@$keyFile" -H 'Content-Type: application/json' `
        --data-binary "@$result" $Api
    $text = Get-Content -Raw $answer
    Write-Log "Concurso ${wanted}: LotoIA respondeu $status $text"
    if ($status -ne '200' -or -not ($text | ConvertFrom-Json).saved) { break }
    Start-Sleep -Seconds 2
}
'@
$scriptFile = Join-Path $dir 'busca_caixa.ps1'
[IO.File]::WriteAllText($scriptFile, $script)

# O .vbs so existe para nao piscar uma janela preta a cada 10 minutos.
$vbsFile = Join-Path $dir 'busca_caixa.vbs'
$vbs = 'folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)' + "`r`n" +
    'CreateObject("WScript.Shell").Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -File """ & folder & "\busca_caixa.ps1""", 0, True'
[IO.File]::WriteAllText($vbsFile, $vbs)

$action = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$vbsFile`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 10)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 9)
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

Write-Host ''
Write-Host 'Instalado. Copie a linha abaixo e cole na conversa:' -ForegroundColor Green
Write-Host "Codigo LotoIA: $code"
