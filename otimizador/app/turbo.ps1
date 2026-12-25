# Processo do Turbo. Roda da pasta Arquivos de Programas, onde só administradores escrevem.
$ErrorActionPreference = 'Stop'
# Prioridade alta: precisa agir mesmo com o processador lotado. Ele quase não usa processador.
[Diagnostics.Process]::GetCurrentProcess().PriorityClass = 'High'
$dados = Join-Path $env:ProgramData 'ThausemOtimizador'
try {
    Add-Type -TypeDefinition ([IO.File]::ReadAllText("$PSScriptRoot\turbo.cs")) -ReferencedAssemblies System, System.Core, System.Drawing, System.Windows.Forms, System.ServiceProcess
    [GC]::Collect()
    [Otimizador.Turbo]::Rodar($dados)
} catch {
    [IO.File]::WriteAllText("$dados\turbo-erro.txt", "$(Get-Date -Format s) $($_.Exception.ToString())")
    exit 1
}
