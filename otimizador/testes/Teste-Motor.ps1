# Estraga o Windows de propósito, otimiza pelo terminal, confere, desfaz e confere de novo.
. "$PSScriptRoot\comum.ps1"
$aprov = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'

# ---------- Estragos ----------
Escrever 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' 'Steam' '"C:\Steam\steam.exe" -silent' 'String'
Escrever 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' 'Discord' '"C:\Discord\Update.exe"' 'String'
Escrever 'HKLM\Software\Microsoft\Windows\CurrentVersion\Run' 'Riot Vanguard' '"C:\Program Files\Riot Vanguard\vgtray.exe"' 'String'
Escrever 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled' 0
Escrever 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' 'DirectXUserGlobalSettings' 'VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;' 'String'
Escrever 'HKU\S-1-5-20\Software\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Settings' 'DownloadMode' 3
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management' 'PagingFiles' ([string[]]@()) 'MultiString'
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' 'DisableDeleteNotification' 1
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl' 'Win32PrioritySeparation' 40
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' 'NtfsDisableLastAccessUpdate' ([int]::MinValue + 2)
Escrever 'HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling' 'PowerThrottlingOff' 1
foreach ($s in 'SysMain', 'UsoSvc', 'DPS') { & sc.exe config $s start= disabled | Out-Null }
& sc.exe create NahimicService binPath= '"C:\Nahimic\NahimicSvc.exe"' start= auto | Out-Null
& powercfg.exe /setactive a1841308-3541-4fab-bc81-f71556f20b4a
& bcdedit.exe /set '{current}' numproc 2 | Out-Null; & bcdedit.exe /set '{current}' useplatformclock yes | Out-Null
Disable-ScheduledTask -TaskPath '\Microsoft\Windows\Defrag\' -TaskName ScheduledDefrag | Out-Null
Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal Disabled
# Temporários: velho some, novo fica, e atalho de pasta nunca é seguido.
$temp = "$env:SystemRoot\Temp"; $canario = 'C:\canario'; New-Item -ItemType Directory "$temp\velha", $canario -Force | Out-Null
foreach ($f in "$temp\velha\grande.bin", "$canario\importante.bin") { $s = [IO.File]::Create($f); $s.SetLength(80MB); $s.Dispose() }
[IO.File]::WriteAllText("$temp\novo-otm.txt", 'fica'); & cmd.exe /c mklink /J "$temp\atalho" $canario | Out-Null
foreach ($f in "$temp\velha\grande.bin", "$canario\importante.bin", "$temp\velha", $canario) { $i = Get-Item $f; $i.CreationTime = $i.LastWriteTime = (Get-Date).AddDays(-40) }
# Steam de mentira, para a pasta de jogos sair do antivírus.
New-Item -ItemType Directory 'C:\SteamTeste\steamapps\common\Jogo' -Force | Out-Null; Escrever 'HKLM\SOFTWARE\WOW6432Node\Valve\Steam' 'InstallPath' 'C:\SteamTeste' 'String'
$nosJogos = 'C:\SteamTeste\steamapps\common\Jogo\video.cfg'; [IO.File]::WriteAllText($nosJogos, 'nao mexa')

