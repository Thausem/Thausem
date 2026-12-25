# Thausem Otimizador. Abra pelo Otimizar-Windows.bat.
#   sem parâmetros   abre a janela
#   -Analisar        só mostra o diagnóstico, no terminal
#   -Automatico      analisa e corrige tudo que é automático, sem perguntar
#   -Modo            seguro, profissional (padrão) ou maximo
#   -SemReparos      com -Automatico, pula as etapas demoradas (DISM, SFC, chkdsk)
#   -Desfazer        desfaz a última otimização
param([switch]$Analisar, [switch]$Automatico, [switch]$SemReparos, [switch]$Desfazer, [ValidateSet('seguro', 'profissional', 'maximo')][string]$Modo = 'profissional')

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$terminal = $Analisar -or $Automatico -or $Desfazer

function Show-Erro([string]$Texto) {
    if ($terminal) { [Console]::Error.WriteLine($Texto); return }
    Add-Type -AssemblyName PresentationFramework
    [void][Windows.MessageBox]::Show($Texto, 'Thausem Otimizador', 'OK', 'Error')
}

$trava = $null; $dono = $false
try {
    if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or [Environment]::OSVersion.Version.Build -lt 22000) { throw 'Este app foi feito para o Windows 11.' }
    if (-not [Environment]::Is64BitProcess) { throw 'Abra pelo Otimizar-Windows.bat (o PowerShell de 32 bits não serve).' }
    $eu = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $eu.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'O app precisa de permissão de administrador. Abra pelo Otimizar-Windows.bat e clique em Sim.' }
    $trava = New-Object Threading.Mutex $false, 'Global\ThausemOtimizador'
    try { $dono = $trava.WaitOne(0) } catch [Threading.AbandonedMutexException] { $dono = $true }
    if (-not $dono) { throw 'O Otimizador já está aberto.' }

    . "$PSScriptRoot\carregar.ps1"
    if (-not $terminal) {
        . "$PSScriptRoot\janela.ps1"
        Show-Janela
        exit 0
    }

    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $script:Avisar = { param($t) Write-Host "  $t" -ForegroundColor DarkGray }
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
