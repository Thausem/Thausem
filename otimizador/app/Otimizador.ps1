# Thausem Turbo Boost. Abra pelo Turbo-Boost.bat.
#   sem parâmetros   abre a janela
#   -Analisar        só mostra o diagnóstico, no terminal
#   -Automatico      analisa e corrige tudo que é automático, sem perguntar
#   -Modo            seguro, profissional, maximo ou extremo (padrão)
#   -SemReparos      com -Automatico, pula as etapas demoradas (DISM, SFC, chkdsk)
#   -Desfazer        desfaz a última otimização
#   -Turbo           ligar, desligar, automatico (liga ao abrir um jogo) ou manual
param([switch]$Analisar, [switch]$Automatico, [switch]$SemReparos, [switch]$Desfazer, [ValidateSet('seguro', 'profissional', 'maximo', 'extremo')][string]$Modo = 'extremo', [ValidateSet('ligar', 'desligar', 'automatico', 'manual')][string]$Turbo)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$terminal = $Analisar -or $Automatico -or $Desfazer -or $Turbo

function Show-Erro([string]$Texto) {
    if ($terminal) { [Console]::Error.WriteLine($Texto); return }
    Add-Type -AssemblyName PresentationFramework
    [void][Windows.MessageBox]::Show($Texto, 'Thausem Turbo Boost', 'OK', 'Error')
}

$trava = $null; $dono = $false
try {
    if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or [Environment]::OSVersion.Version.Build -lt 22000) { throw 'Este app foi feito para o Windows 11.' }
    if (-not [Environment]::Is64BitProcess) { throw 'Abra pelo Turbo-Boost.bat (o PowerShell de 32 bits não serve).' }
    $eu = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $eu.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'O app precisa de permissão de administrador. Abra pelo Turbo-Boost.bat e clique em Sim.' }
    $trava = New-Object Threading.Mutex $false, 'Global\ThausemOtimizador'
    try { $dono = $trava.WaitOne(0) } catch [Threading.AbandonedMutexException] { $dono = $true }
    if (-not $dono) { throw 'O app já está aberto.' }

    . "$PSScriptRoot\carregar.ps1"
    if (Repair-Turbo) { Write-Verbose 'Turbo interrompido: estado normal restaurado.' }
    if (-not $terminal) {
        . "$PSScriptRoot\janela.ps1"
        Show-Janela
        exit 0
    }

    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $script:Avisar = { param($t) Write-Host "  $t" -ForegroundColor DarkGray }
    if ($Turbo) {
        switch ($Turbo) { 'ligar' { Send-Turbo $true } 'desligar' { Send-Turbo $false } 'automatico' { Set-TurboAutomatico $true } 'manual' { Set-TurboAutomatico $false } }
        $e = Get-EstadoTurbo
        Write-Host "Turbo $(if ($e.Ligado) { 'ligado' } else { 'desligado' }). Automático: $(if ($e.Automatico) { 'sim' } else { 'não' })."
        exit 0
    }
    if ((Get-EstadoTurbo).Ligado) { throw 'Desligue o Turbo antes: com ele ligado, a análise veria o PC em força total.' }
    if ($Desfazer) {
        $s = @(Get-Sessoes -ParaDesfazer)
        if (-not $s.Count) { Write-Host 'Não há nada para desfazer.'; exit 0 }
        $script:Sid = Get-UsuarioDaTela
        $u = Undo-Sessao $s[0]
        Write-Host "Desfeito: $($u.Desfeitos)"; $u.Mantidos | ForEach-Object { Write-Host "Mantido: $_" }; $u.Falhas | ForEach-Object { Write-Host "Falhou: $_" }
        exit [int]($u.Falhas.Count -gt 0)
    }
    Invoke-Analise
    if ($Automatico) { $resumo = Invoke-Otimizacao (Get-IdsAutomaticos $Modo -SemDemorados:$SemReparos) }
    Write-Host "`n$($script:PC.Windows)`n$(Get-ResumoPC)"
    Write-Host "`nMedições" -ForegroundColor Cyan; $script:Comparacao | ForEach-Object { Write-Host "  $($_.Nome): $($_.Texto)" }
    foreach ($g in $script:Resultados | Group-Object Categoria) {
        Write-Host "`n$($g.Name)" -ForegroundColor Cyan
        foreach ($r in $g.Group) {
            $m = if ($r.Fase) { $r.Fase } elseif ($r.Estado -eq 'pendente') { if ($r.Nivel -eq 'auto') { 'corrigir' } else { $r.Nivel } } else { $r.Estado }
            Write-Host ("  [{0}] {1}: {2} {3} {4}" -f $m, $r.Nome, $r.Atual, $r.Nota, $r.Dica).TrimEnd()
        }
    }
    if ($Automatico) {
        Write-Host "`n$($resumo.Feitos) feitos, $($resumo.Falhas) falhas, $($resumo.Pulados) pulados. Ponto de restauração: $($resumo.PontoRestauracao)."
        if ($resumo.Reiniciar) { Write-Host 'Reinicie o PC para concluir.' }
        exit [int]($resumo.Falhas -gt 0)
    }
    exit 0
} catch {
    Show-Erro "$($_.Exception.Message)`n`n$($_.InvocationInfo.PositionMessage)"
    exit 1
} finally { if ($dono) { $trava.ReleaseMutex() } }