# ---------- Análise ----------
$json = "$env:RUNNER_TEMP\r.json"; $a = App "-Analisar -Json $json"; Confirmar "análise termina bem ($($a.Codigo))" ($a.Codigo -eq 0)
if ($a.Codigo) { Write-Host $a.Texto; exit 1 }
$r = [IO.File]::ReadAllText($json) | ConvertFrom-Json; $i = @{}; foreach ($x in $r.itens) { $i[$x.id] = $x }
Write-Host "Análise em $($r.segundosAnalise) s ($($a.Segundos) s com a abertura). $($r.windows). $($r.pc)"
foreach ($x in $r.itens) { Write-Host ("  [{0}/{1}] {2} ({3} ms): {4} {5}" -f $x.estado, $x.nivel, $x.id, $x.ms, $x.atual, $x.dica) }
Write-Host "Medidas: $($r.medidas | ConvertTo-Json -Compress)"
Confirmar 'nenhuma verificação deu erro' (-not @($r.itens | Where-Object estado -eq 'Erro').Count)
Confirmar 'ids únicos' ($i.Count -eq @($r.itens).Count)
Confirmar 'medições completas' (-not @('processos', 'servicos', 'ramUsadaGB', 'cpu', 'interferencia', 'disco' | Where-Object { $null -eq $r.medidas.$_ }).Count)
$steam = "inicio:HKCU\$aprov|Steam"; $discord = "inicio:HKCU\$aprov|Discord"; $vanguard = "inicio:HKLM\$aprov|Riot Vanguard"
$auto = 'plano', 'modo', 'boot', 'servicos', 'pagefile', 'trim', 'defrag', 'gamemode', 'janela', 'entrega', 'tcp', 'tempwin', 'appsprop', 'quantum', 'throttling', $steam
if ($i.boot.estado -eq 'Aviso') { Write-Host 'BitLocker não confirmado como desligado: a inicialização vira aviso'; $auto = $auto -ne 'boot' }
foreach ($e in $auto) { Confirmar "detecta $e" ($i[$e].estado -eq 'Pendente' -and $i[$e].nivel -eq 'Auto') }
foreach ($e in 'planopro', 'mmcss', 'ultimoacesso', 'servinuteis', 'servico:NahimicService', 'telemetria', 'limiterede', 'interface', 'aderencia') { Confirmar "detecta $e como profissional" ($i[$e].estado -eq 'Pendente' -and $i[$e].nivel -eq 'Pro') }
foreach ($e in 'memint', 'virtual', 'servextremo', 'defenderjogos', 'timer', 'driverupdate', 'extras') { Confirmar "$e é só do Extremo ($($i[$e].estado): $($i[$e].atual))" ($i[$e].nivel -eq 'Extremo') }
foreach ($e in 'spectre', 'mouse', 'mpo', 'lixeira') { Confirmar "$e nunca vem marcado" ($i[$e].nivel -eq 'Opcional') }
Confirmar 'Discord só sai no Extremo' ($i[$discord].nivel -eq 'Extremo'); Confirmar 'anticheat não é tocado' ($i[$vanguard].estado -eq 'Ok')
$remove = '^MicrosoftWindows.Client.WebExperience$|BingNews|GetHelp|Getstarted|FeedbackHub|WindowsMaps|Microsoft.People$|MixedReality|3DViewer|SkypeApp|PowerAutomate|DevHome$|OfficeHub|549981C3F5F10|LinkedIn|^king.com|Facebook|TikTok|Disney|Todos|Solitaire|BingWeather|Microsoft.Copilot$|QuickAssist|Clipchamp|OutlookForWindows|^MSTeams$|YourPhone|Instagram|PrimeVideo'
$loja = @(Get-AppxPackage | Where-Object Name -match $remove | ForEach-Object Name | Sort-Object -Unique); $apps = @($r.itens | Where-Object id -like 'app:*' | ForEach-Object { $_.id.Substring(4) })
Write-Host "Apps de fábrica no Windows: $($loja -join ', ')"
Confirmar "a lista do app bate com a do Windows ($($apps.Count) de $($loja.Count))" ($apps.Count -eq $loja.Count -and -not @($apps | Where-Object { $n = $_; -not @($loja -match [regex]::Escape($n)).Count }).Count)

$soltos = 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl|Win32PrioritySeparation', 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem|NtfsDisableLastAccessUpdate', 'HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling|PowerThrottlingOff', 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences|DirectXUserGlobalSettings',
    'HKU\S-1-5-20\Software\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Settings|DownloadMode', 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management|PagingFiles', "HKCU\$aprov|Steam", "HKCU\$aprov|Discord", 'HKCU\Control Panel\Mouse|MouseSpeed'
$valores = @($r.itens | ForEach-Object valores) + $soltos | Where-Object { $_ } | Select-Object -Unique; $antes = Fotografia $valores; Write-Host "Fotografia: $($antes.Count) configurações"

