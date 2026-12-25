# Ajustes de nível profissional. Mesmo contrato de itens.ps1: tudo passa por Set-* e pode ser desfeito
# (menos remover apps de fábrica, que voltam pela Microsoft Store).

function New-ItemReg([string]$Id, [string]$Categoria, [string]$Nivel, [string]$Nome, [string]$Porque, [string]$Bom, [string]$Ruim, $Valores, [bool]$Reinicia = $true) {
    New-ItemApp @{ Id = $Id; Categoria = $Categoria; Nivel = $Nivel; Nome = $Nome; Porque = $Porque; Reinicia = $Reinicia
        Dados = @{ Bom = $Bom; Ruim = $Ruim; Valores = $Valores }; Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg }
}

$script:AjustesPlano = @(
    @($script:SubCpu, $script:CpuMax, 100),
    @($script:SubCpu, '893dee8e-2bef-41e0-89c6-b55d0929964c', 100),   # velocidade mínima
    @($script:SubCpu, '0cc5b647-c1df-4637-891a-dec35c318583', 100),   # núcleos sempre acordados
    @($script:SubCpu, '0cc5b647-c1df-4637-891a-dec35c318584', 100),   # idem, segundo tipo de núcleo
    @($script:SubCpu, '36687f9e-e3a5-4dbf-b1dc-15eb381c6863', 0),     # preferência: desempenho
    @($script:SubCpu, '36687f9e-e3a5-4dbf-b1dc-15eb381c6864', 0),
    @($script:SubCpu, 'be337238-0d82-4146-a960-4f3749d470c7', 2),     # turbo agressivo
    @('501a4d13-42af-4429-9fd1-a8218c268e20', 'ee12f906-d277-404b-b6da-e5fa1a576df5', 0),   # PCI Express sem economia
    @('2a737441-1930-4402-8d77-b2bebba308a3', '48e6b7a6-50f5-4782-a5d4-53bb8f07e226', 0),   # USB sem suspensão
    @('19cbb8fa-5279-450e-9fac-8a3d5fedd0c1', '12bbebe6-58d6-4636-95bb-3217ef867c1a', 0),   # Wi-Fi no máximo
    @('0012ee47-9041-4b5d-9b77-535fba8b1442', '6738e2c4-e8a5-4a42-b16a-e040e769756e', 0)    # disco não dorme
)

