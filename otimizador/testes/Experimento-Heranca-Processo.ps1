# Experimento: o que um programa aberto por outro, já rebaixado, herda dele?
. "$PSScriptRoot\comum.ps1"
Add-Type -TypeDefinition @'
using System; using System.Diagnostics; using System.Runtime.InteropServices; using System.Threading;
public static class H {
  [StructLayout(LayoutKind.Sequential)] public struct E { public uint V, C, S; }
  [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr h, int c, ref E e, int t);
  [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref E e, int t);
  [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr h, int c, ref uint v, int t);
  [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref uint v, int t);
  [DllImport("kernel32.dll", SetLastError=true)] static extern bool SetProcessDefaultCpuSets(IntPtr h, uint[] i, uint n);
  [DllImport("kernel32.dll", SetLastError=true)] static extern bool GetProcessDefaultCpuSets(IntPtr h, uint[] i, uint n, out uint q);
  [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr h, int c, ref uint v, int t, IntPtr n);
  [DllImport("ntdll.dll")] static extern int NtSetInformationProcess(IntPtr h, int c, ref uint v, int t);
  public static string Ler(IntPtr h, ProcessPriorityClass p) { var e = new E { V = 1 }; uint d = 9, m = 9, q; GetProcessInformation(h, 4, ref e, 12); GetProcessInformation(h, 0, ref m, 4); NtQueryInformationProcess(h, 33, ref d, 4, IntPtr.Zero); GetProcessDefaultCpuSets(h, new uint[64], 64, out q); return string.Format("prioridade {0}, disco {1}, memória {2}, econômico {3}/{4}, conjuntos {5}", p, d, m, e.C, e.S, q); }
  public static void Pôr(IntPtr h, uint disco, uint mem, uint eco, uint[] ids) { var e = new E { V = 1, C = eco, S = eco }; SetProcessInformation(h, 4, ref e, 12); SetProcessInformation(h, 0, ref mem, 4); NtSetInformationProcess(h, 33, ref disco, 4); SetProcessDefaultCpuSets(h, ids, ids == null ? 0 : (uint)ids.Length); }
}
'@
$pai = Start-Process powershell.exe -ArgumentList '-NoProfile', '-Command', "while (-not (Test-Path '$env:RUNNER_TEMP\vai')) { Start-Sleep -Milliseconds 100 }; & cmd.exe /c 'ping -n 30 127.0.0.1 > nul'" -PassThru -WindowStyle Hidden
$pai.PriorityClass = 'Normal'; [H]::Pôr($pai.Handle, 2, 5, 0, $null); $pai.Refresh(); Write-Host "HERANCA pai antes:    $([H]::Ler($pai.Handle, $pai.PriorityClass))"
$pai.PriorityClass = 'BelowNormal'; [H]::Pôr($pai.Handle, 1, 2, 1, [uint32[]]@(258, 259)); $pai.Refresh(); Write-Host "HERANCA pai rebaixado: $([H]::Ler($pai.Handle, $pai.PriorityClass))"
[IO.File]::WriteAllText("$env:RUNNER_TEMP\vai", ''); Start-Sleep 3
foreach ($f in Get-CimInstance Win32_Process -Filter "ParentProcessId=$($pai.Id)") { $p = Get-Process -Id $f.ProcessId; Write-Host "HERANCA filho $($f.Name): $([H]::Ler($p.Handle, $p.PriorityClass))" }
