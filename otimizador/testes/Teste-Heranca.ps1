# Quem já usou a versão antiga, em PowerShell: o .exe precisa desfazer o que ela fez e trocar o Turbo dela.
param([string]$Antigo)
. "$PSScriptRoot\comum.ps1"
$velho = "$Antigo\otimizador\app\Otimizador.ps1"
function AppVelho([string[]]$P) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $velho @P | Out-String }
Escrever 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' 'Steam' 'C:\Steam\steam.exe' 'String'
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl' 'Win32PrioritySeparation' 40
& sc.exe config SysMain start= disabled | Out-Null

$json = "$env:RUNNER_TEMP\r.json"; [void](App "-Analisar -Json $json"); $valores = @(([IO.File]::ReadAllText($json) | ConvertFrom-Json).itens | ForEach-Object valores) + 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl|Win32PrioritySeparation' | Where-Object { $_ } | Select-Object -Unique
$antes = Fotografia $valores
$t = [Diagnostics.Stopwatch]::StartNew(); $s = AppVelho '-Automatico', '-SemReparos'; Write-Host "Versão antiga: $(($s.Trim() -split "`n")[-3..-1] -join ' ') ($([math]::Round($t.Elapsed.TotalSeconds)) s)"
Confirmar 'versão antiga mudou o Windows' (@(Diferencas $antes (Fotografia $valores)).Count -gt 20)
Confirmar 'antivírus e firewall intocados' (-not @(Protecao-Mexida).Count)
Write-Host (AppVelho '-Turbo', 'automatico').Trim()
$de = { @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like '*Thausem Otimizador\turbo.ps1*').Count }
Confirmar 'Turbo antigo no ar' ((& $de) -eq 1); $m = Get-Process -Id (Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like '*Thausem Otimizador\turbo.ps1*').ProcessId; Write-Host "Turbo antigo: $([math]::Round($m.WorkingSet64 / 1MB)) MB"
Start-Sleep 22   # ele só aceita sair depois de 20 s de vida

$u = App '-Desfazer'; Write-Host $u.Texto.Trim(); Confirmar "o novo desfaz o que o antigo fez ($($u.Segundos) s)" ($u.Codigo -eq 0 -and $u.Texto -match 'Desfeito: [1-9]\d')
# A marca de "início atrasado" não vale nada num serviço que só liga quando pedem.
$d = @(Diferencas $antes (Fotografia $valores) | Where-Object { $_ -notmatch '^(planos do app|tarefa \\Thausem Turbo|servico dmwappushservice: .3 1. -> .3 0)' }); Confirmar 'tudo voltou exatamente ao que era' (-not $d.Count); $d | ForEach-Object { Write-Host "    $_" }
Confirmar 'Turbo antigo saiu' ((& $de) -eq 0 -and -not (Test-Path "$env:ProgramFiles\Thausem Otimizador\turbo.ps1"))
Confirmar 'Turbo novo no lugar, ainda automático' (@(Processos-Turbo).Count -eq 1 -and (Test-Path "$dados\turbo-automatico") -and (Get-ScheduledTask 'Thausem Turbo').Actions[0].Execute -like '*Turbo-Boost.exe*')
[void](App '-Turbo manual'); Confirmar 'sai quando vira manual' (Esperar { -not @(Processos-Turbo).Count } 20)
Write-Host "Falhas: $falhas"; exit [int]($falhas -gt 0)
