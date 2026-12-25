// Que PC é este, quem o usa, e as consultas que várias verificações dividem.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics.Eventing.Reader;
using System.IO;
using System.Linq;
using System.Management;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace Thausem;

static class Ctx
{
    public static Pc Pc;
    public static Coleta Coleta = new();
    public static Action<string> Avisar = _ => { };
    public static readonly string Win = Environment.GetFolderPath(Environment.SpecialFolder.Windows), ProgramData = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
    public static readonly char Unidade = Win[0];
}

sealed class PlacaVideo { public string Nome, Id; public DateTime? Driver; }

sealed class Pc
{
    public string Nome, Modelo, Windows, Versao, Edicao, Cpu, Perfil;
    public bool Portatil, NaTomada, Fraco, MesmoUsuario, Reinicio;
    public bool? BitLocker;   // null = não deu para saber
    public int Build, Nucleos, Threads, Ram;
    public ulong RamBytes;
    public DateTime LigadoDesde;
    public List<PlacaVideo> Placas;

    [DllImport("winbrand.dll", CharSet = CharSet.Unicode)] static extern IntPtr BrandingFormatString(string f);

    // Ryzen 9 X3D com dois blocos de núcleos depende do plano Equilibrado para escolher o bloco certo nos jogos.
    public static bool EhX3DDuplo => Regex.IsMatch(Reg.Texto(Processador, "ProcessorNameString"), "Ryzen 9 (7900X3D|7950X3D|9900X3D|9950X3D|7945HX3D|9955HX3D)");
    const string Processador = @"HKLM\HARDWARE\DESCRIPTION\System\CentralProcessor\0";