# Serviço, início desejado (4 = desligado, 3 = só quando precisar), o que é
$script:ServicosDispensaveis = @(
    @('DiagTrack', 4, 'telemetria'), @('dmwappushservice', 4, 'telemetria'), @('MapsBroker', 4, 'mapas offline'), @('RetailDemo', 4, 'modo de loja'),
    @('RemoteRegistry', 4, 'registro remoto'), @('WMPNetworkSvc', 4, 'compartilhamento do Media Player'), @('Fax', 4, 'fax'), @('WalletService', 4, 'carteira'),
    @('TrkWks', 3, 'rastreio de atalhos em rede'), @('InventorySvc', 3, 'inventário de programas')
)
$script:TarefasDispensaveis = @(
    @('\Microsoft\Windows\Application Experience\', 'Microsoft Compatibility Appraiser*'), @('\Microsoft\Windows\Application Experience\', 'ProgramDataUpdater'),
    @('\Microsoft\Windows\Application Experience\', 'MareBackup'), @('\Microsoft\Windows\Autochk\', 'Proxy'),
    @('\Microsoft\Windows\Customer Experience Improvement Program\', '*'), @('\Microsoft\Windows\DiskDiagnostic\', 'Microsoft-Windows-DiskDiagnosticDataCollector'),
    @('\Microsoft\Windows\Feedback\Siuf\', '*'), @('\Microsoft\Windows\Windows Error Reporting\', 'QueueReporting'), @('\Microsoft\Windows\Maps\', '*'),
    @('\', 'NvTmRep*'), @('\', 'NvTmMon*'), @('\Microsoft\Office\', 'OfficeTelemetry*')
)
function Get-TarefasDispensaveis {
    foreach ($t in $script:TarefasDispensaveis) { Get-ScheduledTask -TaskPath $t[0] -TaskName $t[1] -ErrorAction SilentlyContinue | Where-Object State -ne 'Disabled' }
}

# Serviços de terceiros
$script:ServicoIntocavel = 'NVDisplay|NvContainer|AMD External|AMDRyzen|amdfendr|Intel|igfx|igcc|Realtek|RtkAudio|Synaptics|SynTP|ETD|Elan|Dolby|Waves|DTS|Bluetooth|Fingerprint|Goodix|vgc|vgk|Vanguard|FACEIT|EasyAntiCheat|BEService|BattlEye|Defender|Kaspersky|Avast|AVG|Bitdefender|\bESET\b|ekrn|Norton|McAfee|Malwarebytes|MBAM|Sophos|CrowdStrike|Sentinel|VPN|WireGuard|Tailscale|ZeroTier|docker|Hyper-V|VMware|VBox|SQL|postgres|Backup|Veeam|Acronis|Citrix|Topaz|Warsaw|GAS Tecnologia'
$script:ServicoVilao = 'Nahimic|Killer|RzKLService|Razer Game Scanner|GameManagerService|AdobeARM|AGSService|AGMService|AdobeUpdate|gupdate|GoogleUpdater|edgeupdate|MozillaMaintenance|Bonjour|Apple Mobile Device|iPod|AsusUpdateCheck|WebAdvisor|Wondershare|IObit|AdvancedSystemCare|Driver Booster|CCleaner|CyberLink|HPAppHelperCap|HPDiagsCap|HpTouchpointAnalytics|DellTechHub|SupportAssist|DDVDataCollector|Overwolf Updater|Wallpaper Engine'
function Get-ServicosDeTerceiros {
    foreach ($s in @(Get-CimInstance Win32_Service -Filter "StartMode='Auto'")) {
        $exe = if ("$($s.PathName)" -match '^\s*"([^"]+)"') { $Matches[1] } elseif ("$($s.PathName)" -match '^\s*(.+?\.exe)') { $Matches[1] } else { continue }
        $empresa = ''; try { $empresa = [string][Diagnostics.FileVersionInfo]::GetVersionInfo($exe).CompanyName } catch { $empresa = '' }
        $texto = "$($s.Name) $($s.DisplayName) $empresa $exe"
        $vilao = $texto -match $script:ServicoVilao
        if (-not $vilao -and ($exe -like "$env:SystemRoot\*" -or $empresa -match '^Microsoft' -or $texto -match $script:ServicoIntocavel)) { continue }
        [pscustomobject]@{ Nome = $s.Name; Titulo = $s.DisplayName; Empresa = $empresa; Vilao = $vilao }
    }
}

# Apps de fábrica: @(nome do pacote, nome, nível)
$script:AppsDeFabrica = @(
    # O Windows 11 protege a política que desliga os Widgets; remover o app é o caminho suportado.
    @('MicrosoftWindows.Client.WebExperience', 'Widgets (notícias e clima na barra de tarefas)', 'pro'),
    @('Microsoft.BingNews', 'Notícias', 'pro'), @('Microsoft.GetHelp', 'Obter Ajuda', 'pro'), @('Microsoft.Getstarted', 'Dicas', 'pro'), @('Microsoft.WindowsFeedbackHub', 'Hub de Comentários', 'pro'),
    @('Microsoft.WindowsMaps', 'Mapas', 'pro'), @('Microsoft.People', 'Pessoas', 'pro'), @('Microsoft.MixedReality.Portal', 'Realidade Misturada', 'pro'), @('Microsoft.Microsoft3DViewer', 'Visualizador 3D', 'pro'),
    @('Microsoft.SkypeApp', 'Skype', 'pro'), @('Microsoft.PowerAutomateDesktop', 'Power Automate', 'pro'), @('Microsoft.Windows.DevHome', 'Dev Home', 'pro'), @('Microsoft.MicrosoftOfficeHub', 'Propaganda do Microsoft 365', 'pro'),
    @('Microsoft.549981C3F5F10', 'Cortana', 'pro'), @('*LinkedIn*', 'LinkedIn', 'pro'), @('king.com.*', 'Candy Crush e afins', 'pro'), @('*Facebook*', 'Facebook', 'pro'), @('*TikTok*', 'TikTok', 'pro'), @('*Disney*', 'Disney+', 'pro'),
    @('Clipchamp.Clipchamp', 'Clipchamp', 'opcional'), @('Microsoft.OutlookForWindows', 'Outlook (novo)', 'opcional'), @('MSTeams', 'Teams', 'opcional'), @('Microsoft.Todos', 'To Do', 'opcional'),
    @('Microsoft.MicrosoftSolitaireCollection', 'Paciência', 'opcional'), @('Microsoft.BingWeather', 'Clima', 'opcional'), @('Microsoft.Copilot', 'Copilot', 'opcional'), @('MicrosoftCorporationII.QuickAssist', 'Assistência Rápida', 'opcional'),
    @('Microsoft.YourPhone', 'Vincular ao Celular', 'opcional'), @('*Instagram*', 'Instagram', 'opcional'), @('*AmazonPrimeVideo*', 'Prime Video', 'opcional')
)

function Get-JogosInstalados {
    $steam = Get-Reg 'HKLM\SOFTWARE\WOW6432Node\Valve\Steam' 'InstallPath'
    if ($steam -and (Test-Path -LiteralPath "$steam\steamapps\libraryfolders.vdf")) {
        foreach ($m in [regex]::Matches([IO.File]::ReadAllText("$steam\steamapps\libraryfolders.vdf"), '"path"\s+"([^"]+)"')) {
            "$($m.Groups[1].Value -replace '\\\\', '\')\steamapps\common\Counter-Strike Global Offensive\game\bin\win64\cs2.exe"
        }
    }
    foreach ($k in @('league_of_legends.live', 'Game\League of Legends.exe'), @('valorant.live', 'ShooterGame\Binaries\Win64\VALORANT-Win64-Shipping.exe')) {
        $y = "$env:ProgramData\Riot Games\Metadata\$($k[0])\$($k[0]).product_settings.yaml"
        if ((Test-Path -LiteralPath $y) -and [IO.File]::ReadAllText($y) -match 'product_install_full_path:\s*"?([^"\r\n]+)') { "$($Matches[1] -replace '/', '\')\$($k[1])" }
    }
}

$script:EconomiaPlaca = '*EEE', 'EEELinkAdvertisement', 'AdvancedEEE', 'EnableGreenEthernet', 'GreenEthernet', 'GigaLite', 'PowerSavingMode', 'EnablePowerManagement', 'ULPMode', 'ReduceSpeedOnPowerDown', 'AutoPowerSaveModeEnabled', 'EnableConnectedPowerGating', 'EnableDynamicPowerGating', 'EnableSavePowerNow', '*SelectiveSuspend'
function Get-EconomiaPlaca {
    foreach ($a in @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and $_.PhysicalMediaType -eq '802.3' })) {
        foreach ($p in @(Get-NetAdapterAdvancedProperty -Name $a.Name -ErrorAction SilentlyContinue)) {
            $v = "$(@($p.RegistryValue)[0])"
            if ($p.RegistryKeyword -in $script:EconomiaPlaca -and $v -and $v -ne '0' -and (-not $p.ValidRegistryValues -or '0' -in @($p.ValidRegistryValues))) {
                [pscustomobject]@{ Placa = $a.Name; Chave = $p.RegistryKeyword; Nome = $p.DisplayName; Valor = $v }
            }
        }
    }
}

function Get-CatalogoPro {
    $mesa = if ($script:PC.Portatil) { 'opcional' } else { 'pro' }   # em notebook, custa bateria e calor
    $av = 'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
    $mm = 'HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile'

    # =============== PROCESSADOR E NÚCLEO DO WINDOWS ===============
    New-ItemApp @{ Id = 'planopro'; Categoria = 'Processador e núcleo'; Nivel = $mesa; Nome = 'Plano de energia "Thausem Desempenho"'
        Porque = 'Plano próprio: núcleos sempre acordados, turbo agressivo, e PCI Express, USB, Wi-Fi e disco sem economia. Vale só na tomada. Gasta um pouco mais de luz e esquenta mais.'
        Verificar = {
            if ($script:PC.X3DDuplo) { return Res 'na' 'Seu Ryzen X3D de dois blocos rende mais no Equilibrado, que põe os jogos no bloco certo' }
            if ([Otimizador.Energia]::PlanoAtivo() -eq $script:PlanoThausem) { Res 'ok' 'Ativo' } else { Res 'pendente' 'Usando um plano genérico do Windows' }
        }
        Aplicar = { New-PlanoThausem $script:AjustesPlano }
    }
    New-ItemReg 'throttling' 'Processador e núcleo' $mesa 'Limitação de energia por programa' 'O Windows segura a velocidade de programas que considera "de fundo", e às vezes erra o alvo (gravadores, Discord, servidores de jogo).' 'Desligada' 'Ligada' @(, @('HKLM\SYSTEM\CurrentControlSet\Control\Power\PowerThrottling', 'PowerThrottlingOff', 1, 'DWord', 0))
    New-ItemReg 'mmcss' 'Processador e núcleo' 'pro' 'Prioridade de jogos e áudio' 'Reserva 10% do processador para tarefas de fundo em vez de 20% e sobe a prioridade de jogos que usam o agendador multimídia. Efeito pequeno.' 'Jogos na frente' 'Padrão do Windows' @(
        @($mm, 'SystemResponsiveness', 10, 'DWord', 20), @("$mm\Tasks\Games", 'GPU Priority', 8, 'DWord', 2), @("$mm\Tasks\Games", 'Priority', 6, 'DWord', 2),
        @("$mm\Tasks\Games", 'Scheduling Category', 'High', 'String', 'Medium'), @("$mm\Tasks\Games", 'SFIO Priority', 'High', 'String', 'Normal'))
    New-ItemApp @{ Id = 'quantum'; Categoria = 'Processador e núcleo'; Nivel = 'auto'; Nome = 'Divisão do processador entre programas'
        Porque = 'Valores estranhos aqui vêm de "tweaks" antigos. O padrão do Windows já favorece a janela que você está usando.'
        Dados = @{ C = 'HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl' }
        Verificar = { param($i) $v = Get-Reg $i.Dados.C 'Win32PrioritySeparation'; if ($null -eq $v -or $v -in 2, 38) { Res 'ok' 'Favorece a janela em uso' } else { Res 'pendente' "Alterada (valor $v)" } }
        Aplicar = { param($i) Set-Reg $i.Dados.C 'Win32PrioritySeparation' 2 }
    }
    New-ItemApp @{ Id = 'memint'; Categoria = 'Processador e núcleo'; Nivel = 'opcional'; Reinicia = $true; Nome = 'Integridade de memória'
        Porque = 'Desligar é sugestão da própria Microsoft para jogos; em testes o ganho fica perto de 3%. Em troca, o PC fica mais exposto a vírus que atacam drivers. O FACEIT pode exigir ligada.'
        Dados = @{ C = 'HKLM\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity' }
        Verificar = {
            param($i)
            $dg = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
            if (-not ($dg -and 2 -in @($dg.SecurityServicesRunning)) -or (Get-Reg $i.Dados.C 'Enabled') -eq 0) { return Res 'ok' 'Desligada' }
            if ((Get-Reg $i.Dados.C 'Locked') -eq 1) { return Res 'na' 'Travada pela BIOS ou pela empresa' }
            $ac = @(Get-Service -Name 'FACEIT*', 'vgc' -ErrorAction SilentlyContinue)
            Res 'pendente' 'Ligada' $(if ($ac.Count) { 'Encontrei o FACEIT ou o Vanguard neste PC. Se o jogo reclamar, use Desfazer.' })
        }
        Aplicar = { param($i) Set-Reg $i.Dados.C 'Enabled' 0 }
    }

    # =============== MEMÓRIA E DISCO ===============
    New-ItemReg 'svchost' 'Memória e disco' 'maximo' 'Agrupar os serviços do Windows' 'Junta os serviços em menos processos e economiza memória. Se um travar, derruba os vizinhos junto.' 'Agrupados' 'Um processo para cada serviço' @(, @('HKLM\SYSTEM\CurrentControlSet\Control', 'SvcHostSplitThresholdInKB', $script:PC.RamKB, 'DWord', 3670016))
    New-ItemApp @{ Id = 'compressao'; Categoria = 'Memória e disco'; Nivel = 'maximo'; Reinicia = $true; Nome = 'Compressão de memória'
        Porque = 'Com 32 GB ou mais, comprimir memória só gasta processador. Com menos que isso ela ajuda, e o app não mexe.'
        Verificar = {
            if ($script:PC.Ram -lt 31) { return Res 'na' "Com $($script:PC.Ram) GB ela ajuda; mantida" }
            try { $l = (Get-MMAgent -ErrorAction Stop).MemoryCompression } catch { return Res 'na' 'Não informada' }
            if ($l) { Res 'pendente' 'Ligada' } else { Res 'ok' 'Desligada' }
        }
        Aplicar = { Set-CompressaoMemoria $false }
    }
    New-ItemApp @{ Id = 'ultimoacesso'; Categoria = 'Memória e disco'; Nivel = 'pro'; Reinicia = $true; Nome = 'Anotar a data de cada leitura de arquivo'
        Porque = 'O Windows grava no disco toda vez que um arquivo é lido, só para guardar a data. Desligar evita essas gravações.'
        Dados = @{ C = 'HKLM\SYSTEM\CurrentControlSet\Control\FileSystem' }
        Verificar = { param($i) $v = Get-Reg $i.Dados.C 'NtfsDisableLastAccessUpdate'; if ($null -ne $v -and ($v -band 1)) { Res 'ok' 'Desligado' } else { Res 'pendente' 'Ligado' } }
        Aplicar = { param($i) Set-Reg $i.Dados.C 'NtfsDisableLastAccessUpdate' ([int]::MinValue + 1) }   # 0x80000001: desligado pelo usuário
    }
    New-ItemApp @{ Id = 'hibernar'; Categoria = 'Memória e disco'; Nivel = $mesa; Nome = 'Hibernação'
        Porque = 'Reserva vários GB do disco para guardar a memória. Num PC de mesa quase ninguém usa. "Suspender" continua funcionando.'
        Verificar = {
            $h = Get-Reg 'HKLM\SYSTEM\CurrentControlSet\Control\Power' 'HibernateEnabled'
            $t = 0; $f = Get-Item -LiteralPath "$env:SystemDrive\hiberfil.sys" -Force -ErrorAction SilentlyContinue; if ($f) { $t = $f.Length }
            if ($h -eq 0 -or ($null -eq $h -and -not $f)) { return Res 'ok' 'Desligada' }
            Res 'pendente' "Ligada, ocupando $(Format-Tamanho $t)"
        }
        Aplicar = { Set-Hibernacao $false }
    }

    # =============== SERVIÇOS E TAREFAS ===============
    New-ItemApp @{ Id = 'servinuteis'; Categoria = 'Serviços e tarefas'; Nivel = 'pro'; Reinicia = $true; Nome = 'Serviços do Windows que quase ninguém usa'
        Porque = 'Telemetria, mapas offline, fax, modo de loja. Só entram serviços que não fazem falta para jogos, rede, som ou atualização.'
        Verificar = {
            $l = @($script:ServicosDispensaveis | Where-Object { $v = Get-InicioServico $_[0]; $null -ne $v -and $v -lt $_[1] })
            if ($l.Count) { Res 'pendente' "Para desligar: $(($l | ForEach-Object { "$($_[2]) ($($_[0]))" }) -join ', ')" } else { Res 'ok' 'Já desligados' }
        }
        Aplicar = {
            $erros = @()
            foreach ($s in $script:ServicosDispensaveis) {
                $v = Get-InicioServico $s[0]
                if ($null -ne $v -and $v -lt $s[1]) { try { Set-InicioServico $s[0] $s[1] } catch { $erros += $s[0] } }
            }
            if ($erros.Count) { throw "O Windows não deixou mudar: $($erros -join ', ')" }
        }
    }
    foreach ($s in @(Get-ServicosDeTerceiros)) {
        New-ItemApp @{ Id = "servico:$($s.Nome)"; Categoria = 'Serviços e tarefas'; Nivel = $(if ($s.Vilao) { 'pro' } else { 'opcional' }); Reinicia = $true
            Nome = "Serviço sempre ligado: $($s.Titulo)"; Dados = @{ N = $s.Nome; E = $s.Empresa }
            Porque = $(if ($s.Vilao) { 'Conhecido por pesar sem necessidade. Passa a ligar só quando algum programa pedir.' } else { 'De um programa que você instalou. Se não usa sempre, marque para ligar só quando ele pedir.' })
            Verificar = { param($i) if ((Get-InicioServico $i.Dados.N) -eq 2) { Res 'pendente' "Liga junto com o PC. Fabricante: $(if ($i.Dados.E) { $i.Dados.E } else { 'não informado' })" } else { Res 'ok' 'Liga só quando precisa' } }
            Aplicar = { param($i) Set-InicioServico $i.Dados.N 3 }
        }
    }
    New-ItemApp @{ Id = 'tarefas'; Categoria = 'Serviços e tarefas'; Nivel = 'pro'; Nome = 'Tarefas agendadas de telemetria'
        Porque = 'Coletas de uso do Windows, da NVIDIA e do Office que acordam disco e processador em horas aleatórias. O "Compatibility Appraiser" é o mais pesado.'
        Verificar = { $t = @(Get-TarefasDispensaveis); if ($t.Count) { Res 'pendente' "$(Format-Conta $t.Count 'ativa' 'ativas'): $(($t | ForEach-Object TaskName) -join ', ')" } else { Res 'ok' 'Nenhuma ativa' } }
        Aplicar = {
            $erros = @()
            foreach ($t in @(Get-TarefasDispensaveis)) { try { Set-Tarefa $t.TaskPath $t.TaskName $false } catch { $erros += $t.TaskName } }
            if ($erros.Count) { throw "O Windows não deixou desligar: $($erros -join ', ')" }
        }
    }
    New-ItemApp @{ Id = 'defenderleve'; Categoria = 'Serviços e tarefas'; Nivel = 'pro'; Nome = 'Verificações do antivírus mais leves'
        Porque = 'A proteção continua ligada. Só as verificações agendadas passam a usar no máximo 20% do processador, em prioridade baixa.'
        Verificar = {
            $s = Get-MpComputerStatus -ErrorAction SilentlyContinue; $p = Get-MpPreference -ErrorAction SilentlyContinue
            if (-not $s -or -not $s.AntivirusEnabled -or -not $p) { return Res 'na' 'O Defender não é o antivírus em uso' }
            if ($p.ScanAvgCPULoadFactor -gt 0 -and $p.ScanAvgCPULoadFactor -le 20 -and $p.EnableLowCpuPriority) { Res 'ok' "Até $($p.ScanAvgCPULoadFactor)% do processador" } else { Res 'pendente' "$(if ($p.ScanAvgCPULoadFactor) { "Até $($p.ScanAvgCPULoadFactor)% do processador" } else { 'Sem limite de processador' })$(if (-not $p.EnableLowCpuPriority) { ', em prioridade normal' })" }
        }
        Aplicar = {
            $p = Get-MpPreference -ErrorAction Stop
            if ($p.ScanAvgCPULoadFactor -eq 0 -or $p.ScanAvgCPULoadFactor -gt 20) { Set-Defender 'ScanAvgCPULoadFactor' 20 }   # 0 = sem limite
            if (-not $p.EnableLowCpuPriority) { Set-Defender 'EnableLowCpuPriority' $true }
        }
    }
    New-ItemApp @{ Id = 'impressora'; Categoria = 'Serviços e tarefas'; Nivel = 'maximo'; Reinicia = $true; Nome = 'Serviço de impressão'
        Porque = 'Sem impressora, não faz falta. Desligado, "Imprimir em PDF" também para.'
        Verificar = {
            if ((Get-InicioServico 'Spooler') -eq 4) { return Res 'ok' 'Desligado' }
            $p = @(Get-Printer -ErrorAction SilentlyContinue | Where-Object { "$($_.Name) $($_.DriverName)" -notmatch 'PDF|XPS|OneNote|Fax|Remote Desktop' })
            if ($p.Count) { Res 'na' "Você tem impressora: $($p[0].Name)" } else { Res 'pendente' 'Ligado, sem nenhuma impressora' }
        }
        Aplicar = { Set-InicioServico 'Spooler' 4 }
    }
    New-ItemApp @{ Id = 'indexacao'; Categoria = 'Serviços e tarefas'; Nivel = 'maximo'; Reinicia = $true; Nome = 'Indexação de arquivos'
        Porque = 'Lê seus arquivos em segundo plano para a busca ser rápida. Desligada, a busca no Iniciar e nas pastas fica bem mais lenta.'
        Verificar = { switch (Get-InicioServico 'WSearch') { $null { Res 'na' 'Não instalada' } 4 { Res 'ok' 'Desligada' } default { Res 'pendente' 'Ligada' } } }
        Aplicar = { Set-InicioServico 'WSearch' 4 }
    }
    New-ItemReg 'segundoplano' 'Serviços e tarefas' 'maximo' 'Apps da Loja em segundo plano' 'Nenhum app da Loja roda sem estar aberto. WhatsApp, Mail e parecidos deixam de avisar quando fechados.' 'Bloqueados' 'Permitidos' @(, @('HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy', 'LetAppsRunInBackground', 2, 'DWord', 0))
    New-ItemReg 'telemetria' 'Serviços e tarefas' 'pro' 'Coleta de dados de uso' 'Deixa só o mínimo que o Windows exige e para de guardar histórico de atividades e de pedir opinião. (As Configurações passam a mostrar "gerenciado pela organização".)' 'No mínimo' 'Acima do mínimo' @(
        @('HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection', 'AllowTelemetry', $(if ((Get-Reg 'HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection' 'AllowTelemetry') -eq 0) { 0 } else { 1 }), 'DWord', 3), @('HKLM\SOFTWARE\Policies\Microsoft\Windows\System', 'EnableActivityFeed', 0, 'DWord', 1),
        @('HKLM\SOFTWARE\Policies\Microsoft\Windows\System', 'PublishUserActivities', 0, 'DWord', 1), @('HKCU\Software\Microsoft\Siuf\Rules', 'NumberOfSIUFInPeriod', 0, 'DWord', 1),
        @('HKCU\Software\Microsoft\Windows\CurrentVersion\Privacy', 'TailoredExperiencesWithDiagnosticDataEnabled', 0, 'DWord', 1))
    New-ItemReg 'recall' 'Serviços e tarefas' 'pro' 'Recall e análise de tela por IA' 'Em PCs Copilot+, o Windows fotografa a tela e analisa as imagens. Nos outros isto não muda nada.' 'Bloqueados' 'Permitidos' @(
        @('HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsAI', 'DisableAIDataAnalysis', 1, 'DWord', 0), @('HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsAI', 'AllowRecallEnablement', 0, 'DWord', 1))

    # =============== PLACA DE VÍDEO ===============
    New-ItemApp @{ Id = 'msi'; Categoria = 'Jogos e tela'; Nivel = 'pro'; Reinicia = $true; Nome = 'Interrupções da placa de vídeo'
        Porque = 'No modo antigo a placa divide a linha de aviso com outras peças e gera atrasos. O modo MSI dá uma linha só para ela.'
        Verificar = {
            $g = @($script:PC.Placas | Where-Object { $_.PNPDeviceID -match 'VEN_(10DE|1002)' })
            if (-not $g.Count) { return Res 'na' 'Sem placa NVIDIA ou AMD' }
            $r = @($g | Where-Object { (Get-Reg "HKLM\SYSTEM\CurrentControlSet\Enum\$($_.PNPDeviceID)\Device Parameters\Interrupt Management\MessageSignaledInterruptProperties" 'MSISupported') -eq 0 })
            if ($r.Count) { Res 'pendente' "Modo antigo em $($r[0].Name)" } else { Res 'ok' 'Modo MSI, ou decidido pelo driver' }
        }
        Aplicar = {
            foreach ($g in @($script:PC.Placas | Where-Object { $_.PNPDeviceID -match 'VEN_(10DE|1002)' })) {
                $c = "HKLM\SYSTEM\CurrentControlSet\Enum\$($g.PNPDeviceID)\Device Parameters\Interrupt Management\MessageSignaledInterruptProperties"
                if ((Get-Reg $c 'MSISupported') -eq 0) { Set-Reg $c 'MSISupported' 1 }
            }
        }
    }
    $jogos = @(Get-JogosInstalados | Where-Object { Test-Path -LiteralPath $_ })
    if (@($script:PC.Placas).Count -ge 2 -and $jogos.Count) {
        New-ItemReg 'gpujogos' 'Jogos e tela' 'pro' 'Jogos na placa de vídeo mais forte' "Este PC tem mais de uma placa de vídeo. Garante a mais forte em: $(($jogos | ForEach-Object { [IO.Path]::GetFileNameWithoutExtension($_) }) -join ', ')." 'Garantido' 'O Windows escolhe' @(
            $jogos | ForEach-Object { , @('HKCU\Software\Microsoft\DirectX\UserGpuPreferences', $_, 'GpuPreference=2;', 'String', '') }) $false
    }
    New-ItemReg 'mpo' 'Jogos e tela' 'opcional' 'Sobreposição de planos (MPO)' 'Só marque se a tela pisca ou o vídeo engasga ao lado do jogo, comum com dois monitores de Hz diferentes. Sem o problema, deixe como está.' 'Desligada' 'Ligada (normal)' @(, @('HKLM\SOFTWARE\Microsoft\Windows\Dwm', 'OverlayTestMode', 5, 'DWord', 0))

    # =============== REDE ===============
    New-ItemApp @{ Id = 'placarede'; Categoria = 'Propaganda e rede'; Nivel = $mesa; Reinicia = $true; Nome = 'Economia de energia da placa de rede'
        Porque = 'A placa cochila entre os pacotes e isso causa picos de ping. Não aumenta a velocidade de download.'
        Verificar = { $e = @(Get-EconomiaPlaca); if ($e.Count) { Res 'pendente' "Ligada: $(($e | ForEach-Object Nome | Select-Object -Unique) -join ', ')" } else { Res 'ok' 'Desligada, ou sem rede por cabo' } }
        Aplicar = { foreach ($e in @(Get-EconomiaPlaca)) { Set-PlacaRede $e.Placa $e.Chave $e.Valor '0' } }
    }
    New-ItemReg 'limiterede' 'Propaganda e rede' 'pro' 'Limite de rede durante som e vídeo' 'O Windows segura o processamento da rede quando algo toca som. Pesa em redes de 1 Gb ou mais, com live ou Discord abertos.' 'Sem limite' 'Com limite' @(, @($mm, 'NetworkThrottlingIndex', -1, 'DWord', 10))
    $faces = @(Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object IPv4DefaultGateway | ForEach-Object { "HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\$($_.NetAdapter.InterfaceGuid)" })
    if ($faces.Count) {
        New-ItemReg 'nagle' 'Propaganda e rede' 'maximo' 'Envio imediato de pacotes TCP' 'Ajuda jogos que usam TCP (alguns MMOs). CS2 e LoL usam UDP e não mudam.' 'Imediato' 'Espera juntar pacotes' @(
            $faces | ForEach-Object { , @($_, 'TcpAckFrequency', 1, 'DWord', 2); , @($_, 'TCPNoDelay', 1, 'DWord', 0) })
    }
    New-ItemApp @{ Id = 'roteador'; Categoria = 'Propaganda e rede'; Nome = 'Estabilidade até o roteador'
        Porque = 'Perda ou variação já dentro de casa vira lag em qualquer jogo, e nenhum ajuste do Windows resolve.'
        Verificar = {
            $g = @(Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object IPv4DefaultGateway | ForEach-Object { $_.IPv4DefaultGateway.NextHop })[0]
            if (-not $g) { return Res 'na' 'Sem conexão' }
            $p = New-Object Net.NetworkInformation.Ping; $t = @(); $perda = 0
            foreach ($n in 1..30) { try { $r = $p.Send($g, 500); if ("$($r.Status)" -eq 'Success') { $t += $r.RoundtripTime } else { $perda++ } } catch { $perda++ }; Start-Sleep -Milliseconds 30 }
            if (-not $t.Count) { return Res 'na' 'O roteador não responde a ping' }
            $m = $t | Measure-Object -Average -Maximum; $txt = "Média $([math]::Round($m.Average, 1)) ms, pior $($m.Maximum) ms, $perda de 30 perdidos"
            if ($perda -gt 0 -or $m.Average -gt 10 -or $m.Maximum -gt 40) { Res 'aviso' $txt 'Se está no Wi-Fi, use cabo ou a rede de 5/6 GHz perto do roteador. Se já é cabo, troque o cabo ou a porta.' } else { Res 'ok' $txt }
        }
    }
    New-ItemApp @{ Id = 'dns'; Categoria = 'Propaganda e rede'; Nome = 'Velocidade do DNS'; Porque = 'DNS lento atrasa a abertura de sites. Não muda o ping dentro do jogo.'
        Verificar = {
            $atual = @(Get-DnsClientServerAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.ServerAddresses } | ForEach-Object { $_.ServerAddresses })[0]
            if (-not $atual) { return Res 'na' 'Não identificado' }
            $tempo = {
                param($s) $l = @()
                foreach ($d in 'www.microsoft.com', 'www.google.com', 'store.steampowered.com', 'www.youtube.com') {
                    try { $l += (Measure-Command { Resolve-DnsName $d -Server $s -Type A -DnsOnly -QuickTimeout -ErrorAction Stop }).TotalMilliseconds } catch { $l += 1000 }
                }
                ($l | Sort-Object)[1]
            }
            $a = & $tempo $atual; $o = @(@('Cloudflare', '1.1.1.1'), @('Google', '8.8.8.8'), @('Quad9', '9.9.9.9') | Where-Object { $_[1] -ne $atual } | ForEach-Object { [pscustomobject]@{ N = "$($_[0]) ($($_[1]))"; T = (& $tempo $_[1]) } } | Sort-Object T)[0]
            $txt = "O seu ($atual) responde em $([math]::Round($a)) ms; o melhor testado, $($o.N), em $([math]::Round($o.T)) ms"
            if ($a - $o.T -ge 15 -and $o.T -lt 500) { Res 'aviso' $txt 'Troque em Configurações > Rede e Internet > sua conexão > Atribuição do servidor DNS.' '' 'ms-settings:network' } else { Res 'ok' $txt }
        }
    }

    # =============== INTERFACE ===============
    New-ItemReg 'interface' 'Interface' 'pro' 'Menus, pastas e programas de início sem espera' 'Tira a espera proposital dos menus e da abertura dos programas ao ligar, e a análise do conteúdo de cada pasta, que faz pastas grandes demorarem.' 'Sem espera' 'Com espera' @(
        @('HKCU\Control Panel\Desktop', 'MenuShowDelay', '50', 'String', '400'), @('HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Serialize', 'StartupDelayInMSec', 0, 'DWord', -1),
        @('HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\Bags\AllFolders\Shell', 'FolderType', 'NotSpecified', 'String', ''))
    New-ItemApp @{ Id = 'aderencia'; Categoria = 'Interface'; Nivel = 'pro'; Reinicia = $true; Nome = 'Atalhos das teclas de aderência'
        Porque = 'Apertar Shift 5 vezes no meio do jogo abre uma janela e tira você da partida.'
        Dados = @{ Bom = 'Desligados'; Ruim = 'Ligados'; Valores = @(@('HKCU\Control Panel\Accessibility\StickyKeys', 'Flags', '506', 'String', '510'), @('HKCU\Control Panel\Accessibility\ToggleKeys', 'Flags', '58', 'String', '62'), @('HKCU\Control Panel\Accessibility\Keyboard Response', 'Flags', '122', 'String', '126')) }
        Verificar = {
            param($i)
            # Bit 1 = recurso em uso; bit 4 = atalho do teclado.
            $f = @($i.Dados.Valores | ForEach-Object { $v = Get-Reg $_[0] $_[1]; if ($null -eq $v) { [int]$_[4] } else { [int]$v } })
            if ($f | Where-Object { $_ -band 1 }) { return Res 'na' 'Você usa um desses recursos; deixei quieto' }
            if ($f | Where-Object { $_ -band 4 }) { Res 'pendente' $i.Dados.Ruim } else { Res 'ok' $i.Dados.Bom }
        }
        Aplicar = $script:AplicarReg
    }
    New-ItemReg 'teclado' 'Interface' 'opcional' 'Repetição do teclado no máximo' 'A tecla segurada começa a repetir antes e mais rápido. É gosto pessoal; não muda o atraso do teclado.' 'No máximo' 'Mais lenta' @(@('HKCU\Control Panel\Keyboard', 'KeyboardDelay', '0', 'String', '1'), @('HKCU\Control Panel\Keyboard', 'KeyboardSpeed', '31', 'String', '31'))
    New-ItemReg 'barra' 'Interface' 'opcional' 'Barra de tarefas enxuta' 'Tira os botões de Pesquisa e Visão de Tarefas. A busca continua ao abrir o Iniciar e digitar.' 'Enxuta' 'Com botões extras' @(@('HKCU\Software\Microsoft\Windows\CurrentVersion\Search', 'SearchboxTaskbarMode', 0, 'DWord', 2), @($av, 'ShowTaskViewButton', 0, 'DWord', 1)) $false

    # =============== APPS DE FÁBRICA ===============
    if ($script:PC.MesmoUsuario) {
        $todos = @(Get-AppxPackage -PackageTypeFilter Main -ErrorAction SilentlyContinue | Where-Object { -not $_.NonRemovable })
        foreach ($a in $script:AppsDeFabrica) {
            if (-not @($todos | Where-Object Name -like $a[0]).Count) { continue }
            New-ItemApp @{ Id = "app:$($a[0])"; Categoria = 'Apps de fábrica'; Nivel = $a[2]; Definitivo = $true; Nome = "Remover: $($a[1])"; Dados = @{ P = $a[0] }
                Porque = 'Libera espaço e evita atualizações e processos de fundo. O Desfazer não traz de volta; para isso, instale pela Microsoft Store.'
                Verificar = { param($i) if (@(Get-AppxPackage -Name $i.Dados.P -ErrorAction SilentlyContinue).Count) { Res 'pendente' 'Instalado' } else { Res 'ok' 'Removido' } }
                Aplicar = { param($i) Get-AppxPackage -Name $i.Dados.P | Remove-AppxPackage -ErrorAction Stop }
            }
        }
    }
    New-ItemApp @{ Id = 'programas'; Categoria = 'Apps de fábrica'; Nome = 'Programas que costumam pesar'
        Porque = 'Outros "otimizadores", instaladores de driver e barras de navegador brigam com o Windows e deixam processos abertos.'
        Verificar = {
            $re = 'Advanced SystemCare|IObit|Driver Booster|DriverPack|Driver Easy|DriverMax|WebAdvisor|Wise Care|Glary|Auslogics|PC Accelerate|Baidu|Hao123|360 Total|Segurazo|Restoro|Reimage|MyCleanPC|Avast Cleanup|AVG TuneUp|CCleaner|Ask Toolbar|Norton Utilities|Razer Cortex|Wondershare Helper'
            $u = 'Software\Microsoft\Windows\CurrentVersion\Uninstall'
            $l = @(foreach ($c in "HKLM\$u", 'HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall', "HKCU\$u") { foreach ($k in Get-NomesReg $c -Subchaves) { $n = [string](Get-Reg "$c\$k" 'DisplayName'); if ($n -match $re) { $n } } }) | Select-Object -Unique
            if (@($l).Count) { Res 'aviso' ($l -join ', ') 'Desinstale os que você não faz questão de manter.' '' 'ms-settings:appsfeatures' } else { Res 'ok' 'Nenhum encontrado' }
        }
    }
}
