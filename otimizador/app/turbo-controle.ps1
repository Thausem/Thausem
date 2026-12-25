# Liga, desliga e instala o Turbo a partir da janela ou do terminal.
$script:PastaTurbo = Join-Path $env:ProgramFiles 'Thausem Otimizador'
$script:TarefaTurbo = 'Thausem Turbo'

function Test-TurboRodando {
    $m = $null
    if ([Threading.Mutex]::TryOpenExisting('Global\ThausemTurbo', [ref]$m)) { $m.Dispose(); $true } else { $false }
}
function Repair-Turbo {
    # Se faltou luz com o Turbo ligado, devolve o que ficou mudado.
    if ((Test-TurboRodando) -or -not (Test-Path -LiteralPath (Join-Path $script:PastaDados 'turbo.txt'))) { return $false }
    if (-not ('Otimizador.Turbo' -as [type])) { Add-Type -TypeDefinition ([IO.File]::ReadAllText("$PSScriptRoot\turbo.cs")) -ReferencedAssemblies System, System.Core, System.Drawing, System.Windows.Forms, System.ServiceProcess }
    [Otimizador.Turbo]::RestaurarSobra($script:PastaDados)
}
function Get-EstadoTurbo {
    $a = Join-Path $script:PastaDados 'turbo.txt'
    $e = [pscustomobject]@{ Ligado = $false; Nome = ''; Processos = 0; Servicos = 0; Plano = $false; Automatico = (Test-Path -LiteralPath (Join-Path $script:PastaDados 'turbo-automatico')) }
    try { $l = [IO.File]::ReadAllLines($a) } catch { return $e }
    $e.Ligado = $true
    foreach ($x in $l) {
        $c, $v = $x -split '=', 2
        switch ($c) { 'nome' { $e.Nome = $v } 'servico' { $e.Servicos++ } 'plano' { $e.Plano = [bool]$v } 'processo' { if (-not $v.EndsWith('|1')) { $e.Processos++ } } }
    }
    $e
}
function Install-Turbo {
    New-Item -ItemType Directory -Path $script:PastaTurbo -Force | Out-Null
    foreach ($f in 'turbo.ps1', 'turbo.cs') { Copy-Item -LiteralPath "$PSScriptRoot\$f" -Destination $script:PastaTurbo -Force; Unblock-File -LiteralPath "$($script:PastaTurbo)\$f" }
    # O plano de força total só é usado durante o jogo, então criá-lo não muda nada agora.
    if (-not ((Invoke-Programa 'powercfg.exe' @('/list')) -match $script:PlanoThausem)) { New-PlanoBruto $script:AjustesPlano ([Otimizador.Energia]::PlanoAtivo()) | Out-Null }
}
function Get-ArgumentosTurbo { "-NoProfile -ExecutionPolicy Bypass -STA -WindowStyle Hidden -File `"$($script:PastaTurbo)\turbo.ps1`"" }
function Start-ProcessoTurbo {
    if (Test-TurboRodando) { return }
    Install-Turbo
    Remove-Item -LiteralPath (Join-Path $script:PastaDados 'turbo-erro.txt') -ErrorAction SilentlyContinue
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList (Get-ArgumentosTurbo)
    $fim = (Get-Date).AddSeconds(25)
    while (-not (Test-TurboRodando)) {
        if ((Get-Date) -gt $fim) { $e = Join-Path $script:PastaDados 'turbo-erro.txt'; throw "O Turbo não abriu. $(if (Test-Path $e) { [IO.File]::ReadAllText($e) })" }
        Start-Sleep -Milliseconds 200
    }
}
function Send-Turbo([bool]$Ligar) {
    if (-not $Ligar -and -not (Test-TurboRodando)) { [void](Repair-Turbo); return }
    if ($Ligar) { Start-ProcessoTurbo }
    $nome = if ($Ligar) { 'Global\ThausemTurbo.Ligar' } else { 'Global\ThausemTurbo.Desligar' }
    # O processo cria os avisos logo depois da trava.
    foreach ($n in 1..50) { $h = $null; if ([Threading.EventWaitHandle]::TryOpenExisting($nome, [ref]$h)) { break }; Start-Sleep -Milliseconds 100 }
    if (-not $h) { throw 'O Turbo não respondeu.' }
    [void]$h.Set(); $h.Dispose()
    $fim = (Get-Date).AddSeconds(30)
    while ((Get-EstadoTurbo).Ligado -ne $Ligar) { if ((Get-Date) -gt $fim) { throw 'O Turbo não respondeu.' }; Start-Sleep -Milliseconds 200 }
}
function Set-TurboAutomatico([bool]$Ligar) {
    $marca = Join-Path $script:PastaDados 'turbo-automatico'
    if ($Ligar) {
        $eu = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
        if ($eu -ne (Get-UsuarioDaTela)) { throw 'O automático precisa que a sua própria conta do Windows seja de administrador. O botão Ligar Turbo funciona mesmo assim.' }
        Install-Turbo
        $a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument (Get-ArgumentosTurbo)
        $g = New-ScheduledTaskTrigger -AtLogOn -User ([Security.Principal.WindowsIdentity]::GetCurrent().Name)
        $p = New-ScheduledTaskPrincipal -UserId $eu -LogonType Interactive -RunLevel Highest
        $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $script:TarefaTurbo -Action $a -Trigger $g -Principal $p -Settings $s -Force -ErrorAction Stop | Out-Null
        [IO.File]::WriteAllText($marca, '')
        Start-ProcessoTurbo
    } else {
        Remove-Item -LiteralPath $marca -ErrorAction SilentlyContinue   # o processo sai sozinho quando não tiver mais o que fazer
        Unregister-ScheduledTask -TaskName $script:TarefaTurbo -Confirm:$false -ErrorAction SilentlyContinue
    }
}
