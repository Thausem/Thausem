# Roda SÓ em máquina descartável (CI): estraga o Windows de propósito, otimiza, confere, desfaz e confere de novo.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Este teste muda o Windows de propósito. Use apenas no CI.' }
. "$PSScriptRoot\..\app\carregar.ps1"
$script:Avisar = { param($t) Write-Host "    $t" }
$falhas = 0
function Confirmar([string]$Nome, $Ok) { if ($Ok) { Write-Host "ok    $Nome" } else { Write-Host "FALHA $Nome"; $script:falhas++ } }
function Ver([string]$Id) { $script:Resultados | Where-Object Id -eq $Id }
$script:Sid = Get-UsuarioDaTela
$run = 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run'
function Bruto([string]$C, [string]$N, $V, [string]$T = 'DWord') { $k = Open-Chave $C $true; $k.SetValue($N, $V, $T); $k.Dispose() }

# ---------- Estragos ----------
Bruto $run 'Steam' '"C:\Steam\steam.exe" -silent' 'String'
Bruto $run 'Discord' '"C:\Discord\Update.exe"' 'String'
Bruto 'HKLM\Software\Microsoft\Windows\CurrentVersion\Run' 'Riot Vanguard' '"C:\Program Files\Riot Vanguard\vgtray.exe"' 'String'
Bruto 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled' 0
Bruto 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' 'DirectXUserGlobalSettings' 'VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;' 'String'
Bruto 'HKU\S-1-5-20\Software\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Settings' 'DownloadMode' 3
Bruto 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management' 'PagingFiles' ([string[]]@()) 'MultiString'
Bruto 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' 'DisableDeleteNotification' 1
& sc.exe config SysMain start= disabled | Out-Null
& sc.exe config UsoSvc start= disabled | Out-Null
& sc.exe create NahimicService binPath= '"C:\Nahimic\NahimicSvc.exe"' start= auto | Out-Null
Bruto 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl' 'Win32PrioritySeparation' 40
Bruto 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' 'NtfsDisableLastAccessUpdate' ([int]::MinValue + 2)
& powercfg.exe /setactive a1841308-3541-4fab-bc81-f71556f20b4a
& bcdedit.exe /set '{current}' numproc 2 | Out-Null
& bcdedit.exe /set '{current}' useplatformclock yes | Out-Null
Disable-ScheduledTask -TaskPath '\Microsoft\Windows\Defrag\' -TaskName ScheduledDefrag | Out-Null
Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal Disabled
# Temporários: velho some, novo fica, e atalho de pasta nunca é seguido.
$temp = "$env:SystemRoot\Temp"; $canario = 'C:\canario'
New-Item -ItemType Directory "$temp\velha", $canario -Force | Out-Null
foreach ($f in "$temp\velha\grande.bin", "$canario\importante.bin") { $s = [IO.File]::Create($f); $s.SetLength(80MB); $s.Dispose() }
[IO.File]::WriteAllText("$temp\novo-otm.txt", 'fica')
& cmd.exe /c mklink /J "$temp\atalho" $canario | Out-Null
$velho = (Get-Date).AddDays(-40)
foreach ($f in "$temp\velha\grande.bin", "$canario\importante.bin", "$temp\velha", $canario) { $i = Get-Item $f; $i.CreationTime = $velho; $i.LastWriteTime = $velho }

# Steam de mentira, para a pasta de jogos sair do antivírus.
New-Item -ItemType Directory 'C:\SteamTeste\steamapps\common\Jogo' -Force | Out-Null
Bruto 'HKLM\SOFTWARE\WOW6432Node\Valve\Steam' 'InstallPath' 'C:\SteamTeste' 'String'
$nosJogos = 'C:\SteamTeste\steamapps\common\Jogo\video.cfg'; [IO.File]::WriteAllText($nosJogos, 'nao mexa')

