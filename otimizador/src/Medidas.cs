// Medições curtas do PC: a prova do que mudou entre antes e depois.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;

namespace Thausem;

static class Medidas
{
    static readonly (string Id, string Nome, string Unidade, int Casas)[] Tabela =
    {
        ("processos", "Processos abertos", "", 0), ("servicos", "Serviços rodando", "", 0), ("ramUsadaGB", "Memória em uso", " GB", 1),
        ("inicializacao", "Programas que abrem com o Windows", "", 0), ("boot", "Tempo para ligar", " s", 0), ("livreGB", "Espaço livre no disco do Windows", " GB", 1),
        ("cpu", "Resposta do processador depois de parado", " µs", 0), ("interferencia", "Tempo que o Windows rouba dos programas", "‰", 1), ("disco", "Leitura aleatória do disco", " µs", 0)
    };
    public static Dictionary<string, object> Atual;
    // Uso de processador de cada programa durante as medições, enquanto o app quase não trabalha.
    public static List<(string Nome, double Uso)> Pesados = new();
    public static List<Processo> Abertos = new();

    public static void Medir()
    {
        Ctx.Avisar("Medindo o seu PC (uns 5 segundos)...");
        var antes = Processos.Listar().ToDictionary(p => p.Pid, p => p.Cpu); var t = Stopwatch.StartNew();
        var boot = Eventos.Boot(); double total = Sistema.RamTotal, livre = Sistema.RamLivre;
        var m = new Dictionary<string, object>
        {
            ["data"] = DateTime.Now.ToString("s"), ["boot"] = boot?.Segundos, ["dataBoot"] = boot?.Data.ToString("s"), ["processos"] = antes.Count, ["servicos"] = Servicos.Listar().Count(s => s.Rodando),
            ["ramUsadaGB"] = Math.Round((total - livre) / (1L << 30), 1), ["inicializacao"] = Partida.Listar().Count(p => p.Ligada), ["livreGB"] = Math.Round(new DriveInfo(Ctx.Win.Substring(0, 1)).AvailableFreeSpace / (double)(1L << 30), 1),
            ["cpu"] = Math.Round(Medidor.RespostaCpu()),
            // Melhor de 3: uma tarefa passageira não deve decidir o número.
            ["interferencia"] = Math.Round(Enumerable.Range(0, 3).Min(_ => Medidor.Interferencia(600)), 1)
        };
        try { m["disco"] = Math.Round(Medidor.Disco4K(Pasta.Em("teste.tmp"))); } catch (Exception e) when (e is Win32Exception or IOException) { m["disco"] = null; }
        double janela = t.Elapsed.Ticks * (double)Environment.ProcessorCount; int eu = Process.GetCurrentProcess().Id;
        Abertos = Processos.Listar();
        Pesados = Abertos.Where(p => p.Pid != 0 && p.Pid != eu && antes.ContainsKey(p.Pid)).Select(p => (p.Nome, 100 * (p.Cpu - antes[p.Pid]) / janela)).Where(p => p.Item2 >= 15).OrderByDescending(p => p.Item2).ToList();
        Atual = m;
    }

    public static List<Item> Comparar()
    {
        // Como o PC era antes da otimização mais antiga que ainda está valendo.
        var antes = Historico.Sessoes(true).LastOrDefault()?.Dados["medidas"] as Dictionary<string, object>;
        var l = new List<Item>();
        foreach (var t in Tabela)
        {
            if (Atual[t.Id] == null) continue;
            string N(double v) => v.ToString("N" + t.Casas, Texto.Br) + t.Unidade;
            double a = Convert.ToDouble(Atual[t.Id]); double? v = antes != null && antes.TryGetValue(t.Id, out var x) && x != null ? Convert.ToDouble(x) : null;
            // O tempo de ligar só compara depois de um reinício novo.
            if (t.Id == "boot" && antes != null && Equals(antes["dataBoot"], Atual["dataBoot"])) v = null;
            string texto = N(a); var cor = Tendencia.Igual;
            if (v > 0)
            {
                double ganho = (v.Value - a) / v.Value * (t.Id == "livreGB" ? -1 : 1);
                // Diferença pequena é variação normal, não resultado.
                cor = ganho >= 0.05 ? Tendencia.Melhor : ganho <= -0.05 ? Tendencia.Pior : Tendencia.Igual;
                texto = $"Antes {N(v.Value)}, agora {texto} ({(cor == Tendencia.Igual ? "sem diferença" : $"{Math.Round(100 * Math.Abs(ganho))}% {(cor == Tendencia.Melhor ? "melhor" : "pior")}")})";
            }
            l.Add(new Item { Id = "medida:" + t.Id, Categoria = "Medições", Nome = t.Nome, Porque = "", Estado = Estado.Medida, Atual = texto, Tendencia = cor, Ordem = l.Count });
        }
        return l;
    }
}

