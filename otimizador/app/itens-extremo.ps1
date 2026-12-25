# Modo Extremo: deixa o Windows no osso. Também diz quanto cada item do catálogo pesa no FPS.
# Aqui entram trocas de segurança e de recursos. Tudo continua reversível, menos remover apps.

# alto = pode mudar muito; medio = alguns por cento; estavel = menos travadinhas, FPS médio quase igual.
$script:PesoFps = @{
    cpumax = 'alto'; boot = 'alto'; plano = 'alto'; ram = 'alto'; placaamd = 'alto'
    modo = 'medio'; planopro = 'medio'; memint = 'medio'; virtual = 'medio'; hags = 'medio'; gamemode = 'medio'; gravacao = 'medio'; janela = 'medio'; nvidia = 'medio'; driver = 'medio'; pesados = 'medio'
    throttling = 'estavel'; mmcss = 'estavel'; quantum = 'estavel'; msi = 'estavel'; limiterede = 'estavel'; defenderleve = 'estavel'; defenderjogos = 'estavel'
    segundoplano = 'estavel'; edgefundo = 'estavel'; tarefas = 'estavel'; pagefile = 'estavel'; servextremo = 'estavel'; servinuteis = 'estavel'; indexacao = 'estavel'
    timer = 'estavel'; fth = 'estavel'; gamebar = 'estavel'; usbenergia = 'estavel'; latenciarede = 'estavel'; driverupdate = 'estavel'
}
function Get-PesoFps([string]$Id) { if ($Id -like 'hz:*') { 'alto' } else { "$($script:PesoFps[$Id])" } }

# Serviço, início desejado (4 = desligado, 3 = só quando pedirem), o que se perde, condição para entrar
$script:ServicosExtremo = @(
    @('PcaSvc', 4, 'assistente de programas antigos', ''), @('WerSvc', 4, 'relatório de erros', ''), @('DPS', 4, 'solução de problemas', ''), @('WdiServiceHost', 4, 'solução de problemas', ''), @('WdiSystemHost', 4, 'solução de problemas', ''),
    @('diagsvc', 4, 'solução de problemas', ''), @('SSDPSRV', 4, 'achar TVs na rede', ''), @('upnphost', 4, 'achar TVs na rede', ''), @('FDResPub', 4, 'aparecer na rede local', ''), @('fdPHost', 4, 'achar PCs na rede local', ''),
    @('lfsvc', 4, 'localização', ''), @('PhoneSvc', 4, 'telefonia', ''), @('icssvc', 4, 'roteador Wi-Fi do Windows', ''), @('SEMgrSvc', 4, 'pagamento por aproximação', ''), @('WpcMonSvc', 4, 'controle dos pais', ''), @('wisvc', 4, 'Windows Insider', ''),
    @('DusmSvc', 4, 'contagem de dados usados', ''), @('InventorySvc', 4, 'inventário de programas', ''), @('TrkWks', 4, 'rastreio de atalhos em rede', ''),
    @('OneSyncSvc', 4, 'sincronia do Email e Calendário', ''), @('PimIndexMaintenanceSvc', 4, 'busca de contatos', ''), @('UnistoreSvc', 4, 'dados de contatos', ''), @('UserDataSvc', 4, 'dados de contatos', ''), @('MessagingService', 4, 'SMS', ''),
    @('LanmanServer', 4, 'compartilhar pastas deste PC', 'compartilha'), @('stisvc', 3, 'scanner', ''),
    @('WbioSrvc', 4, 'digital e rosto', 'biometria'), @('bthserv', 4, 'Bluetooth', 'bluetooth'), @('BTAGService', 4, 'Bluetooth', 'bluetooth'), @('BthAvctpSvc', 4, 'Bluetooth', 'bluetooth')
)
function Get-ServicosExtremo {
    # Quem usa o recurso fica com ele.
    $usa = @{
        compartilha = @(Get-SmbShare -Special $false -ErrorAction SilentlyContinue).Count -gt 0
        biometria   = @(Get-PnpDevice -Class Biometric -PresentOnly -ErrorAction SilentlyContinue).Count -gt 0
        bluetooth   = @(Get-PnpDevice -Class Bluetooth -PresentOnly -ErrorAction SilentlyContinue).Count -gt 0
    }
    foreach ($s in $script:ServicosExtremo) {
        if ($s[3] -and $usa[$s[3]]) { continue }
        $v = Get-InicioServico $s[0]
        if ($null -ne $v -and $v -lt $s[1]) { [pscustomobject]@{ Nome = $s[0]; Alvo = $s[1]; Texto = $s[2] } }
    }
}