    public static Pc Conhecer()
    {
        Reg.Sid = Processos.DonoDaTela();
        const string cv = @"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion", bios = @"HKLM\HARDWARE\DESCRIPTION\System\BIOS";
        var bitlocker = Task.Run(() => Wmi.Tentar(@"root\cimv2\Security\MicrosoftVolumeEncryption", $"SELECT ConversionStatus FROM Win32_EncryptableVolume WHERE DriveLetter='{Ctx.Unidade}:'").Select(v => (bool?)(v.Num("ConversionStatus") != 0)).FirstOrDefault());
        var chassi = Task.Run(() => Wmi.Tentar(Wmi.Cim, "SELECT ChassisTypes FROM Win32_SystemEnclosure").SelectMany(c => (ushort[])c["ChassisTypes"] ?? new ushort[0]).Any(t => t is 8 or 9 or 10 or 14 or 30 or 31 or 32));
        var p = new Pc
        {
            Nome = Environment.MachineName, Modelo = $"{Reg.Texto(bios, "SystemManufacturer")} {Reg.Texto(bios, "SystemProductName")}".Trim(),
            Versao = Reg.Texto(cv, "DisplayVersion"), Edicao = Reg.Texto(cv, "EditionID"), Build = Environment.OSVersion.Version.Build,
            Cpu = Regex.Replace(Reg.Texto(Processador, "ProcessorNameString"), @"\s+", " ").Trim(),
            Nucleos = Sistema.Nucleos, Threads = Environment.ProcessorCount, RamBytes = Sistema.RamTotal, LigadoDesde = Sistema.LigadoDesde, NaTomada = Energia.NaTomada,
            Perfil = Environment.ExpandEnvironmentVariables(Reg.Texto(@"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\" + Reg.Sid, "ProfileImagePath")),
            MesmoUsuario = Reg.Sid == WindowsIdentity.GetCurrent().User.Value,
            Reinicio = Reg.Existe(@"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending") || Reg.Existe(@"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"),
            Placas = Dispositivos.Listar("{4d36e968-e325-11ce-bfc1-08002be10318}").Where(id => id.StartsWith("PCI") || id.StartsWith("ACPI")).Select(id => new PlacaVideo { Id = id, Nome = Dispositivos.NomeDe(id), Driver = Dispositivos.Ler(id, Dispositivos.DataDriver) as DateTime? }).ToList()
        };
        if (p.Perfil == "") p.Perfil = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        p.Ram = (int)Math.Round(p.RamBytes / (double)(1L << 30));
        p.Windows = $"{Marshal.PtrToStringUni(BrandingFormatString("%WINDOWS_LONG%"))} {p.Versao} ({p.Build}.{Reg.Num(cv, "UBR")})";
        p.Fraco = p.Ram <= 8 || p.Nucleos <= 2;
        p.Portatil = Energia.Portatil || chassi.Result;
        p.BitLocker = bitlocker.Result;
        return p;
    }
    public string Resumo => $"{Cpu} ({Nucleos} núcleos), {Ram} GB de memória, {(Placas.Count > 0 ? Placas.Select(p => p.Nome).Juntar(" + ") : "vídeo não identificado")}";
}

// Cada consulta roda uma vez só por análise, na primeira verificação que precisar dela.
sealed class Coleta
{
    readonly Lazy<Dictionary<string, Servico>> _servicos = new(() => Servicos.Listar().GroupBy(s => s.Nome, StringComparer.OrdinalIgnoreCase).ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase));
    readonly Lazy<ManagementObject> _defEstado = new(() => Wmi.Tentar(Wmi.Defender, "SELECT AntivirusEnabled, RealTimeProtectionEnabled, AntivirusSignatureAge FROM MSFT_MpComputerStatus").FirstOrDefault());
    readonly Lazy<ManagementObject> _defOpcoes = new(() => Wmi.Tentar(Wmi.Defender, "SELECT * FROM MSFT_MpPreference").FirstOrDefault());
    readonly Lazy<List<ManagementObject>> _discos = new(() => Wmi.Tentar(Wmi.Discos, "SELECT * FROM MSFT_PhysicalDisk"));
    readonly Lazy<List<PlacaRede>> _rede = new(Thausem.Rede.Listar);
    readonly Lazy<List<string>> _jogos = new(PastasDeJogos.Listar);
    readonly Lazy<List<(string Nome, string Completo)>> _apps = new(Loja.Pacotes);
    readonly Lazy<Dictionary<string, int>> _eventos = new(Eventos.Contar);

    public Dictionary<string, Servico> Serv => _servicos.Value;
    public ManagementObject DefenderEstado => _defEstado.Value;
    public ManagementObject DefenderOpcoes => _defOpcoes.Value;
    public bool DefenderLigado => DefenderEstado?["AntivirusEnabled"] is true;
    public List<ManagementObject> Discos => _discos.Value;
    public List<PlacaRede> Rede => _rede.Value;
    public List<string> Jogos => _jogos.Value;
    public List<(string Nome, string Completo)> Apps => _apps.Value;
    public Dictionary<string, int> Erros => _eventos.Value;

    // Vale a pena desligar? Só se liga junto com o PC ou se já rodou alguma vez desde então.
    // Serviços por usuário aparecem com um sufixo: OneSyncSvc_4f3a2.
    public bool Atua(string servico) => Servicos.Inicio(servico) is { } i && i < 4 && (i == 2 || Serv.Values.Any(s => !s.NuncaRodou && (s.Nome.Eh(servico) || s.Nome.StartsWith(servico + "_", StringComparison.OrdinalIgnoreCase))));
}

// ---------- Rede ----------
sealed class PlacaRede { public string Nome, Descricao, Chave, Interface, Roteador; public List<string> Dns; public long Velocidade; public bool Ativa, Cabo; }

static class Rede
{
    const string Classe = @"HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e972-e325-11ce-bfc1-08002be10318}", Conexoes = @"HKLM\SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002BE10318}";

    static string ChaveDe(string guid) => Reg.Chaves(Classe).Where(k => k.All(char.IsDigit)).Select(k => $@"{Classe}\{k}").FirstOrDefault(k => Reg.Texto(k, "NetCfgInstanceId").Eh(guid));

