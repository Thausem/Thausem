# Prova do Turbo com carga de verdade: um "jogo" com janela, que conta quanto trabalho consegue fazer, contra um "chrome" pesado.
. "$PSScriptRoot\comum.ps1"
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
Add-Type -TypeDefinition $cod -ReferencedAssemblies System.Windows.Forms -OutputAssembly "$pj\jogo.exe" -OutputType WindowsApplication; Copy-Item "$pj\jogo.exe" "$pc\chrome.exe"
Add-Type -Namespace Tst -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern System.IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr h, out int p); [DllImport("ntdll.dll")] public static extern int NtQueryTimerResolution(out uint min, out uint max, out uint atual); [DllImport("ntdll.dll")] public static extern int NtQueryInformationProcess(System.IntPtr h, int c, ref uint v, int t, System.IntPtr n);'
$nucleos = [Environment]::ProcessorCount; $conta = "$env:RUNNER_TEMP\conta.txt"
function Ritmo { $a = [long][IO.File]::ReadAllText($conta); $t = [Diagnostics.Stopwatch]::StartNew(); Start-Sleep 8; ([long][IO.File]::ReadAllText($conta) - $a) / $t.Elapsed.TotalSeconds }
function Prioridade($P) { "$((Get-Process -Id $P.Id).PriorityClass)" }
function Disco($P) { $v = [uint32]9; [void][Tst.U]::NtQueryInformationProcess((Get-Process -Id $P.Id).Handle, 33, [ref]$v, 4, [IntPtr]::Zero); $v }   # 1 = baixa, 2 = normal
function Relogio { $a = [uint32]0; $b = [uint32]0; $c = [uint32]0; [void][Tst.U]::NtQueryTimerResolution([ref]$a, [ref]$b, [ref]$c); $c / 10000 }
# No Windows 11 do CI a tela de boas-vindas cobre tudo e nenhum programa consegue ser a janela ativa: ali só dá para provar o botão.
function JanelaAtiva { $p = 0; [void][Tst.U]::GetWindowThreadProcessId([Tst.U]::GetForegroundWindow(), [ref]$p); $p }

& sc.exe config WSearch start= demand | Out-Null; Start-Service WSearch -ErrorAction SilentlyContinue
$busca = "$((Get-Service WSearch -ErrorAction SilentlyContinue).Status)"; $plano = Plano; Write-Host "Busca do Windows: $busca. $nucleos processadores"
$ruido = Start-Process "$pc\chrome.exe" -ArgumentList ($nucleos * 2) -PassThru; $jogo = Start-Process "$pj\jogo.exe" -ArgumentList $nucleos, $conta -PassThru
$ruido.PriorityClass = 'Normal'; $jogo.PriorityClass = 'Normal'   # em algumas máquinas do CI tudo nasce abaixo do normal
Confirmar 'jogo de teste abriu' (Esperar { Test-Path $conta } 20); Start-Sleep 2; $sem = Ritmo

