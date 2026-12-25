# Tweaks avançados. Só entra o que tem efeito conhecido e volta pelo Desfazer; os mitos estão no LEIA-ME, com o motivo.

$script:LatenciaRede = '*InterruptModeration', '*FlowControl'
function Get-LatenciaRede {
    foreach ($a in @(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' -and $_.PhysicalMediaType -eq '802.3' })) {
        foreach ($p in @(Get-NetAdapterAdvancedProperty -Name $a.Name -ErrorAction SilentlyContinue | Where-Object RegistryKeyword -in $script:LatenciaRede)) {
            $v = "$(@($p.RegistryValue)[0])"
            if ($v -and $v -ne '0' -and '0' -in @($p.ValidRegistryValues)) { [pscustomobject]@{ Placa = $a.Name; Chave = $p.RegistryKeyword; Nome = $p.DisplayName; Valor = $v } }
        }
    }
}
function Get-UsbComEconomia { Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable -ErrorAction SilentlyContinue | Where-Object { $_.Enable -and $_.InstanceName -like 'USB\*' } }

function Get-CatalogoTweaks {
    $mesa = if ($script:PC.Portatil) { 'opcional' } else { 'extremo' }
    $wu = 'HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'

    New-ItemReg 'timer' 'Processador e núcleo' 'extremo' 'Temporizador preciso para todos os programas' 'O Windows 11 deixa cada programa com um relógio próprio, às vezes impreciso. Com isto, o Turbo consegue pedir 0,5 ms para o PC inteiro. Ajuda na regularidade dos quadros em alguns jogos; não aumenta o FPS médio.' 'Vale para todos' 'Um para cada programa' @(, @('HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\kernel', 'GlobalTimerResolutionRequests', 1, 'DWord', 0))
    New-ItemApp @{ Id = 'fth'; Categoria = 'Processador e núcleo'; Nivel = 'pro'; Reinicia = $true; Nome = 'Modo de tolerância a travamentos (Fault Tolerant Heap)'
        Porque = 'Quando um jogo trava algumas vezes, o Windows passa a rodá-lo com uma proteção de memória mais lenta, sem avisar e para sempre. Desliga isso e esquece os programas já marcados.'
        Dados = @{ C = 'HKLM\SOFTWARE\Microsoft\FTH'; Valores = @(, @('HKLM\SOFTWARE\Microsoft\FTH', 'Enabled', 0, 'DWord', 1)) }
        Verificar = {
            param($i)
            if (-not (Test-Chave $i.Dados.C)) { return Res 'na' 'Este Windows não tem' }
            $n = @(Get-NomesReg "$($i.Dados.C)\State").Count
            if ((Get-Reg $i.Dados.C 'Enabled') -eq 0) { Res 'ok' 'Desligado' } else { Res 'pendente' "Ligado$(if ($n) { ", com $(Format-Conta $n 'programa marcado' 'programas marcados')" })" }
        }
        Aplicar = {
            param($i)
            if (@(Get-NomesReg "$($i.Dados.C)\State").Count) { Start-Process rundll32.exe -ArgumentList 'fthsvc.dll,FthSysprepSpecialize' -Wait -WindowStyle Hidden }   # forma documentada de zerar a lista
            & $script:AplicarReg $i
        }
    }
    New-ItemReg 'driverupdate' 'Jogos e tela' 'extremo' 'Windows Update trocando o driver de vídeo' 'O Windows Update costuma pôr um driver AMD mais velho por cima do que você instalou, e o AMD Software para de abrir. As atualizações de segurança continuam, mas os drivers passam a ser por sua conta. Também impede o PC de reiniciar sozinho com você usando.' 'Bloqueado' 'Permitido' @(
        @($wu, 'ExcludeWUDriversInQualityUpdate', 1, 'DWord', 0), @("$wu\AU", 'NoAutoRebootWithLoggedOnUsers', 1, 'DWord', 0))

    # Quem já gravou pela Game Bar provavelmente quer continuar gravando.
    $gravou = @(Get-ChildItem -LiteralPath (Join-Path $script:PC.Perfil 'Videos\Captures') -Filter *.mp4 -ErrorAction SilentlyContinue).Count -gt 0
    New-ItemReg 'gamebar' 'Jogos e tela' $(if ($gravou) { 'opcional' } else { 'extremo' }) 'Captura de jogos da Game Bar' 'O gravador do Windows acompanha todo jogo que abre, mesmo sem gravar. Desligado, Win+Alt+R para de funcionar; OBS e AMD Software continuam gravando.' 'Desligada' $(if ($gravou) { 'Ligada, e você já gravou por ela' } else { 'Ligada, sem nenhuma gravação sua' }) @(
        @('HKCU\System\GameConfigStore', 'GameDVR_Enabled', 0, 'DWord', 1), @('HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR', 'AppCaptureEnabled', 0, 'DWord', 1)) $false

    New-ItemApp @{ Id = 'usbenergia'; Categoria = 'Jogos e tela'; Nivel = $mesa; Nome = 'USB que dorme para economizar'
        Porque = 'O Windows pode desligar portas USB paradas. Isso causa mouse que demora a responder e fone ou controle que some por um instante.'
        Verificar = { $u = @(Get-UsbComEconomia); if ($u.Count) { Res 'pendente' "$(Format-Conta $u.Count 'dispositivo pode' 'dispositivos podem') ser desligado pelo Windows" } else { Res 'ok' 'Nenhum dorme' } }
        Aplicar = { foreach ($u in @(Get-UsbComEconomia)) { Set-EconomiaUsb $u.InstanceName $false } }
    }
    New-ItemApp @{ Id = 'latenciarede'; Categoria = 'Propaganda e rede'; Nivel = $mesa; Reinicia = $true; Nome = 'Placa de rede sem juntar pacotes'
        Porque = 'Para poupar processador, a placa segura os pacotes e avisa o Windows de vez em quando. Avisar na hora tira uma fração de milissegundo e deixa o ping mais constante. Em downloads muito rápidos usa um pouco mais de processador.'
        Verificar = { $e = @(Get-LatenciaRede); if ($e.Count) { Res 'pendente' "Segurando: $(($e | ForEach-Object Nome | Select-Object -Unique) -join ', ')" } else { Res 'ok' 'Avisa na hora, ou sem rede por cabo' } }
        Aplicar = { foreach ($e in @(Get-LatenciaRede)) { Set-PlacaRede $e.Placa $e.Chave $e.Valor '0' } }
    }

    # Gravadores de diagnóstico que ligam junto com o Windows. Só os de telemetria e os que os serviços desligados usavam.
    $raiz = 'HKLM\SYSTEM\CurrentControlSet\Control\WMI\Autologger'
    $logs = @(Get-NomesReg $raiz -Subchaves | Where-Object { $_ -in 'AutoLogger-Diagtrack-Listener', 'Diagtrack-Listener', 'SQMLogger', 'CloudExperienceHostOobe', 'LwtNetLog', 'WdiContextLog', 'WiFiSession' -and $null -ne (Get-Reg "$raiz\$_" 'Start') })
    if ($logs.Count) { New-ItemReg 'rastros' 'Serviços e tarefas' 'extremo' 'Gravadores de diagnóstico' 'Registram rede e uso o tempo todo para relatórios que ninguém lê. O registro de erros do Windows continua.' 'Desligados' "Ligados: $($logs -join ', ')" @($logs | ForEach-Object { , @("$raiz\$_", 'Start', 0, 'DWord', 0) }) }

    New-ItemReg 'nomescurtos' 'Memória e disco' 'pro' 'Nomes de arquivo do tempo do MS-DOS' 'Para cada arquivo novo o Windows ainda cria um segundo nome curto (PROGRA~1), o que pesa em pastas com milhares de arquivos.' 'Não cria mais' 'Cria nos discos que pedem' @(, @('HKLM\SYSTEM\CurrentControlSet\Control\FileSystem', 'NtfsDisable8dot3NameCreation', 1, 'DWord', 2))
    New-ItemReg 'desligarrapido' 'Inicialização' 'pro' 'Desligar sem demora' 'Espera menos por programas e serviços que não respondem na hora de desligar. Programa com arquivo não salvo continua perguntando.' 'Espera curta' 'Espera longa' @(
        @('HKLM\SYSTEM\CurrentControlSet\Control', 'WaitToKillServiceTimeout', '2500', 'String', '5000'), @('HKCU\Control Panel\Desktop', 'WaitToKillAppTimeout', '5000', 'String', '20000'))
    New-ItemReg 'distracoes' 'Propaganda e rede' 'pro' 'Destaques na busca e avisos de conta no Iniciar' 'Tira as figuras e notícias da busca, que ele baixa da internet toda vez, e os avisos para assinar serviços da Microsoft.' 'Desligados' 'Ligados' @(
        @('HKCU\Software\Microsoft\Windows\CurrentVersion\SearchSettings', 'IsDynamicSearchBoxEnabled', 0, 'DWord', 1),
        @('HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced', 'Start_AccountNotifications', 0, 'DWord', 1)) $false
    if (Test-Chave 'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe') {
        New-ItemReg 'chromefundo' 'Serviços e tarefas' 'extremo' 'Chrome rodando depois de fechado' 'O Chrome continua na memória depois que você fecha a janela. (Ele passa a mostrar "gerenciado pela sua organização".)' 'Bloqueado' 'Permitido' @(, @('HKLM\SOFTWARE\Policies\Google\Chrome', 'BackgroundModeEnabled', 0, 'DWord', 1)) $false
    }
    New-ItemReg 'volumecall' 'Interface' 'opcional' 'Windows abaixando o jogo durante chamadas' 'Quando alguém fala numa chamada, o Windows pode baixar o volume do resto em 80%. É gosto pessoal.' 'Não mexe no volume' 'Abaixa os outros sons' @(, @('HKCU\Software\Microsoft\Multimedia\Audio', 'UserDuckingPreference', 3, 'DWord', 1)) $false
}