    // Só placas de verdade: nada de VPN, máquina virtual ou Bluetooth.
    public static List<PlacaRede> Listar()
    {
        var l = new List<PlacaRede>();
        foreach (var n in NetworkInterface.GetAllNetworkInterfaces())
        {
            string k = ChaveDe(n.Id);
            if (k == null || (Reg.Num(k, "Characteristics") & 4) != 4 || Reg.Texto(k, "ComponentId").StartsWith("bth", StringComparison.OrdinalIgnoreCase)) continue;
            var ip = n.GetIPProperties();
            string V4(IEnumerable<System.Net.IPAddress> a) => a.FirstOrDefault(x => x.AddressFamily == AddressFamily.InterNetwork && !x.Equals(System.Net.IPAddress.Any))?.ToString();
            l.Add(new PlacaRede
            {
                Nome = n.Name, Descricao = n.Description, Chave = k, Interface = @"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\" + n.Id.ToLowerInvariant(), Velocidade = n.Speed, Ativa = n.OperationalStatus == OperationalStatus.Up,
                Cabo = n.NetworkInterfaceType == NetworkInterfaceType.Ethernet, Roteador = V4(ip.GatewayAddresses.Select(g => g.Address)), Dns = ip.DnsAddresses.Where(d => d.AddressFamily == AddressFamily.InterNetwork).Select(d => d.ToString()).ToList()
            });
        }
        return l;
    }

    // Ajustes do driver que estão ligados e aceitam ser desligados (0).
    public static List<(string Placa, string Chave, string Nome, string Valor)> Ligados(IEnumerable<string> chaves) =>
        (from p in Ctx.Coleta.Rede where p.Ativa && p.Cabo
         from c in chaves
         let d = $@"{p.Chave}\Ndi\params\{c}" where Reg.Existe(d)
         let v = (Reg.Ler(p.Chave, c) ?? Reg.Ler(d, "Default"))?.ToString() ?? ""
         let aceitos = Reg.Nomes(d + @"\enum")
         where v != "" && v != "0" && (aceitos.Length == 0 || aceitos.Contains("0"))
         select (p.Nome, c, Reg.Texto(d, "ParamDesc"), v)).ToList();

    public static void Gravar(string conexao, string chave, string valor)
    {
        string guid = Reg.Chaves(Conexoes).FirstOrDefault(g => Reg.Texto($@"{Conexoes}\{g}\Connection", "Name") == conexao), k = guid == null ? null : ChaveDe(guid);
        if (k == null) return;   // a placa não está mais no PC
        using var r = Reg.Abrir(k, true);
        if (r.GetValue(chave) is int) r.SetValue(chave, int.Parse(valor), RegistryValueKind.DWord); else r.SetValue(chave, valor, RegistryValueKind.String);
    }

