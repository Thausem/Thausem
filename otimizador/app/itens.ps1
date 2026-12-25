# Catálogo: tudo que o app verifica e corrige.
#   auto      já vem marcado: seguro para qualquer PC e reversível
#   opcional  tem um lado ruim ou é gosto pessoal: vem desmarcado, com a explicação
#   aviso     o app não consegue (ou não deve) resolver sozinho: diz o que fazer
# Verificar recebe o próprio item e devolve Res <estado> <texto>.
# Estados: ok | pendente | aviso | na (não se aplica a este PC)

function Res([string]$Estado, [string]$Atual, [string]$Dica = '', [string]$Nivel = '', [string]$Link = '') {
    [pscustomobject]@{ Estado = $Estado; Atual = $Atual; Dica = $Dica; Nivel = $Nivel; Link = $Link }
}
function New-ItemApp([hashtable]$H) {
    foreach ($c in 'Id', 'Categoria', 'Nome', 'Porque', 'Verificar') { if (-not $H[$c]) { throw "Item sem $c" } }
    $base = @{ Nivel = 'aviso'; Aplicar = $null; Reinicia = $false; Demorado = $false; Definitivo = $false; Dados = $null; Link = '' }
    foreach ($c in $H.Keys) { $base[$c] = $H[$c] }
    [pscustomobject]$base
}
# Atalho para o caso comum: valores de registro que precisam ser X.
# Dados.Valores = @( @(caminho, nome, valor, tipo, valorQuandoAusente), ... )
$script:VerificarReg = {
    param($i)
    $fora = @($i.Dados.Valores | Where-Object {
            $v = Get-Reg $_[0] $_[1]
            if ($null -eq $v) { $v = $_[4] }
            -not (Test-Igual $v $_[2])
        })
    if ($fora.Count) { Res 'pendente' $i.Dados.Ruim } else { Res 'ok' $i.Dados.Bom }
}
$script:AplicarReg = {
    param($i)
    foreach ($v in $i.Dados.Valores) {
        $agora = Get-Reg $v[0] $v[1]
        if ($null -eq $agora) { $agora = $v[4] }
        if (-not (Test-Igual $agora $v[2])) { Set-Reg $v[0] $v[1] $v[2] $v[3] }
    }
}

$script:Equilibrado = '381b4222-f694-41f0-9685-ff5bb260df2e'
$script:Economia = 'a1841308-3541-4fab-bc81-f71556f20b4a'
$script:MelhorDesempenho = 'ded574b5-45a0-4f42-8737-46345c09c238'
$script:SubCpu = '54533251-82be-4824-96c1-47b60b740d00'
$script:CpuMax = 'bc5038f7-23e0-4960-96da-33abaf5935ec'

# Fim das atualizações de segurança nas edições Home e Pro.
$script:FimSuporte = @{ '21H2' = '2023-10-10'; '22H2' = '2024-10-08'; '23H2' = '2025-11-11'; '24H2' = '2026-10-13'; '25H2' = '2027-10-12'; '26H2' = '2028-10-10' }

# Início padrão de serviços que "otimizadores" costumam desligar e que fazem falta.
$script:ServicosEssenciais = @(
    @('SysMain', 2, 'pré-carrega programas na memória'), @('wuauserv', 3, 'Windows Update'), @('UsoSvc', 2, 'Windows Update'),
    @('BITS', 3, 'downloads do Windows'), @('CryptSvc', 2, 'assinaturas e atualizações'), @('TrustedInstaller', 3, 'instalação de atualizações'),
    @('msiserver', 3, 'instalador de programas'), @('Schedule', 2, 'manutenção automática'), @('EventLog', 2, 'registro de erros'),
    @('Winmgmt', 2, 'informações do sistema'), @('W32Time', 3, 'relógio certo'), @('AppXSVC', 3, 'aplicativos da Loja'),
    @('VSS', 3, 'pontos de restauração'), @('swprv', 3, 'pontos de restauração'), @('Audiosrv', 2, 'som'), @('Themes', 2, 'aparência')
)