static class Medidor
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr CreateFileW(string n, uint a, uint s, IntPtr sec, uint c, uint f, IntPtr t);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool ReadFile(IntPtr h, IntPtr b, uint n, out uint lidos, IntPtr o);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetFilePointerEx(IntPtr h, long d, IntPtr novo, uint m);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern IntPtr VirtualAlloc(IntPtr a, UIntPtr t, uint tipo, uint p);
    [DllImport("kernel32.dll")] static extern bool VirtualFree(IntPtr a, UIntPtr t, uint tipo);

    static double _lixo;
    static double Conta() { double x = 1; for (int i = 1; i < 60000; i++) x += Math.Sqrt(i) / (x + 1); return x; }
    static double Us(long ticks) => ticks * 1000000.0 / Stopwatch.Frequency;
    static double Mediana(List<double> l) { l.Sort(); return l[l.Count / 2]; }

    // Tempo para fazer uma conta fixa logo depois de o processador ficar parado (microssegundos).
    public static double RespostaCpu()
    {
        for (int i = 0; i < 50; i++) _lixo += Conta();
        var l = new List<double>();
        for (int i = 0; i < 30; i++)
        {
            Thread.Sleep(40);
            long a = Stopwatch.GetTimestamp(); _lixo += Conta();
            l.Add(Us(Stopwatch.GetTimestamp() - a));
        }
        return Mediana(l);
    }
    // Quanto tempo o Windows "roubou" de um programa que queria rodar sem parar (partes por mil).
    public static double Interferencia(int ms)
    {
        long f = Stopwatch.Frequency, ini = Stopwatch.GetTimestamp(), fim = ini + f * ms / 1000, ant = ini, roubado = 0;
        while (ant < fim)
        {
            long t = Stopwatch.GetTimestamp();
            if (t - ant > f / 50000) roubado += t - ant;   // buracos maiores que 20 microssegundos
            ant = t;
        }
        return 1000.0 * roubado / (ant - ini);
    }
    // Leitura aleatória de 4 KB direto do disco, sem cache (microssegundos por leitura).
    public static double Disco4K(string arquivo)
    {
        const int MB = 64;
        var b = new byte[1 << 20]; var r = new Random(1);
        using (var fs = new FileStream(arquivo, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20, FileOptions.WriteThrough))
            for (int i = 0; i < MB; i++) { r.NextBytes(b); fs.Write(b, 0, b.Length); }
        IntPtr h = CreateFileW(arquivo, 0x80000000, 1, IntPtr.Zero, 3, 0x20000000 | 0x10000000, IntPtr.Zero), m = IntPtr.Zero;
        if (h == (IntPtr)(-1)) throw new Win32Exception();
        try
        {
            m = VirtualAlloc(IntPtr.Zero, (UIntPtr)4096, 0x3000, 4);
            var l = new List<double>();
            for (var tudo = Stopwatch.StartNew(); l.Count < 3000 && tudo.ElapsedMilliseconds < 1200;)
            {
                long a = Stopwatch.GetTimestamp();
                if (!SetFilePointerEx(h, 4096L * r.Next(MB * 256), IntPtr.Zero, 0) || !ReadFile(h, m, 4096, out _, IntPtr.Zero)) throw new Win32Exception();
                l.Add(Us(Stopwatch.GetTimestamp() - a));
            }
            return Mediana(l);
        }
        finally { VirtualFree(m, UIntPtr.Zero, 0x8000); CloseHandle(h); File.Delete(arquivo); }
    }
}