$script:RecursosVirtuais = 'VirtualMachinePlatform', 'HypervisorPlatform', 'Microsoft-Hyper-V-All', 'Microsoft-Hyper-V', 'Containers-DisposableClientVM'
function Get-RecursosVirtuais { foreach ($n in $script:RecursosVirtuais) { Get-WindowsOptionalFeature -Online -FeatureName $n -ErrorAction SilentlyContinue | Where-Object { "$($_.State)" -like 'Enable*' } } }
function Get-UsoDeVirtualizacao {
    if (@(Get-NomesReg 'HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss' -Subchaves).Count) { 'WSL (Linux dentro do Windows)' }
    foreach ($s in @(Get-Service -Name 'com.docker*', 'BstHdDrv*', 'BlueStacks*', 'VBoxSDS', 'VMware*' -ErrorAction SilentlyContinue)) { $s.DisplayName }
}
function Get-Anticheat { foreach ($s in @(Get-Service -Name 'FACEIT*' -ErrorAction SilentlyContinue)) { $s.Name } }

function Get-PastasDeJogos {
    $l = @()
    $steam = Get-Reg 'HKLM\SOFTWARE\WOW6432Node\Valve\Steam' 'InstallPath'
    if ($steam) {
        $l += "$steam\steamapps\common"
        if (Test-Path -LiteralPath "$steam\steamapps\libraryfolders.vdf") {
            foreach ($m in [regex]::Matches([IO.File]::ReadAllText("$steam\steamapps\libraryfolders.vdf"), '"path"\s+"([^"]+)"')) { $l += "$($m.Groups[1].Value -replace '\\\\', '\')\steamapps\common" }
        }
    }
    foreach ($k in 'league_of_legends.live', 'valorant.live') {
        $y = "$env:ProgramData\Riot Games\Metadata\$k\$k.product_settings.yaml"
        if ((Test-Path -LiteralPath $y) -and [IO.File]::ReadAllText($y) -match 'product_install_full_path:\s*"?([^"\r\n]+)') { $l += ($Matches[1] -replace '/', '\').TrimEnd('\') }
    }
    # Só pastas de verdade e nunca a raiz de um disco.
    $l | Where-Object { $_ -match '^[A-Za-z]:\\[^\\]+' -and (Test-Path -LiteralPath $_ -PathType Container) } | Sort-Object -Unique
}

function Get-DadosAmd {
    $g = @($script:PC.Placas | Where-Object { $_.PNPDeviceID -match 'VEN_1002' -and $_.Name -match 'RX' })[0]
    if (-not $g) { return $null }
    $prop = { param($id, $c) (Get-PnpDeviceProperty -InstanceId $id -KeyName $c -ErrorAction SilentlyContinue).Data }
    # A placa tem pontes internas que sempre dizem x16. A conexão com a placa-mãe é a da ponte AMD mais de fora.
    $id = $g.PNPDeviceID; $pontes = 0
    foreach ($n in 1..4) { $pai = & $prop $id 'DEVPKEY_Device_Parent'; if ("$pai" -match 'VEN_1002') { $id = $pai; $pontes++ } else { break } }
    $maior = 0
    try {
        $e = Get-CimInstance Win32_PnPEntity -Filter "DeviceID='$($g.PNPDeviceID -replace '\\', '\\')'" -ErrorAction Stop
        foreach ($m in @(Get-CimAssociatedInstance -InputObject $e -ResultClassName Win32_DeviceMemoryAddress -ErrorAction Stop)) { $t = [double]$m.EndingAddress - [double]$m.StartingAddress + 1; if ($t -gt $maior) { $maior = $t } }
    } catch { Write-Andamento 'Memória da placa de vídeo não informada' }
    [pscustomobject]@{ Nome = $g.Name; Largura = [int](& $prop $id 'DEVPKEY_PciDevice_CurrentLinkWidth'); LarguraMax = [int](& $prop $id 'DEVPKEY_PciDevice_MaxLinkWidth'); JanelaMB = $maior / 1MB; Pontes = $pontes }
}

function Get-CatalogoExtremo {
    $dg = 'HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard'; $hv = "$dg\Scenarios\HypervisorEnforcedCodeIntegrity"
    $faceit = @(Get-Anticheat).Count -gt 0
    New-ItemApp @{ Id = 'memint'; Categoria = 'Processador e núcleo'; Nivel = $(if ($faceit) { 'opcional' } else { 'extremo' }); Reinicia = $true; Nome = 'Virtualização de segurança (VBS) e integridade de memória'
        Porque = 'O Windows 11 roda dentro de uma camada de virtualização que confere cada driver. Tirar essa camada costuma ser o maior ganho de FPS entre as configurações do Windows, principalmente quando o processador é o limite. Em troca, o PC fica mais exposto a vírus que atacam drivers.'
        Dados = @{ Valores = @(@($hv, 'Enabled', 0, 'DWord', 1), @($dg, 'EnableVirtualizationBasedSecurity', 0, 'DWord', 1)); Travas = @(@($hv, 'Locked'), @($dg, 'Locked')) }
        Verificar = {
            param($i)
            $d = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
            if (-not $d -or $d.VirtualizationBasedSecurityStatus -eq 0) { return Res 'ok' 'Desligada' }
            if (-not @($i.Dados.Valores | Where-Object { (Get-Reg $_[0] $_[1]) -ne $_[2] }).Count) { return Res 'ok' 'Desligada a partir do próximo reinício' }
            if (@($i.Dados.Travas | Where-Object { (Get-Reg $_[0] $_[1]) -eq 1 }).Count) { return Res 'na' 'Travada pela BIOS ou pela empresa' }
            Res 'pendente' 'Ligada' $(if (@(Get-Anticheat).Count) { 'Você tem o FACEIT, que exige isto ligado de parte dos jogadores. Só marque se não joga nele; se ele reclamar, use Desfazer.' })
        }
        Aplicar = $script:AplicarReg
    }
    $usos = @(Get-UsoDeVirtualizacao)
    New-ItemApp @{ Id = 'virtual'; Categoria = 'Processador e núcleo'; Nivel = $(if ($usos.Count -or $faceit) { 'opcional' } else { 'extremo' }); Reinicia = $true; Nome = 'Plataforma de máquina virtual'; Dados = @{ Usos = $usos }
        Porque = 'Mantém o hipervisor ligado embaixo do Windows mesmo sem nenhuma máquina virtual. A própria Microsoft sugere desligar para jogos. WSL, Docker e alguns emuladores de Android precisam dela.'
        Verificar = {
            param($i)
            $r = @(Get-RecursosVirtuais)
            if (-not $r.Count) { return Res 'ok' 'Desligada' }
            Res 'pendente' "Ligada: $(($r | ForEach-Object FeatureName) -join ', ')" $(if ($i.Dados.Usos.Count) { "Em uso por: $($i.Dados.Usos -join ', ')." })
        }
        Aplicar = { foreach ($r in @(Get-RecursosVirtuais)) { Set-Recurso $r.FeatureName $false } }
    }
    New-ItemReg 'spectre' 'Processador e núcleo' 'opcional' 'Proteções Spectre e Meltdown' 'É o "mitigations=off" do Linux. Em Ryzen recente o ganho em jogos é quase zero, e alguns anticheats reclamam. Por isso nenhum modo marca.' 'Desligadas' 'Ligadas' @(
        @('HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management', 'FeatureSettingsOverride', 3, 'DWord', 0), @('HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management', 'FeatureSettingsOverrideMask', 3, 'DWord', 0))

    New-ItemApp @{ Id = 'servextremo'; Categoria = 'Serviços e tarefas'; Nivel = 'extremo'; Reinicia = $true; Nome = 'Serviços de recursos que um PC de jogos não usa'
        Porque = 'Deixa só rede, som, vídeo, segurança, atualização e jogos. Bluetooth, digital e compartilhamento só saem se este PC não os tiver.'
        Verificar = { $l = @(Get-ServicosExtremo); if ($l.Count) { Res 'pendente' "$(Format-Conta $l.Count 'serviço' 'serviços'). Você perde: $(($l | ForEach-Object Texto | Select-Object -Unique) -join ', ')" } else { Res 'ok' 'Já desligados' } }
        Aplicar = {
            $erros = @()
            foreach ($s in @(Get-ServicosExtremo)) { try { Set-InicioServico $s.Nome $s.Alvo } catch { $erros += $s.Nome } }
            if ($erros.Count) { throw "O Windows não deixou mudar: $($erros -join ', ')" }
        }
    }
    New-ItemApp @{ Id = 'defenderjogos'; Categoria = 'Serviços e tarefas'; Nivel = 'extremo'; Nome = 'Antivírus fora das pastas de jogos'
        Porque = 'O Defender confere cada arquivo que o jogo abre, o que atrasa carregamentos e causa engasgos. Ele continua ligado no resto do PC. Em troca, um vírus dentro dessas pastas passaria batido: não ponha mods ou cheats de origem duvidosa nelas.'
        Verificar = {
            $s = Get-MpComputerStatus -ErrorAction SilentlyContinue
            if (-not $s -or -not $s.AntivirusEnabled) { return Res 'na' 'O Defender não é o antivírus em uso' }
            $p = @(Get-PastasDeJogos); if (-not $p.Count) { return Res 'na' 'Nenhuma pasta da Steam ou da Riot encontrada' }
            $tem = @((Get-MpPreference -ErrorAction Stop).ExclusionPath); $f = @($p | Where-Object { $_ -notin $tem })
            if ($f.Count) { Res 'pendente' "Conferindo: $($f -join ', ')" } else { Res 'ok' 'Já fora' }
        }
        Aplicar = { $tem = @((Get-MpPreference -ErrorAction Stop).ExclusionPath); foreach ($p in @(Get-PastasDeJogos)) { if ($p -notin $tem) { Add-ExclusaoDefender $p } } }
    }
    New-ItemReg 'extras' 'Serviços e tarefas' 'extremo' 'Copilot e sincronização com a nuvem' 'Tira o Copilot da barra e para de enviar preferências e área de transferência para a nuvem.' 'Desligados' 'Ligados' @(
        @('HKCU\Software\Policies\Microsoft\Windows\WindowsCopilot', 'TurnOffWindowsCopilot', 1, 'DWord', 0),
        @('HKLM\SOFTWARE\Policies\Microsoft\Windows\SettingSync', 'DisableSettingSync', 2, 'DWord', 0), @('HKLM\SOFTWARE\Policies\Microsoft\Windows\SettingSync', 'DisableSettingSyncUserOverride', 1, 'DWord', 0), @('HKLM\SOFTWARE\Policies\Microsoft\Windows\System', 'AllowCrossDeviceClipboard', 0, 'DWord', 1))

    New-ItemApp @{ Id = 'placaamd'; Categoria = 'Jogos e tela'; Nome = 'Placa AMD: Smart Access Memory e conexão'
        Porque = 'Com o Smart Access Memory o processador enxerga toda a memória da placa de uma vez. Só liga na BIOS, e em vários jogos rende mais que qualquer ajuste do Windows.'
        Verificar = {
            $a = Get-DadosAmd
            if (-not $a) { return Res 'na' 'Sem placa Radeon RX' }
            $p = @(); $d = @()
            if ($a.Pontes -and $a.Largura -gt 0 -and $a.LarguraMax -gt $a.Largura) { $p += "conexão x$($a.Largura) de x$($a.LarguraMax)"; $d += 'Confira se a placa está no primeiro slot (o mais perto do processador) e bem encaixada.' }
            if ($a.JanelaMB -gt 0 -and $a.JanelaMB -le 256 -and $a.Nome -match 'RX (5[3-9]|6|7|9)\d\d') { $p += 'Smart Access Memory desligado'; $d += 'Na BIOS, ligue "Above 4G Decoding" e "Re-Size BAR Support" (e deixe o CSM desligado). Depois confira no AMD Software, em Desempenho > Ajuste.' }
            $ok = "$($a.Nome)$(if ($a.Pontes -and $a.Largura) { ", x$($a.Largura)" })$(if ($a.JanelaMB -gt 256) { ', Smart Access Memory ligado' })"
            if ($p.Count) { Res 'aviso' "$($a.Nome): $($p -join '; ')" ($d -join ' ') } elseif ($a.JanelaMB -gt 0) { Res 'ok' $ok } else { Res 'aviso' "$ok. O Windows não informou o Smart Access Memory" 'Confira no AMD Software, em Desempenho > Ajuste. Se estiver indisponível, ligue "Above 4G Decoding" e "Re-Size BAR Support" na BIOS.' }
        }
    }
}
