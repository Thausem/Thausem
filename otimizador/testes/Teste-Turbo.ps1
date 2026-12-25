# Prova do Turbo com carga de verdade: um "jogo" com janela, que conta quanto trabalho consegue fazer, contra um "navegador" pesado.
. "$PSScriptRoot\comum.ps1"
$pj = 'C:\Jogos\steamapps\common\Teste'; $pc = 'C:\Navegador'; $po = 'C:\Outro'; New-Item -ItemType Directory $pj, $pc, $po -Force | Out-Null
Add-Type -ReferencedAssemblies System.Windows.Forms -OutputAssembly "$pj\jogo.exe" -OutputType WindowsApplication -TypeDefinition @'
using System; using System.Diagnostics; using System.IO; using System.Threading; using System.Windows.Forms; using System.Runtime.InteropServices;
class P {
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern void keybd_event(byte k, byte s, uint f, IntPtr e);
  static long n; static double z; static volatile int ativos;
  static void T(object o) { while (true) { if ((int)o >= ativos) { Thread.Sleep(20); continue; } double x = 1; for (int i = 1; i < 20000; i++) x += Math.Sqrt(i) / x; z = x; Interlocked.Increment(ref n); } }
  static void Abrir(string exe, string args) { var i = new ProcessStartInfo(exe, args); i.UseShellExecute = false; Process.Start(i); }
  [STAThread] static void Main(string[] a) {
    // Como num navegador: um processo principal abre os outros, que fazem o trabalho pesado. Os dois também abrem programas de fora, quando o teste pede.
    if (a[0] == "principal") Abrir(Application.ExecutablePath, "aba " + a[1] + " " + a[2] + ".aba");
    else { ativos = int.Parse(a[1]); for (int i = 0; i < ativos; i++) { var t = new Thread(T); t.IsBackground = true; t.Start(i); } }
    while (a[0] != "jogo") { Thread.Sleep(200); if (!File.Exists(a[2])) continue; Thread.Sleep(200); string[] l = File.ReadAllLines(a[2]); File.Delete(a[2]); foreach (string x in l) Abrir(x, "aba 0 nada"); }
    var f = new Form(); f.Text = "Jogo de teste"; f.TopMost = true; f.WindowState = FormWindowState.Maximized;
    var r = new System.Windows.Forms.Timer(); r.Interval = 250;
    r.Tick += delegate {
      try { File.WriteAllText(a[2], Interlocked.Read(ref n).ToString()); if (File.Exists(a[2] + ".ativos")) ativos = int.Parse(File.ReadAllText(a[2] + ".ativos")); } catch (IOException) { }
      keybd_event(0x12, 0, 0, IntPtr.Zero); keybd_event(0x12, 0, 2, IntPtr.Zero); SetForegroundWindow(f.Handle);
    };
    r.Start(); Application.Run(f);
  }
}
'@
Copy-Item "$pj\jogo.exe" "$pc\chrome.exe"; 'pelo-principal', 'pela-aba' | ForEach-Object { Copy-Item "$pj\jogo.exe" "$po\$_.exe" }
Add-Type -TypeDefinition @'
using System; using System.Diagnostics; using System.Runtime.InteropServices;
public static class U {
  [StructLayout(LayoutKind.Sequential)] struct E { public uint V, C, S; }
  [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref E e, int t);
  [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref uint v, int t);
  [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr h, int c, ref uint v, int t);
  [DllImport("kernel32.dll")] static extern bool GetProcessDefaultCpuSets(IntPtr h, uint[] i, uint n, out uint q);
  [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr h, int c, ref uint v, int t, IntPtr n);
  [DllImport("ntdll.dll")] static extern int NtSetInformationProcess(IntPtr h, int c, ref uint v, int t);
  [DllImport("ntdll.dll")] static extern int NtQueryTimerResolution(out uint min, out uint max, out uint atual);
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int p);
  // prioridade | disco (1 baixa, 2 normal) | memória (2 baixa, 5 normal) | modo econômico | núcleos a que está limitado
  public static string Ler(int pid) { using (var p = Process.GetProcessById(pid)) { var e = new E(); e.V = 1; uint d = 9, m = 9, q; GetProcessInformation(p.Handle, 4, ref e, 12); GetProcessInformation(p.Handle, 0, ref m, 4); NtQueryInformationProcess(p.Handle, 33, ref d, 4, IntPtr.Zero); GetProcessDefaultCpuSets(p.Handle, new uint[64], 64, out q); return string.Format("{0}|{1}|{2}|{3}|{4}", p.PriorityClass, d, m, e.C & e.S, q); } }
  public static void Normal(int pid) { using (var p = Process.GetProcessById(pid)) { uint d = 2, m = 5; p.PriorityClass = ProcessPriorityClass.Normal; NtSetInformationProcess(p.Handle, 33, ref d, 4); SetProcessInformation(p.Handle, 0, ref m, 4); } }
  public static double Relogio() { uint a, b, c; NtQueryTimerResolution(out a, out b, out c); return c / 10000.0; }
  public static int NaFrente() { int p; GetWindowThreadProcessId(GetForegroundWindow(), out p); return p; }
}
'@
$nucleos = [Environment]::ProcessorCount; $conta = "$env:RUNNER_TEMP\conta.txt"; $sinal = "$env:RUNNER_TEMP\abrir.txt"; $normal = 'Normal|2|5|0|0'
function Abas { @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe' and ParentProcessId=$($nav.Id)" | Sort-Object CreationDate | ForEach-Object ProcessId) }
# O jogo falso usa os mesmos arquivos ao mesmo tempo: se bater na hora, tenta de novo.
function Insistir([scriptblock]$C) { for ($n = 0; ; $n++) { try { $v = & $C; if ("$v" -ne '') { return $v } } catch { if ($n -gt 500) { throw } }; Start-Sleep -Milliseconds 10 } }
function Contagem { [long](Insistir { [IO.File]::ReadAllText($conta) }) }
# Quanto o jogo rende com várias tarefas pesadas, com metade e com uma só, que é o caso mais comum.
function Ritmos { foreach ($a in $nucleos, ($nucleos / 2), 1) { [void](Insistir { [IO.File]::WriteAllText("$conta.ativos", "$a"); 'ok' }); Start-Sleep 1; $i = Contagem; $t = [Diagnostics.Stopwatch]::StartNew(); Start-Sleep 5; ((Contagem) - $i) / $t.Elapsed.TotalSeconds } }

# Com erro ou sem, os programas falsos sempre fecham: soltos, eles tomam o processador todo e o CI trava sem nem mostrar o erro.
function Fechar-Falsos { Get-Process chrome, jogo, pelo-principal, pela-aba -ErrorAction SilentlyContinue | Where-Object { $_.Path -like 'C:\Navegador\*' -or $_.Path -like 'C:\Jogos\*' -or $_.Path -like 'C:\Outro\*' } | Stop-Process -Force }
trap { Fechar-Falsos; Write-Host "ERRO: $_`n$($_.ScriptStackTrace)"; exit 1 }
& sc.exe config WSearch start= demand | Out-Null; Start-Service WSearch -ErrorAction SilentlyContinue
$busca = "$((Get-Service WSearch -ErrorAction SilentlyContinue).Status)"; $plano = Plano; Write-Host "Busca do Windows: $busca. $nucleos processadores"
$nav = Start-Process "$pc\chrome.exe" -ArgumentList 'principal', ($nucleos * 2), $sinal -PassThru; $jogo = Start-Process "$pj\jogo.exe" -ArgumentList 'jogo', $nucleos, $conta -PassThru
Confirmar 'jogo e navegador de teste abriram' (Esperar { (Test-Path $conta) -and @(Abas).Count } 20); $aba = @(Abas)[0]
foreach ($p in $nav.Id, $aba, $jogo.Id) { [U]::Normal($p) }   # no CI tudo nasce em prioridade baixa, inclusive de disco
$sem = @(Ritmos)

# ---------- Automático: liga sozinho ao ver o jogo ----------
# No Windows 11 do CI a tela de boas-vindas cobre tudo e nenhum programa consegue ser a janela ativa: ali só dá para provar o botão.
$naFrente = Esperar { [U]::NaFrente() -eq $jogo.Id } 20
$t = [Diagnostics.Stopwatch]::StartNew(); $r = App '-Turbo automatico'; Write-Host "$($r.Texto.Trim()) ($($r.Segundos) s)"; Confirmar 'automático ligado' ($r.Codigo -eq 0)
Confirmar 'tarefa de início criada' ("$((Get-ScheduledTask 'Thausem Turbo').Principal.RunLevel)" -eq 'Highest' -and (Get-ScheduledTask 'Thausem Turbo').Actions[0].Execute -like '*Turbo-Boost.exe*')
if ($naFrente) { Confirmar 'liga sozinho ao ver o jogo' (Esperar { Turbo-Ligado } 30); Confirmar 'reconheceu o jogo' ((Get-Content "$dados\turbo.txt") -contains 'nome=jogo') }
else { Write-Host 'PULADO: ligar sozinho (o jogo falso não chegou à frente)'; Confirmar 'liga pelo terminal' ((App '-Turbo ligar').Codigo -eq 0) }
Start-Sleep 2; Get-Content "$dados\turbo.txt" | ForEach-Object { Write-Host "    $_" }
Write-Host "    jogo $([U]::Ler($jogo.Id)), navegador $([U]::Ler($nav.Id)), aba $([U]::Ler($aba))"
Confirmar 'não toca no processo do jogo' ([U]::Ler($jogo.Id) -eq $normal)
Confirmar 'aba pesada fora do caminho' ([U]::Ler($aba) -match '^BelowNormal\|1\|2\|1\|[1-9]')
Confirmar 'processo principal do navegador fica com a prioridade que passaria adiante' ([U]::Ler($nav.Id) -match '^Normal\|2\|5\|1\|[1-9]')
Confirmar "relógio de 0,5 ms ($([U]::Relogio()))" ([U]::Relogio() -le 0.55); Confirmar 'plano de força total' ((Plano) -eq $thausem)
if ($busca -eq 'Running') { $vistos = New-Object Collections.ArrayList; $relogio = [Diagnostics.Stopwatch]::StartNew(); $parou = Esperar { $e = "$((Get-Service WSearch).Status)"; if ($vistos[-1] -ne $e) { [void]$vistos.Add($e) }; $e -eq 'Stopped' } 20; Confirmar "busca pausada ($($vistos -join ' > ') em $([math]::Round($relogio.Elapsed.TotalSeconds, 1)) s)" $parou }
$com = @(Ritmos); foreach ($n in 0..2) { Write-Host ("RESULTADO com {0} tarefas pesadas no jogo: sem Turbo {1:N0}/s, com Turbo {2:N0}/s = {3:P0} do que era" -f ($nucleos, ($nucleos / 2), 1)[$n], $sem[$n], $com[$n], ($com[$n] / $sem[$n])) }
Confirmar 'o jogo rende pelo menos 20% mais com o processador disputado' ($com[0] -ge 1.2 * $sem[0])

# ---------- O que abre no meio do jogo ----------
[IO.File]::WriteAllText("$sinal.aba", "$po\pela-aba.exe"); [IO.File]::WriteAllLines($sinal, [string[]]("$pc\chrome.exe", "$po\pelo-principal.exe")); Confirmar 'aba nova sai do caminho sozinha' (Esperar { @(Abas).Count -eq 2 -and [U]::Ler(@(Abas)[1]) -match '^BelowNormal\|1\|2\|1\|[1-9]' } 25)
[void](Esperar { @(Get-Process pelo-principal, pela-aba -ErrorAction SilentlyContinue).Count -eq 2 } 20)
$outros = @('pelo-principal', 'pela-aba' | ForEach-Object { (Get-Process $_).Id }); Write-Host "    abertos pelo processo principal e pela aba: $([U]::Ler($outros[0])), $([U]::Ler($outros[1]))"
Confirmar 'jogo aberto por um navegador ou launcher não nasce rebaixado' ([U]::Ler($outros[0]) -eq $normal); Confirmar 'quem nasceu de um programa rebaixado volta ao normal' (Esperar { [U]::Ler($outros[1]) -eq $normal } 15)
$h = @(Processos-Turbo); Confirmar 'um só processo do Turbo' ($h.Count -eq 1)
$p = Get-Process -Id $h[0].ProcessId; $c0 = $p.CPU; Start-Sleep 15; $p.Refresh()
$privada = (Get-CimInstance Win32_PerfRawData_PerfProc_Process -Filter "IDProcess=$($p.Id)").WorkingSetPrivate
Write-Host ("Turbo usa {0:N1} MB no Gerenciador de Tarefas ({1:N0} MB contando o que é dividido com o Windows) e {2:N2}% de um núcleo" -f ($privada / 1MB), ($p.WorkingSet64 / 1MB), (100 * ($p.CPU - $c0) / 15))

# ---------- Fechou o jogo: tudo volta ----------
Stop-Process -Id $jogo.Id -Force; $t.Restart(); if (-not $naFrente) { [void](App '-Turbo desligar') }
Confirmar 'desliga quando o jogo fecha' (Esperar { -not (Turbo-Ligado) } 30); Write-Host "Desligou em $([math]::Round($t.Elapsed.TotalSeconds, 1)) s"
$agora = @($nav.Id) + @(Abas) | ForEach-Object { [U]::Ler($_) }; Confirmar "navegador inteiro volta ao normal ($($agora -join ', '))" (-not @($agora | Where-Object { $_ -notmatch '^Normal\|[12]\|[25]\|0\|0$' }).Count -and $agora[1] -eq $normal); Confirmar 'plano volta' ((Plano) -eq $plano)
if ($busca -eq 'Running') { Confirmar 'busca volta' (Esperar { "$((Get-Service WSearch).Status)" -eq 'Running' } 20) }
$t.Restart(); [void](App '-Turbo ligar'); Write-Host "Ligar pelo terminal: $([math]::Round($t.Elapsed.TotalSeconds, 1)) s"

# ---------- Queda no meio: a próxima abertura conserta ----------
Confirmar 'liga pelo botão' (Esperar { [U]::Ler($aba) -like 'BelowNormal*' } 15)
Stop-Process -Id @(Processos-Turbo)[0].ProcessId -Force; Start-Sleep 1; Confirmar 'sobra ficou no disco' (Turbo-Ligado)
Confirmar 'próxima abertura restaura' ((App '-Turbo desligar').Codigo -eq 0 -and -not (Turbo-Ligado)); Confirmar 'navegador e plano normais depois da queda' ([U]::Ler($aba) -eq $normal -and (Plano) -eq $plano)

# ---------- Manual e desinstalação ----------
Confirmar 'volta ao manual' ((App '-Turbo manual').Codigo -eq 0 -and -not (Get-ScheduledTask 'Thausem Turbo' -ErrorAction SilentlyContinue))
[void](App '-Turbo ligar'); [void](App '-Turbo desligar'); Confirmar 'sem automático, o processo sai sozinho' (Esperar { -not @(Processos-Turbo).Count } 20)
Fechar-Falsos
if (Test-Path "$dados\turbo-erro.txt") { Confirmar "sem erro anotado: $([IO.File]::ReadAllText("$dados\turbo-erro.txt"))" $false }
Write-Host "Falhas: $falhas"; exit [int]($falhas -gt 0)
