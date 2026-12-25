// Thausem Turbo Boost. Sem parâmetros, abre a janela. No terminal:
//   -Analisar          só mostra o diagnóstico
//   -Automatico        analisa e aplica tudo do modo escolhido, sem perguntar
//   -Modo X            seguro, profissional, maximo ou extremo (padrão)
//   -SemReparos        com -Automatico, pula as etapas demoradas (DISM, SFC, chkdsk)
//   -Desfazer          desfaz a última otimização
//   -Turbo X           ligar, desligar, automatico (liga ao abrir um jogo) ou manual
//   -Json ARQUIVO      grava o resultado para outro programa ler
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;

namespace Thausem;

static class Programa
{
    [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);
    [DllImport("kernel32.dll")] static extern bool AllocConsole();
    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int n);
    [DllImport("kernel32.dll")] static extern int GetFileType(IntPtr h);
    [DllImport("kernel32.dll")] static extern uint GetConsoleOutputCP();
    [DllImport("kernel32.dll")] static extern bool SetConsoleOutputCP(uint cp);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindowW(string classe, string titulo);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int c);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int MessageBoxW(IntPtr h, string t, string titulo, uint f);

    public const string Nome = "Thausem Turbo Boost";
    public static void Erro(string t) => MessageBoxW(IntPtr.Zero, t, Nome, 0x50010);
    // O detalhe técnico vai para um arquivo; a pessoa vê só a explicação.
    public static string Anotar(Exception e)
    {
        try { File.WriteAllText(Pasta.Em("relatorios", "erro.txt"), $"{DateTime.Now:s} {e}"); } catch (Exception x) when (x is IOException or UnauthorizedAccessException) { }
        return e is Falha ? e.Message : $"{e.Message}\n\nDetalhes em {Pasta.Em("relatorios", "erro.txt")}";
    }

    [STAThread]
    static int Main(string[] args)
    {
        if (args.Length > 0 && args[0] == ControleTurbo.Argumento)
        {
            try { Residente.Rodar(); return 0; } catch (Exception e) { File.WriteAllText(ControleTurbo.Erro, $"{DateTime.Now:s} {e}"); return 1; }
        }
        if (args.Length > 0) return Terminal(args);
        try
        {
            using var trava = Entrar(out bool dono);
            if (!dono)
            {
                IntPtr h = FindWindowW(null, Nome); if (h == IntPtr.Zero) throw new Falha("O app já está aberto.");
                ShowWindow(h, 9); SetForegroundWindow(h); return 0;
            }
            try { Janela(); } finally { trava.ReleaseMutex(); }
            return 0;
        }
        catch (Exception e) { Erro(Anotar(e)); return 1; }
    }
    [MethodImpl(MethodImplOptions.NoInlining)] static void Janela() => new Janela().Mostrar();   // separado para o terminal e o Turbo nem carregarem a parte gráfica

    static Mutex Entrar(out bool dono)
    {
        if (Environment.OSVersion.Version.Build < 22000) throw new Falha("Este app foi feito para o Windows 11.");
        if (!Environment.Is64BitProcess) throw new Falha("Este app precisa do Windows de 64 bits.");
        if (!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator)) throw new Falha("O app precisa de permissão de administrador. Abra de novo e clique em Sim.");
        var m = new Mutex(false, @"Global\ThausemOtimizador");
        try { dono = m.WaitOne(0); } catch (AbandonedMutexException) { dono = true; }
        if (dono) { Pasta.Preparar(); System.Runtime.ProfileOptimization.SetProfileRoot(Pasta.Dados); System.Runtime.ProfileOptimization.StartProfile("inicio.perfil"); ControleTurbo.Consertar(); }
        return m;
    }

    static int Terminal(string[] args)
    {
        // Usa a saída que já veio (arquivo ou outro programa); senão, o terminal que chamou; senão, abre um.
        bool abriu = false; uint cp = 0;
        if (GetFileType(GetStdHandle(-11)) is not (1 or 3)) { if (!AttachConsole(-1)) abriu = AllocConsole(); cp = GetConsoleOutputCP(); SetConsoleOutputCP(65001); }
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
        try
        {
            string modo = "extremo", turbo = null, json = null; bool analisar = false, automatico = false, semReparos = false, desfazer = false;
            for (int i = 0; i < args.Length; i++)
            {
                string Valor() => ++i < args.Length ? args[i] : throw new Falha("Faltou o valor de " + args[i - 1]);
                switch (args[i].ToLowerInvariant())
                {
                    case "-analisar": analisar = true; break;
                    case "-automatico": automatico = true; break;
                    case "-semreparos": semReparos = true; break;
                    case "-desfazer": desfazer = true; break;
                    case "-modo": modo = Valor().ToLowerInvariant(); if (!Motor.ModoExiste(modo)) throw new Falha("Modo desconhecido: " + modo); break;
                    case "-turbo": turbo = Valor().ToLowerInvariant(); break;
                    case "-json": json = Path.GetFullPath(Valor()); break;
                    default: throw new Falha($"Não conheço \"{args[i]}\". Use -Analisar, -Automatico, -Modo, -SemReparos, -Desfazer, -Turbo ou -Json.");
                }
            }
            if (!analisar && !automatico && !desfazer && turbo == null) throw new Falha("Diga o que fazer: -Analisar, -Automatico, -Desfazer ou -Turbo.");
            using var trava = Entrar(out bool dono); if (!dono) throw new Falha("O app já está aberto.");
            try { return Executar(automatico, semReparos, desfazer, modo, turbo, json); } finally { trava.ReleaseMutex(); }
        }
        catch (Exception e) { Console.WriteLine("Erro: " + (e is Falha ? e.Message : Anotar(e) + "\n" + e)); return 1; }
        finally
        {
            if (abriu) { Console.WriteLine("\nAperte Enter para fechar."); Console.ReadLine(); }
            if (cp != 0) SetConsoleOutputCP(cp);
        }
    }

    static int Executar(bool automatico, bool semReparos, bool desfazer, string modo, string turbo, string json)
    {
        if (turbo != null)
        {
            switch (turbo)
            {
                case "ligar": ControleTurbo.Pedir(true); break;
                case "desligar": ControleTurbo.Pedir(false); break;
                case "automatico": ControleTurbo.Automatico(true); break;
                case "manual": ControleTurbo.Automatico(false); break;
                default: throw new Falha("Use -Turbo ligar, desligar, automatico ou manual.");
            }
            var s = ControleTurbo.Ver(); Console.WriteLine($"Turbo {(s.Ligado ? "ligado" : "desligado")}. Automático: {(s.Automatico ? "sim" : "não")}."); return 0;
        }
        if (ControleTurbo.Ver().Ligado) throw new Falha("Desligue o Turbo antes: com ele ligado, a análise veria o PC em força total.");
        string ultimo = ""; Ctx.Avisar = t => { string e = System.Text.RegularExpressions.Regex.Replace(t, @"\d+", ""); if (e != ultimo) Console.WriteLine("  " + t); ultimo = e; };   // só o começo de cada etapa, não cada porcentagem
        if (desfazer)
        {
            Reg.Sid = Processos.DonoDaTela(); var s = Historico.Sessoes(true).FirstOrDefault();
            if (s == null) { Console.WriteLine("Não há nada para desfazer."); return 0; }
            var u = Historico.Desfazer(s); Console.WriteLine("Desfeito: " + u.Desfeitos); u.Mantidos.ForEach(t => Console.WriteLine("Mantido: " + t)); u.Falhas.ForEach(t => Console.WriteLine("Falhou: " + t));
            return u.Falhas.Count > 0 ? 1 : 0;
        }
        var relogio = Stopwatch.StartNew(); Motor.Analisar(); double segundos = relogio.Elapsed.TotalSeconds;
        var x = automatico ? Motor.Otimizar(Motor.Automaticos(modo, semReparos)) : null;
        if (json != null) Relatorio.GravarJson(json, x, segundos);
        Console.WriteLine($"\n{Ctx.Pc.Windows}\n{Ctx.Pc.Resumo}");
        foreach (var g in Motor.Comparacao.Concat(Motor.Itens).GroupBy(i => i.Categoria))
        {
            Console.WriteLine($"\n{g.Key}");
            foreach (var i in g)
            {
                string m = i.Fase != Fase.Nada ? i.Fase.ToString().ToLowerInvariant() : i.Estado switch { Estado.Pendente => i.NomeNivel.ToLowerInvariant(), Estado.Aviso => "atenção", Estado.Ok => "certo", Estado.Erro => "erro", Estado.Medida => "", _ => "não se aplica" };
                Console.WriteLine($"  {(m == "" ? "" : $"[{m}] ")}{i.Nome}: {i.Detalhe} {i.Dica}".TrimEnd());
            }
        }
        if (x == null) return 0;
        Console.WriteLine($"\n{x.Feitos} feitos, {x.Falhas} falhas, {x.Pulados} pulados. Ponto de restauração: {x.Ponto}.");
        if (x.Reiniciar) Console.WriteLine("Reinicie o PC para concluir.");
        return x.Falhas > 0 ? 1 : 0;
    }
}
