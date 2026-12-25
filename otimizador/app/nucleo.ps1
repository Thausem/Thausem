# Núcleo: contexto do PC, leitura/escrita do registro e histórico para desfazer.
# Regra de ouro: toda mudança passa por uma função Set-*, que grava o valor
# anterior no histórico ANTES de mudar qualquer coisa.

$script:PastaDados = Join-Path $env:ProgramData 'ThausemOtimizador'
$script:Sessao = $null
$script:Avisar = $null   # scriptblock que recebe mensagens de andamento

function Write-Andamento([string]$Texto) { if ($script:Avisar) { & $script:Avisar $Texto } }

# ---------- Pasta de dados (só administradores escrevem) ----------
function Initialize-PastaDados {
    if (-not (Test-Path -LiteralPath $script:PastaDados)) { New-Item -ItemType Directory -Path $script:PastaDados -Force | Out-Null }
    $item = Get-Item -LiteralPath $script:PastaDados -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "A pasta $($script:PastaDados) é um atalho. Apague-a e abra o app de novo." }
    # O histórico é lido com poder de administrador, então programas comuns não podem alterá-lo.
    Invoke-Programa 'icacls.exe' @($script:PastaDados, '/setowner', '*S-1-5-32-544', '/T', '/C', '/Q') | Out-Null
    Invoke-Programa 'icacls.exe' @($script:PastaDados, '/inheritance:r', '/grant:r', '*S-1-5-32-544:(OI)(CI)F', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-545:(OI)(CI)RX', '/Q') | Out-Null
    foreach ($p in 'historico', 'relatorios') { New-Item -ItemType Directory -Path (Join-Path $script:PastaDados $p) -Force | Out-Null }
}

function Save-Json($Objeto, [string]$Arquivo) {
    $tmp = "$Arquivo.tmp"
    [IO.File]::WriteAllText($tmp, (ConvertTo-Json -InputObject $Objeto -Depth 8), (New-Object Text.UTF8Encoding $false))
    Move-Item -LiteralPath $tmp -Destination $Arquivo -Force
}
function Read-Json([string]$Arquivo) {
    if (Test-Path -LiteralPath $Arquivo) { [IO.File]::ReadAllText($Arquivo) | ConvertFrom-Json }
}

# Marcas de tarefas demoradas (quando rodou e o que achou), para não repetir à toa.
function Get-Marca([string]$Nome) {
    $m = Read-Json (Join-Path $script:PastaDados 'marcas.json')
    if ($m -and $m.PSObject.Properties[$Nome]) { $m.$Nome }
}
function Set-Marca([string]$Nome, [string]$Resultado, [string]$Texto) {
    $arq = Join-Path $script:PastaDados 'marcas.json'
    $m = Read-Json $arq
    if (-not $m) { $m = New-Object psobject }
    $m | Add-Member -NotePropertyName $Nome -NotePropertyValue ([pscustomobject]@{ data = (Get-Date).ToString('s'); resultado = $Resultado; texto = $Texto }) -Force
    Save-Json $m $arq
}

