// Motor: verifica tudo ao mesmo tempo, otimiza um ajuste por vez, confere cada um e escreve o relatório.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Threading;

namespace Thausem;

sealed class Resumo { public int Feitos, Falhas, Pulados; public bool Reiniciar, Parado; public string Ponto = "criado"; public long MsPonto; }

static class Motor
{
    public static List<Item> Itens = new(), Comparacao = new();
    public static Action<Item> Publicar = _ => { };
    public static Action<int, int> Andar = (_, _) => { };
    public static Func<bool> Parar = () => false, ConfirmarTela;   // ConfirmarTela pergunta "a imagem está boa?"

    static Resposta Verificar(Item i)
    {
        try { return i.Verificar(); } catch (Exception e) { return new Resposta(Estado.Erro, "Não consegui verificar: " + e.Message); }
    }

    public static void Analisar()
    {
        Ctx.Avisar("Conhecendo o seu PC...");
        Ctx.Pc = Pc.Conhecer(); Ctx.Coleta = new Coleta(); Itens = new();
        Medidas.Medir();
        foreach (var m in Comparacao = Medidas.Comparar()) Publicar(m);
        Ctx.Avisar("Montando a lista do que verificar no seu PC...");
        Itens = Catalogo.Montar();

        // Quase todas esperam por disco, WMI ou rede, não por processador: várias ao mesmo tempo.
        // As que cronometram a rede ficam para o fim, com o PC já quieto.
        var fila = new ConcurrentQueue<Item>(Itens.OrderBy(i => i.Id is "roteador" or "dns")); var abertos = new HashSet<Item>(Itens); int total = Itens.Count;
        using var prontas = new ManualResetEvent(false);
        void Concluir(Item i, Resposta r, long ms)
        {
            lock (abertos)
            {
                if (!abertos.Remove(i)) return;
                i.Receber(r); i.Ms = ms; Publicar(i); int n = total - abertos.Count; Andar(n, total); Ctx.Avisar($"Verificando o Windows: {n} de {total} pontos");
                if (n == total) prontas.Set();
            }
        }
        for (int n = 0; n < 8; n++)
            new Thread(() => { while (fila.TryDequeue(out var i)) { var t = Stopwatch.StartNew(); var r = Verificar(i); try { Concluir(i, r, t.ElapsedMilliseconds); } catch (ObjectDisposedException) { return; } } }) { IsBackground = true }.Start();
        if (!prontas.WaitOne(TimeSpan.FromSeconds(120)))
        {
            List<Item> presos; lock (abertos) presos = abertos.ToList();
            foreach (var i in presos) Concluir(i, new Resposta(Estado.Erro, "O Windows demorou demais para responder"), 120000);
        }
        Relatorio.Gravar(null);
    }

    static readonly Dictionary<string, Nivel> Modos = new() { ["seguro"] = Nivel.Auto, ["profissional"] = Nivel.Pro, ["maximo"] = Nivel.Maximo, ["extremo"] = Nivel.Extremo };
    public static bool ModoExiste(string modo) => Modos.ContainsKey(modo);
    // Cada modo faz tudo do anterior e mais um pouco.
    public static bool NoModo(Item i, string modo) => i.Nivel <= Modos[modo];
    public static HashSet<string> Automaticos(string modo, bool semDemorados) => new(Itens.Where(i => i.Estado == Estado.Pendente && NoModo(i, modo) && !(semDemorados && i.Demorado)).Select(i => i.Id));