# ---------- Automático: liga sozinho ao ver o jogo ----------
$naFrente = Esperar { (JanelaAtiva) -eq $jogo.Id } 20
$t = [Diagnostics.Stopwatch]::StartNew(); $r = App '-Turbo automatico'; Write-Host "$($r.Texto.Trim()) ($($r.Segundos) s)"; Confirmar 'automático ligado' ($r.Codigo -eq 0)
Confirmar 'tarefa de início criada' ("$((Get-ScheduledTask 'Thausem Turbo').Principal.RunLevel)" -eq 'Highest' -and (Get-ScheduledTask 'Thausem Turbo').Actions[0].Execute -like '*Turbo-Boost.exe*')
if ($naFrente) { Confirmar 'liga sozinho ao ver o jogo' (Esperar { Turbo-Ligado } 30); Confirmar 'reconheceu o jogo' ((Get-Content "$dados\turbo.txt") -contains 'nome=jogo') }
else { Write-Host 'PULADO: ligar sozinho (o jogo falso não chegou à frente)'; Confirmar 'liga pelo terminal' ((App '-Turbo ligar').Codigo -eq 0) }
Start-Sleep 2; Get-Content "$dados\turbo.txt" | ForEach-Object { Write-Host "    $_" }
Confirmar 'não toca no processo do jogo' ((Prioridade $jogo) -eq 'Normal' -and (Disco $jogo) -eq 2)
Confirmar 'navegador com prioridade menor' ((Prioridade $ruido) -eq 'BelowNormal'); Confirmar 'navegador com disco em prioridade baixa' ((Disco $ruido) -eq 1)
Confirmar "relógio de 0,5 ms ($(Relogio))" ((Relogio) -le 0.55); Confirmar 'plano de força total' ((Plano) -eq $thausem)
if ($busca -eq 'Running') { Confirmar 'busca pausada' (Esperar { "$((Get-Service WSearch).Status)" -eq 'Stopped' } 20) }
$com = Ritmo; Write-Host ("RESULTADO: jogo sem Turbo {0:N0}/s, com Turbo {1:N0}/s = {2:P0} do que era" -f $sem, $com, ($com / $sem))
Confirmar 'o jogo rende pelo menos 20% mais com o processador disputado' ($com -ge 1.2 * $sem)
$h = Processos-Turbo; Confirmar 'um só processo do Turbo' ($h.Count -eq 1)
$p = Get-Process -Id $h[0].ProcessId; $c0 = $p.CPU; Start-Sleep 15; $p.Refresh()
$privada = (Get-CimInstance Win32_PerfRawData_PerfProc_Process -Filter "IDProcess=$($p.Id)").WorkingSetPrivate
Write-Host ("Turbo usa {0:N1} MB no Gerenciador de Tarefas ({1:N0} MB contando o que é dividido com o Windows) e {2:N2}% de um núcleo" -f ($privada / 1MB), ($p.WorkingSet64 / 1MB), (100 * ($p.CPU - $c0) / 15))

# ---------- Fechou o jogo: tudo volta ----------
Stop-Process -Id $jogo.Id -Force; $t.Restart(); if (-not $naFrente) { [void](App '-Turbo desligar') }
Confirmar 'desliga quando o jogo fecha' (Esperar { -not (Turbo-Ligado) } 30); Write-Host "Desligou em $([math]::Round($t.Elapsed.TotalSeconds, 1)) s"
Confirmar 'navegador volta ao normal' ((Prioridade $ruido) -eq 'Normal' -and (Disco $ruido) -eq 2); Confirmar 'plano volta' ((Plano) -eq $plano)
if ($busca -eq 'Running') { Confirmar 'busca volta' (Esperar { "$((Get-Service WSearch).Status)" -eq 'Running' } 20) }
$t.Restart(); [void](App '-Turbo ligar'); Write-Host "Ligar pelo terminal: $([math]::Round($t.Elapsed.TotalSeconds, 1)) s"

# ---------- Queda no meio: a próxima abertura conserta ----------
Confirmar 'liga pelo botão' (Esperar { (Prioridade $ruido) -eq 'BelowNormal' } 15)
Stop-Process -Id (Processos-Turbo)[0].ProcessId -Force; Start-Sleep 1; Confirmar 'sobra ficou no disco' (Turbo-Ligado)
Confirmar 'próxima abertura restaura' ((App '-Turbo desligar').Codigo -eq 0 -and -not (Turbo-Ligado)); Confirmar 'navegador e plano normais depois da queda' ((Prioridade $ruido) -eq 'Normal' -and (Plano) -eq $plano)

# ---------- Manual e desinstalação ----------
Confirmar 'volta ao manual' ((App '-Turbo manual').Codigo -eq 0 -and -not (Get-ScheduledTask 'Thausem Turbo' -ErrorAction SilentlyContinue))
[void](App '-Turbo ligar'); [void](App '-Turbo desligar'); Confirmar 'sem automático, o processo sai sozinho' (Esperar { -not (Processos-Turbo).Count } 20)
Stop-Process -Id $ruido.Id -Force
if (Test-Path "$dados\turbo-erro.txt") { Confirmar "sem erro anotado: $([IO.File]::ReadAllText("$dados\turbo-erro.txt"))" $false }
Write-Host "Falhas: $falhas"; exit [int]($falhas -gt 0)
