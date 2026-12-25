# Experimento: deixar os programas de fundo só em parte dos núcleos ajuda o jogo, além do que o Turbo já faz?
. "$PSScriptRoot\comum.ps1"
$cod = @'
using System; using System.Diagnostics; using System.Collections.Generic; using System.Linq; using System.Threading; using System.Runtime.InteropServices;
public static class X {
  [DllImport("kernel32.dll")] static extern bool GetSystemCpuSetInformation(byte[] b, int t, out int n, IntPtr p, uint f);
  [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetProcessDefaultCpuSets(IntPtr h, uint[] ids, uint n);
  [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool h, int pid);
  [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
  // id, processador lógico, núcleo, classe de eficiência, preferência
  public static List<int[]> Conjuntos() { int n; GetSystemCpuSetInformation(null, 0, out n, IntPtr.Zero, 0); var b = new byte[n]; GetSystemCpuSetInformation(b, n, out n, IntPtr.Zero, 0); var l = new List<int[]>(); for (int i = 0; i < n; i += BitConverter.ToInt32(b, i)) l.Add(new[] { BitConverter.ToInt32(b, i + 8), b[i + 14], b[i + 15], b[i + 18], b[i + 20] }); return l; }
  public static bool Prender(int pid, uint[] ids) { IntPtr h = OpenProcess(0x2000, false, pid); bool ok = SetProcessDefaultCpuSets(h, ids.Length == 0 ? null : ids, (uint)ids.Length); CloseHandle(h); return ok; }
  static long _n; static double _z; static volatile bool _fim;
  static void T() { while (!_fim) { double x = 1; for (int i = 1; i < 20000; i++) x += Math.Sqrt(i) / x; _z = x; Interlocked.Increment(ref _n); } }
  public static double Jogar(int threads, int ms) { _n = 0; _fim = false; var l = Enumerable.Range(0, threads).Select(_ => { var t = new Thread(T); t.Start(); return t; }).ToList(); Thread.Sleep(500); long a = Interlocked.Read(ref _n); var s = Stopwatch.StartNew(); Thread.Sleep(ms); double r = (Interlocked.Read(ref _n) - a) / s.Elapsed.TotalSeconds; _fim = true; l.ForEach(t => t.Join()); return r; }
}
'@
Add-Type -TypeDefinition $cod
[Diagnostics.Process]::GetCurrentProcess().PriorityClass = 'Normal'   # este script faz o papel do jogo
$c = [X]::Conjuntos(); $c | ForEach-Object { Write-Host "conjunto $($_[0]): lógico $($_[1]), núcleo $($_[2]), eficiência $($_[3]), preferência $($_[4])" }
$nucleos = @($c | ForEach-Object { $_[2] } | Sort-Object -Unique); $fora = $nucleos[-1]; $ids = [uint32[]]@($c | Where-Object { $_[2] -eq $fora } | ForEach-Object { $_[0] })
$pc = 'C:\Navegador'; New-Item -ItemType Directory $pc -Force | Out-Null
Add-Type -TypeDefinition 'using System; using System.Threading; class P { static double z; static void T(object o) { int uso = (int)o; while (true) { var s = System.Diagnostics.Stopwatch.StartNew(); while (s.ElapsedMilliseconds < uso) { double x = 1; for (int i = 1; i < 2000; i++) x += Math.Sqrt(i) / x; z = x; } if (uso < 100) Thread.Sleep(100 - uso); } } static void Main(string[] a) { for (int i = 0; i < int.Parse(a[0]); i++) { var t = new Thread(T); t.IsBackground = true; t.Start(int.Parse(a[1])); } Thread.Sleep(-1); } }' -OutputAssembly "$pc\chrome.exe" -OutputType WindowsApplication
foreach ($carga in @(8, 100), @(8, 20)) {
    $f = Start-Process "$pc\chrome.exe" -ArgumentList $carga -PassThru; $f.PriorityClass = 'Normal'; [void](App '-Turbo ligar'); Start-Sleep 1
    foreach ($threads in 1, 2, 4) {
        $a = @(); $b = @()
        foreach ($volta in 1..3) { [void][X]::Prender($f.Id, @()); $a += [X]::Jogar($threads, 3000); if (-not [X]::Prender($f.Id, $ids)) { throw 'não prendeu' }; $b += [X]::Jogar($threads, 3000) }
        $ma = ($a | Sort-Object)[1]; $mb = ($b | Sort-Object)[1]
        Write-Host ("EXPERIMENTO fundo {0} threads a {1}%, jogo com {2}: só Turbo {3:N0} | com reserva {4:N0} | {5:P1}   ({6} / {7})" -f $carga[0], $carga[1], $threads, $ma, $mb, ($mb / $ma - 1), (($a | ForEach-Object { [int]$_ }) -join ' '), (($b | ForEach-Object { [int]$_ }) -join ' '))
    }
    [void](App '-Turbo desligar'); Stop-Process -Id $f.Id -Force
}