    public static Resumo Otimizar(HashSet<string> ids)
    {
        var x = new Resumo(); var todos = Itens.Where(i => ids.Contains(i.Id) && i.Aplicar != null && i.Estado == Estado.Pendente).ToList(); int comecei = 0, acabei = 0;
        Historico.Iniciar(Ctx.Pc.Windows, Medidas.Atual);
        try
        {
            Ctx.Avisar("Criando um ponto de restauração do Windows...");
            var relogio = Stopwatch.StartNew();
            try { PontoDeRestauracao(); } catch (Exception e) { x.Ponto = $"não foi possível criar ({e.Message})"; Ctx.Avisar("Sem ponto de restauração; sigo com o histórico do app, que também desfaz."); }
            x.MsPonto = relogio.ElapsedMilliseconds;
            var aoLado = new Thread(() => Fila(Vez.AoLado)) { IsBackground = true }; aoLado.Start();
            Fila(Vez.Normal); Fila(Vez.Depois); aoLado.Join(); Fila(Vez.Fim);
        }
        finally { Historico.Fechar(); }
        Relatorio.Gravar(x);
        return x;

        void Fila(Vez v)
        {
            foreach (var i in todos.Where(i => i.Vez == v))
            {
                if (Parar()) { x.Parado = true; return; }
                Ctx.Avisar($"{Interlocked.Increment(ref comecei)} de {todos.Count}: {i.Nome}"); i.Nota = ""; i.Fase = Fase.Fazendo; Publicar(i);
                if (v != Vez.AoLado) Historico.Item = i.Id;
                var tempo = Stopwatch.StartNew(); var fase = Fazer(i); i.MsAplicar = tempo.ElapsedMilliseconds;
                lock (x)
                {
                    if (fase == Fase.Feito) x.Feitos++; else if (fase == Fase.Falhou) x.Falhas++; else x.Pulados++;
                    if (fase == Fase.Feito && i.Reinicia) { x.Reiniciar = true; i.Nota = (i.Nota + " Vale depois de reiniciar.").Trim(); }
                }
                i.Fase = fase; Publicar(i); Andar(Interlocked.Increment(ref acabei), todos.Count);
            }
        }
    }
    static Fase Fazer(Item i)
    {
        var fase = Fase.Feito; bool tela = i.Id.StartsWith("hz:");
        if (tela && ConfirmarTela == null) { i.Nota = "Precisa de alguém olhando a tela. Faça pela janela do app."; return Fase.Pulado; }
        try
        {
            i.Aplicar(i);
            if (tela && !ConfirmarTela()) { Historico.DesfazerAtual(); fase = Fase.Pulado; i.Nota = "Você não confirmou a imagem, então voltei à taxa anterior."; }
        }
        catch (Exception e) { fase = Fase.Falhou; i.Nota = e.Message; }
        Ctx.Coleta = new Coleta(); i.Receber(Verificar(i));
        // Só digo "feito" se a verificação nova confirmar.
        if (fase != Fase.Feito || i.Estado is not (Estado.Pendente or Estado.Erro)) return fase;
        if (i.Categoria == "Limpeza") { i.Nota += " O resto está em uso."; return fase; }
        i.Nota = "O Windows não aceitou a mudança."; return Fase.Falhou;
    }