# ---------- Contexto: quem usa e que máquina é ----------
function Get-UsuarioDaTela {
    # Se o usuário comum digitou a senha de outra conta de administrador, HKCU seria
    # o do administrador. Aqui vale quem está com a área de trabalho aberta.
    $sessao = (Get-Process -Id $PID).SessionId
    foreach ($p in @(Get-CimInstance Win32_Process -Filter "Name='explorer.exe' AND SessionId=$sessao" -ErrorAction SilentlyContinue)) {
        $dono = Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid -ErrorAction SilentlyContinue
        if ($dono -and $dono.Sid -like 'S-1-5-21-*' -or $dono.Sid -like 'S-1-12-1-*') { return $dono.Sid }
    }
    [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
}

function Test-ReinicioPendente {
    foreach ($c in 'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
        'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') {
        if (Test-Chave $c) { return $true }
    }
    $false
}

function Initialize-Contexto {
    $script:Sid = Get-UsuarioDaTela
    $cs = Get-CimInstance Win32_ComputerSystem
    $so = Get-CimInstance Win32_OperatingSystem
    $cpu = @(Get-CimInstance Win32_Processor)[0]
    $cv = 'HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $chassi = @((Get-CimInstance Win32_SystemEnclosure -ErrorAction SilentlyContinue).ChassisTypes)
    $portatil = $cs.PCSystemType -eq 2 -or @($chassi | Where-Object { $_ -in 8, 9, 10, 14, 30, 31, 32 }).Count -gt 0
    $perfil = Get-Reg "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$($script:Sid)" 'ProfileImagePath'
    if (-not $perfil) { $perfil = $env:USERPROFILE }
    $ram = [math]::Round($cs.TotalPhysicalMemory / 1GB)
    $bitlocker = $false
    try { $bitlocker = (Get-BitLockerVolume -MountPoint $env:SystemDrive -ErrorAction Stop).VolumeStatus -ne 'FullyDecrypted' } catch { $bitlocker = $null }
    $script:PC = [pscustomobject]@{
        Nome       = $cs.Name
        Modelo     = ("$($cs.Manufacturer) $($cs.Model)").Trim()
        Portatil   = $portatil
        NaTomada   = [Otimizador.Energia]::NaTomada()
        Windows    = "$($so.Caption -replace '^Microsoft ', '') $(Get-Reg $cv 'DisplayVersion') ($($so.BuildNumber).$(Get-Reg $cv 'UBR'))"
        Versao     = [string](Get-Reg $cv 'DisplayVersion')
        Edicao     = [string](Get-Reg $cv 'EditionID')
        Build      = [int]$so.BuildNumber
        Cpu        = ($cpu.Name -replace '\s+', ' ').Trim()
        Nucleos    = [int]$cpu.NumberOfCores
        Threads    = [int]$cpu.NumberOfLogicalProcessors
        Ram        = $ram
        RamKB      = [int]($cs.TotalPhysicalMemory / 1KB)
        Placas     = @(Get-CimInstance Win32_VideoController | Where-Object { $_.PNPDeviceID -like 'PCI*' -or $_.PNPDeviceID -like 'ACPI*' })
        LigadoDesde = $so.LastBootUpTime
        Fraco      = ($ram -le 8 -or $cpu.NumberOfCores -le 2)
        # Ryzen 9 X3D com dois blocos de núcleos depende do plano Equilibrado para escolher o bloco certo nos jogos.
        X3DDuplo   = $cpu.Name -match 'Ryzen 9 (7900X3D|7950X3D|9900X3D|9950X3D|7945HX3D|9955HX3D)'
        BitLocker  = $bitlocker      # $null = não deu para saber
        Perfil     = $perfil
        MesmoUsuario = ($script:Sid -eq [Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
        Reinicio   = (Test-ReinicioPendente)
    }
}

# ---------- Registro ----------
function Resolve-Chave([string]$Caminho) {
    # HKCU\ vira HKU\<sid>\ de quem está usando o computador.
    $colmeia, $sub = $Caminho -split '\\', 2
    switch ($colmeia) {
        'HKLM' { @('LocalMachine', $sub) }
        'HKCU' { @('Users', "$($script:Sid)\$sub") }
        'HKU' { @('Users', $sub) }
        default { throw "Caminho de registro inválido: $Caminho" }
    }
}
function Open-Chave([string]$Caminho, [bool]$Escrita) {
    $r = Resolve-Chave $Caminho
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($r[0], 'Registry64')
    try { if ($Escrita) { $base.CreateSubKey($r[1]) } else { $base.OpenSubKey($r[1]) } } finally { $base.Dispose() }
}
function Test-Chave([string]$Caminho) {
    $k = Open-Chave $Caminho $false
    if ($k) { $k.Dispose(); $true } else { $false }
}
function Get-Reg([string]$Caminho, [string]$Nome) {
    try { $k = Open-Chave $Caminho $false } catch { return $null }
    if (-not $k) { return $null }
    try { , $k.GetValue($Nome, $null, 'DoNotExpandEnvironmentNames') } finally { $k.Dispose() }
}
function Get-NomesReg([string]$Caminho, [switch]$Subchaves) {
    try { $k = Open-Chave $Caminho $false } catch { return @() }
    if (-not $k) { return @() }
    try { if ($Subchaves) { @($k.GetSubKeyNames()) } else { @($k.GetValueNames() | Where-Object { $_ }) } } finally { $k.Dispose() }
}
function ConvertTo-Guardavel($Valor) {
    if ($Valor -is [byte[]]) { [Convert]::ToBase64String($Valor) } else { $Valor }
}
function ConvertFrom-Guardavel($Valor, [string]$Tipo) {
    switch ($Tipo) {
        'DWord' { [int]$Valor }
        'QWord' { [long]$Valor }
        'Binary' { , [Convert]::FromBase64String($Valor) }
        'MultiString' { , [string[]]@($Valor) }
        default { [string]$Valor }
    }
}
function Test-Igual($A, $B) {
    if ($null -eq $A -or $null -eq $B) { return ($null -eq $A -and $null -eq $B) }
    (@($A) -join '|') -ceq (@($B) -join '|')
}

function Set-Reg([string]$Caminho, [string]$Nome, $Valor, [string]$Tipo = 'DWord') {
    $r = Resolve-Chave $Caminho
    $real = if ($r[0] -eq 'Users') { "HKU\$($r[1])" } else { $Caminho }
    $existiaChave = Test-Chave $real
    $antes = $null; $tipoAntes = $null
    if ($existiaChave) {
        $k = Open-Chave $real $false
        try {
            $antes = $k.GetValue($Nome, $null, 'DoNotExpandEnvironmentNames')
            if ($null -ne $antes) { $tipoAntes = [string]$k.GetValueKind($Nome) }
        } finally { $k.Dispose() }
    }
    if ($null -ne $antes -and $tipoAntes -eq $Tipo -and (Test-Igual $antes $Valor)) { return }
    Add-Historico @{ tipo = 'reg'; caminho = $real; nome = $Nome; antes = (ConvertTo-Guardavel $antes); tipoAntes = $tipoAntes
        depois = (ConvertTo-Guardavel $Valor); tipoDepois = $Tipo; chaveNova = (-not $existiaChave) }
    $k = Open-Chave $real $true
    try { $k.SetValue($Nome, $Valor, $Tipo) } finally { $k.Dispose() }
}

function Remove-Reg([string]$Caminho, [string]$Nome) {
    $antes = Get-Reg $Caminho $Nome
    if ($null -eq $antes) { return }
    $r = Resolve-Chave $Caminho
    $real = if ($r[0] -eq 'Users') { "HKU\$($r[1])" } else { $Caminho }
    $k = Open-Chave $real $true
    try {
        Add-Historico @{ tipo = 'reg'; caminho = $real; nome = $Nome; antes = (ConvertTo-Guardavel $antes); tipoAntes = [string]$k.GetValueKind($Nome)
            depois = $null; tipoDepois = $null; chaveNova = $false }
        $k.DeleteValue($Nome, $false)
    } finally { $k.Dispose() }
}

# ---------- Outras mudanças reversíveis ----------
function Invoke-Programa([string]$Exe, [string[]]$Argumentos) {
    $ErrorActionPreference = 'Continue'   # no PowerShell 5.1, qualquer texto no stderr viraria erro fatal
    $saida = & $Exe @Argumentos 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "$Exe $($Argumentos -join ' ') falhou ($LASTEXITCODE): $($saida.Trim())" }
    $saida
}

# 2 = automático, 3 = manual, 4 = desativado
function Get-InicioServico([string]$Nome) { Get-Reg "HKLM\SYSTEM\CurrentControlSet\Services\$Nome" 'Start' }
function Set-InicioServicoBruto([string]$Nome, [int]$Inicio, [bool]$Atrasado) {
    $modo = switch ($Inicio) { 2 { if ($Atrasado) { 'delayed-auto' } else { 'auto' } } 3 { 'demand' } 4 { 'disabled' } default { throw "Início inválido: $Inicio" } }
    Invoke-Programa 'sc.exe' @('config', $Nome, 'start=', $modo) | Out-Null
}
function Set-InicioServico([string]$Nome, [int]$Inicio, [bool]$Atrasado = $false) {
    $antes = Get-InicioServico $Nome
    if ($null -eq $antes -or $antes -eq $Inicio) { return }
    $atrasadoAntes = [bool](Get-Reg "HKLM\SYSTEM\CurrentControlSet\Services\$Nome" 'DelayedAutostart')
    Add-Historico @{ tipo = 'servico'; nome = $Nome; antes = [int]$antes; atrasadoAntes = $atrasadoAntes; depois = $Inicio }
    Set-InicioServicoBruto $Nome $Inicio $Atrasado
}

function Set-TarefaBruta([string]$Pasta, [string]$Nome, [bool]$Ligada) {
    if ($Ligada) { Enable-ScheduledTask -TaskPath $Pasta -TaskName $Nome -ErrorAction Stop | Out-Null }
    else { Disable-ScheduledTask -TaskPath $Pasta -TaskName $Nome -ErrorAction Stop | Out-Null }
}
function Set-Tarefa([string]$Pasta, [string]$Nome, [bool]$Ligada) {
    Add-Historico @{ tipo = 'tarefa'; pasta = $Pasta; nome = $Nome; ligada = $Ligada }
    Set-TarefaBruta $Pasta $Nome $Ligada
}

function Set-PlacaRede([string]$Placa, [string]$Chave, [string]$Antes, [string]$Valor) {
    # Só vale depois de reiniciar, para não derrubar a internet no meio da otimização.
    Add-Historico @{ tipo = 'placa'; placa = $Placa; chave = $Chave; antes = $Antes; depois = $Valor }
    Set-NetAdapterAdvancedProperty -Name $Placa -RegistryKeyword $Chave -RegistryValue $Valor -NoRestart -ErrorAction Stop
}
function Set-Defender([string]$Opcao, $Valor) {
    Add-Historico @{ tipo = 'defender'; opcao = $Opcao; antes = (Get-MpPreference -ErrorAction Stop).$Opcao; depois = $Valor }
    $p = @{ $Opcao = $Valor }; Set-MpPreference @p -ErrorAction Stop
}
function Set-CompressaoMemoria([bool]$Ligada) {
    Add-Historico @{ tipo = 'compressao'; antes = (-not $Ligada) }
    if ($Ligada) { Enable-MMAgent -MemoryCompression -ErrorAction Stop } else { Disable-MMAgent -MemoryCompression -ErrorAction Stop }
}
function Set-Hibernacao([bool]$Ligada) {
    Add-Historico @{ tipo = 'hibernacao'; antes = (-not $Ligada) }
    Invoke-Programa 'powercfg.exe' @('/hibernate', $(if ($Ligada) { 'on' } else { 'off' })) | Out-Null
}

$script:PlanoThausem = '7a4e5d10-5a1c-4d6e-9b1f-746861757365'
function New-PlanoBruto($Ajustes, [string]$antes) {
    # Parte do Equilibrado, e não do "Desempenho Máximo": assim o Windows continua sabendo
    # separar núcleos rápidos e econômicos nos processadores híbridos.
    Invoke-Programa 'powercfg.exe' @('/duplicatescheme', '381b4222-f694-41f0-9685-ff5bb260df2e', $script:PlanoThausem) | Out-Null
    Invoke-Programa 'powercfg.exe' @('/changename', $script:PlanoThausem, 'Thausem Desempenho', 'Criado pelo Thausem Otimizador') | Out-Null
    # Mantém os tempos de tela e de suspensão que você já usa.
    foreach ($t in @(@('7516b95f-f776-4464-8c53-06167f40cc99', '3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e'), @('238c9fa8-0aad-41ed-83f4-97be242c8f20', '29f6c1db-86da-48c5-9fdb-f2b67b1f44da'))) {
        try { $Ajustes += , @($t[0], $t[1], [Otimizador.Energia]::ValorNaTomada($antes, $t[0], $t[1])) } catch { Write-Andamento 'Tempo de tela não lido' }
    }
    $sem = 0
    foreach ($a in $Ajustes) {
        try { Invoke-Programa 'powercfg.exe' @('/setacvalueindex', $script:PlanoThausem, $a[0], $a[1], "$($a[2])") | Out-Null } catch { $sem++ }
    }
    if ($sem) { "$sem ajustes não existem neste PC" }
}
function New-PlanoThausem($Ajustes) {
    $antes = [Otimizador.Energia]::PlanoAtivo()
    if ((Invoke-Programa 'powercfg.exe' @('/list')) -match $script:PlanoThausem) { Invoke-Programa 'powercfg.exe' @('/delete', $script:PlanoThausem) | Out-Null }
    Add-Historico @{ tipo = 'plano'; antes = $antes; depois = $script:PlanoThausem; criado = $true }
    New-PlanoBruto $Ajustes $antes
    Invoke-Programa 'powercfg.exe' @('/setactive', $script:PlanoThausem) | Out-Null
}

function Set-PlanoEnergia([string]$Guid) {
    Add-Historico @{ tipo = 'plano'; antes = [Otimizador.Energia]::PlanoAtivo(); depois = $Guid }
    Invoke-Programa 'powercfg.exe' @('/setactive', $Guid) | Out-Null
}
function Set-ModoEnergia([string]$Guid) {
    Add-Historico @{ tipo = 'modo'; antes = [Otimizador.Energia]::Modo(); depois = $Guid }
    [Otimizador.Energia]::DefinirModo($Guid)
}
function Set-ValorEnergia([string]$Sub, [string]$Conf, [int]$Valor) {
    $plano = [Otimizador.Energia]::PlanoAtivo()
    Add-Historico @{ tipo = 'energia'; plano = $plano; sub = $Sub; conf = $Conf; antes = [int][Otimizador.Energia]::ValorNaTomada($plano, $Sub, $Conf); depois = $Valor }
    Invoke-Programa 'powercfg.exe' @('/setacvalueindex', $plano, $Sub, $Conf, "$Valor") | Out-Null
    Invoke-Programa 'powercfg.exe' @('/setactive', $plano) | Out-Null
}
# ---------- Opções em arquivo de jogo, no formato "nome" "valor" ----------
function Get-OpcaoTexto([string]$Texto, [string]$Opcao) { if ($Texto -match "`"$([regex]::Escape($Opcao))`"\s+`"([^`"]*)`"") { $Matches[1] } }
function Set-OpcaoTextoBruta([string]$Arquivo, [string]$Opcao, [string]$Valor) {
    # Atalho no lugar do arquivo faria o app, que é administrador, escrever em outro lugar.
    if ((Get-Item -LiteralPath $Arquivo -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "O arquivo é um atalho: $Arquivo" }
    $b = [IO.File]::ReadAllBytes($Arquivo); $bom = $b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF
    $t = [regex]::Replace([IO.File]::ReadAllText($Arquivo), "(`"$([regex]::Escape($Opcao))`"\s+`")[^`"]*(`")", "`${1}$Valor`${2}")
    [IO.File]::WriteAllText($Arquivo, $t, (New-Object Text.UTF8Encoding $bom))
}
function Set-OpcaoTexto([string]$Arquivo, [string]$Opcao, [string]$Valor, [string]$Jogo) {
    $antes = Get-OpcaoTexto ([IO.File]::ReadAllText($Arquivo)) $Opcao
    if ($null -eq $antes) { return }   # nunca cria opção que o jogo não escreveu
    Add-Historico @{ tipo = 'opcaojogo'; arquivo = $Arquivo; nome = $Opcao; antes = $antes; depois = $Valor; jogo = $Jogo }
    Set-OpcaoTextoBruta $Arquivo $Opcao $Valor
}
function Set-Hz([string]$Dispositivo, [int]$Antes, [int]$Hz) {
    Add-Historico @{ tipo = 'monitor'; dispositivo = $Dispositivo; antes = $Antes; depois = $Hz }
    [Otimizador.Tela]::DefinirHz($Dispositivo, $Hz)
}
function Remove-OpcaoBoot([string]$Nome, [string]$Antes) {
    Add-Historico @{ tipo = 'boot'; nome = $Nome; antes = $Antes }
    Invoke-Programa 'bcdedit.exe' @('/deletevalue', '{current}', $Nome) | Out-Null
}
function Set-AjusteTcp([string]$Valor) {
    $antes = [string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal
    Add-Historico @{ tipo = 'tcp'; antes = $antes; depois = $Valor }
    Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal $Valor -ErrorAction Stop
}

# ---------- Histórico ----------
function Start-Sessao($Medidas) {
    $id = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
    $script:Sessao = @{
        arquivo = Join-Path $script:PastaDados "historico\$id.json"
        dados   = [ordered]@{ versao = 1; id = $id; windows = $script:PC.Windows; medidas = $Medidas; registros = @() }
    }
}
function Add-Historico([hashtable]$Registro) {
    if (-not $script:Sessao) { throw 'Nenhuma otimização em andamento: a mudança não foi feita porque não daria para desfazer.' }
    $Registro.desfeito = $false
    $Registro.item = $script:ItemAtual
    $script:Sessao.dados.registros = @($script:Sessao.dados.registros) + $Registro
    Save-Json $script:Sessao.dados $script:Sessao.arquivo
}
function Stop-Sessao { $script:Sessao = $null; $script:ItemAtual = $null }

function Get-Sessoes([switch]$ParaDesfazer) {
    # Mais nova primeiro.
    $lista = foreach ($a in @(Get-ChildItem -LiteralPath (Join-Path $script:PastaDados 'historico') -Filter '*.json' -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
        try { $d = Read-Json $a.FullName } catch { Write-Andamento "Histórico ilegível: $($a.Name)"; continue }
        [pscustomobject]@{ Arquivo = $a.FullName; Dados = $d; Restam = @($d.registros | Where-Object { $_ -and -not $_.desfeito }).Count }
    }
    if ($ParaDesfazer) { @($lista | Where-Object { $_.Restam -gt 0 }) } else { @($lista) }
}

function Undo-Registro($r) {
    # Devolve $null se desfez, ou um texto quando deixou como está de propósito.
    switch ($r.tipo) {
        'reg' {
            $agora = ConvertTo-Guardavel (Get-Reg $r.caminho $r.nome)
            if (-not (Test-Igual $agora $r.depois) -and -not (Test-Igual $agora $r.antes)) { return "$($r.nome): você mudou depois; mantive o seu valor." }
            if (Test-Igual $agora $r.antes) { return $null }   # já está como era
            $k = Open-Chave $r.caminho $true
            try {
                if ($null -eq $r.tipoAntes) { $k.DeleteValue($r.nome, $false) }
                else { $k.SetValue($r.nome, (ConvertFrom-Guardavel $r.antes $r.tipoAntes), $r.tipoAntes) }
                $vazia = $k.ValueCount -eq 0 -and $k.SubKeyCount -eq 0
            } finally { $k.Dispose() }
            if ($r.chaveNova -and $vazia) {
                $p = Resolve-Chave $r.caminho
                $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($p[0], 'Registry64')
                try { $base.DeleteSubKey($p[1], $false) } catch { Write-Andamento "Chave vazia mantida: $($r.caminho)" } finally { $base.Dispose() }
            }
        }
        'servico' { if ((Get-InicioServico $r.nome) -ne $r.antes) { Set-InicioServicoBruto $r.nome $r.antes $r.atrasadoAntes } }
        # Históricos da primeira versão não tinham "ligada": lá as tarefas só eram ligadas.
        'tarefa' {
            $ligar = -not ($null -eq $r.ligada -or $r.ligada)
            $t = Get-ScheduledTask -TaskPath $r.pasta -TaskName $r.nome -ErrorAction SilentlyContinue
            if ($t -and (($t.State -ne 'Disabled') -ne $ligar)) { Set-TarefaBruta $r.pasta $r.nome $ligar }
        }
        'placa' { Set-NetAdapterAdvancedProperty -Name $r.placa -RegistryKeyword $r.chave -RegistryValue $r.antes -NoRestart -ErrorAction Stop }
        'defender' { $p = @{ $r.opcao = $r.antes }; Set-MpPreference @p -ErrorAction Stop }
        'compressao' { if ($r.antes) { Enable-MMAgent -MemoryCompression -ErrorAction Stop } else { Disable-MMAgent -MemoryCompression -ErrorAction Stop } }
        'hibernacao' { Invoke-Programa 'powercfg.exe' @('/hibernate', $(if ($r.antes) { 'on' } else { 'off' })) | Out-Null }
        'plano' {
            Invoke-Programa 'powercfg.exe' @('/setactive', $r.antes) | Out-Null
            if ($r.criado -and (Invoke-Programa 'powercfg.exe' @('/list')) -match $r.depois) { Invoke-Programa 'powercfg.exe' @('/delete', $r.depois) | Out-Null }
        }
        'modo' { [Otimizador.Energia]::DefinirModo($r.antes) }
        'energia' {
            Invoke-Programa 'powercfg.exe' @('/setacvalueindex', $r.plano, $r.sub, $r.conf, "$($r.antes)") | Out-Null
            Invoke-Programa 'powercfg.exe' @('/setactive', [Otimizador.Energia]::PlanoAtivo()) | Out-Null
        }
        'monitor' {
            $m = [Otimizador.Tela]::Listar() | Where-Object { $_.Dispositivo -eq $r.dispositivo }
            if ($m -and $m.Hz -ne $r.antes) { [Otimizador.Tela]::DefinirHz($r.dispositivo, $r.antes) }
        }
        'opcaojogo' {
            if (-not (Test-Path -LiteralPath $r.arquivo)) { return "$($r.nome): o arquivo do jogo não existe mais." }
            $agora = Get-OpcaoTexto ([IO.File]::ReadAllText($r.arquivo)) $r.nome
            if ($agora -eq $r.antes) { return $null }
            if ($agora -ne $r.depois) { return "$($r.nome): você mudou depois; mantive o seu valor." }
            if (Get-Process -Name $r.jogo -ErrorAction SilentlyContinue) { throw "Feche o jogo ($($r.jogo)) e desfaça de novo." }
            Set-OpcaoTextoBruta $r.arquivo $r.nome $r.antes
        }
        'boot' { Invoke-Programa 'bcdedit.exe' @('/set', '{current}', $r.nome, $r.antes) | Out-Null }
        'tcp' { Set-NetTCPSetting -SettingName Internet -AutoTuningLevelLocal $r.antes -ErrorAction Stop }
        default { throw "Tipo de histórico desconhecido: $($r.tipo)" }
    }
    $null
}

function Undo-Sessao($Sessao, [string]$SomenteItem) {
    $regs = @($Sessao.Dados.registros)
    $ok = 0; $falhas = @(); $mantidos = @()
    for ($i = $regs.Count - 1; $i -ge 0; $i--) {
        $r = $regs[$i]
        if ($r.desfeito -or ($SomenteItem -and $r.item -ne $SomenteItem)) { continue }
        try {
            $nota = Undo-Registro $r
            $r.desfeito = $true
            if ($nota) { $mantidos += $nota } else { $ok++ }
        } catch { $falhas += "$($r.item): $($_.Exception.Message)" }
        Save-Json $Sessao.Dados $Sessao.Arquivo
    }
    [Otimizador.Sistema]::Avisar('ImmersiveColorSet')
    [pscustomobject]@{ Desfeitos = $ok; Falhas = $falhas; Mantidos = $mantidos }
}

function New-PontoRestauracao {
    # Rede de segurança extra: ponto de restauração do próprio Windows.
    $chave = 'HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore'
    $antes = Get-Reg $chave 'SystemRestorePointCreationFrequency'
    $k = Open-Chave $chave $true
    try {
        Enable-ComputerRestore -Drive "$env:SystemDrive\" -ErrorAction Stop
        $k.SetValue('SystemRestorePointCreationFrequency', 0, 'DWord')   # senão o Windows só aceita um por dia
        Checkpoint-Computer -Description 'Antes do Thausem Otimizador' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop -WarningAction Stop
    } finally {
        if ($null -eq $antes) { $k.DeleteValue('SystemRestorePointCreationFrequency', $false) } else { $k.SetValue('SystemRestorePointCreationFrequency', $antes, 'DWord') }
        $k.Dispose()
    }
}

function Format-Tamanho([double]$Bytes) {
    if ($Bytes -ge 1GB) { '{0:N1} GB' -f ($Bytes / 1GB) } else { '{0:N0} MB' -f ($Bytes / 1MB) }
}
function Format-Conta([int]$N, [string]$Um, [string]$Varios) { "$N $(if ($N -eq 1) { $Um } else { $Varios })" }