# ---------- Programas que abrem junto com o Windows ----------
function Get-Inicializacao {
    $run = 'Software\Microsoft\Windows\CurrentVersion\Run'
    $aprov = 'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved'
    foreach ($f in @(
            @("HKCU\$run", "HKCU\$aprov\Run"), @("HKLM\$run", "HKLM\$aprov\Run"),
            @('HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run', "HKLM\$aprov\Run32"))) {
        foreach ($n in Get-NomesReg $f[0]) {
            [pscustomobject]@{ Nome = $n; Comando = [string](Get-Reg $f[0] $n); Chave = $f[1]; Valor = $n; Loja = $false }
        }
    }
    foreach ($f in @(
            @("$($script:PC.Perfil)\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup", "HKCU\$aprov\StartupFolder"),
            @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs\StartUp", "HKLM\$aprov\StartupFolder"))) {
        foreach ($a in @(Get-ChildItem -LiteralPath $f[0] -File -ErrorAction SilentlyContinue | Where-Object Name -ne 'desktop.ini')) {
            [pscustomobject]@{ Nome = $a.BaseName; Comando = $a.FullName; Chave = $f[1]; Valor = $a.Name; Loja = $false }
        }
    }
    $loja = 'HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData'
    foreach ($pacote in Get-NomesReg $loja -Subchaves) {
        foreach ($t in Get-NomesReg "$loja\$pacote" -Subchaves) {
            # State: 0/1 desligado, 2 ligado, 3/4 definido por política
            if ($null -ne (Get-Reg "$loja\$pacote\$t" 'State')) {
                [pscustomobject]@{ Nome = (($pacote -split '_')[0] -replace '^[0-9A-F]{5,}\.', ''); Comando = "$pacote $t"; Chave = "$loja\$pacote\$t"; Valor = 'State'; Loja = $true }
            }
        }
    }
}
function Test-InicializacaoLigada($e) {
    $v = Get-Reg $e.Chave $e.Valor
    if ($e.Loja) { return $v -eq 2 }
    if ($null -eq $v -or @($v).Count -eq 0) { return $true }
    -not ([int]@($v)[0] -band 1)
}
$script:InicioIntocavel = 'SecurityHealth|Vanguard|vgtray|Realtek|RtkAud|RtHD|Synaptics|SynTP|ETDCtrl|Elan|Waves|Maxx|Dolby|Defender|Kaspersky|Avast|AVG|Bitdefender|\bESET\b|egui|Norton|McAfee|Malwarebytes|Sophos|FACEIT'
$script:InicioDispensavel = '^Steam$|EpicGames|EADM|EA ?Desktop|EALauncher|Battle\.net|GogGalaxy|GalaxyClient|Ubisoft|RiotClient|MicrosoftEdgeAutoLaunch|GoogleChromeAutoLaunch|Opera|Brave|Vivaldi|Spotify|iTunesHelper|CCleaner|CCXProcess|Creative Cloud|AdobeGCInvoker|AdobeAAM|SunJavaUpdate|uTorrent|BitTorrent|Cortana|XboxAppServices|GamingApp|PowerAutomateDesktop'

# ---------- Coletas reaproveitadas ----------
function Get-DiscoDoSistema {
    $n = (Get-Partition -DriveLetter $env:SystemDrive[0] -ErrorAction Stop).DiskNumber
    Get-PhysicalDisk -ErrorAction Stop | Where-Object DeviceId -eq "$n" | Select-Object -First 1
}
function Get-EventosRecentes([hashtable]$Filtro, [int]$Dias = 30) {
    $Filtro.StartTime = (Get-Date).AddDays(-$Dias)
    try { @(Get-WinEvent -FilterHashtable $Filtro -MaxEvents 200 -ErrorAction Stop) } catch { @() }
}
function Get-TempoDeBoot {
    # O próprio Windows mede cada inicialização (evento 100).
    try {
        $e = Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Diagnostics-Performance/Operational'; Id = 100 } -MaxEvents 1 -ErrorAction Stop
        $ms = ([xml]$e.ToXml()).Event.EventData.Data | Where-Object Name -eq 'MainPathBootTime' | Select-Object -ExpandProperty '#text'
        [pscustomobject]@{ Segundos = [math]::Round([int]$ms / 1000); Data = $e.TimeCreated }
    } catch { $null }
}
function Get-Medidas {
    $b = Get-TempoDeBoot
    $so = Get-CimInstance Win32_OperatingSystem
    [ordered]@{
        data         = (Get-Date).ToString('s')
        boot         = $(if ($b) { $b.Segundos })
        livreGB      = [math]::Round((New-Object IO.DriveInfo $env:SystemDrive).AvailableFreeSpace / 1GB, 1)
        ramUsadaGB   = [math]::Round(($so.TotalVisibleMemorySize - $so.FreePhysicalMemory) / 1MB, 1)
        processos    = @(Get-Process).Count
        inicializacao = @(Get-Inicializacao | Where-Object { Test-InicializacaoLigada $_ }).Count
    }
}
function Get-NvidiaDados {
    $exe = "$env:SystemRoot\System32\nvidia-smi.exe"
    if (-not (Test-Path -LiteralPath $exe)) { return $null }
    $ErrorActionPreference = 'Continue'
    try {
        $c = (& $exe '--query-gpu=name,memory.total,pcie.link.width.current,pcie.link.width.max' '--format=csv,noheader,nounits' 2>$null | Select-Object -First 1) -split ',\s*'
        $bar = (& $exe -q -d MEMORY 2>$null | Out-String) -replace '(?s).*?BAR1 Memory Usage\s+Total\s+:\s+(\d+) MiB.*', '$1'
        [pscustomobject]@{ Nome = $c[0]; Vram = [int]$c[1]; Largura = [int]$c[2]; LarguraMax = [int]$c[3]; Bar1 = [int]$bar }
    } catch { $null }
}
function Test-MarcaRecente($Marca, [int]$Dias) { $Marca -and ([datetime]$Marca.data) -gt (Get-Date).AddDays(-$Dias) }

function New-ItemLimpeza([string]$Id, [string]$Nome, [string]$Porque, [string[]]$Pastas, [int]$Dias, [string]$Servico = '') {
    New-ItemApp @{
        Id = $Id; Categoria = 'Limpeza'; Nome = $Nome; Porque = $Porque; Nivel = 'auto'; Definitivo = $true
        Dados = @{ Pastas = $Pastas; Dias = $Dias; Servico = $Servico }
        Verificar = {
            param($i)
            $t = 0; foreach ($p in $i.Dados.Pastas) { $t += [Otimizador.Limpador]::Medir($p, $i.Dados.Dias) }
            if ($i.Dados.Servico -and $script:PC.Reinicio) { return Res 'na' 'Há atualização esperando reinício; deixei quieto.' }
            if ($t -lt 50MB) { Res 'ok' 'Nada relevante para limpar' } else { Res 'pendente' "$(Format-Tamanho $t) para liberar" }
        }
        Aplicar = {
            param($i)
            $s = $null
            if ($i.Dados.Servico) { $s = Get-Service $i.Dados.Servico -ErrorAction SilentlyContinue }
            $rodava = $s -and $s.Status -eq 'Running'
            if ($rodava) { Stop-Service $s.Name -Force -ErrorAction Stop }
            try { $t = 0; foreach ($p in $i.Dados.Pastas) { $t += [Otimizador.Limpador]::Apagar($p, $i.Dados.Dias) } }
            finally { if ($rodava) { Start-Service $s.Name -ErrorAction SilentlyContinue } }
            "Liberou $(Format-Tamanho $t)"
        }
    }
}

function Get-Catalogo {
    $cdm = 'HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'
    $av = 'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'

    # =============== DESEMPENHO ===============
    New-ItemApp @{ Id = 'plano'; Categoria = 'Desempenho'; Nivel = 'auto'; Nome = 'Plano de energia'
        Porque = 'O plano "Economia de energia" segura o processador mesmo com o PC na tomada.'
        Verificar = {
            switch ([Otimizador.Energia]::PlanoAtivo()) {
                $script:Economia { Res 'pendente' 'Economia de energia: vai para Equilibrado' }
                $script:Equilibrado { Res 'ok' 'Equilibrado' }
                default { Res 'ok' 'Alto desempenho ou plano do fabricante' }
            }
        }
        Aplicar = { Set-PlanoEnergia $script:Equilibrado }
    }
    New-ItemApp @{ Id = 'modo'; Categoria = 'Desempenho'; Nivel = 'auto'; Nome = 'Modo de energia "Melhor desempenho"'
        Porque = 'Faz o processador subir para a velocidade máxima mais rápido. Vale só na tomada; na bateria nada muda.'
        Verificar = {
            # Com o plano Economia, a correção acima troca para Equilibrado antes de chegar aqui.
            if ([Otimizador.Energia]::PlanoAtivo() -notin $script:Equilibrado, $script:Economia) { return Res 'na' 'O plano atual não usa esse modo' }
            if ($script:PC.X3DDuplo) { return Res 'ok' 'Mantido: seu Ryzen X3D precisa do modo Equilibrado para pôr os jogos nos núcleos certos' }
            try { $m = [Otimizador.Energia]::Modo() } catch { return Res 'na' 'Este PC não tem esse modo' }
            if ($m -eq $script:MelhorDesempenho) { return Res 'ok' 'Melhor desempenho' }
            if (-not $script:PC.NaTomada) { return Res 'aviso' 'O notebook está na bateria' 'Ligue na tomada e analise de novo.' }
            Res 'pendente' 'Equilibrado ou econômico'
        }
        Aplicar = { Set-ModoEnergia $script:MelhorDesempenho }
    }
    New-ItemApp @{ Id = 'cpumax'; Categoria = 'Desempenho'; Nivel = 'auto'; Nome = 'Limite de velocidade do processador'
        Porque = 'Um limite abaixo de 100% desliga o turbo do processador.'
        Verificar = {
            $p = [Otimizador.Energia]::PlanoAtivo(); if ($p -eq $script:Economia) { $p = $script:Equilibrado }
            try { $v = [Otimizador.Energia]::ValorNaTomada($p, $script:SubCpu, $script:CpuMax) } catch { return Res 'na' 'Não informado por este PC' }
            if ($v -ge 100) { Res 'ok' 'Sem limite (100%)' } else { Res 'pendente' "Limitado a $v%" }
        }
        Aplicar = { Set-ValorEnergia $script:SubCpu $script:CpuMax 100 }
    }
    New-ItemApp @{ Id = 'boot'; Categoria = 'Desempenho'; Nivel = 'auto'; Reinicia = $true; Nome = 'Limites escondidos na inicialização'
        Porque = 'Núcleos ou memória limitados no msconfig e temporizadores forçados por "dicas de otimização" deixam o PC mais lento.'
        Verificar = {
            try { $t = Invoke-Programa 'bcdedit.exe' @('/enum', '{current}') } catch { return Res 'na' 'Não consegui ler a inicialização' }
            $achou = @([regex]::Matches($t, '(?im)^(numproc|truncatememory|removememory|onecpu|useplatformclock|useplatformtick|disabledynamictick)\s+(\S+)') | ForEach-Object { $_.Groups[1].Value })
            if (-not $achou.Count) { return Res 'ok' 'Nenhum limite' }
            if ($script:PC.BitLocker -ne $false) { return Res 'aviso' "Encontrado: $($achou -join ', ')" 'Seu disco pode estar criptografado e mexer aqui poderia pedir a chave de recuperação. Abra o msconfig > Inicialização do Sistema > Opções avançadas e desmarque os limites.' }
            Res 'pendente' "Encontrado: $($achou -join ', ')"
        }
        Aplicar = {
            $t = Invoke-Programa 'bcdedit.exe' @('/enum', '{current}')
            foreach ($m in [regex]::Matches($t, '(?im)^(numproc|truncatememory|removememory|onecpu|useplatformclock|useplatformtick|disabledynamictick)\s+(\S+)')) {
                $v = $m.Groups[2].Value
                if ($v -match '^(y|s)') { $v = 'yes' } elseif ($v -match '^n') { $v = 'no' }
                Remove-OpcaoBoot $m.Groups[1].Value $v
            }
        }
    }
    New-ItemApp @{ Id = 'servicos'; Categoria = 'Desempenho'; Nivel = 'auto'; Reinicia = $true; Nome = 'Serviços essenciais do Windows'
        Porque = 'Muitos "otimizadores" desligam serviços que o Windows usa para ser rápido, se atualizar e se consertar.'
        Verificar = {
            $d = @($script:ServicosEssenciais | Where-Object { (Get-InicioServico $_[0]) -eq 4 })
            if ($d.Count) { Res 'pendente' "Desligados: $(($d | ForEach-Object { "$($_[0]) ($($_[2]))" }) -join ', ')" } else { Res 'ok' 'Todos no lugar' }
        }
        Aplicar = {
            $erros = @()
            foreach ($s in $script:ServicosEssenciais) {
                if ((Get-InicioServico $s[0]) -ne 4) { continue }
                try { Set-InicioServico $s[0] $s[1] ($s[0] -eq 'UsoSvc') } catch { $erros += $s[0] }
            }
            if ($erros.Count) { throw "O Windows não deixou religar: $($erros -join ', ')" }
        }
    }
    New-ItemApp @{ Id = 'pagefile'; Categoria = 'Desempenho'; Nivel = 'auto'; Reinicia = $true; Nome = 'Memória virtual'
        Porque = 'Sem arquivo de paginação, jogos e programas fecham sozinhos quando a memória aperta.'
        Dados = @{ Chave = 'HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management' }
        Verificar = {
            param($i)
            $p = @(Get-Reg $i.Dados.Chave 'PagingFiles' | Where-Object { "$_".Trim() })
            if (-not $p.Count) { Res 'pendente' 'Desligada: vai para o controle automático do Windows' }
            elseif ($p[0] -like '?:\pagefile.sys*' -and $p[0].StartsWith('?')) { Res 'ok' 'Controlada pelo Windows' }
            else { Res 'ok' 'Tamanho definido por você' }
        }
        Aplicar = { param($i) Set-Reg $i.Dados.Chave 'PagingFiles' ([string[]]@('?:\pagefile.sys')) 'MultiString' }
    }
    New-ItemApp @{ Id = 'trim'; Categoria = 'Desempenho'; Nivel = 'auto'; Nome = 'TRIM do SSD'
        Porque = 'Sem TRIM o SSD vai ficando lento para gravar.'
        Dados = @{ Bom = 'Ligado'; Ruim = 'Desligado'; Valores = @(, @('HKLM\SYSTEM\CurrentControlSet\Control\FileSystem', 'DisableDeleteNotification', 0, 'DWord', 0)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'defrag'; Categoria = 'Desempenho'; Nivel = 'auto'; Nome = 'Otimização semanal dos discos'
        Porque = 'É a tarefa do Windows que cuida dos SSDs (TRIM) e desfragmenta os HDs.'
        Verificar = {
            $t = Get-ScheduledTask -TaskPath '\Microsoft\Windows\Defrag\' -TaskName 'ScheduledDefrag' -ErrorAction SilentlyContinue
            if (-not $t) { Res 'na' 'Tarefa não existe neste Windows' } elseif ($t.State -eq 'Disabled') { Res 'pendente' 'Desligada' } else { Res 'ok' 'Ligada' }
        }
        Aplicar = { Enable-Tarefa '\Microsoft\Windows\Defrag\' 'ScheduledDefrag' }
    }
    New-ItemApp @{ Id = 'visual'; Categoria = 'Desempenho'; Nivel = 'opcional'; Nome = 'Menos transparência e animações'
        Porque = 'Alivia PCs com pouca memória ou processador simples. Num PC forte a diferença é só visual.'
        Dados = @{ Bom = 'Já reduzidas'; Ruim = 'Ligadas'; Valores = @(
                @('HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize', 'EnableTransparency', 0, 'DWord', 1),
                @('HKCU\Control Panel\Desktop\WindowMetrics', 'MinAnimate', '0', 'String', '1'),
                @("$av", 'TaskbarAnimations', 0, 'DWord', 1)) }
        Verificar = { param($i) $r = & $script:VerificarReg $i; if ($script:PC.Fraco) { $r.Nivel = 'auto' }; $r }
        Aplicar = { param($i) & $script:AplicarReg $i; [Otimizador.Sistema]::Avisar('ImmersiveColorSet') }
    }

    # =============== JOGOS E TELA ===============
    foreach ($m in [Otimizador.Tela]::Listar()) {
        New-ItemApp @{ Id = "hz:$($m.Dispositivo)"; Categoria = 'Jogos e tela'; Nivel = 'auto'; Dados = $m
            Nome = "Taxa de atualização: $($m.Dispositivo -replace '^\\\\\.\\', '') ($($m.Largura)×$($m.Altura))"
            Porque = 'Monitor de 144 Hz ou mais rodando a 60 Hz é um dos erros mais comuns, e o que mais se nota ao corrigir.'
            Verificar = {
                param($i)
                $a = [Otimizador.Tela]::Listar() | Where-Object Dispositivo -eq $i.Dados.Dispositivo
                if (-not $a) { return Res 'na' 'Monitor desligado' }
                if ($a.MaxHz - $a.Hz -gt 2) { Res 'pendente' "$($a.Hz) Hz: vai para $($a.MaxHz) Hz" } else { Res 'ok' "$($a.Hz) Hz, o máximo nesta resolução" }
            }
            Aplicar = {
                param($i)
                $a = [Otimizador.Tela]::Listar() | Where-Object Dispositivo -eq $i.Dados.Dispositivo
                Set-Hz $a.Dispositivo $a.Hz $a.MaxHz
            }
        }
    }
    New-ItemApp @{ Id = 'gamemode'; Categoria = 'Jogos e tela'; Nivel = 'auto'; Nome = 'Modo de Jogo'
        Porque = 'Segura atualizações e tarefas de fundo enquanto você joga.'
        Dados = @{ Bom = 'Ligado'; Ruim = 'Desligado'; Valores = @(
                @('HKCU\Software\Microsoft\GameBar', 'AutoGameModeEnabled', 1, 'DWord', 1), @('HKCU\Software\Microsoft\GameBar', 'AllowAutoGameMode', 1, 'DWord', 1)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'janela'; Categoria = 'Jogos e tela'; Nivel = 'auto'; Nome = 'Otimizações para jogos em janela'
        Porque = 'Recurso do Windows 11 que diminui o atraso em jogos DirectX 10/11 em janela ou sem borda.'
        Dados = @{ Chave = 'HKCU\Software\Microsoft\DirectX\UserGpuPreferences' }
        Verificar = {
            param($i)
            if ("$(Get-Reg $i.Dados.Chave 'DirectXUserGlobalSettings')" -match 'SwapEffectUpgradeEnable=1') { Res 'ok' 'Ligadas' } else { Res 'pendente' 'Desligadas' }
        }
        Aplicar = {
            param($i)
            $v = "$(Get-Reg $i.Dados.Chave 'DirectXUserGlobalSettings')" -replace 'SwapEffectUpgradeEnable=\d;?', ''
            if ($v -and -not $v.EndsWith(';')) { $v += ';' }
            Set-Reg $i.Dados.Chave 'DirectXUserGlobalSettings' "${v}SwapEffectUpgradeEnable=1;" 'String'
        }
    }
    New-ItemApp @{ Id = 'gravacao'; Categoria = 'Jogos e tela'; Nivel = 'opcional'; Nome = 'Gravação em segundo plano'
        Porque = 'Gravar o tempo todo custa FPS. Só marque se você não usa o "gravar o que aconteceu" da Game Bar; gravar com Win+Alt+R continua funcionando.'
        Dados = @{ Bom = 'Desligada'; Ruim = 'Ligada: gravando durante todo o jogo'; Valores = @(, @('HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR', 'HistoricalCaptureEnabled', 0, 'DWord', 0)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'mouse'; Categoria = 'Jogos e tela'; Nivel = 'opcional'; Nome = 'Aceleração do mouse'
        Porque = 'Desligar deixa a mira igual em qualquer velocidade de movimento. Muda a sensação do mouse, então é escolha sua.'
        Verificar = { if ("$(Get-Reg 'HKCU\Control Panel\Mouse' 'MouseSpeed')" -eq '0') { Res 'ok' 'Desligada' } else { Res 'pendente' 'Ligada' } }
        Aplicar = {
            foreach ($n in 'MouseSpeed', 'MouseThreshold1', 'MouseThreshold2') { Set-Reg 'HKCU\Control Panel\Mouse' $n '0' 'String' }
            if ($script:PC.MesmoUsuario) { [Otimizador.Sistema]::Mouse(0, 0, 0) }
        }
    }
    New-ItemApp @{ Id = 'hags'; Categoria = 'Jogos e tela'; Nivel = 'opcional'; Reinicia = $true; Nome = 'Agendamento de GPU por hardware'
        Porque = 'Necessário para o Frame Generation (DLSS 3+). Em alguns PCs piora a gravação de tela, por isso é opcional.'
        Dados = @{ Chave = 'HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' }
        Verificar = {
            param($i)
            switch (Get-Reg $i.Dados.Chave 'HwSchMode') { 2 { Res 'ok' 'Ligado' } 1 { Res 'pendente' 'Desligado' } default { Res 'na' 'O driver de vídeo decide sozinho' } }
        }
        Aplicar = { param($i) Set-Reg $i.Dados.Chave 'HwSchMode' 2 }
    }
    New-ItemApp @{ Id = 'nvidia'; Categoria = 'Jogos e tela'; Nome = 'Placa NVIDIA: Resizable BAR e conexão'
        Porque = 'Placa no slot errado ou Resizable BAR desligado na BIOS tira desempenho sem dar nenhum sinal.'
        Verificar = {
            $n = Get-NvidiaDados
            if (-not $n) { return Res 'na' 'Sem placa NVIDIA' }
            $p = @(); $d = @()
            if ($n.Largura -gt 0 -and $n.LarguraMax -gt $n.Largura) { $p += "conexão x$($n.Largura) de x$($n.LarguraMax)"; $d += 'Confira se a placa está no primeiro slot (o mais perto do processador) e bem encaixada.' }
            if ($n.Nome -match 'RTX (?:30|40|50)\d\d' -and $n.Bar1 -gt 0 -and $n.Bar1 -le 256) { $p += 'Resizable BAR desligado'; $d += 'Ligue "Above 4G Decoding" e "Resizable BAR" na BIOS.' }
            if ($p.Count) { Res 'aviso' "$($n.Nome): $($p -join '; ')" ($d -join ' ') } else { Res 'ok' "$($n.Nome), x$($n.Largura)" }
        }
    }
    New-ItemApp @{ Id = 'driver'; Categoria = 'Jogos e tela'; Nome = 'Driver de vídeo'
        Porque = 'Driver antigo perde desempenho e correções para jogos novos.'
        Verificar = {
            $p = @($script:PC.Placas)
            if (-not $p.Count) { return Res 'na' 'Nenhuma placa física encontrada' }
            if ($p | Where-Object { $_.Name -match 'Microsoft Basic|Básico da Microsoft' }) { return Res 'aviso' 'Sem driver: vídeo no modo básico' 'Instale o driver da placa de vídeo pelo site do fabricante ou pelo Windows Update.' }
            $v = @($p | Where-Object { $_.DriverDate -and $_.DriverDate -lt (Get-Date).AddYears(-1) })
            $txt = ($p | ForEach-Object { "$($_.Name)$(if ($_.DriverDate) { " ($($_.DriverDate.ToString('dd/MM/yyyy')))" })" }) -join '; '
            if (-not $v.Count) { return Res 'ok' $txt }
            $l = switch -Regex ($v[0].Name) { 'NVIDIA' { 'https://www.nvidia.com/pt-br/drivers/' } 'AMD|Radeon' { 'https://www.amd.com/pt/support' } 'Intel' { 'https://www.intel.com.br/content/www/br/pt/support/detect.html' } default { 'ms-settings:windowsupdate' } }
            Res 'aviso' $txt 'O driver tem mais de um ano. Baixe o novo direto do fabricante.' '' $l
        }
    }

    # =============== INICIALIZAÇÃO ===============
    New-ItemApp @{ Id = 'tempoboot'; Categoria = 'Inicialização'; Nome = 'Tempo para ligar'
        Porque = 'Medido pelo próprio Windows na última vez que ligou, até a área de trabalho aparecer.'
        Verificar = {
            $b = Get-TempoDeBoot
            if (-not $b) { return Res 'na' 'O Windows ainda não mediu' }
            $a = @(Get-Sessoes | Where-Object { $_.Dados.medidas.boot -and [datetime]$_.Dados.medidas.data -lt $b.Data })
            $txt = "$($b.Segundos) s"; if ($a.Count) { $txt += " (antes da otimização de $(([datetime]$a[0].Dados.medidas.data).ToString('dd/MM')): $($a[0].Dados.medidas.boot) s)" }
            if ($b.Segundos -gt 60) { Res 'aviso' $txt 'Está demorando. Desmarque programas da inicialização abaixo e veja se o Windows está num SSD.' } else { Res 'ok' $txt }
        }
    }
    foreach ($e in @(Get-Inicializacao | Group-Object { "$($_.Chave)|$($_.Valor)" } | ForEach-Object { $_.Group[0] })) {
        $texto = "$($e.Nome) $($e.Comando)"
        $nivel = if ($e.Nome -match $script:InicioDispensavel) { 'auto' } else { 'opcional' }
        New-ItemApp @{ Id = "inicio:$($e.Chave)|$($e.Valor)"; Categoria = 'Inicialização'; Nivel = $nivel; Nome = "Abre com o Windows: $($e.Nome)"
            Dados = @{ E = $e; Fica = ($texto -match $script:InicioIntocavel) }
            Porque = $(if ($nivel -eq 'auto') { 'Não precisa abrir sozinho: funciona normal quando você abrir.' } else { 'Se você não usa logo que liga o PC, marque para não abrir sozinho. O programa continua instalado.' })
            Verificar = {
                param($i)
                if (-not (Test-InicializacaoLigada $i.Dados.E)) { Res 'ok' 'Não abre sozinho' }
                elseif ($i.Dados.Fica) { Res 'ok' 'Mantido: faz parte do som, do touchpad, da segurança ou do anticheat' }
                else { Res 'pendente' 'Abre toda vez que o PC liga' }
            }
            Aplicar = {
                param($i)
                $x = $i.Dados.E
                if ($x.Loja) { Set-Reg $x.Chave $x.Valor 1 }
                else {
                    # Mesmo formato que o Gerenciador de Tarefas grava: 03 + data.
                    [byte[]]$b = @(3, 0, 0, 0) + [BitConverter]::GetBytes([DateTime]::UtcNow.ToFileTimeUtc())
                    Set-Reg $x.Chave $x.Valor $b 'Binary'
                }
            }
        }
    }
    New-ItemApp @{ Id = 'faststartup'; Categoria = 'Inicialização'; Nivel = 'opcional'; Reinicia = $true; Nome = 'Inicialização rápida'
        Porque = 'Com ela, "Desligar" não desliga de verdade e problemas de driver se acumulam. Sem ela, ligar leva alguns segundos a mais.'
        Dados = @{ Bom = 'Desligada'; Ruim = 'Ligada'; Valores = @(, @('HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power', 'HiberbootEnabled', 0, 'DWord', 0)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'ligado'; Categoria = 'Inicialização'; Nome = 'Último reinício'
        Porque = 'Reiniciar limpa a memória e conclui atualizações. "Desligar" nem sempre faz isso.'
        Verificar = {
            $d = [math]::Floor(((Get-Date) - $script:PC.LigadoDesde).TotalDays)
            if ($script:PC.Reinicio) { Res 'aviso' 'O Windows está esperando um reinício para concluir atualizações' 'Use Iniciar > Reiniciar.' }
            elseif ($d -ge 7) { Res 'aviso' "Há $d dias" 'Use Iniciar > Reiniciar.' } else { Res 'ok' "Há $d dia(s)" }
        }
    }

    # =============== PRIVACIDADE E PROPAGANDA ===============
    New-ItemApp @{ Id = 'appsprop'; Categoria = 'Propaganda e rede'; Nivel = 'auto'; Nome = 'Apps e sugestões instalados sem pedir'
        Porque = 'O Windows pode baixar apps patrocinados e mostrar anúncios no Iniciar, nas Configurações e na tela de bloqueio.'
        Dados = @{ Bom = 'Bloqueados'; Ruim = 'Permitidos'; Valores = @(
                @($cdm, 'SilentInstalledAppsEnabled', 0, 'DWord', 1), @($cdm, 'SystemPaneSuggestionsEnabled', 0, 'DWord', 1), @($cdm, 'SoftLandingEnabled', 0, 'DWord', 1),
                @($cdm, 'SubscribedContent-338388Enabled', 0, 'DWord', 1), @($cdm, 'SubscribedContent-338389Enabled', 0, 'DWord', 1), @($cdm, 'SubscribedContent-338393Enabled', 0, 'DWord', 1),
                @($cdm, 'SubscribedContent-353694Enabled', 0, 'DWord', 1), @($cdm, 'SubscribedContent-353696Enabled', 0, 'DWord', 1), @($av, 'Start_IrisRecommendations', 0, 'DWord', 1),
                @('HKCU\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo', 'Enabled', 0, 'DWord', 1)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'bing'; Categoria = 'Propaganda e rede'; Nivel = 'opcional'; Reinicia = $true; Nome = 'Pesquisa da web no menu Iniciar'
        Porque = 'Sem ela a busca mostra só o que está no seu PC, mais direto. Você perde os resultados do Bing no Iniciar.'
        Dados = @{ Bom = 'Desligada'; Ruim = 'Ligada'; Valores = @(, @('HKCU\Software\Policies\Microsoft\Windows\Explorer', 'DisableSearchBoxSuggestions', 1, 'DWord', 0)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'widgets'; Categoria = 'Propaganda e rede'; Nivel = 'opcional'; Reinicia = $true; Nome = 'Widgets (notícias e clima)'
        Porque = 'Mantém processos do Edge abertos o tempo todo. Desligar tira o painel da barra de tarefas.'
        Dados = @{ Bom = 'Desligados'; Ruim = 'Ligados'; Valores = @(, @('HKLM\SOFTWARE\Policies\Microsoft\Dsh', 'AllowNewsAndInterests', 0, 'DWord', 1)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'edgefundo'; Categoria = 'Propaganda e rede'; Nivel = 'opcional'; Nome = 'Edge rodando sem estar aberto'
        Porque = 'O Edge fica na memória para abrir mais rápido. Se não é o seu navegador, é memória perdida. (O Edge passa a mostrar "gerenciado pela organização".)'
        Dados = @{ Bom = 'Bloqueado'; Ruim = 'Permitido'; Valores = @(
                @('HKLM\SOFTWARE\Policies\Microsoft\Edge', 'StartupBoostEnabled', 0, 'DWord', 1), @('HKLM\SOFTWARE\Policies\Microsoft\Edge', 'BackgroundModeEnabled', 0, 'DWord', 1)) }
        Verificar = $script:VerificarReg; Aplicar = $script:AplicarReg
    }
    New-ItemApp @{ Id = 'entrega'; Categoria = 'Propaganda e rede'; Nivel = 'auto'; Nome = 'Sua internet enviando atualizações para estranhos'
        Porque = 'O Windows pode usar seu upload para mandar atualizações a outros PCs da internet, o que sobe o ping.'
        Dados = @{ Chave = 'HKU\S-1-5-20\Software\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Settings' }
        Verificar = { param($i) if ((Get-Reg $i.Dados.Chave 'DownloadMode') -eq 3) { Res 'pendente' 'Ligado: fica só na rede da sua casa' } else { Res 'ok' 'Não envia para a internet' } }
        Aplicar = { param($i) Set-Reg $i.Dados.Chave 'DownloadMode' 1 }
    }
    New-ItemApp @{ Id = 'tcp'; Categoria = 'Propaganda e rede'; Nivel = 'auto'; Nome = 'Ajuste automático da rede'
        Porque = 'Desligar o ajuste automático é uma "dica" antiga que limita a velocidade de download.'
        Verificar = {
            $s = Get-NetTCPSetting -SettingName Internet -ErrorAction SilentlyContinue
            if (-not $s) { return Res 'na' 'Não informado' }
            if ("$($s.AutoTuningLevelLocal)" -eq 'Normal') { Res 'ok' 'Normal' } else { Res 'pendente' "$($s.AutoTuningLevelLocal)" }
        }
        Aplicar = { Set-AjusteTcp 'Normal' }
    }
    New-ItemApp @{ Id = 'cabo'; Categoria = 'Propaganda e rede'; Nome = 'Velocidade da conexão'
        Porque = 'Um cabo ruim derruba uma rede de 1 Gb para 100 Mb sem avisar.'
        Verificar = {
            $a = @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object Status -eq 'Up')
            if (-not $a.Count) { return Res 'na' 'Nenhuma placa de rede ativa' }
            $ruim = @($a | Where-Object { $_.PhysicalMediaType -eq '802.3' -and $_.ReceiveLinkSpeed -le 100000000 -and $_.InterfaceDescription -match 'Gb|Gigabit|2\.5G|I2\d\d' })
            $txt = ($a | ForEach-Object { "$($_.Name): $($_.LinkSpeed)" }) -join '; '
            if ($ruim.Count) { Res 'aviso' $txt 'A placa aceita 1 Gb ou mais, mas conectou a 100 Mb. Troque o cabo (Cat5e ou melhor) ou teste outra porta do roteador.' } else { Res 'ok' $txt }
        }
    }

    # =============== LIMPEZA ===============
    $local = "$($script:PC.Perfil)\AppData\Local"; $win = $env:SystemRoot; $wer = "$env:ProgramData\Microsoft\Windows\WER"
    New-ItemLimpeza 'temp' 'Arquivos temporários seus' 'Sobras de programas com mais de 2 dias.' @("$local\Temp") 2
    New-ItemLimpeza 'tempwin' 'Arquivos temporários do Windows' 'Sobras de instalações com mais de 2 dias.' @("$win\Temp") 2
    New-ItemLimpeza 'erros' 'Relatórios de erro antigos' 'Relatórios com mais de 30 dias.' @("$wer\ReportArchive", "$wer\ReportQueue", "$local\Microsoft\Windows\WER", "$local\CrashDumps", "$win\LiveKernelReports") 30
    New-ItemLimpeza 'wucache' 'Instaladores antigos do Windows Update' 'Atualizações já instaladas, com mais de 30 dias.' @("$win\SoftwareDistribution\Download") 30 'wuauserv'
    New-ItemApp @{ Id = 'lixeira'; Categoria = 'Limpeza'; Nivel = 'opcional'; Definitivo = $true; Nome = 'Esvaziar a Lixeira'
        Porque = 'Não dá para desfazer, então só acontece se você marcar.'
        Verificar = {
            if (-not $script:PC.MesmoUsuario) { return Res 'na' 'Esvazie pela sua conta' }
            $t = 0; foreach ($d in [IO.DriveInfo]::GetDrives()) { if ($d.DriveType -eq 'Fixed' -and $d.IsReady) { $t += [Otimizador.Limpador]::Medir("$($d.Name)`$Recycle.Bin\$($script:Sid)", 0) } }
            if ($t -lt 10MB) { Res 'ok' 'Vazia ou quase' } else { Res 'pendente' (Format-Tamanho $t) }
        }
        Aplicar = { Clear-RecycleBin -Force -ErrorAction Stop }
    }
    New-ItemApp @{ Id = 'windowsold'; Categoria = 'Limpeza'; Nome = 'Versão anterior do Windows'
        Porque = 'A pasta Windows.old ocupa vários GB, mas é ela que permite voltar para a versão anterior.'
        Verificar = {
            if (Test-Path -LiteralPath "$env:SystemDrive\Windows.old") { Res 'aviso' 'Existe uma pasta Windows.old' 'Se está tudo bem com o Windows atual, remova em Arquivos temporários > Instalações anteriores do Windows.' '' 'ms-settings:storagesense' }
            else { Res 'ok' 'Não há' }
        }
    }
    New-ItemApp @{ Id = 'espaco'; Categoria = 'Limpeza'; Nome = 'Espaço livre'
        Porque = 'SSD quase cheio grava mais devagar, e o Windows precisa de folga para atualizar.'
        Verificar = {
            $r = @(); $ruim = $false
            foreach ($d in [IO.DriveInfo]::GetDrives()) {
                if ($d.DriveType -ne 'Fixed' -or -not $d.IsReady -or $d.TotalSize -lt 8GB) { continue }
                $p = [math]::Round(100 * $d.AvailableFreeSpace / $d.TotalSize); $r += "$($d.Name.TrimEnd('\')) $(Format-Tamanho $d.AvailableFreeSpace) livres ($p%)"
                if ($p -lt 10 -or ($d.Name[0] -eq $env:SystemDrive[0] -and $p -lt 15)) { $ruim = $true }
            }
            if ($ruim) { Res 'aviso' ($r -join '; ') 'Veja o que mais ocupa espaço e mova ou desinstale o que não usa.' '' 'ms-settings:storagesense' } else { Res 'ok' ($r -join '; ') }
        }
    }

    # =============== REPAROS (demorados) ===============
    New-ItemApp @{ Id = 'integridade'; Categoria = 'Reparos'; Nivel = 'auto'; Demorado = $true; Definitivo = $true; Nome = 'Arquivos do Windows'
        Porque = 'Procura e conserta arquivos corrompidos do sistema (DISM e SFC). É a parte mais demorada.'
        Verificar = {
            $m = Get-Marca 'integridade'
            if (-not (Test-MarcaRecente $m 30)) { return Res 'pendente' 'Não verificados nos últimos 30 dias' }
            if ($m.resultado -eq 'ok') { Res 'ok' "$($m.texto) ($(([datetime]$m.data).ToString('dd/MM')))" } else { Res 'aviso' $m.texto 'Reinicie e rode o app de novo. Se continuar, use Configurações > Sistema > Recuperação > Corrigir problemas usando o Windows Update.' '' 'ms-settings:recovery' }
        }
        Aplicar = {
            Write-Andamento 'Verificando a imagem do Windows (DISM)...'
            $e = (Repair-WindowsImage -Online -ScanHealth -NoRestart -ErrorAction Stop).ImageHealthState
            $consertou = $false
            if ("$e" -ne 'Healthy') {
                Write-Andamento 'Encontrei problemas. Baixando arquivos bons da Microsoft...'
                $e = (Repair-WindowsImage -Online -RestoreHealth -NoRestart -ErrorAction Stop).ImageHealthState; $consertou = $true
            }
            Write-Andamento 'Verificando cada arquivo do sistema (SFC)...'
            $psi = New-Object Diagnostics.ProcessStartInfo "$env:SystemRoot\System32\sfc.exe", '/scannow'
            $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true; $psi.RedirectStandardOutput = $true; $psi.StandardOutputEncoding = [Text.Encoding]::Unicode
            $p = [Diagnostics.Process]::Start($psi); $s = $p.StandardOutput.ReadToEnd(); $p.WaitForExit()
            $fim = @($s -split '[\r\n]+' | Where-Object { $_.Trim() -and $_ -notmatch '%' } | Select-Object -Last 3) -join ' '
            if ("$e" -eq 'Healthy' -and $p.ExitCode -eq 0) { Set-Marca 'integridade' 'ok' $(if ($consertou) { 'Problemas encontrados e consertados' } else { 'Verificados' }) }
            else { Set-Marca 'integridade' 'problema' "DISM: $e. SFC: $($fim.Trim())" }
        }
    }
    New-ItemApp @{ Id = 'chkdsk'; Categoria = 'Reparos'; Nivel = 'auto'; Demorado = $true; Definitivo = $true; Nome = 'Sistema de arquivos do disco'
        Porque = 'Procura erros no disco C: sem precisar reiniciar.'
        Verificar = {
            $m = Get-Marca 'chkdsk'
            if (-not (Test-MarcaRecente $m 30)) { return Res 'pendente' 'Não verificado nos últimos 30 dias' }
            if ($m.resultado -eq 'ok') { Res 'ok' "Sem erros ($(([datetime]$m.data).ToString('dd/MM')))" }
            else { Res 'aviso' "Encontrou erros: $($m.texto)" 'Faça backup do que é importante. Depois abra o Terminal como administrador, digite chkdsk C: /spotfix, confirme e reinicie.' }
        }
        Aplicar = {
            Write-Andamento 'Verificando o disco C:...'
            $r = "$(Repair-Volume -DriveLetter $env:SystemDrive[0] -Scan -ErrorAction Stop)"
            Set-Marca 'chkdsk' $(if ($r -eq 'NoErrorsFound') { 'ok' } else { 'problema' }) $r
        }
    }
    New-ItemApp @{ Id = 'componentes'; Categoria = 'Reparos'; Nivel = 'auto'; Demorado = $true; Definitivo = $true; Nome = 'Componentes antigos do Windows'
        Porque = 'Remove versões de arquivos que atualizações já substituíram. As atualizações recentes ainda podem ser desinstaladas.'
        Verificar = {
            if ($script:PC.Reinicio) { return Res 'na' 'Há atualização esperando reinício; deixei quieto.' }
            $m = Get-Marca 'componentes'
            if (Test-MarcaRecente $m 30) { Res 'ok' "Limpos em $(([datetime]$m.data).ToString('dd/MM'))" } else { Res 'pendente' 'Não limpos nos últimos 30 dias' }
        }
        Aplicar = {
            Write-Andamento 'Removendo componentes antigos do Windows...'
            Invoke-Programa 'dism.exe' @('/Online', '/Cleanup-Image', '/StartComponentCleanup', '/NoRestart') | Out-Null
            Set-Marca 'componentes' 'ok' ''
        }
    }
    New-ItemApp @{ Id = 'retrim'; Categoria = 'Reparos'; Nivel = 'auto'; Definitivo = $true; Nome = 'TRIM agora nos SSDs'
        Porque = 'Depois da limpeza, avisa o SSD do que ficou livre para ele voltar a gravar rápido.'
        Verificar = {
            $m = Get-Marca 'retrim'
            if (Test-MarcaRecente $m 7) { return Res 'ok' "Feito em $(([datetime]$m.data).ToString('dd/MM'))" }
            if (@(Get-PhysicalDisk -ErrorAction SilentlyContinue | Where-Object MediaType -eq 'SSD').Count) { Res 'pendente' 'Não feito nos últimos 7 dias' } else { Res 'na' 'Nenhum SSD identificado' }
        }
        Aplicar = {
            $ssd = @(Get-PhysicalDisk | Where-Object MediaType -eq 'SSD' | ForEach-Object { "$($_.DeviceId)" })
            $n = 0
            foreach ($p in @(Get-Partition | Where-Object { $_.DriveLetter -and "$($_.DiskNumber)" -in $ssd })) {
                Write-Andamento "TRIM na unidade $($p.DriveLetter):"
                try { Optimize-Volume -DriveLetter $p.DriveLetter -ReTrim -ErrorAction Stop; $n++ } catch { Write-Andamento "$($p.DriveLetter): não aceita TRIM" }
            }
            if (-not $n) { throw 'Nenhuma unidade aceitou o TRIM.' }
            Set-Marca 'retrim' 'ok' "$n"
        }
    }

    # =============== SAÚDE DO PC ===============
    New-ItemApp @{ Id = 'disco'; Categoria = 'Saúde do PC'; Nome = 'Saúde dos discos'
        Porque = 'Disco com defeito trava o PC inteiro e pode levar seus arquivos junto.'
        Verificar = {
            $r = @(); $ruim = $false; $quente = $false
            foreach ($d in @(Get-PhysicalDisk -ErrorAction SilentlyContinue)) {
                $t = "$("$($d.FriendlyName)".Trim()): $(if ("$($d.HealthStatus)" -eq 'Healthy') { 'saudável' } else { "$($d.HealthStatus)" })"
                if ("$($d.HealthStatus)" -ne 'Healthy') { $ruim = $true }
                $c = $d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
                if ($c -and $c.Wear -gt 0) { $t += ", $($c.Wear)% da vida útil usada"; if ($c.Wear -ge 90) { $ruim = $true } }
                if ($c -and $c.Temperature -gt 0) { $t += ", $($c.Temperature) °C"; if ($c.Temperature -ge 75) { $quente = $true } }
                $r += $t
            }
            if (-not $r.Count) { return Res 'na' 'O Windows não informou' }
            if ($ruim) { Res 'aviso' ($r -join '; ') 'Faça backup agora. Disco gasto ou com defeito precisa ser trocado.' }
            elseif ($quente) { Res 'aviso' ($r -join '; ') 'O disco está quente demais e pode ficar lento para se proteger. Melhore a ventilação ou use um dissipador.' }
            else { Res 'ok' ($r -join '; ') }
        }
    }
    New-ItemApp @{ Id = 'ssd'; Categoria = 'Saúde do PC'; Nome = 'Windows no SSD'
        Porque = 'Trocar o HD do sistema por um SSD é a melhoria que mais se sente num PC.'
        Verificar = {
            try { $d = Get-DiscoDoSistema } catch { return Res 'na' 'Não identificado' }
            if (-not $d) { return Res 'na' 'Não identificado' }
            switch ("$($d.MediaType)") {
                'HDD' { Res 'aviso' "O Windows está no HD $($d.FriendlyName)" 'Coloque um SSD para o Windows e os jogos.' }
                'SSD' { Res 'ok' "$("$($d.FriendlyName)".Trim()) ($($d.BusType))" }
                default { Res 'na' 'Tipo do disco não informado' }
            }
        }
    }
    New-ItemApp @{ Id = 'ram'; Categoria = 'Saúde do PC'; Nome = 'Velocidade e canais da memória'
        Porque = 'Memória sem o perfil XMP/EXPO, ou com um pente só, tira FPS principalmente em CS2 e LoL.'
        Verificar = {
            $p = @(Get-CimInstance Win32_PhysicalMemory -ErrorAction SilentlyContinue)
            if (-not $p.Count) { return Res 'na' 'Não informada' }
            $usa = ($p | Measure-Object ConfiguredClockSpeed -Minimum).Minimum; $pode = ($p | Measure-Object Speed -Minimum).Minimum
            if (-not $usa) { return Res 'na' "$($p.Count) pente(s), velocidade não informada" }
            $tipo = switch ([int]$p[0].SMBIOSMemoryType) { 26 { 'DDR4' } 34 { 'DDR5' } 24 { 'DDR3' } default { '' } }
            $t = "$($script:PC.Ram) GB $tipo, $($p.Count) pente(s) a $usa MT/s"; $d = @()
            if ($pode -gt $usa) { $d += "A memória aceita $pode MT/s: ligue o perfil XMP/EXPO (ou DOCP) na BIOS." }
            elseif (-not $script:PC.Portatil -and (($tipo -eq 'DDR4' -and $usa -le 2666) -or ($tipo -eq 'DDR5' -and $usa -le 4800))) { $d += 'Essa é a velocidade de fábrica. Veja na etiqueta do pente se ele é mais rápido e, se for, ligue o XMP/EXPO na BIOS.' }
            if ($p.Count -eq 1) { $d += 'Com um segundo pente igual a memória trabalha em dois canais.' }
            if ($d.Count) { Res 'aviso' $t ($d -join ' ') } else { Res 'ok' $t }
        }
    }
    New-ItemApp @{ Id = 'pesados'; Categoria = 'Saúde do PC'; Nome = 'Programas pesando agora'
        Porque = 'Mostra o que está consumindo processador ou memória neste momento.'
        Verificar = {
            $a = @{}; foreach ($p in Get-Process) { if ($null -ne $p.CPU) { $a[$p.Id] = $p.CPU } }
            $t0 = Get-Date; Start-Sleep -Seconds 3; $seg = ((Get-Date) - $t0).TotalSeconds
            $cpu = @(Get-Process | Where-Object { $_.Id -ne $PID -and $_.Id -ne 0 -and $a.ContainsKey($_.Id) } | ForEach-Object {
                    [pscustomobject]@{ N = $_.ProcessName; P = [math]::Round(100 * ($_.CPU - $a[$_.Id]) / $seg / $script:PC.Threads) } } | Where-Object P -ge 15 | Sort-Object P -Descending)
            $so = Get-CimInstance Win32_OperatingSystem; $livre = [math]::Round(100 * $so.FreePhysicalMemory / $so.TotalVisibleMemorySize)
            $mem = @(Get-Process | Group-Object ProcessName | ForEach-Object { [pscustomobject]@{ N = $_.Name; M = ($_.Group | Measure-Object WorkingSet64 -Sum).Sum } } | Sort-Object M -Descending | Select-Object -First 3)
            $tm = "Memória livre: $livre%. Maiores: $(($mem | ForEach-Object { "$($_.N) $(Format-Tamanho $_.M)" }) -join ', ')"
            if ($cpu.Count) { Res 'aviso' "$(($cpu | ForEach-Object { "$($_.N) usando $($_.P)% do processador" }) -join ', '). $tm" 'Se não é algo que você está usando agora, feche o programa ou passe o antivírus.' }
            elseif ($livre -lt 15) { Res 'aviso' $tm 'Feche o que não está usando. Se isso é comum, vale ter mais memória.' } else { Res 'ok' $tm }
        }
    }
    New-ItemApp @{ Id = 'dispositivos'; Categoria = 'Saúde do PC'; Nome = 'Dispositivos com problema'
        Porque = 'Peça sem driver ou com erro aparece aqui.'
        Verificar = {
            # 22 = desativado de propósito, 45 = desconectado
            $d = @(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode<>0 AND ConfigManagerErrorCode<>22 AND ConfigManagerErrorCode<>45' -ErrorAction SilentlyContinue)
            if ($d.Count) { Res 'aviso' (($d | ForEach-Object { "$(if ($_.Name) { $_.Name } else { "Dispositivo sem nome $($_.PNPDeviceID)" }) (código $($_.ConfigManagerErrorCode))" }) -join '; ') 'Procure o driver em Windows Update > Opções avançadas > Atualizações opcionais ou no site da placa-mãe/notebook.' '' 'ms-settings:windowsupdate-optionalupdates' } else { Res 'ok' 'Nenhum' }
        }
    }
    New-ItemApp @{ Id = 'travamentos'; Categoria = 'Saúde do PC'; Nome = 'Travamentos nos últimos 30 dias'
        Porque = 'Telas azuis, desligamentos repentinos e erros de hardware que o Windows registrou.'
        Verificar = {
            $azul = (Get-EventosRecentes @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WER-SystemErrorReporting'; Id = 1001 }).Count
            $queda = (Get-EventosRecentes @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-Kernel-Power'; Id = 41 }).Count
            $hw = (Get-EventosRecentes @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WHEA-Logger'; Level = 1, 2 }).Count
            $dk = (Get-EventosRecentes @{ LogName = 'System'; ProviderName = 'disk'; Id = 7, 51, 153 }).Count
            if (-not ($azul + $queda + $hw + $dk)) { return Res 'ok' 'Nenhum' }
            $d = @()
            if ($hw) { $d += 'Erro de hardware: volte overclock e XMP ao padrão para testar e confira temperaturas.' }
            if ($dk) { $d += 'Erro de leitura no disco: faça backup e confira o cabo ou o disco.' }
            if ($azul -or $queda) { $d += 'Tela azul ou queda repetida costuma ser driver, memória, fonte ou calor.' }
            Res 'aviso' "$azul tela(s) azul(is), $queda desligamento(s) repentino(s), $hw erro(s) de hardware, $dk erro(s) de disco" ($d -join ' ')
        }
    }
    New-ItemApp @{ Id = 'bateria'; Categoria = 'Saúde do PC'; Nome = 'Desgaste da bateria'
        Porque = 'Compara a carga máxima de hoje com a de fábrica.'
        Verificar = {
            if (-not $script:PC.Portatil) { return Res 'na' 'Este PC não é notebook' }
            $f = @(Get-CimInstance -Namespace root\wmi -ClassName BatteryFullChargedCapacity -ErrorAction SilentlyContinue)[0]
            $p = @(Get-CimInstance -Namespace root\wmi -ClassName BatteryStaticData -ErrorAction SilentlyContinue)[0]
            if (-not $f -or -not $p -or -not $p.DesignedCapacity) { return Res 'na' 'Não informado pela bateria' }
            $s = [math]::Min(100, [math]::Round(100 * $f.FullChargedCapacity / $p.DesignedCapacity))
            if ($s -lt 60) { Res 'aviso' "$s% da capacidade original" 'A bateria está gasta. Considere trocar.' } else { Res 'ok' "$s% da capacidade original" }
        }
    }

    # =============== SEGURANÇA E ATUALIZAÇÕES ===============
    New-ItemApp @{ Id = 'versao'; Categoria = 'Segurança'; Nome = 'Versão do Windows'; Link = 'ms-settings:windowsupdate'
        Porque = 'Versão sem suporte não recebe mais correções de segurança nem de desempenho.'
        Verificar = {
            $f = $script:FimSuporte[$script:PC.Versao]
            if ($script:PC.Edicao -notmatch '^(Core|Professional)' -or -not $f) { return Res 'ok' $script:PC.Windows }
            $d = [datetime]$f
            if ($d -lt (Get-Date)) { Res 'aviso' "$($script:PC.Windows): sem suporte desde $($d.ToString('dd/MM/yyyy'))" 'Atualize para a versão mais nova em Configurações > Windows Update.' '' 'ms-settings:windowsupdate' } else { Res 'ok' "$($script:PC.Windows), com suporte até $($d.ToString('dd/MM/yyyy'))" }
        }
    }
    New-ItemApp @{ Id = 'updates'; Categoria = 'Segurança'; Nome = 'Windows Update em dia'
        Porque = 'A Microsoft lança correções todo mês.'
        Verificar = {
            $u = $null; try { $u = (New-Object -ComObject Microsoft.Update.AutoUpdate).Results.LastInstallationSuccessDate } catch { $u = $null }
            if ((Get-Reg 'HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' 'NoAutoUpdate') -eq 1) { return Res 'aviso' 'Atualizações automáticas bloqueadas por uma política' 'Foi você, sua empresa ou outro otimizador. Abra o Windows Update e procure atualizações.' '' 'ms-settings:windowsupdate' }
            if (-not $u -or $u.Year -lt 2015) { return Res 'na' 'Data não informada' }
            $dias = [math]::Floor(((Get-Date) - $u).TotalDays)
            if ($dias -gt 35) { Res 'aviso' "Última instalação há $dias dias" 'Abra o Windows Update e clique em Verificar se há atualizações.' '' 'ms-settings:windowsupdate' } else { Res 'ok' "Última instalação há $dias dia(s)" }
        }
    }
    New-ItemApp @{ Id = 'antivirus'; Categoria = 'Segurança'; Nivel = 'auto'; Definitivo = $true; Nome = 'Antivírus ligado e atualizado'
        Porque = 'Vírus e mineradores são causa comum de PC lento. Dois antivírus juntos também.'
        Verificar = {
            $outros = @(Get-CimInstance -Namespace root\SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue | Where-Object displayName -notmatch 'Defender' | Select-Object -ExpandProperty displayName -Unique)
            if ($outros.Count -gt 1) { return Res 'aviso' "Mais de um: $($outros -join ', ')" 'Fique com um só e desinstale os outros.' '' 'ms-settings:appsfeatures' }
            $m = Get-MpComputerStatus -ErrorAction SilentlyContinue
            if ($outros.Count -eq 1 -and -not ($m -and $m.RealTimeProtectionEnabled)) { return Res 'ok' $outros[0] }
            if (-not $m -or -not $m.AntivirusEnabled -or -not $m.RealTimeProtectionEnabled) { return Res 'aviso' 'O Microsoft Defender está desligado' 'Ligue a proteção em tempo real.' '' 'windowsdefender://threatsettings' }
            if ($m.AntivirusSignatureAge -gt 3) { Res 'pendente' "Microsoft Defender sem atualizar há $($m.AntivirusSignatureAge) dias" } else { Res 'ok' 'Microsoft Defender ligado e atualizado' }
        }
        Aplicar = {
            Write-Andamento 'Atualizando as definições do antivírus...'
            # O Defender recusa o pedido enquanto já está se atualizando sozinho (0x80070652): espera e confere.
            $fim = (Get-Date).AddMinutes(4)
            while ($true) {
                $erro = $null
                try { Update-MpSignature -ErrorAction Stop } catch { $erro = $_.Exception.Message }
                $m = Get-MpComputerStatus -ErrorAction SilentlyContinue
                if ($m -and $m.AntivirusSignatureAge -le 3) { return }
                if ((Get-Date) -gt $fim) { throw "O Defender não conseguiu se atualizar agora. Tente pelo Windows Update. $erro" }
                Start-Sleep -Seconds 15
            }
        }
    }
    New-ItemApp @{ Id = 'firewall'; Categoria = 'Segurança'; Nome = 'Firewall'
        Porque = 'Desligar o firewall não deixa a internet mais rápida, só deixa o PC exposto.'
        Verificar = {
            $o = @(Get-CimInstance -Namespace root\SecurityCenter2 -ClassName FirewallProduct -ErrorAction SilentlyContinue)
            if ($o.Count) { return Res 'ok' $o[0].displayName }
            $d = @(Get-NetFirewallProfile -ErrorAction SilentlyContinue | Where-Object { "$($_.Enabled)" -eq 'False' })
            if ($d.Count) { Res 'aviso' "Desligado em: $($d.Name -join ', ')" 'Ligue o firewall em todos os perfis.' '' 'windowsdefender://network' } else { Res 'ok' 'Ligado' }
        }
    }
    New-ItemApp @{ Id = 'protecoes'; Categoria = 'Segurança'; Nome = 'Proteções do Windows 11'
        Porque = 'Anticheats como Vanguard e FACEIT podem exigir Secure Boot, TPM ou integridade de memória, então o app nunca desliga essas proteções para ganhar FPS.'
        Verificar = {
            $sb = $null; try { $sb = Confirm-SecureBootUEFI -ErrorAction Stop } catch { $sb = $false }
            $tpm = $false; try { $tpm = (Get-Tpm -ErrorAction Stop).TpmReady } catch { $tpm = $false }
            $dg = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
            $hvci = $dg -and 2 -in @($dg.SecurityServicesRunning); $sn = { param($v) if ($v) { 'ligado' } else { 'desligado' } }
            $t = "Secure Boot $(& $sn $sb), TPM $(& $sn $tpm), integridade de memória $(& $sn $hvci)"
            if ((Get-Reg 'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' 'EnableLUA') -eq 0) { return Res 'aviso' "Controle de Conta de Usuário (UAC) desligado. $t" 'Pesquise "UAC" no Iniciar e volte ao nível padrão.' }
            if ($sb -and $tpm) { Res 'ok' $t } else { Res 'aviso' $t 'Se algum jogo reclamar, ligue Secure Boot e TPM (fTPM/PTT) na BIOS. Se usa BitLocker, tenha a chave de recuperação em mãos antes.' }
        }
    }
}
