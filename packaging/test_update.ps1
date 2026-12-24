# Teste de ponta a ponta da atualização, só para o GitHub Actions (instala programas de verdade).
# Instala a última versão publicada, deixa o overlay aberto e atualiza para o instalador
# recém-gerado do mesmo jeito que o overlay faz (core.updater.run_installer).
param([Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Rode só no GitHub Actions: este teste instala e fecha o overlay." }

$app = "$env:LOCALAPPDATA\Programs\WF Overlay"
$key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F2B8C1E-5A0D-4F3B-9C2E-7D41A9E3B5F0}_is1"

function Wait-Until([string]$What, [scriptblock]$Test, [int]$Seconds = 180) {
    $limit = (Get-Date).AddSeconds($Seconds)
    while (-not (& $Test)) {
        if ((Get-Date) -gt $limit) {
            Get-Content "$PWD\update-test\install.log" -Tail 60 -ErrorAction SilentlyContinue
            throw "Tempo esgotado: $What"
        }
        Start-Sleep -Milliseconds 500
    }
    Write-Host "ok: $What"
}
function Get-InstalledVersion { (Get-ItemProperty $key -ErrorAction SilentlyContinue).DisplayVersion }
function Get-Overlay { Get-Process WFOverlay -ErrorAction SilentlyContinue }

New-Item -ItemType Directory -Force old-release, update-test | Out-Null
gh release download --repo $env:GITHUB_REPOSITORY --pattern "WFOverlay-Setup-*.exe" --dir old-release
if ($LASTEXITCODE -ne 0) { throw "não baixou a versão publicada" }
$old = Get-ChildItem old-release\*.exe | Select-Object -First 1
Write-Host "versão publicada: $($old.Name)"
Start-Process $old.FullName -ArgumentList "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"
Wait-Until "versão publicada instalada e aberta" { (Get-InstalledVersion) -and (Get-Overlay) }
$oldId = (Get-Overlay | Select-Object -First 1).Id
Set-Content "$app\_internal\sobra-da-versao-antiga.txt" "x"

Copy-Item "dist\WFOverlay-Setup-$Version.exe" update-test
$env:SETUP_PATH = (Resolve-Path "update-test\WFOverlay-Setup-$Version.exe").Path
python -c "import os; from pathlib import Path; from core.updater import run_installer; run_installer(Path(os.environ['SETUP_PATH']))"
if ($LASTEXITCODE -ne 0) { throw "run_installer falhou" }

Wait-Until "versão $Version registrada" { (Get-InstalledVersion) -eq $Version }
Wait-Until "overlay reaberto sozinho" { Get-Overlay | Where-Object Id -ne $oldId }
Start-Sleep -Seconds 8
$running = @(Get-Overlay)
if ($running.Count -ne 1 -or $running[0].Id -eq $oldId) { throw "esperava só o overlay novo aberto; há $($running.Count)" }
if ($running[0].Path -ne "$app\WFOverlay.exe") { throw "aberto de outro lugar: $($running[0].Path)" }
if (Test-Path "$app\_internal\sobra-da-versao-antiga.txt") { throw "arquivos da versão antiga ficaram" }
if (-not (Test-Path "$app\unins*.exe")) { throw "sem desinstalador: install_kind() diria que é portátil" }
$running | Stop-Process
Write-Host "Atualização de ponta a ponta: ok"
