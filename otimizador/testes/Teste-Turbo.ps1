# Prova do Turbo com carga de verdade. SÓ no CI.
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Use apenas no CI.' }
. "$PSScriptRoot\..\app\carregar.ps1"
# No CI este script nasce abaixo do normal e ficaria sem processador com o jogo falso ligado.
[Diagnostics.Process]::GetCurrentProcess().PriorityClass = 'High'
$falhas = 0
function Confirmar([string]$Nome, $Ok) { if ($Ok) { Write-Host "ok    $Nome" } else { Write-Host "FALHA $Nome"; $script:falhas++ } }
function Esperar([scriptblock]$C, [int]$S) { $f = (Get-Date).AddSeconds($S); while ((Get-Date) -lt $f) { if (& $C) { return $true }; Start-Sleep -Milliseconds 300 }; $false }

# "Jogo" com janela, que conta quanto trabalho consegue fazer, e um "chrome" pesado disputando o processador.
$pj = 'C:\Jogos\steamapps\common\Teste'; $pc = 'C:\Navegador'; New-Item -ItemType Directory $pj, $pc -Force | Out-Null
$cod = @'
using System; using System.IO; using System.Threading; using System.Windows.Forms; using System.Runtime.InteropServices;
class P {
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern void keybd_event(byte k, byte s, uint f, IntPtr e);
  static long n; static double z;
  static void T() { while (true) { double x = 1; for (int i = 1; i < 20000; i++) x += Math.Sqrt(i) / x; z = x; Interlocked.Increment(ref n); } }
  [STAThread] static void Main(string[] a) {
    int q = int.Parse(a[0]); for (int i = 0; i < q; i++) { var t = new Thread(T); t.IsBackground = true; t.Start(); }
    if (a.Length < 2) { Thread.Sleep(Timeout.Infinite); return; }
    var f = new Form(); f.Text = "Jogo de teste"; f.TopMost = true; f.WindowState = FormWindowState.Maximized;
    var r = new System.Windows.Forms.Timer(); r.Interval = 500;
    r.Tick += delegate { try { File.WriteAllText(a[1], Interlocked.Read(ref n).ToString()); } catch (IOException) { } keybd_event(0x12, 0, 0, IntPtr.Zero); keybd_event(0x12, 0, 2, IntPtr.Zero); SetForegroundWindow(f.Handle); };
    r.Start(); Application.Run(f);
  }
}
'@
Add-Type -TypeDefinition $cod -ReferencedAssemblies System.Windows.Forms -OutputAssembly "$pj\jogo.exe" -OutputType WindowsApplication
Copy-Item "$pj\jogo.exe" "$pc\chrome.exe"
$nucleos = [Environment]::ProcessorCount; $conta = "$env:RUNNER_TEMP\conta.txt"
function Ritmo { $a = [long][IO.File]::ReadAllText($conta); $t = [Diagnostics.Stopwatch]::StartNew(); Start-Sleep 8; ([long][IO.File]::ReadAllText($conta) - $a) / $t.Elapsed.TotalSeconds }
function Prioridade($P) { "$((Get-Process -Id $P.Id).PriorityClass)" }

& sc.exe config WSearch start= demand | Out-Null; Start-Service WSearch -ErrorAction SilentlyContinue
$busca = "$((Get-Service WSearch -ErrorAction SilentlyContinue).Status)"; Write-Host "Busca do Windows: $busca"
$plano = [Otimizador.Energia]::PlanoAtivo()
$ruido = Start-Process "$pc\chrome.exe" -ArgumentList ($nucleos * 2) -PassThru
$jogo = Start-Process "$pj\jogo.exe" -ArgumentList $nucleos, $conta -PassThru
$ruido.PriorityClass = 'Normal'; $jogo.PriorityClass = 'Normal'   # em algumas máquinas do CI tudo nasce abaixo do normal
Confirmar 'jogo de teste abriu' (Esperar { Test-Path $conta } 20); Start-Sleep 2
$sem = Ritmo