    // Pergunta direto a um servidor DNS quanto tempo ele leva para achar um site, em ms.
    public static double TempoDns(string servidor, string site)
    {
        var p = new List<byte> { 0x4f, 0x54, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0 };
        foreach (string parte in site.Split('.')) { p.Add((byte)parte.Length); p.AddRange(System.Text.Encoding.ASCII.GetBytes(parte)); }
        p.AddRange(new byte[] { 0, 0, 1, 0, 1 });
        using var u = new UdpClient(servidor, 53); u.Client.ReceiveTimeout = 1000;
        var t = System.Diagnostics.Stopwatch.StartNew();
        try { u.Send(p.ToArray(), p.Count); System.Net.IPEndPoint de = null; return u.Receive(ref de).Length > 12 ? t.Elapsed.TotalMilliseconds : 1000; } catch (SocketException) { return 1000; }
    }
}

// ---------- Tarefas agendadas ----------
static class Tarefas
{
    static object Servico() { var s = Com.Criar("Schedule.Service"); s.Chamar("Connect"); return s; }
    static bool Falta(Exception e) => e is FileNotFoundException or DirectoryNotFoundException or UnauthorizedAccessException or COMException;
    static object Abrir(object servico, string pasta) { try { return servico.Chamar("GetFolder", pasta == @"\" ? pasta : pasta.TrimEnd('\\')); } catch (Exception e) when (Falta(e)) { return null; } }

    // O nome aceita * no fim.
    public static List<(string Pasta, string Nome, bool Ligada)> Listar(params (string Pasta, string Nome)[] quais)
    {
        var l = new List<(string, string, bool)>(); var s = Servico();
        foreach (var g in quais.GroupBy(q => q.Pasta))
            if (Abrir(s, g.Key) is { } pasta)
                foreach (object t in (IEnumerable)pasta.Chamar("GetTasks", 1))
                {
                    string n = (string)t.Pegar("Name");
                    if (g.Any(q => q.Nome.EndsWith("*") ? n.StartsWith(q.Nome.TrimEnd('*'), StringComparison.OrdinalIgnoreCase) : n.Eh(q.Nome))) l.Add((g.Key, n, (bool)t.Pegar("Enabled")));
                }
        return l;
    }
    public static void Ligar(string pasta, string nome, bool ligada)
    {
        object t; try { t = Abrir(Servico(), pasta)?.Chamar("GetTask", nome); } catch (FileNotFoundException) { t = null; }
        if (t != null && (bool)t.Pegar("Enabled") != ligada) t.Por("Enabled", ligada);   // removida pelo Windows: nada a fazer
    }
    public static void Criar(string nome, string xml) => Abrir(Servico(), @"\").Chamar("RegisterTask", nome, xml, 6, null, null, 3);
    public static void Apagar(string nome) { try { Abrir(Servico(), @"\").Chamar("DeleteTask", nome, 0); } catch (FileNotFoundException) { } }
}

// ---------- Programas que abrem junto com o Windows ----------
sealed class Partida
{
    public string Nome, Comando, Chave, Valor; public bool Loja;
    public bool Ligada
    {
        get
        {
            object v = Reg.Ler(Chave, Valor);
            // Loja: 0/1 desligado, 2 ligado, 3/4 definido por política. Os outros: bit 1 do primeiro byte = desligado.
            return Loja ? v is 2 : v is not byte[] b || b.Length == 0 || (b[0] & 1) == 0;
        }
    }

    public static List<Partida> Listar()
    {
        const string cv = @"Software\Microsoft\Windows\CurrentVersion", aprov = cv + @"\Explorer\StartupApproved", loja = @"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData";
        var l = new List<Partida>();
        foreach (var (run, chave) in new[] { ($@"HKCU\{cv}\Run", $@"HKCU\{aprov}\Run"), ($@"HKLM\{cv}\Run", $@"HKLM\{aprov}\Run"), (@"HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", $@"HKLM\{aprov}\Run32") })
            l.AddRange(Reg.Nomes(run).Select(n => new Partida { Nome = n, Comando = Reg.Ler(run, n)?.ToString() ?? "", Chave = chave, Valor = n }));
        foreach (var (pasta, chave) in new[] { (Ctx.Pc.Perfil + @"\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup", $@"HKCU\{aprov}\StartupFolder"), (Ctx.ProgramData + @"\Microsoft\Windows\Start Menu\Programs\StartUp", $@"HKLM\{aprov}\StartupFolder") })
            if (Directory.Exists(pasta))
                l.AddRange(Directory.GetFiles(pasta).Where(f => !Path.GetFileName(f).Eh("desktop.ini")).Select(f => new Partida { Nome = Path.GetFileNameWithoutExtension(f), Comando = f, Chave = chave, Valor = Path.GetFileName(f) }));
        l.AddRange(from pacote in Reg.Chaves(loja) from t in Reg.Chaves($@"{loja}\{pacote}") let k = $@"{loja}\{pacote}\{t}" where Reg.Ler(k, "State") != null
                   select new Partida { Nome = Regex.Replace(pacote.Split('_')[0], @"^[0-9A-Fa-f]{5,}\.", ""), Comando = $"{pacote} {t}", Chave = k, Valor = "State", Loja = true });
        return l.GroupBy(p => p.Chave + "|" + p.Valor, StringComparer.OrdinalIgnoreCase).Select(g => g.First()).ToList();
    }
}

static class PastasDeJogos
{
    public static List<string> Listar()
    {
        var l = new List<string>();
        string steam = Reg.Texto(@"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath");
        if (steam != "")
        {
            l.Add(steam + @"\steamapps\common");
            string lista = steam + @"\steamapps\libraryfolders.vdf";
            if (File.Exists(lista)) foreach (Match m in Regex.Matches(File.ReadAllText(lista), "\"path\"\\s+\"([^\"]+)\"")) l.Add(m.Groups[1].Value.Replace(@"\\", @"\") + @"\steamapps\common");
        }
        foreach (string k in new[] { "league_of_legends.live", "valorant.live" })
        {
            string y = $@"{Ctx.ProgramData}\Riot Games\Metadata\{k}\{k}.product_settings.yaml";
            if (File.Exists(y) && Regex.Match(File.ReadAllText(y), "product_install_full_path:\\s*\"?([^\"\\r\\n]+)") is { Success: true } m) l.Add(m.Groups[1].Value.Replace('/', '\\').TrimEnd('\\', ' '));
        }
        string epic = Ctx.ProgramData + @"\Epic\EpicGamesLauncher\Data\Manifests";
        if (Directory.Exists(epic))
            foreach (string f in Directory.GetFiles(epic, "*.item"))
                try { if (Json.LerArquivo(f) is { } j && j.TryGetValue("InstallLocation", out var p) && p is string s) l.Add(s.Replace('/', '\\').TrimEnd('\\')); }
                catch (Exception e) when (e is IOException or FormatException or IndexOutOfRangeException) { }
        // Só pastas de verdade e nunca a raiz de um disco.
        return l.Where(p => Regex.IsMatch(p, @"^[A-Za-z]:\\[^\\]+") && Directory.Exists(p)).Distinct(StringComparer.OrdinalIgnoreCase).OrderBy(p => p).ToList();
    }
}

// ---------- Registro de eventos ----------
static class Eventos
{
    // Um passe só pelo registro do sistema, contando o que interessa dos últimos 30 dias.
    public static Dictionary<string, int> Contar()
    {
        const string tela = "Microsoft-Windows-WER-SystemErrorReporting", queda = "Microsoft-Windows-Kernel-Power", hw = "Microsoft-Windows-WHEA-Logger", freio = "Microsoft-Windows-Kernel-Processor-Power";
        string De(string p, string filtro) => $"(Provider[@Name='{p}'] and ({filtro}))";
        string q = $"*[System[TimeCreated[timediff(@SystemTime) <= 2592000000] and ({De(tela, "EventID=1001")} or {De(queda, "EventID=41")} or {De(hw, "Level=1 or Level=2")} or {De("disk", "EventID=7 or EventID=51 or EventID=153")} or {De(freio, "EventID=37")})]]";
        var c = new Dictionary<string, int> { ["tela"] = 0, ["queda"] = 0, ["hw"] = 0, ["disco"] = 0, ["freio"] = 0 };
        using var r = new EventLogReader(new EventLogQuery("System", PathType.LogName, q));
        for (int n = 0; n < 2000 && r.ReadEvent() is { } e; n++) using (e) c[e.ProviderName switch { tela => "tela", queda => "queda", hw => "hw", freio => "freio", _ => "disco" }]++;
        return c;
    }
    // O próprio Windows mede cada inicialização (evento 100).
    public static (int Segundos, DateTime Data)? Boot()
    {
        try
        {
            using var r = new EventLogReader(new EventLogQuery("Microsoft-Windows-Diagnostics-Performance/Operational", PathType.LogName, "*[System[EventID=100]]") { ReverseDirection = true });
            if (r.ReadEvent() is not EventLogRecord e) return null;
            using (e) return ((int)Math.Round(Convert.ToDouble(e.GetPropertyValues(new EventLogPropertySelector(new[] { "Event/EventData/Data[@Name='MainPathBootTime']" }))[0]) / 1000), e.TimeCreated ?? DateTime.MinValue);
        }
        catch (Exception e) when (e is EventLogException or UnauthorizedAccessException or InvalidCastException) { return null; }
    }
}