function Fotografia {
    [ordered]@{
        plano = [Otimizador.Energia]::PlanoAtivo(); modo = $(try { [Otimizador.Energia]::Modo() } catch { 'n/d' })
        servicos = ($script:ServicosEssenciais | ForEach-Object { "$($_[0])=$(Get-InicioServico $_[0])" }) -join ','
        boot = ((& bcdedit.exe /enum '{current}') -match '^(numproc|useplatformclock)') -replace '\s+', ' ' -join ','
        tarefa = "$((Get-ScheduledTask -TaskPath '\Microsoft\Windows\Defrag\' -TaskName ScheduledDefrag).State)"
        usb = @(Get-UsbComEconomia).Count
        recursos = (@(Get-RecursosVirtuais) | ForEach-Object FeatureName) -join ','
        exclusoes = $(try { @((Get-MpPreference -ErrorAction Stop).ExclusionPath | Sort-Object) -join ',' } catch { 'n/d' })
        servicos2 = (@($script:ServicosDispensaveis | ForEach-Object { $_[0] }) + @($script:ServicosExtremo | ForEach-Object { $_[0] }) + 'NahimicService', 'Spooler', 'WSearch' | ForEach-Object { "$_=$(Get-InicioServico $_)" }) -join ','
        tarefas = (@($script:TarefasDispensaveis | ForEach-Object { Get-ScheduledTask -TaskPath $_[0] -TaskName $_[1] -ErrorAction SilentlyContinue }) | ForEach-Object { "$($_.TaskName)=$($_.State -ne 'Disabled')" }) -join ','
        planos = @((& powercfg.exe /list) -match 'Thausem').Count
        rede = (@(Get-NetAdapter -Physical | Get-NetAdapterAdvancedProperty -ErrorAction SilentlyContinue | Where-Object RegistryKeyword -in ($script:EconomiaPlaca + $script:LatenciaRede)) | ForEach-Object { "$($_.Name)/$($_.RegistryKeyword)=$($_.RegistryValue)" }) -join ','
        defender = $(try { $p = Get-MpPreference -ErrorAction Stop; "$($p.ScanAvgCPULoadFactor)/$($p.EnableLowCpuPriority)" } catch { 'n/d' })
        compressao = $(try { "$((Get-MMAgent).MemoryCompression)" } catch { 'n/d' })
        hibernacao = Test-Path 'C:\hiberfil.sys'
        soltos = ('HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl|Win32PrioritySeparation', 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem|NtfsDisableLastAccessUpdate' | ForEach-Object { $c, $n = $_ -split '\|'; "$n=$(Get-Reg $c $n)" }) -join ','
        tcp = "$((Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal)"
        reg = ($script:Catalogo | Where-Object { $_.Dados -is [hashtable] -and $_.Dados.Valores } | ForEach-Object { $_.Dados.Valores } | ForEach-Object { "$($_[0])\$($_[1])=$(Get-Reg $_[0] $_[1])" }) -join "`n"
        dx = Get-Reg 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' 'DirectXUserGlobalSettings'
        do = Get-Reg 'HKU\S-1-5-20\Software\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Settings' 'DownloadMode'
        pag = @(Get-Reg 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management' 'PagingFiles') -join ','
        inicio = (@(Get-Inicializacao) | ForEach-Object { "$($_.Nome)=$(@(Get-Reg $_.Chave $_.Valor) -join '-')" }) -join ','
    } | ConvertTo-Json
}

# ---------- Análise ----------
Write-Host '::group::Analise'
$t = Measure-Command { Invoke-Analise }
Write-Host '::endgroup::'
Write-Host "Análise em $([math]::Round($t.TotalSeconds)) s. $($script:PC.Windows). $(Get-ResumoPC)"
$script:Resultados | ForEach-Object { Write-Host ("  [{0}/{1}] {2}: {3} {4}" -f $_.Estado, $_.Nivel, $_.Id, $_.Atual, $_.Dica) }
Confirmar 'nenhuma verificação deu erro' (-not @($script:Resultados | Where-Object Estado -eq 'erro').Count)
Confirmar 'ids únicos' (@($script:Resultados | Group-Object Id | Where-Object Count -gt 1).Count -eq 0)
$steam = "inicio:HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run|Steam"
$esperados = 'plano', 'modo', 'boot', 'servicos', 'pagefile', 'trim', 'defrag', 'gamemode', 'janela', 'entrega', 'tcp', 'tempwin', 'appsprop', $steam
if ($script:PC.BitLocker -ne $false) { Write-Host "BitLocker: '$($script:PC.BitLocker)'"; Confirmar 'com BitLocker, inicialização vira aviso' ((Ver 'boot').Estado -eq 'aviso'); $esperados = $esperados | Where-Object { $_ -ne 'boot' } }
foreach ($e in $esperados) { Confirmar "detecta $e" ((Ver $e).Estado -eq 'pendente' -and (Ver $e).Nivel -eq 'auto') }
Confirmar 'medições completas' (@('processos', 'servicos', 'ramUsadaGB', 'cpu', 'interferencia', 'disco' | Where-Object { $null -eq $script:Medidas[$_] }).Count -eq 0)
$script:Comparacao | ForEach-Object { Write-Host "  $($_.Nome): $($_.Texto)" }
foreach ($e in 'planopro', 'throttling', 'mmcss', 'ultimoacesso', 'servinuteis', 'servico:NahimicService', 'telemetria', 'limiterede', 'interface', 'aderencia') { Confirmar "detecta $e como profissional" ((Ver $e).Estado -eq 'pendente' -and (Ver $e).Nivel -eq 'pro') }
Confirmar 'conserta tweak antigo do processador' ((Ver 'quantum').Estado -eq 'pendente')
Confirmar 'modo seguro não inclui profissional' ('planopro' -notin (Get-IdsAutomaticos 'seguro'))
Confirmar 'modo profissional não inclui máximo' ('svchost' -notin (Get-IdsAutomaticos 'profissional'))
Confirmar 'só o Extremo tira proteções' (-not @(Get-IdsAutomaticos 'maximo' | Where-Object { $_ -in 'memint', 'virtual', 'defenderjogos', 'servextremo' }).Count)
Confirmar 'detecta serviços do Extremo' ((Ver 'servextremo').Estado -eq 'pendente' -and (Ver 'servextremo').Nivel -eq 'extremo')
foreach ($e in 'timer', 'fth', 'driverupdate', 'gamebar', 'nomescurtos', 'desligarrapido', 'distracoes') { Confirmar "tweak $e tem resposta ($((Ver $e).Estado): $((Ver $e).Atual))" ((Ver $e).Estado -in 'pendente', 'ok', 'na') }
Confirmar 'Spectre nunca vem marcado' ('spectre' -notin (Get-IdsAutomaticos 'extremo'))
Confirmar 'Discord só sai no Extremo' ((Ver ($steam -replace 'Steam$', 'Discord')).Nivel -eq 'extremo')
Confirmar 'anticheat não é tocado' ((Ver 'inicio:HKLM\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run|Riot Vanguard').Estado -eq 'ok')
$antes = Fotografia

# ---------- Otimização ----------
Write-Host '::group::Otimizacao'
$ids = Get-IdsAutomaticos 'extremo' -SemDemorados
$resumo = Invoke-Otimizacao $ids
Write-Host '::endgroup::'
Write-Host ($resumo | Out-String)
foreach ($i in $ids) { $r = Ver $i; Confirmar "aplica $i ($($r.Fase): $($r.Nota))" ($r.Fase -in 'feito', 'pulado' -and ($r.Fase -eq 'feito' -or $i -like 'hz:*')) }
Write-Host (& powercfg.exe /list | Out-String)
Write-Host 'Antes e depois, sem reiniciar:'; $script:Medidas = Get-Medidas; Get-ComparacaoMedidas | ForEach-Object { Write-Host "  $($_.Nome): $($_.Texto)" }
foreach ($a in $script:AjustesPlano) { try { $v = [Otimizador.Energia]::ValorNaTomada($script:PlanoThausem, $a[0], $a[1]); if ($v -ne $a[2]) { Confirmar "plano: $($a[1]) = $($a[2]) (veio $v)" $false } } catch { Write-Host "  plano: $($a[1]) não existe aqui" } }
Confirmar 'Vanguard continua ligado' ((Ver 'inicio:HKLM\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run|Riot Vanguard').Estado -eq 'ok')
Confirmar 'rede, som e vídeo intactos' (-not @('Dhcp', 'Dnscache', 'NlaSvc', 'nsi', 'Audiosrv', 'AudioEndpointBuilder', 'BFE', 'mpssvc', 'WinDefend', 'RpcSs', 'ProfSvc', 'wuauserv' | Where-Object { (Get-InicioServico $_) -eq 4 }).Count)
Confirmar 'preserva a outra opção do DirectX' ((Get-Reg 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' 'DirectXUserGlobalSettings') -eq 'VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;')
Confirmar 'nada muda dentro dos jogos' ([IO.File]::ReadAllText($nosJogos) -eq 'nao mexa')
Confirmar 'temporário velho sumiu' (-not (Test-Path "$temp\velha\grande.bin"))
Confirmar 'temporário novo ficou' (Test-Path "$temp\novo-otm.txt")
Confirmar 'não seguiu o atalho de pasta' (Test-Path "$canario\importante.bin")
Confirmar 'relatório escrito' ((Get-Item "$($script:PastaDados)\relatorios\ultimo.html").Length -gt 3000)
Confirmar 'histórico protegido' (-not @((Get-Acl "$($script:PastaDados)\historico").Access | Where-Object { "$($_.IdentityReference)" -match 'Users|Usu' -and "$($_.FileSystemRights)" -match 'Write|Modify|Full' }).Count)

# ---------- Desfazer ----------
Bruto 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled' 7   # o "usuário" mudou depois
$s = @(Get-Sessoes -ParaDesfazer); Confirmar 'uma sessão para desfazer' ($s.Count -eq 1)
$u = Undo-Sessao $s[0]
Write-Host "Desfeitos: $($u.Desfeitos). Mantidos: $($u.Mantidos -join ' | '). Falhas: $($u.Falhas -join ' | ')"
Confirmar 'desfazer sem falhas' ($u.Falhas.Count -eq 0)
Confirmar 'mantém o que o usuário mudou depois' ($u.Mantidos.Count -eq 1 -and (Get-Reg 'HKCU\Software\Microsoft\GameBar' 'AutoGameModeEnabled') -eq 7)
Confirmar 'nada mais para desfazer' (@(Get-Sessoes -ParaDesfazer).Count -eq 0)
$depois = Fotografia
# O BITS alterna sozinho entre 2 e 3 conforme há downloads pendentes; o app só mexe nele se estiver em 4.
# O Windows põe o TrustedInstaller em automático enquanto um componente espera o reinício.
$fora = 'AutoGameModeEnabled=\d*|BITS=[23]|TrustedInstaller=[23]'
$x = $antes -replace $fora, ''; $y = $depois -replace $fora, ''
Confirmar 'tudo voltou exatamente ao que era' ($x -ceq $y)
if ($x -cne $y) { Write-Host $x; Write-Host '-----'; Write-Host $y }

Write-Host "`nFalhas: $falhas"
exit [int]($falhas -gt 0)