# ---------- Automático: liga sozinho ao ver o jogo ----------
Set-TurboAutomatico $true
Confirmar 'tarefa de início criada' ("$((Get-ScheduledTask 'Thausem Turbo').Principal.RunLevel)" -eq 'Highest')
Add-Type -Namespace Tst -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr h, out int p);'
# No Windows 11 do CI a tela de boas-vindas cobre tudo e nenhum programa consegue ser a janela ativa: ali só dá para provar o botão.
function JanelaAtiva { $p = 0; [void][Tst.U]::GetWindowThreadProcessId([Tst.U]::GetForegroundWindow(), [ref]$p); $p }
Add-Type -Namespace Tst -Name N -MemberDefinition '[DllImport("ntdll.dll")] public static extern int NtQueryTimerResolution(out uint min, out uint max, out uint atual);'
function Relogio { $a = [uint32]0; $b = [uint32]0; $c = [uint32]0; [void][Tst.N]::NtQueryTimerResolution([ref]$a, [ref]$b, [ref]$c); $c / 10000 }
$relogio0 = Relogio
$naFrente = Esperar { (JanelaAtiva) -eq $jogo.Id } 20
if ($naFrente) { Confirmar 'liga sozinho ao ver o jogo' (Esperar { (Get-EstadoTurbo).Ligado } 30) } else { Write-Host 'PULADO: ligar sozinho (o jogo falso não chegou à frente)'; Send-Turbo $true }
Start-Sleep 3
$fp = 0; [void][Tst.U]::GetWindowThreadProcessId([Tst.U]::GetForegroundWindow(), [ref]$fp); Write-Host "Janela ativa: $fp $((Get-Process -Id $fp -ErrorAction SilentlyContinue).Path). Jogo: $($jogo.Id) $((Get-Process -Id $jogo.Id).Path)"
$e = Get-EstadoTurbo; Write-Host "Estado: $($e | ConvertTo-Json -Compress)"
if ($naFrente) { Confirmar 'reconheceu o jogo' ($e.Nome -eq 'jogo') }
Confirmar 'não toca no processo do jogo' ((Prioridade $jogo) -eq 'Normal')
Confirmar 'navegador com prioridade menor' ((Prioridade $ruido) -eq 'BelowNormal')
Write-Host "Relógio: $relogio0 ms antes, $(Relogio) ms com Turbo"; Confirmar 'relógio de 0,5 ms' ((Relogio) -le 0.55)
Confirmar 'plano de força total' ([Otimizador.Energia]::PlanoAtivo() -eq $script:PlanoThausem)
Write-Host "Busca agora: $((Get-Service WSearch -ErrorAction SilentlyContinue).Status), pode parar: $((Get-Service WSearch -ErrorAction SilentlyContinue).CanStop)"; Get-Content (Join-Path $script:PastaDados 'turbo.txt') | Where-Object { $_ -match '^(servico|plano)' }
if ($busca -eq 'Running') { Confirmar 'busca pausada' (Esperar { "$((Get-Service WSearch).Status)" -eq 'Stopped' } 20) }
$com = Ritmo
Write-Host ("RESULTADO: jogo sem Turbo {0:N0}/s, com Turbo {1:N0}/s = {2:P0} do que era" -f $sem, $com, ($com / $sem))
if ($busca -eq 'Running') { Write-Host "Busca depois da medição: $((Get-Service WSearch).Status)"; Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = 'Service Control Manager'; StartTime = (Get-Date).AddMinutes(-3) } -ErrorAction SilentlyContinue | Where-Object Message -match 'Search' | ForEach-Object { Write-Host "  $($_.TimeCreated.ToString('HH:mm:ss')) $($_.Message -replace '\s+', ' ')" } }
Confirmar 'o jogo rende pelo menos 20% mais com o processador disputado' ($com -ge 1.2 * $sem)
$h = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like '*Thausem Otimizador\turbo.ps1*')
Confirmar 'um só processo do Turbo' ($h.Count -eq 1)
$p = Get-Process -Id $h[0].ProcessId; $c0 = $p.CPU; Start-Sleep 5; $p.Refresh()
Write-Host ("Turbo usa {0:N0} MB e {1:N2}% de um núcleo" -f ($p.WorkingSet64 / 1MB), (100 * ($p.CPU - $c0) / 5))

# ---------- Fechou o jogo: tudo volta ----------
Stop-Process -Id $jogo.Id -Force
if (-not $naFrente) { Send-Turbo $false }
Confirmar 'desliga quando o jogo fecha' (Esperar { -not (Get-EstadoTurbo).Ligado } 30)
Confirmar 'navegador volta ao normal' ((Prioridade $ruido) -eq 'Normal')
Confirmar 'plano volta' ([Otimizador.Energia]::PlanoAtivo() -eq $plano)
if ($busca -eq 'Running') { Confirmar 'busca volta' (Esperar { "$((Get-Service WSearch).Status)" -eq 'Running' } 20) }

# ---------- Queda no meio: a próxima abertura conserta ----------
Send-Turbo $true
Confirmar 'liga pelo botão' (Esperar { (Prioridade $ruido) -eq 'BelowNormal' } 15)
$h = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like '*Thausem Otimizador\turbo.ps1*'); Stop-Process -Id $h[0].ProcessId -Force; Start-Sleep 1
Confirmar 'sobra detectada e restaurada' (Repair-Turbo)
Confirmar 'navegador e plano normais depois da queda' ((Prioridade $ruido) -eq 'Normal' -and [Otimizador.Energia]::PlanoAtivo() -eq $plano)

# ---------- Manual e desinstalação ----------
Set-TurboAutomatico $false
Confirmar 'tarefa removida' (-not (Get-ScheduledTask 'Thausem Turbo' -ErrorAction SilentlyContinue))
Send-Turbo $true; Send-Turbo $false
Confirmar 'sem automático, o processo sai sozinho' (Esperar { -not (Test-TurboRodando) } 20)
Stop-Process -Id $ruido.Id -Force
Write-Host "Falhas: $falhas"; exit [int]($falhas -gt 0)
