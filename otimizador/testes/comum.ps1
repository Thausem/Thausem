# Peças dos testes. Eles usam o .exe por fora, como uma pessoa, e conferem o Windows com as ferramentas da própria Microsoft.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Estes testes mudam o Windows de propósito. Use apenas no CI.' }
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Diagnostics.Process]::GetCurrentProcess().PriorityClass = 'High'   # no CI os scripts nascem abaixo do normal
$exe = "$env:RUNNER_TEMP\exe\Turbo-Boost.exe"; $dados = "$env:ProgramData\ThausemOtimizador"
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value; $falhas = 0; $thausem = '7a4e5d10-5a1c-4d6e-9b1f-746861757365'

function Confirmar([string]$Nome, $Ok) { if ($Ok) { Write-Host "ok    $Nome" } else { Write-Host "FALHA $Nome"; $script:falhas++ } }
function Esperar([scriptblock]$C, [double]$S) { $f = (Get-Date).AddSeconds($S); while ((Get-Date) -lt $f) { if (& $C) { return $true }; Start-Sleep -Milliseconds 200 }; $false }
function App([string]$Args_) {
    $t = [Diagnostics.Stopwatch]::StartNew(); $s = & $exe ($Args_ -split ' ') | Out-String
    [pscustomobject]@{ Codigo = $LASTEXITCODE; Texto = $s; Segundos = [math]::Round($t.Elapsed.TotalSeconds, 1) }
}
function Abrir-Chave([string]$C, [bool]$Escrita) {
    $C = $C -replace '^HKCU\\', "HKU\$sid\"; $r, $c2 = $C -split '\\', 2
    $b = [Microsoft.Win32.RegistryKey]::OpenBaseKey($(if ($r -eq 'HKLM') { 'LocalMachine' } else { 'Users' }), 'Registry64'); if ($Escrita) { $b.CreateSubKey($c2) } else { $b.OpenSubKey($c2) }
}
function Ler([string]$C, [string]$N) { $k = Abrir-Chave $C $false; if (-not $k) { return $null }; $v = $k.GetValue($N, $null, 'DoNotExpandEnvironmentNames'); $k.Dispose(); if ($v -is [array]) { $v -join '-' } else { $v } }
function Escrever([string]$C, [string]$N, $V, [string]$T = 'DWord') { $k = Abrir-Chave $C $true; $k.SetValue($N, $V, $T); $k.Dispose() }
function Plano { [regex]::Match((& powercfg.exe /getactivescheme), '[0-9a-f-]{36}').Value }
function Turbo-Ligado { Test-Path "$dados\turbo.txt" }
function Processos-Turbo { @(Get-CimInstance Win32_Process -Filter "Name='Turbo-Boost.exe'" | Where-Object CommandLine -like '*-Residente*') }

# Tudo que o app pode mudar e o Desfazer precisa devolver, lido sem usar o app. $Valores vem do resultado da análise.
# O histórico tem tudo o que o app mudou: nada ali pode ser do antivírus, do firewall ou da Central de Segurança.
function Protecao-Mexida { Select-String -Path "$dados\historico\*.json" -Pattern '"nome"\s*:\s*"(Wd(?!i)\w+|WinDefend|Sense|mpssvc|BFE|wscsvc|SecurityHealthService)"' -AllMatches | ForEach-Object { $_.Matches } | ForEach-Object Value }
function Fotografia([string[]]$Valores) {
    $doWindows = '^(BITS|TrustedInstaller|IsolationSession|Wd(?!i)\w+)$'   # o próprio Windows muda estes: os dois primeiros alternam, o terceiro acompanha a plataforma de máquina virtual, e os Wd são do Defender (Wdi é do diagnóstico)
    $f = [ordered]@{}
    foreach ($k in Get-ChildItem HKLM:\SYSTEM\CurrentControlSet\Services) { $s = $k.GetValue('Start'); if ($null -ne $s -and $k.PSChildName -notmatch '_[0-9a-f]{4,}$' -and $k.PSChildName -notmatch $doWindows) { $f["servico $($k.PSChildName)"] = "$s $([int]$k.GetValue('DelayedAutostart'))" } }
    foreach ($t in Get-ScheduledTask) { $f["tarefa $($t.TaskPath)$($t.TaskName)"] = "$($t.State -ne 'Disabled')" }; $f.Remove('tarefa \Microsoft\Windows\Printing\PrintJobCleanupTask')   # o serviço de impressão liga e desliga esta sozinho
    foreach ($v in $Valores) { $c, $n = $v -split '\|', 2; $f["reg $v"] = "$(Ler $c $n)" }
    foreach ($l in (& bcdedit.exe /enum '{current}') -match '^\w+\s') { $n, $v = $l -split '\s+', 2; $f["boot $n"] = $v }
    foreach ($r in 'VirtualMachinePlatform', 'HypervisorPlatform', 'Microsoft-Hyper-V-All', 'Containers-DisposableClientVM') { $f["recurso $r"] = "$((Get-WindowsOptionalFeature -Online -FeatureName $r -ErrorAction SilentlyContinue).State)" -replace 'Pending|d$', '' }   # voltar um recurso só termina no reinício
    foreach ($p in Get-NetAdapter -Physical | Get-NetAdapterAdvancedProperty -ErrorAction SilentlyContinue) { $f["rede $($p.Name) $($p.RegistryKeyword)"] = "$($p.RegistryValue)" }
    foreach ($u in Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable -ErrorAction SilentlyContinue) { $f["usb $($u.InstanceName)"] = "$($u.Enable)" }
    $f['plano'] = Plano; $f['planos do app'] = "$(@((& powercfg.exe /list) -match $thausem).Count)"
    $f['modo'] = "$(Ler 'HKLM\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes' 'ActiveOverlayAcPowerScheme')" -replace '^[0-]+$', ''   # vazio e zero são o mesmo modo
    try { $p = Get-MpPreference -ErrorAction Stop; $f['defender'] = "$($p.ScanAvgCPULoadFactor) $($p.EnableLowCpuPriority) $(@($p.ExclusionPath | Sort-Object) -join ',')" } catch { $f['defender'] = 'n/d' }
    try { $f['compressao'] = "$((Get-MMAgent).MemoryCompression)" } catch { $f['compressao'] = 'n/d' }
    $f['hibernacao'] = Test-Path 'C:\hiberfil.sys'; $f['tcp'] = "$((Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal)"
    $f
}
function Diferencas($A, $B) { foreach ($k in @(@($A.Keys) + @($B.Keys) | Select-Object -Unique)) { if ("$($A[$k])" -cne "$($B[$k])") { "${k}: '$($A[$k])' -> '$($B[$k])'" } } }