    // Rede de segurança extra: ponto de restauração do próprio Windows.
    static void PontoDeRestauracao()
    {
        const string wmi = @"root\default", classe = "SystemRestore", freq = "SystemRestorePointCreationFrequency"; const uint jaLigada = 1056;
        static void Conferir(uint r) { if (r is not (0 or jaLigada)) throw new Falha("código " + r); }
        using var k = Reg.Abrir(@"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore", true); object antes = k.GetValue(freq);
        try
        {
            Conferir(Wmi.Chamar(wmi, classe, "Enable", ("Drive", Ctx.Unidade + @":\")));
            k.SetValue(freq, 0);   // senão o Windows só aceita um por dia
            Conferir(Wmi.Chamar(wmi, classe, "CreateRestorePoint", ("Description", "Antes do Thausem Turbo Boost"), ("RestorePointType", 12), ("EventType", 100)));   // 12 = mudança de configurações, 100 = começo
        }
        finally { if (antes == null) k.DeleteValue(freq, false); else k.SetValue(freq, antes); }
    }
}

static class Relatorio
{
    public static string Arquivo => Pasta.Em("relatorios", "ultimo.html");

    static (string Classe, string Texto) Rotulo(Item i) => i.Fase switch
    {
        Fase.Feito => ("feito", "Feito agora"), Fase.Falhou => ("falhou", "Falhou"), Fase.Pulado => ("pulado", "Pulado"),
        _ => i.Estado switch
        {
            Estado.Ok => ("ok", "Certo"), Estado.Pendente => ("pendente", i.Nivel == Nivel.Auto ? "Para corrigir" : i.NomeNivel), Estado.Aviso => ("aviso", "Depende de você"),
            Estado.Erro => ("erro", "Não verificado"), Estado.Medida => (i.Tendencia == Tendencia.Pior ? "erro" : "ok", i.Tendencia switch { Tendencia.Melhor => "Melhorou", Tendencia.Pior => "Piorou", _ => "" }), _ => ("na", "Não se aplica")
        }
    };

    public static void Gravar(Resumo x)
    {
        static string H(string t) => WebUtility.HtmlEncode(t);
        var b = new StringBuilder(@"<!DOCTYPE html><html lang=""pt-BR""><head><meta charset=""utf-8""><meta name=""viewport"" content=""width=device-width""><title>Relatório do Thausem Turbo Boost</title><style>
:root{color-scheme:light dark}body{font:15px/1.5 'Segoe UI',sans-serif;max-width:980px;margin:32px auto;padding:0 16px}h1{margin-bottom:4px}h2{margin:28px 0 8px}
table{width:100%;border-collapse:collapse}td{padding:8px 10px 8px 0;border-top:1px solid #8884;vertical-align:top}td:first-child{width:120px;font-weight:600}
small{opacity:.75;display:block}.ok,.feito{color:#1a8f55}.aviso,.pendente,.pulado{color:#b86e00}.falhou,.erro{color:#d03b3b}.na{opacity:.6}</style></head><body>
<h1>Relatório do Thausem Turbo Boost</h1><p>");
        b.Append($"{H(Ctx.Pc.Nome)}, {DateTime.Now:dd/MM/yyyy HH:mm}<br>{H($"{Ctx.Pc.Modelo} | {Ctx.Pc.Windows}")}<br>{H(Ctx.Pc.Resumo)}</p>");
        if (x != null) b.Append($"<p><b>{Texto.Conta(x.Feitos, "correção feita", "correções feitas")}, {Texto.Conta(x.Falhas, "falha", "falhas")}.</b> Ponto de restauração: {H(x.Ponto)}.</p>");
        foreach (var g in Motor.Comparacao.Concat(Motor.Itens).GroupBy(i => i.Categoria))
        {
            b.Append($"<h2>{H(g.Key)}</h2><table>");
            foreach (var i in g)
            {
                var (classe, texto) = Rotulo(i); string extra = new[] { i.Nota, i.Dica }.Where(t => t != "").Juntar(" ");
                b.Append($"<tr><td class=\"{classe}\">{texto}</td><td><b>{H(i.Nome)}</b>{(i.TextoFps == "" ? "" : $" ({i.TextoFps})")}<br>{H(i.Atual)}{(extra == "" ? "" : "<br>" + H(extra))}<small>{H(i.Porque)}</small></td></tr>");
            }
            b.Append("</table>");
            if (g.First().Estado == Estado.Medida) b.Append("<p><small>Medido no começo desta análise. Compare depois de reiniciar e esperar uns 5 minutos; pequenas variações são normais.</small></p>");
        }
        File.WriteAllText(Arquivo, b.Append("</body></html>").ToString(), new UTF8Encoding(false));
    }

    // O mesmo resultado para outro programa ler.
    public static void GravarJson(string arquivo, Resumo x, double segundos) => Json.Gravar(arquivo, new Dictionary<string, object>
    {
        ["windows"] = Ctx.Pc.Windows, ["pc"] = Ctx.Pc.Resumo, ["segundosAnalise"] = Math.Round(segundos, 1), ["medidas"] = Medidas.Atual,
        ["feitos"] = x?.Feitos, ["falhas"] = x?.Falhas, ["pulados"] = x?.Pulados, ["reiniciar"] = x?.Reiniciar, ["ponto"] = x?.Ponto, ["msPonto"] = x?.MsPonto,
        ["itens"] = Motor.Itens.Select(i => new Dictionary<string, object>
        {
            ["id"] = i.Id, ["categoria"] = i.Categoria, ["nome"] = i.Nome, ["nivel"] = i.Nivel.ToString(), ["estado"] = i.Estado.ToString(), ["fase"] = i.Fase.ToString(), ["fps"] = i.Fps.ToString(),
            ["atual"] = i.Atual, ["nota"] = i.Nota, ["dica"] = i.Dica, ["link"] = i.Link, ["ms"] = i.Ms, ["msAplicar"] = i.MsAplicar, ["valores"] = i.Valores.Select(v => $"{Reg.Real(v.Chave)}|{v.Nome}").ToArray()
        }).ToArray()
    });
}
