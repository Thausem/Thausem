# TEMPORÁRIO: quanto tempo a busca do Windows leva para pausar quando o Turbo liga, com o processador lotado.
. "$PSScriptRoot\comum.ps1"
$pj = 'C:\Jogos\steamapps\common\Teste'; $pc = 'C:\Navegador'; New-Item -ItemType Directory $pj, $pc -Force | Out-Null
Add-Type -OutputAssembly "$pc\chrome.exe" -OutputType ConsoleApplication -TypeDefinition @"
using System; using System.Threading;
class P { static double z; static void Main(string[] a) { for (int i = 0; i < int.Parse(a[0]); i++) { var t = new Thread(() => { double x = 1; while (true) { for (int k = 1; k < 20000; k++) x += Math.Sqrt(k) / x; z = x; } }); t.IsBackground = true; t.Start(); } Thread.Sleep(400000); } }
"@
Copy-Item "$pc\chrome.exe" "$pj\jogo.exe"
$falsos = @(); trap { $falsos | Stop-Process -Force -ErrorAction SilentlyContinue; Write-Host "ERRO: $_`n$($_.ScriptStackTrace)"; exit 1 }
$n = [Environment]::ProcessorCount; & sc.exe config WSearch start= demand | Out-Null
$falsos += Start-Process "$pc\chrome.exe" -ArgumentList ($n * 2) -PassThru -WindowStyle Hidden; $falsos += Start-Process "$pj\jogo.exe" -ArgumentList $n -PassThru -WindowStyle Hidden
foreach ($f in $falsos) { $f.PriorityClass = 'Normal' }
$tempos = @(); $total = [Diagnostics.Stopwatch]::StartNew()
for ($v = 1; $v -le 12 -and $total.Elapsed.TotalSeconds -lt 240; $v++) {
    Start-Service WSearch -ErrorAction SilentlyContinue; if (-not (Esperar { "$((Get-Service WSearch).Status)" -eq 'Running' } 40)) { Write-Host "vez ${v}: a busca não ligou"; continue }
    Start-Sleep 1; $vistos = New-Object Collections.ArrayList; $r = App '-Turbo ligar'; $t = [Diagnostics.Stopwatch]::StartNew()
    $ok = Esperar { $e = "$((Get-Service WSearch).Status)"; if ($vistos[-1] -ne $e) { [void]$vistos.Add($e) }; $e -eq 'Stopped' } 60
    $s = [math]::Round($t.Elapsed.TotalSeconds, 1); $tempos += $s; Write-Host "MEDIDA vez ${v}: $($vistos -join ' > ') em $s s (código $($r.Codigo), ok $ok)"
    if ($v -eq 1) { Get-Content "$dados\turbo.txt" | Where-Object { $_ -like 'servico=*' } | ForEach-Object { Write-Host "    $_" } }
    [void](App '-Turbo desligar')
}
Write-Host "MEDIDA resumo: $($tempos.Count) vezes, maior $(($tempos | Measure-Object -Maximum).Maximum) s, média $([math]::Round(($tempos | Measure-Object -Average).Average, 1)) s"
# A busca fica pausada, ou alguém a liga de novo no meio do jogo?
Start-Service WSearch -ErrorAction SilentlyContinue; [void](Esperar { "$((Get-Service WSearch).Status)" -eq 'Running' } 40); [void](App '-Turbo ligar'); [void](Esperar { "$((Get-Service WSearch).Status)" -eq 'Stopped' } 60)
$vistos = New-Object Collections.ArrayList; [void](Esperar { $e = "$((Get-Service WSearch).Status)"; if ($vistos[-1] -ne $e) { [void]$vistos.Add($e) }; $false } 40); Write-Host "MEDIDA nos 40 s seguintes: $($vistos -join ' > ')"
[void](App '-Turbo desligar'); $falsos | Stop-Process -Force; exit 0
