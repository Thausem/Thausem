// Regra de ouro do app: toda mudança passa por Mudar, que anota o valor antigo no disco ANTES de mexer.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Principal;
using Microsoft.Win32;
using Registro = System.Collections.Generic.Dictionary<string, object>;

namespace Thausem;

static class Pasta
{
    public static readonly string Dados = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "ThausemOtimizador");
    public static string Em(params string[] p) => Path.Combine(new[] { Dados }.Concat(p).ToArray());

    static SecurityIdentifier Sid(string s) => new(s);
    // O histórico é lido com poder de administrador, então programas comuns podem ler, mas não escrever.
    public static void Preparar()
    {
        var admins = Sid("S-1-5-32-544");
        Directory.CreateDirectory(Dados);
        var raiz = new DirectoryInfo(Dados);
        if ((raiz.Attributes & FileAttributes.ReparsePoint) != 0) throw new Exception($"A pasta {Dados} é um atalho. Apague-a e abra o app de novo.");
        if (!raiz.GetAccessControl(AccessControlSections.Owner).GetOwner(typeof(SecurityIdentifier)).Equals(admins) || !raiz.GetAccessControl().AreAccessRulesProtected)
        {
            var s = new DirectorySecurity(); s.SetOwner(admins); s.SetAccessRuleProtection(true, false);
            foreach (var (quem, o) in new[] { (admins, FileSystemRights.FullControl), (Sid("S-1-5-18"), FileSystemRights.FullControl), (Sid("S-1-5-32-545"), FileSystemRights.ReadAndExecute) })
                s.AddAccessRule(new FileSystemAccessRule(quem, o, InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
            raiz.SetAccessControl(s);
            // O que já estava dentro passa a herdar daqui.
            foreach (var f in raiz.GetFiles("*", SearchOption.AllDirectories)) { var a = new FileSecurity(); a.SetOwner(admins); a.SetAccessRuleProtection(false, false); f.SetAccessControl(a); }
            foreach (var d in raiz.GetDirectories("*", SearchOption.AllDirectories)) { var a = new DirectorySecurity(); a.SetOwner(admins); a.SetAccessRuleProtection(false, false); d.SetAccessControl(a); }
        }
        Directory.CreateDirectory(Em("historico")); Directory.CreateDirectory(Em("relatorios"));
    }
}

// Quando uma etapa demorada rodou e o que achou, para não repetir à toa.
static class Marcas
{
    static string Arquivo => Pasta.Em("marcas.json");
    public static (DateTime Data, bool Ok, string Texto)? Ler(string nome) =>
        Json.LerArquivo(Arquivo) is { } m && m.TryGetValue(nome, out var v) && v is Registro r ? (DateTime.Parse((string)r["data"]), (string)r["resultado"] == "ok", r["texto"] as string ?? "") : null;
    public static void Gravar(string nome, bool ok, string texto = "")
    {
        var m = Json.LerArquivo(Arquivo) ?? new Registro();
        m[nome] = new Registro { ["data"] = DateTime.Now.ToString("s"), ["resultado"] = ok ? "ok" : "problema", ["texto"] = texto };
        Json.Gravar(Arquivo, m);
    }
}

sealed class Sessao
{
    public string Arquivo; public Registro Dados;
    public List<object> Registros => (List<object>)Dados["registros"];
    public int Restam => Registros.Cast<Registro>().Count(r => r["desfeito"] is not true);
    public DateTime Data => DateTime.ParseExact((string)Dados["id"], "yyyy-MM-dd_HH-mm-ss", null);
    public void Gravar() => Json.Gravar(Arquivo, Dados);
}

static class Historico
{
    static Sessao _s;
    public static string Item;   // de qual ajuste são as próximas anotações

    public static void Iniciar(string windows, object medidas)
    {
        string id = DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss");
        _s = new Sessao { Arquivo = Pasta.Em("historico", id + ".json"), Dados = new Registro { ["versao"] = 1, ["id"] = id, ["windows"] = windows, ["medidas"] = medidas, ["registros"] = new List<object>() } };
    }
    public static void Fechar() { _s = null; Item = null; }

    public static void Anotar(string tipo, params (string Nome, object Valor)[] campos)
    {
        if (_s == null) throw new InvalidOperationException("Nenhuma otimização em andamento: a mudança não foi feita porque não daria para desfazer.");
        var r = new Registro { ["tipo"] = tipo, ["item"] = Item, ["desfeito"] = false };
        foreach (var c in campos) r[c.Nome] = c.Valor;
        _s.Registros.Add(r); _s.Gravar();
    }

    // Mais nova primeiro.
    public static List<Sessao> Sessoes(bool paraDesfazer = false)
    {
        var l = new List<Sessao>();
        if (!Directory.Exists(Pasta.Em("historico"))) return l;
        foreach (string a in Directory.GetFiles(Pasta.Em("historico"), "*.json").OrderByDescending(a => a, StringComparer.Ordinal))
            try
            {
                var s = new Sessao { Arquivo = a, Dados = Json.LerArquivo(a) };
                // O PowerShell da versão antiga gravava uma lista de um item só sem os colchetes.
                if (s.Dados["registros"] is Registro um) s.Dados["registros"] = new List<object> { um };
                s.Dados["registros"] ??= new List<object>();
                if (!paraDesfazer || s.Restam > 0) l.Add(s);
            }
            catch (Exception e) when (e is IOException or FormatException or IndexOutOfRangeException or KeyNotFoundException or NullReferenceException or InvalidCastException) { Ctx.Avisar("Histórico ilegível: " + Path.GetFileName(a)); }
        return l;
    }
    // Quando este ajuste foi feito pela última vez e continua valendo.
    public static DateTime? Quando(string item) => Sessoes().FirstOrDefault(s => s.Registros.Cast<Registro>().Any(r => r["item"] as string == item && r["desfeito"] is not true))?.Data;

    public sealed class Resultado { public int Desfeitos; public List<string> Falhas = new(), Mantidos = new(); }
    public static Resultado Desfazer(Sessao s)
    {
        var x = new Resultado();
        for (int i = s.Registros.Count - 1; i >= 0; i--)
        {
            var r = (Registro)s.Registros[i];
            if (r["desfeito"] is true) continue;
            try
            {
                string nota = Voltar(r);
                r["desfeito"] = true;
                if (nota == null) x.Desfeitos++; else x.Mantidos.Add(nota);
            }
            catch (Exception e) { x.Falhas.Add($"{r["item"]}: {e.Message}"); }
            s.Gravar();
        }
        Sistema.Avisar("ImmersiveColorSet");
        return x;
    }
    // Só o ajuste em andamento, na sessão aberta (quando a pessoa não confirma a imagem do monitor).
    public static void DesfazerAtual()
    {
        foreach (Registro r in _s.Registros.Cast<Registro>().Where(r => r["item"] as string == Item && r["desfeito"] is not true).Reverse().ToList()) { Voltar(r); r["desfeito"] = true; }
        _s.Gravar();
    }

    // Devolve null se desfez, ou um texto quando deixou como está de propósito.
    static string Voltar(Registro r)
    {
        string T(string c) => r.TryGetValue(c, out var v) ? v?.ToString() : null;
        int N(string c) => Convert.ToInt32(r[c]);
        bool B(string c) => r.TryGetValue(c, out var v) && v is true;
        switch (T("tipo"))
        {
            case "reg":
                string chave = T("caminho"), nome = T("nome"), tipo = T("tipoAntes");
                object agora = Mudar.Guardavel(Reg.Ler(chave, nome)), antes = r["antes"];
                if (Reg.Igual(agora, antes)) return null;   // já está como era
                if (!Reg.Igual(agora, r["depois"])) return $"{nome}: você mudou depois; mantive o seu valor.";
                bool vazia;
                using (var k = Reg.Abrir(chave, true))
                {
                    if (tipo == null) k.DeleteValue(nome, false);
                    else { var t = (RegistryValueKind)Enum.Parse(typeof(RegistryValueKind), tipo); k.SetValue(nome, Mudar.DeVolta(antes, t), t); }
                    vazia = k.ValueCount == 0 && k.SubKeyCount == 0;
                }
                if (B("chaveNova") && vazia) Reg.ApagarChave(chave);
                return null;
            case "servico":
                if (Servicos.Inicio(T("nome")) is { } ini && ini != N("antes")) Servicos.UsarInicio(T("nome"), N("antes"), B("atrasadoAntes"));
                return null;
            case "tarefa":   // na primeira versão do app só existia ligar, sem o campo "ligada"
                Tarefas.Ligar(T("pasta"), T("nome"), r.ContainsKey("ligada") && !B("ligada")); return null;
            case "placa": Rede.Gravar(T("placa"), T("chave"), T("antes")); return null;
            case "defender": Mudar.OpcaoDefender(T("opcao"), r["antes"]); return null;
            case "exclusao": Mudar.ExclusaoDefender(T("pasta"), false); return null;
            case "compressao": Mudar.CompressaoBruta(B("antes")); return null;
            case "hibernacao": Externo.Exigir("powercfg.exe", "/hibernate " + (B("antes") ? "on" : "off")); return null;
            case "plano":
                if (Energia.Existe(T("antes"))) Energia.Usar(T("antes")); else Energia.Usar(Energia.Equilibrado);
                if (B("criado") && Energia.Existe(T("depois"))) Energia.Apagar(T("depois"));
                return null;
            case "modo": Energia.UsarModo(T("antes")); return null;
            case "energia":
                if (!Energia.Existe(T("plano"))) return null;
                Energia.Gravar(T("plano"), T("sub"), T("conf"), N("antes")); Energia.Usar(Energia.Ativo); return null;
            case "monitor":
                var m = Tela.Listar().FirstOrDefault(x => x.Dispositivo == T("dispositivo"));
                if (m != null && m.Hz != N("antes")) Tela.UsarHz(m.Dispositivo, N("antes"));
                return null;
            case "recurso": Imagem.Recurso(T("nome"), B("antes")); return null;
            case "usb": Mudar.UsbBruto(T("dispositivo"), B("antes")); return null;
            case "boot": Externo.Exigir("bcdedit.exe", r["antes"] == null ? $"/deletevalue {{current}} {T("nome")}" : $"/set {{current}} {T("nome")} {T("antes")}"); return null;
            case "tcp": Mudar.TcpBruto(T("antes")); return null;
            default: throw new Exception("Tipo de histórico desconhecido: " + T("tipo"));
        }
    }
}

static class Mudar
{
    public static object Guardavel(object v) => v is byte[] b ? Convert.ToBase64String(b) : v;
    public static object DeVolta(object v, RegistryValueKind t) => t switch
    {
        RegistryValueKind.DWord => unchecked((int)Convert.ToInt64(v)),
        RegistryValueKind.QWord => Convert.ToInt64(v),
        RegistryValueKind.Binary => Convert.FromBase64String((string)v),
        RegistryValueKind.MultiString => v is IEnumerable<object> l ? l.Select(x => x?.ToString() ?? "").ToArray() : v == null ? new string[0] : new[] { v.ToString() },
        _ => v?.ToString() ?? ""
    };
    static RegistryValueKind TipoDe(object v) => v switch { int => RegistryValueKind.DWord, string => RegistryValueKind.String, byte[] => RegistryValueKind.Binary, string[] => RegistryValueKind.MultiString, _ => throw new ArgumentException("Tipo de registro não previsto") };

    // valor null = apagar
    public static void Valor(string caminho, string nome, object valor)
    {
        caminho = Reg.Real(caminho);
        bool existia; object antes = null; RegistryValueKind? tipo = null;
        using (var k = Reg.Abrir(caminho))
        {
            existia = k != null; antes = k?.GetValue(nome, null, RegistryValueOptions.DoNotExpandEnvironmentNames);
            if (antes != null) tipo = k.GetValueKind(nome);
        }
        if (valor == null ? antes == null : tipo == TipoDe(valor) && Reg.Igual(antes, valor)) return;
        Historico.Anotar("reg", ("caminho", caminho), ("nome", nome), ("antes", Guardavel(antes)), ("tipoAntes", tipo?.ToString()), ("depois", Guardavel(valor)), ("tipoDepois", valor == null ? null : TipoDe(valor).ToString()), ("chaveNova", !existia));
        using var e = Reg.Abrir(caminho, true);
        if (valor == null) e.DeleteValue(nome, false); else e.SetValue(nome, valor, TipoDe(valor));
    }
    public static void Servico(string nome, int inicio, bool atrasado = false)
    {
        if (Servicos.Inicio(nome) is not { } antes || antes == inicio) return;
        Historico.Anotar("servico", ("nome", nome), ("antes", antes), ("atrasadoAntes", Servicos.Atrasado(nome)), ("depois", inicio));
        Servicos.UsarInicio(nome, inicio, inicio == 2 ? atrasado : null);
    }
    // Tenta todos e só reclama no fim, com o nome dos que o Windows não deixou mudar.
    public static void VariosServicos(IEnumerable<(string Nome, int Inicio)> lista)
    {
        var erros = new List<string>();
        foreach (var (nome, inicio) in lista) try { Servico(nome, inicio, nome == "UsoSvc" && inicio == 2); } catch (System.ComponentModel.Win32Exception) { erros.Add(nome); }
        if (erros.Count > 0) throw new Falha("O Windows não deixou mudar: " + erros.Juntar());
    }
    public static void Tarefa(string pasta, string nome, bool ligada)
    {
        Historico.Anotar("tarefa", ("pasta", pasta), ("nome", nome), ("ligada", ligada));
        Tarefas.Ligar(pasta, nome, ligada);
    }
    // Só vale depois de reiniciar, para não derrubar a internet no meio da otimização.
    public static void Placa(string placa, string chave, string antes, string valor)
    {
        Historico.Anotar("placa", ("placa", placa), ("chave", chave), ("antes", antes), ("depois", valor));
        Rede.Gravar(placa, chave, valor);
    }

    // ---------- Energia ----------
    public static void Plano(string guid) { Historico.Anotar("plano", ("antes", Energia.Ativo), ("depois", guid)); Energia.Usar(guid); }
    public static void Modo(string guid) { Historico.Anotar("modo", ("antes", Energia.Modo), ("depois", guid)); Energia.UsarModo(guid); }
    public static void ValorEnergia(string sub, string conf, int valor)
    {
        string p = Energia.Ativo;
        Historico.Anotar("energia", ("plano", p), ("sub", sub), ("conf", conf), ("antes", Energia.Ler(p, sub, conf) ?? 0), ("depois", valor));
        Energia.Gravar(p, sub, conf, valor); Energia.Usar(p);
    }
    // Parte do Equilibrado, e não do "Desempenho Máximo": assim o Windows continua sabendo separar núcleos rápidos e econômicos.
    public static void CriarPlano(string antes)
    {
        Energia.Copiar(Energia.Equilibrado, Energia.Thausem, "Thausem Desempenho", "Criado pelo Thausem Turbo Boost");
        foreach (var a in Catalogo.AjustesPlano) if (Energia.Ler(Energia.Thausem, a.Sub, a.Conf) != null) Energia.Gravar(Energia.Thausem, a.Sub, a.Conf, a.Valor);
        // Mantém os tempos de tela e de suspensão que você já usa.
        foreach (var (sub, conf) in new[] { ("7516b95f-f776-4464-8c53-06167f40cc99", "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e"), ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "29f6c1db-86da-48c5-9fdb-f2b67b1f44da") })
            if (Energia.Ler(antes, sub, conf) is { } v) Energia.Gravar(Energia.Thausem, sub, conf, v);
    }
    public static void PlanoThausem()
    {
        string antes = Energia.Ativo;
        if (Energia.Existe(Energia.Thausem)) Energia.Apagar(Energia.Thausem);
        Historico.Anotar("plano", ("antes", antes), ("depois", Energia.Thausem), ("criado", true));
        CriarPlano(antes); Energia.Usar(Energia.Thausem);
    }
    public static void Hibernacao(bool ligada) { Historico.Anotar("hibernacao", ("antes", !ligada)); Externo.Exigir("powercfg.exe", "/hibernate " + (ligada ? "on" : "off")); }

    // ---------- Windows ----------
    public static void Recurso(string nome, bool ligado) { Historico.Anotar("recurso", ("nome", nome), ("antes", !ligado), ("depois", ligado)); Imagem.Recurso(nome, ligado); }
    // valor null = apagar a opção
    public static void Boot(string nome, string antes, string valor)
    {
        Historico.Anotar("boot", ("nome", nome), ("antes", antes), ("depois", valor));
        Externo.Exigir("bcdedit.exe", valor == null ? $"/deletevalue {{current}} {nome}" : $"/set {{current}} {nome} {valor}");
    }
    public static void Hz(string dispositivo, int antes, int hz) { Historico.Anotar("monitor", ("dispositivo", dispositivo), ("antes", antes), ("depois", hz)); Tela.UsarHz(dispositivo, hz); }
    public static void Tcp(string antes, string valor) { Historico.Anotar("tcp", ("antes", antes), ("depois", valor)); TcpBruto(valor); }
    public static void TcpBruto(string valor) => Externo.Exigir("netsh.exe", "int tcp set global autotuninglevel=" + valor.ToLowerInvariant());
    public static void Compressao(bool ligada) { Historico.Anotar("compressao", ("antes", !ligada)); CompressaoBruta(ligada); }
    public static void CompressaoBruta(bool ligada) => Externo.Exigir(@"WindowsPowerShell\v1.0\powershell.exe", $"-NoProfile -Command \"{(ligada ? "Enable" : "Disable")}-MMAgent -MemoryCompression -ErrorAction Stop\"");
    public static void Usb(string dispositivo, bool ligada) { Historico.Anotar("usb", ("dispositivo", dispositivo), ("antes", !ligada), ("depois", ligada)); UsbBruto(dispositivo, ligada); }
    public static void UsbBruto(string dispositivo, bool ligada)
    {
        // Se o dispositivo foi desconectado, não há o que fazer.
        foreach (var d in Wmi.Ler(Wmi.Raiz, "SELECT * FROM MSPower_DeviceEnable")) using (d) if (d.Texto("InstanceName") == dispositivo && (bool)d["Enable"] != ligada) { d["Enable"] = ligada; d.Put(); }
    }

    // ---------- Antivírus ----------
    static void Exigir(uint r) { if (r != 0) throw new Falha($"O Defender recusou a mudança (0x{r:x8})."); }
    public static void Defender(string opcao, object antes, object valor) { Historico.Anotar("defender", ("opcao", opcao), ("antes", antes), ("depois", valor)); OpcaoDefender(opcao, valor); }
    public static void OpcaoDefender(string opcao, object valor) => Exigir(Wmi.Chamar(Wmi.Defender, "MSFT_MpPreference", "Set", (opcao, valor is bool ? valor : Convert.ToByte(valor))));
    public static void Excluir(string pasta) { Historico.Anotar("exclusao", ("pasta", pasta)); ExclusaoDefender(pasta, true); }
    public static void ExclusaoDefender(string pasta, bool por) => Exigir(Wmi.Chamar(Wmi.Defender, "MSFT_MpPreference", por ? "Add" : "Remove", ("ExclusionPath", new[] { pasta })));
}