# ---------- Otimização ----------
$o = App "-Automatico -SemReparos -Json $json"; $r = [IO.File]::ReadAllText($json) | ConvertFrom-Json; $i = @{}; foreach ($x in $r.itens) { $i[$x.id] = $x }
Write-Host "Otimização em $($o.Segundos) s: $($r.feitos) feitos, $($r.falhas) falhas, $($r.pulados) pulados, ponto de restauração $($r.ponto)"
Write-Host "Mais demorados: ponto de restauração $([math]::Round($r.msPonto / 1000, 1)) s, $(($r.itens | Sort-Object msAplicar -Descending | Select-Object -First 10 | ForEach-Object { "$($_.id) $([math]::Round($_.msAplicar / 1000, 1)) s" }) -join ', ')"
$p = @(Protecao-Mexida); Confirmar "antivírus e firewall intocados $p" (-not $p.Count); Confirmar 'o histórico anotou os serviços' (@(Select-String -Path "$dados\historico\*.json" -Pattern '"SysMain"').Count -gt 0)
foreach ($x in $r.itens | Where-Object fase -ne 'Nada') { Confirmar "aplica $($x.id) ($($x.fase): $($x.nota))" ($x.fase -eq 'Feito' -or ($x.fase -eq 'Pulado' -and $x.id -like 'hz:*')) }
$faltou = @($r.itens | Where-Object { $_.estado -eq 'Pendente' -and $_.fase -eq 'Nada' -and $_.nivel -notin 'Opcional' -and $_.id -notin 'integridade', 'chkdsk', 'componentes' }); Confirmar "nada do Extremo ficou para trás ($($faltou.id -join ', '))" (-not $faltou.Count)
Confirmar 'código de saída certo' ($o.Codigo -eq [int]($r.falhas -gt 0)); Confirmar 'plano próprio ativo' ((Plano) -eq $thausem)
$texto = (& powercfg.exe /qh $thausem) -join "`n"
foreach ($g in 'bc5038f7-23e0-4960-96da-33abaf5935ec=100', '893dee8e-2bef-41e0-89c6-b55d0929964c=100', '0cc5b647-c1df-4637-891a-dec35c318583=100', '36687f9e-e3a5-4dbf-b1dc-15eb381c6863=0', 'be337238-0d82-4146-a960-4f3749d470c7=2', 'ee12f906-d277-404b-b6da-e5fa1a576df5=0', '48e6b7a6-50f5-4782-a5d4-53bb8f07e226=0', 'fc95af4d-40e7-4b6d-835a-56d131dbc80e=0', '0b2d69d7-a2a1-449c-9680-f91c70521c60=0') {
    $id, $quer = $g -split '='; $m = [regex]::Match($texto, "(?s)$id.*?Current AC Power Setting Index:\s*0x([0-9a-f]{8})")
    if ($m.Success) { $veio = [Convert]::ToUInt32($m.Groups[1].Value, 16); Confirmar "plano: $id = $quer (veio $veio)" ($veio -eq $quer) } else { Write-Host "  plano: $id não existe aqui" }
}
Confirmar 'Vanguard continua ligado' ($i[$vanguard].estado -eq 'Ok')
Confirmar 'rede, som, segurança e atualização intactos' (-not @('Dhcp', 'Dnscache', 'NlaSvc', 'nsi', 'Audiosrv', 'AudioEndpointBuilder', 'BFE', 'mpssvc', 'WinDefend', 'RpcSs', 'ProfSvc', 'wuauserv', 'DPS', 'SysMain' | Where-Object { (Ler "HKLM\SYSTEM\CurrentControlSet\Services\$_" 'Start') -eq 4 }).Count)
Confirmar 'preserva a outra opção do DirectX' ((Ler 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' 'DirectXUserGlobalSettings') -eq 'VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;')
Confirmar 'nada muda dentro dos jogos' ([IO.File]::ReadAllText($nosJogos) -eq 'nao mexa')
Confirmar 'temporário velho sumiu' (-not (Test-Path "$temp\velha\grande.bin")); Confirmar 'temporário novo ficou' (Test-Path "$temp\novo-otm.txt"); Confirmar 'não seguiu o atalho de pasta' (Test-Path "$canario\importante.bin")
Confirmar 'apps removidos sumiram' (-not @($r.itens | Where-Object { $_.id -like 'app:*' -and $_.fase -eq 'Feito' } | Where-Object { @(Get-AppxPackage | ForEach-Object Name) -match [regex]::Escape($_.id.Substring(4)) }).Count)
Confirmar 'relatório escrito' ((Get-Item "$dados\relatorios\ultimo.html").Length -gt 3000)
Confirmar 'histórico protegido' (-not @((Get-Acl "$dados\historico").Access | Where-Object { "$($_.IdentityReference)" -match 'Users|Usu' -and "$($_.FileSystemRights)" -match 'Write|Modify|Full' }).Count)

# O próprio Defender, já com as definições de hoje, olha o .exe.
$mp = "$env:ProgramFiles\Windows Defender\MpCmdRun.exe"
if ($i['antivirus'].estado -eq 'Ok' -and (Test-Path $mp)) { $v = & $mp -Scan -ScanType 3 -File $exe -DisableRemediation | Out-String; Confirmar "o Defender não acusa o .exe ($($v.Trim() -replace '\s+', ' '))" ($LASTEXITCODE -eq 0) }

# ---------- De novo: não deve sobrar nada para fazer ----------
[void](App "-Automatico -SemReparos -Json $json"); $r2 = [IO.File]::ReadAllText($json) | ConvertFrom-Json
Confirmar "repetir não acha mais o que mudar ($(@($r2.itens | Where-Object fase -ne 'Nada' | ForEach-Object id) -join ', '))" (-not @($r2.itens | Where-Object { $_.fase -ne 'Nada' -and $_.id -notlike 'hz:*' }).Count)
Write-Host "Medidas sem reiniciar: $($r2.medidas | ConvertTo-Json -Compress)"

# ---------- Desfazer ----------
Escrever 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled' 7   # a "pessoa" mudou depois
$u = App '-Desfazer'; Write-Host $u.Texto.Trim(); Write-Host "Desfeito em $($u.Segundos) s"
Confirmar 'desfazer sem falhas' ($u.Codigo -eq 0 -and $u.Texto -notmatch 'Falhou:')
Confirmar 'mantém o que a pessoa mudou depois' (@([regex]::Matches($u.Texto, 'Mantido:')).Count -eq 1 -and (Ler 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled') -eq 7)
Confirmar 'nada mais para desfazer' ((App '-Desfazer').Texto -match 'nada para desfazer')
$d = @(Diferencas $antes (Fotografia $valores) | Where-Object { $_ -notmatch 'AutoGameModeEnabled' }); Confirmar 'tudo voltou exatamente ao que era' (-not $d.Count); $d | ForEach-Object { Write-Host "    $_" }

Write-Host "`nFalhas: $falhas"; exit [int]($falhas -gt 0)
