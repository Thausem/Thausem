// Turbo: força total enquanto o jogo está aberto, e tudo de volta quando ele fecha.
// O processo do jogo nunca é tocado: prioridade alta nele deixaria som, mouse e rede sem vez, e anticheats não gostam.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace Thausem;

static class Turbo
{
    // Pausados durante o jogo e religados depois. Nada de som, rede, segurança ou anticheat.
    static readonly string[] Pausaveis = { "WSearch", "DoSvc", "BITS", "wuauserv", "DiagTrack" };
    // Saem do caminho do jogo, sem fechar. Discord, OBS, Spotify, som e periféricos ficam de fora de propósito.
    // O indexador da busca também: ele fecha com o serviço, e devagar demoraria a terminar.
    static readonly HashSet<string> Fundo = new(("chrome,msedge,msedgewebview2,firefox,opera,opera_gx,brave,vivaldi,steamwebhelper,EpicGamesLauncher,EpicWebHelper,EADesktop,EACefSubProcess,UbisoftConnect,UplayWebCore,upc,Battle.net,GalaxyClient,GalaxyClient Helper,"
        + "RiotClientUx,RiotClientUxRender,Riot Client,LeagueClientUx,LeagueClientUxRender,OneDrive,Dropbox,GoogleDriveFS,ms-teams,Teams,WhatsApp,WhatsApp.Root,Telegram,Slack,SearchHost,Widgets,WidgetService,"
        + "PhoneExperienceHost,CompatTelRunner,OfficeClickToRun,Creative Cloud,CCXProcess,CCLibrary,AdobeIPCBroker,wallpaper32,wallpaper64,qbittorrent,uTorrent,GoogleUpdate,MicrosoftEdgeUpdate,AcroCEF,NahimicService,NahimicSvc32,NahimicSvc64").Split(','), StringComparer.OrdinalIgnoreCase);
    // Estes abrem jogos, e prioridade baixa passa para quem eles abrirem. Recebem só o que não passa.
    static readonly HashSet<string> AbremJogos = new("EpicGamesLauncher,EADesktop,UbisoftConnect,upc,Battle.net,GalaxyClient".Split(','), StringComparer.OrdinalIgnoreCase);
    static readonly Regex PastaDeJogo = new(@"\\(steamapps\\common|XboxGames|Epic Games|GOG Galaxy\\Games|GOG Games|EA Games|Origin Games|Ubisoft Game Launcher\\games|Rockstar Games|Battlestate Games)\\", RegexOptions.IgnoreCase),
        NomeDeJogo = new(@"\\(cs2|League of Legends|VALORANT-Win64-Shipping|FortniteClient-Win64-Shipping|RobloxPlayerBeta|r5apex(_dx12)?|Overwatch|Wow|Diablo IV|GTA5(_Enhanced)?|FiveM_.*GTAProcess|TslGame|RainbowSix(_Vulkan)?)\.exe$|\\[^\\]*minecraft[^\\]*\\.*\\javaw\.exe$", RegexOptions.IgnoreCase),
        NaoEhJogo = new(@"\\(wallpaper_engine|SteamVR|OBS Studio|Blender|Steamworks Shared|Aseprite|Soundpad|Launcher\\Portal|Epic Games\\Launcher|Rockstar Games\\Launcher|Social Club)\\|(launcher|crash\w*|setup|install\w*|updater?|report\w*|EasyAntiCheat\w*|start_protected_game)\.exe$", RegexOptions.IgnoreCase);
    public static bool EhJogo(string exe) => exe != "" && !NaoEhJogo.IsMatch(exe) && (NomeDeJogo.IsMatch(exe) || PastaDeJogo.IsMatch(exe));

    [StructLayout(LayoutKind.Sequential)] struct ECONOMIA { public uint Versao, Controle, Estado; }
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool h, int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool SetPriorityClass(IntPtr h, uint c);
    [DllImport("kernel32.dll")] static extern uint GetPriorityClass(IntPtr h);
    [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref ECONOMIA e, int t);
    [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr h, int c, ref ECONOMIA e, int t);
    [DllImport("kernel32.dll")] static extern bool GetProcessInformation(IntPtr h, int c, ref uint v, int t);
    [DllImport("kernel32.dll")] static extern bool SetProcessInformation(IntPtr h, int c, ref uint v, int t);
    [DllImport("kernel32.dll")] static extern bool GetProcessTimes(IntPtr h, out long c, out long e, out long k, out long u);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool QueryFullProcessImageNameW(IntPtr h, uint f, StringBuilder s, ref int n);
    [DllImport("kernel32.dll")] static extern bool GetSystemCpuSetInformation(byte[] b, int t, out int n, IntPtr p, uint f);
    [DllImport("kernel32.dll")] static extern bool GetProcessDefaultCpuSets(IntPtr h, uint[] ids, uint t, out uint n);
    [DllImport("kernel32.dll")] static extern bool SetProcessDefaultCpuSets(IntPtr h, uint[] ids, uint n);
    [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
    [DllImport("ntdll.dll")] static extern int NtSetTimerResolution(uint desejado, bool ligar, out uint atual);
    [DllImport("ntdll.dll")] static extern int NtQueryInformationProcess(IntPtr h, int c, ref uint v, int t, IntPtr n);
    [DllImport("ntdll.dll")] static extern int NtSetInformationProcess(IntPtr h, int c, ref uint v, int t);

    const uint Consultar = 0x1000, Ajustar = 0x2200, Normal = 0x20, AbaixoDoNormal = 0x4000;
    const int Economico = 4, PrioridadeMemoria = 0, PrioridadeDisco = 33;

    // O que foi mudado. Vai para o disco antes de cada mudança: se faltar luz, dá para restaurar depois.
    struct Mexido { public int Pid; public long Nasceu; public uint Prioridade, Controle, Estado, Disco, Memoria, Nucleos, Baixo; }   // Nucleos: limitei os núcleos dele. Baixo: baixei também as prioridades
    static readonly string Arquivo = Pasta.Em("turbo.txt");
    static string _plano = "", _nome = ""; static DateTime _desde;
    static readonly List<string> _parados = new();
    static readonly Dictionary<int, Mexido> _mexidos = new();
    public static bool Ligado { get; private set; }

    static void Salvar()
    {
        var s = new StringBuilder().Append("nome=").AppendLine(_nome).Append("desde=").AppendLine(_desde.ToString("s")).Append("plano=").AppendLine(_plano);
        foreach (string p in _parados) s.Append("servico=").AppendLine(p);
        foreach (var i in _mexidos.Values) s.AppendLine($"processo={i.Pid}|{i.Nasceu}|{i.Prioridade}|{i.Controle}|{i.Estado}|{i.Disco}|{i.Memoria}|{i.Nucleos}|{i.Baixo}");
        File.WriteAllText(Arquivo + ".tmp", s.ToString());
        if (File.Exists(Arquivo)) File.Replace(Arquivo + ".tmp", Arquivo, null); else File.Move(Arquivo + ".tmp", Arquivo);
    }
    static void Carregar()
    {
        _plano = _nome = ""; _parados.Clear(); _mexidos.Clear();
        foreach (string l in File.ReadAllLines(Arquivo))
        {
            int k = l.IndexOf('='); if (k < 0) continue;
            string v = l.Substring(k + 1);
            switch (l.Substring(0, k))
            {
                case "plano": _plano = v; break;
                case "nome": _nome = v; break;
                case "desde": DateTime.TryParse(v, out _desde); break;
                case "servico": _parados.Add(v); break;
                case "processo":
                    var p = Array.ConvertAll(v.Split('|'), ulong.Parse); uint N(int i, uint senao) => i < p.Length ? (uint)p[i] : senao;   // versões antigas gravavam menos campos
                    _mexidos[(int)p[0]] = new Mexido { Pid = (int)p[0], Nasceu = (long)p[1], Prioridade = N(2, Normal), Controle = N(3, 0), Estado = N(4, 0), Disco = N(5, 2), Memoria = N(6, 5), Nucleos = N(7, 0), Baixo = N(8, 1) }; break;
            }
        }
    }

    public static void Ligar(string nome, int jogo)
    {
        if (Ligado) return;
        _plano = ""; _nome = nome; _desde = DateTime.Now; _parados.Clear(); _mexidos.Clear(); Ligado = true;
        if (Energia.NaTomada && !Pc.EhX3DDuplo)
        {
            string atual = Energia.Ativo, novo = Energia.Existe(Energia.Thausem) ? Energia.Thausem : Energia.AltoDesempenho;
            if (atual != novo && Energia.Existe(novo)) { _plano = atual; Salvar(); Energia.Usar(novo); }
        }
        var abertos = AcalmarFundo(jogo);
        bool instalando = abertos.Exists(p => p.Nome == "TiWorker.exe");   // atualização pela metade não se interrompe
        foreach (string s in Pausaveis) if (!(instalando && s is "wuauserv" or "BITS") && Servicos.Estado(s) == 4) _parados.Add(s);
        Salvar();
        _parados.RemoveAll(s => !Servicos.Parar(s));
        Relogio(true); Salvar();
    }
    public static void Renomear(string nome) { _nome = nome; Salvar(); }
    public static void Desligar()
    {
        DevolverHerdeiros(Processos.Listar());
        foreach (var i in _mexidos.Values) Devolver(i);
        if (_plano != "" && Energia.Existe(_plano)) Energia.Usar(_plano);
        foreach (string s in _parados) Servicos.Iniciar(s);
        Relogio(false); Ligado = false; _mexidos.Clear(); _parados.Clear(); _plano = "";
        File.Delete(Arquivo);
    }
    // Conserta o que uma queda de luz deixou pela metade.
    public static void RestaurarSobra() { if (File.Exists(Arquivo)) { Carregar(); Desligar(); } }

    // Tira os programas de fundo do caminho. Repetido durante o jogo, para pegar os que abrirem depois.
    public static List<Processo> AcalmarFundo(int jogo)
    {
        var todos = Processos.Listar(); DevolverHerdeiros(todos);
        var nomes = todos.ToDictionary(p => p.Pid, p => p.Nome.SemExe()); var novos = new List<(IntPtr H, Mexido M)>(); bool mudou = false;
        // O processo principal de um navegador abre os outros dele, e também programas de fora.
        var principais = new HashSet<int>(todos.Where(p => nomes.TryGetValue(p.Pai, out string pai) && pai.Eh(nomes[p.Pid])).Select(p => p.Pai));
        foreach (var p in todos)
        {
            string nome = nomes[p.Pid]; if (p.Pid == jogo || !Fundo.Contains(nome)) continue;
            bool conheco = _mexidos.TryGetValue(p.Pid, out var m) && m.Nasceu == p.Nasceu; if (conheco && m.Baixo == 0) continue;
            IntPtr h = OpenProcess(Consultar | Ajustar, false, p.Pid);
            if (h == IntPtr.Zero) continue;   // protegido: não insiste
            // Só empurra para baixo quem está no normal: quem já se rebaixou sabe o que faz.
            if (GetPriorityClass(h) != Normal) { CloseHandle(h); continue; }
            if (!conheco)
            {
                var e = new ECONOMIA { Versao = 1 }; uint disco = 2, memoria = 5;
                GetProcessInformation(h, Economico, ref e, 12); GetProcessInformation(h, PrioridadeMemoria, ref memoria, 4); NtQueryInformationProcess(h, PrioridadeDisco, ref disco, 4, IntPtr.Zero);
                bool livre = GetProcessDefaultCpuSets(h, null, 0, out uint seus) && seus == 0;   // quem escolheu os próprios núcleos fica com eles
                mudou = true; _mexidos[p.Pid] = m = new Mexido
                {
                    Pid = p.Pid, Nasceu = p.Nasceu, Prioridade = Normal, Controle = e.Controle, Estado = e.Estado, Disco = disco, Memoria = memoria,
                    Nucleos = livre && NucleosDoFundo.Length > 0 ? 1u : 0, Baixo = AbremJogos.Contains(nome) || principais.Contains(p.Pid) ? 0u : 1
                };
            }
            novos.Add((h, m));
        }
        if (mudou) Salvar();
        foreach (var (h, m) in novos)
        {
            Economia(h, 1, 1);
            if (m.Nucleos == 1) SetProcessDefaultCpuSets(h, NucleosDoFundo, (uint)NucleosDoFundo.Length);
            if (m.Baixo == 1) Prioridades(h, AbaixoDoNormal, 1, 2);
            CloseHandle(h);
        }
        return todos;
    }
    // Quem nasce de um programa rebaixado herda as três prioridades dele (o modo econômico e os núcleos, não): volta ao normal.
    static void DevolverHerdeiros(List<Processo> todos)
    {
        long desde = _desde.ToUniversalTime().ToFileTimeUtc();
        foreach (var p in todos)
        {
            if (p.Nasceu < desde || _mexidos.ContainsKey(p.Pid) || !_mexidos.TryGetValue(p.Pai, out var pai) || pai.Baixo == 0 || p.Nasceu < pai.Nasceu) continue;
            IntPtr h = OpenProcess(Consultar | Ajustar, false, p.Pid); if (h == IntPtr.Zero) continue;
            uint processador = GetPriorityClass(h), disco = 2, memoria = 5; GetProcessInformation(h, PrioridadeMemoria, ref memoria, 4); NtQueryInformationProcess(h, PrioridadeDisco, ref disco, 4, IntPtr.Zero);
            bool herdou = disco == 1 && memoria == 2;   // o programa pode ter pedido a própria prioridade de processador e herdado só estas
            if (processador == AbaixoDoNormal || herdou) Prioridades(h, processador == AbaixoDoNormal ? pai.Prioridade : processador, herdou ? pai.Disco : disco, herdou ? pai.Memoria : memoria);
            CloseHandle(h);
        }
    }
    static void Devolver(Mexido i)
    {
        IntPtr h = OpenProcess(Consultar | Ajustar, false, i.Pid); if (h == IntPtr.Zero) return;
        if (Nasceu(h) == i.Nasceu)   // senão, o número foi reaproveitado por outro programa
        {
            Economia(h, i.Controle, i.Estado);
            if (i.Nucleos == 1) SetProcessDefaultCpuSets(h, null, 0);
            if (i.Baixo == 1) { uint agora = GetPriorityClass(h); Prioridades(h, agora == AbaixoDoNormal ? i.Prioridade : agora, i.Disco, i.Memoria); }
        }
        CloseHandle(h);
    }
    static void Economia(IntPtr h, uint controle, uint estado) { var e = new ECONOMIA { Versao = 1, Controle = controle, Estado = estado }; SetProcessInformation(h, Economico, ref e, 12); }
    static void Prioridades(IntPtr h, uint processador, uint disco, uint memoria) { SetPriorityClass(h, processador); SetProcessInformation(h, PrioridadeMemoria, ref memoria, 4); NtSetInformationProcess(h, PrioridadeDisco, ref disco, 4); }

    // Onde os programas de fundo podem rodar durante o jogo: um terço dos núcleos, começando pelos mais fracos. O jogo pode usar todos.
    // Só a prioridade não basta: dois programas no mesmo núcleo físico dividem a velocidade dele.
    static readonly uint[] NucleosDoFundo = EscolherNucleos();
    static uint[] EscolherNucleos()
    {
        var b = new byte[64 * 1024]; if (Pc.EhX3DDuplo || !GetSystemCpuSetInformation(b, b.Length, out int n, IntPtr.Zero, 0)) return new uint[0];
        var l = new List<(uint Id, int Nucleo, int Classe, int Preferido)>();
        for (int i = 0; i < n; i += BitConverter.ToInt32(b, i)) if (BitConverter.ToUInt16(b, i + 12) == 0) l.Add((BitConverter.ToUInt32(b, i + 8), b[i + 15], b[i + 18], b[i + 20]));
        var nucleos = l.GroupBy(x => x.Nucleo).OrderBy(g => g.First().Classe).ThenBy(g => g.Max(x => x.Preferido)).ThenByDescending(g => g.Key).ToList(); if (nucleos.Count < 2) return new uint[0];
        int fracos = nucleos.Count(g => g.First().Classe == nucleos[0].First().Classe);   // em processador com núcleos econômicos, todos eles
        return nucleos.Take(fracos < nucleos.Count ? fracos : Math.Max(1, nucleos.Count / 3)).SelectMany(g => g.Select(x => x.Id)).ToArray();
    }
    static long Nasceu(IntPtr h) => GetProcessTimes(h, out long c, out _, out _, out _) ? c : 0;

    // Relógio de 0,5 ms enquanto joga. Vale para o PC todo se o item "Temporizador preciso" estiver aplicado.
    static void Relogio(bool ligar)
    {
        // O Windows 11 ignora o pedido de programas sem janela visível, a menos que eles digam que não querem isso.
        var e = new ECONOMIA { Versao = 1, Controle = ligar ? 4u : 0u };
        SetProcessInformation(GetCurrentProcess(), Economico, ref e, 12); NtSetTimerResolution(5000, ligar, out _);
    }
    // Prioridade alta para o próprio Turbo: ele precisa agir mesmo com o processador lotado, e quase não usa processador.
    public static void TerPressa() => SetPriorityClass(GetCurrentProcess(), 0x80);

    public static string Caminho(int pid)
    {
        IntPtr h = OpenProcess(Consultar, false, pid); if (h == IntPtr.Zero) return "";
        var s = new StringBuilder(1024); int n = s.Capacity; string r = QueryFullProcessImageNameW(h, 0, s, ref n) ? s.ToString() : ""; CloseHandle(h); return r;
    }
}

// O processo que fica perto do relógio. Sem jogo, dorme: só acorda quando a janela da frente muda.
static class Residente
{
    delegate IntPtr Receber(IntPtr h, uint m, IntPtr w, IntPtr l);
    delegate void Mudou(IntPtr gancho, uint evento, IntPtr h, int objeto, int filho, uint thread, uint ms);
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)] struct CLASSE { public int Tamanho; public uint Estilo; public Receber Proc; public int ExtraC, ExtraJ; public IntPtr Modulo, Icone, Cursor, Fundo; public string Menu, Nome; public IntPtr Pequeno; }
    [StructLayout(LayoutKind.Sequential)] struct MENSAGEM { public IntPtr H; public uint M; public IntPtr W, L; public uint Tempo; public int X, Y, Extra; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct BANDEJA
    {
        public int Tamanho; public IntPtr Janela; public uint Id, Marcas, Mensagem; public IntPtr Icone;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string Dica;
        public uint Estado, Mascara;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string Texto;
        public uint Versao;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string Titulo;
        public uint TipoAviso; public Guid Guid; public IntPtr IconeAviso;
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern ushort RegisterClassExW(ref CLASSE c);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr CreateWindowExW(uint ex, string classe, string nome, uint estilo, int x, int y, int l, int a, IntPtr pai, IntPtr menu, IntPtr modulo, IntPtr p);
    [DllImport("user32.dll")] static extern IntPtr DefWindowProcW(IntPtr h, uint m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool PeekMessageW(out MENSAGEM m, IntPtr h, uint a, uint b, uint tirar);
    [DllImport("user32.dll")] static extern IntPtr DispatchMessageW(ref MENSAGEM m);
    [DllImport("user32.dll", SetLastError = true)] static extern uint MsgWaitForMultipleObjectsEx(uint n, IntPtr[] h, uint ms, uint oque, uint f);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern uint RegisterWindowMessageW(string n);
    [DllImport("user32.dll")] static extern IntPtr SetWinEventHook(uint de, uint ate, IntPtr dll, Mudou f, uint pid, uint thread, uint marcas);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
    [DllImport("user32.dll")] static extern IntPtr CreateIconFromResourceEx(byte[] b, int n, bool icone, uint versao, int l, int a, uint f);
    [DllImport("user32.dll")] static extern int GetSystemMetrics(int i);
    [DllImport("user32.dll")] static extern IntPtr CreatePopupMenu();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool AppendMenuW(IntPtr m, uint f, UIntPtr id, string t);
    [DllImport("user32.dll")] static extern int TrackPopupMenu(IntPtr m, uint f, int x, int y, int r, IntPtr h, IntPtr p);
    [DllImport("user32.dll")] static extern bool DestroyMenu(IntPtr m);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out long xy);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern bool Shell_NotifyIconW(uint oque, ref BANDEJA b);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool h, int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);

    const uint DaBandeja = 0x8001, Fechando = 0x16, SoltouEsquerdo = 0x202, SoltouDireito = 0x205;
    static readonly Receber _proc = NaMensagem; static readonly Mudou _mudou = (_, _, h, _, _, _, _) => Olhar(h);
    static BANDEJA _b; static IntPtr _frio, _quente, _espera; static uint _barraNova;
    static int _jogo, _ignorado; static bool _manual, _sair, _pedido;
    static bool Automatico => File.Exists(ControleTurbo.Marca);

    static IntPtr LerIcone(string nome)
    {
        using var s = typeof(Residente).Assembly.GetManifestResourceStream(nome); var b = new byte[s.Length]; s.Read(b, 0, b.Length);
        int lado = GetSystemMetrics(49), melhor = 6;   // 49 = tamanho de ícone pequeno nesta tela
        for (int i = 6; i < 6 + 16 * BitConverter.ToUInt16(b, 4); i += 16) if (b[melhor] < lado && b[i] > b[melhor]) melhor = i;
        var img = new byte[BitConverter.ToInt32(b, melhor + 8)]; Array.Copy(b, BitConverter.ToInt32(b, melhor + 12), img, 0, img.Length);
        return CreateIconFromResourceEx(img, img.Length, true, 0x30000, lado, lado, 0);
    }
    static void Pintar(uint oque, string titulo = null, string texto = null)
    {
        _b.Marcas = titulo == null ? 7u : 0x17u;   // mensagem, ícone, dica e, se tiver, aviso
        _b.Icone = Turbo.Ligado ? _quente : _frio; _b.Dica = Turbo.Ligado ? "Turbo ligado" : "Turbo esperando um jogo"; _b.Titulo = titulo; _b.Texto = texto;
        Shell_NotifyIconW(oque, ref _b);
    }

    static void Seguir(int pid)
    {
        if (_espera != IntPtr.Zero) CloseHandle(_espera);
        _jogo = pid; _espera = pid == 0 ? IntPtr.Zero : OpenProcess(0x100000, false, pid);   // para saber na hora quando ele fechar
    }
    static void Ligar(bool manual, string nome, int pid)
    {
        _manual = manual; Seguir(pid); Turbo.Ligar(nome, pid);
        Pintar(1, "Turbo ligado", nome == "" ? "Força total até você desligar." : $"Força total em {nome}.");
    }
    static void Desligar() { _ignorado = _jogo; Seguir(0); Turbo.Desligar(); Pintar(1, "Turbo desligado", "Tudo voltou ao normal."); }
    static void JogoFechou() { if (_manual) Seguir(0); else { Desligar(); _ignorado = 0; } }

    static void Olhar(IntPtr janela)
    {
        if (_jogo != 0 || !Turbo.Ligado && !Automatico) return;
        GetWindowThreadProcessId(janela, out int pid); if (pid <= 4 || pid == _ignorado) return;
        string exe = Turbo.Caminho(pid); if (!Turbo.EhJogo(exe)) return;
        string nome = Path.GetFileNameWithoutExtension(exe);
        if (Turbo.Ligado) { Seguir(pid); Turbo.Renomear(nome); } else Ligar(false, nome, pid);
    }
    static void Menu()
    {
        IntPtr m = CreatePopupMenu(); AppendMenuW(m, 0, (UIntPtr)1, Turbo.Ligado ? "Desligar Turbo" : "Ligar Turbo"); AppendMenuW(m, 0, (UIntPtr)2, "Sair");
        GetCursorPos(out long xy); SetForegroundWindow(_b.Janela);
        int r = TrackPopupMenu(m, 0x182, (int)xy, (int)(xy >> 32), 0, _b.Janela, IntPtr.Zero); DestroyMenu(m);   // devolve a escolha
        if (r == 2) _sair = true; else if (r == 1) { if (Turbo.Ligado) Desligar(); else Ligar(true, "", 0); }
    }
    static IntPtr NaMensagem(IntPtr h, uint m, IntPtr w, IntPtr l)
    {
        if (m == DaBandeja && (uint)l is SoltouDireito or SoltouEsquerdo) Menu();
        else if (m == Fechando && w != IntPtr.Zero && Turbo.Ligado) Turbo.Desligar();   // o Windows está desligando
        else if (m == _barraNova && m != 0) Pintar(0);   // o Explorer reiniciou
        else return DefWindowProcW(h, m, w, l);
        return IntPtr.Zero;
    }

    public static void Rodar()
    {
        using var unico = new Mutex(true, ControleTurbo.Trava, out bool primeiro); if (!primeiro) return;
        Turbo.TerPressa(); Turbo.RestaurarSobra();
        using var ligar = new EventWaitHandle(false, EventResetMode.AutoReset, ControleTurbo.Trava + ".Ligar");
        using var desligar = new EventWaitHandle(false, EventResetMode.AutoReset, ControleTurbo.Trava + ".Desligar");
        using var sair = new EventWaitHandle(false, EventResetMode.AutoReset, ControleTurbo.Trava + ".Sair");
        IntPtr modulo = Marshal.GetHINSTANCE(typeof(Residente).Module);
        var c = new CLASSE { Tamanho = Marshal.SizeOf(typeof(CLASSE)), Proc = _proc, Modulo = modulo, Nome = "ThausemTurbo" };
        if (RegisterClassExW(ref c) == 0) throw new Win32Exception();
        IntPtr j = CreateWindowExW(0, c.Nome, "Turbo", 0x80000000, 0, 0, 0, 0, IntPtr.Zero, IntPtr.Zero, modulo, IntPtr.Zero); if (j == IntPtr.Zero) throw new Win32Exception();   // nunca aparece
        _barraNova = RegisterWindowMessageW("TaskbarCreated"); _frio = LerIcone("frio.ico"); _quente = LerIcone("quente.ico");
        _b = new BANDEJA { Tamanho = Marshal.SizeOf(typeof(BANDEJA)), Janela = j, Id = 1, Mensagem = DaBandeja }; Pintar(0);
        SetWinEventHook(3, 3, IntPtr.Zero, _mudou, 0, 0, 0);   // 3 = a janela da frente mudou
        Olhar(GetForegroundWindow());

        Stopwatch vida = Stopwatch.StartNew(), volta = Stopwatch.StartNew();
        while (!_sair)
        {
            var h = new List<IntPtr> { ligar.SafeWaitHandle.DangerousGetHandle(), desligar.SafeWaitHandle.DangerousGetHandle(), sair.SafeWaitHandle.DangerousGetHandle() }; if (_espera != IntPtr.Zero) h.Add(_espera);
            uint r = MsgWaitForMultipleObjectsEx((uint)h.Count, h.ToArray(), (uint)Math.Max(0, 12000 - volta.ElapsedMilliseconds), 0x4FF, 4); if (r == uint.MaxValue) throw new Win32Exception();
            if (r == 0) { _pedido = true; if (!Turbo.Ligado) Ligar(true, "", 0); }
            else if (r == 1) { if (Turbo.Ligado) Desligar(); }
            else if (r == 2) _sair = true;
            else if (r == 3 && _espera != IntPtr.Zero) JogoFechou();
            while (PeekMessageW(out var m, IntPtr.Zero, 0, 0, 1)) DispatchMessageW(ref m);
            if (volta.ElapsedMilliseconds >= 12000)   // de tempos em tempos: programas abertos no meio do jogo e o que o aviso não pegou
            {
                volta.Restart();
                Olhar(GetForegroundWindow());
                if (Turbo.Ligado && !Turbo.AcalmarFundo(_jogo).Exists(p => p.Pid == _jogo) && _jogo != 0) JogoFechou();
            }
            // Sem automático e desligado, não há motivo para continuar aberto (espera o primeiro pedido por 20 s).
            if (!Turbo.Ligado && !Automatico && (_pedido || vida.ElapsedMilliseconds > 20000)) _sair = true;
        }
        if (Turbo.Ligado) Turbo.Desligar();
        Shell_NotifyIconW(2, ref _b);
    }
}

// Liga, desliga e instala o Turbo a partir da janela ou do terminal.
static class ControleTurbo
{
    public const string Trava = @"Global\ThausemTurbo", Argumento = "-Residente"; const string Tarefa = "Thausem Turbo";
    static readonly string Instalado = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Thausem Otimizador"), Exe = Path.Combine(Instalado, "Turbo-Boost.exe");
    public static readonly string Marca = Pasta.Em("turbo-automatico"), Erro = Pasta.Em("turbo-erro.txt");

    public struct Situacao { public bool Ligado, Plano, Automatico; public string Nome; public int Processos, Servicos; }
    public static Situacao Ver()
    {
        var s = new Situacao { Nome = "", Automatico = File.Exists(Marca) };
        try
        {
            foreach (string l in File.ReadAllLines(Pasta.Em("turbo.txt")))
                if (l.StartsWith("nome=")) s.Nome = l.Substring(5); else if (l.StartsWith("plano=")) s.Plano = l.Length > 6; else if (l.StartsWith("servico=")) s.Servicos++; else if (l.StartsWith("processo=")) s.Processos++;
            s.Ligado = true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        return s;
    }
    public static bool Rodando { get { if (!Mutex.TryOpenExisting(Trava, out var m)) return false; m.Dispose(); return true; } }
    static bool Avisar(string qual) { if (!EventWaitHandle.TryOpenExisting($"{Trava}.{qual}", out var h)) return false; h.Set(); h.Dispose(); return true; }
    static bool Esperar(Func<bool> f, int segundos) { for (var t = Stopwatch.StartNew(); t.Elapsed.TotalSeconds < segundos; Thread.Sleep(50)) if (f()) return true; return f(); }

    // Ao abrir o app: devolve o que uma queda de luz deixou mudado e troca o Turbo antigo, em PowerShell, por este.
    public static void Consertar()
    {
        if (!Rodando) Turbo.RestaurarSobra();
        if (File.Exists(Path.Combine(Instalado, "turbo.ps1")) && !Ver().Ligado) { bool auto = File.Exists(Marca); Instalar(); if (auto) Automatico(true); }
    }
    static void Encerrar()
    {
        if (!Rodando) return;
        // O antigo não conhece o aviso de sair: ele fecha sozinho quando não está mais no automático.
        bool auto = File.Exists(Marca); if (!Avisar("Sair")) File.Delete(Marca);
        try { if (!Esperar(() => !Rodando, 45)) throw new Falha("O Turbo antigo não fechou. Reinicie o PC e tente de novo."); } finally { if (auto) File.WriteAllText(Marca, ""); }
    }
    // Roda da pasta Arquivos de Programas, onde só administradores escrevem.
    static void Instalar()
    {
        string eu = typeof(ControleTurbo).Assembly.Location;
        bool igual = File.Exists(Exe) && (eu.Eh(Exe) || Texto.Iguais(File.ReadAllBytes(eu), File.ReadAllBytes(Exe)));
        if (!igual) { Encerrar(); Directory.CreateDirectory(Instalado); File.Copy(eu, Exe, true); Sistema.Desbloquear(Exe); }
        foreach (string velho in new[] { "turbo.ps1", "turbo.cs" }) File.Delete(Path.Combine(Instalado, velho));
        // O plano de força total só é usado durante o jogo, então criá-lo não muda nada agora.
        if (!Energia.Existe(Energia.Thausem)) Mudar.CriarPlano(Energia.Ativo);
    }
    static void Abrir()
    {
        if (Rodando) return;
        File.Delete(Erro);
        // Pelo shell, ele não herda a saída deste processo: senão, um script que chamasse o app ficaria preso até o Turbo fechar.
        using var p = Process.Start(new ProcessStartInfo(Exe, Argumento) { UseShellExecute = true, WorkingDirectory = Instalado });
        if (!Esperar(() => Rodando || p.HasExited, 25) || !Rodando) throw new Falha("O Turbo não abriu. " + (File.Exists(Erro) ? File.ReadAllText(Erro) : ""));
    }
    public static void Pedir(bool ligar)
    {
        if (!ligar && !Rodando) { Turbo.RestaurarSobra(); return; }
        if (ligar) { if (!Ver().Ligado) Instalar(); Abrir(); }
        // O processo cria os avisos logo depois da trava.
        if (!Esperar(() => Avisar(ligar ? "Ligar" : "Desligar"), 5) || !Esperar(() => Ver().Ligado == ligar, 30)) throw new Falha("O Turbo não respondeu. Tente de novo; se repetir, reinicie o PC.");
    }
    public static void Automatico(bool ligar)
    {
        if (!ligar) { File.Delete(Marca); Tarefas.Apagar(Tarefa); if (!Ver().Ligado) Avisar("Sair"); return; }
        using var eu = WindowsIdentity.GetCurrent();
        if (eu.User.Value != Processos.DonoDaTela()) throw new Falha("O automático precisa que a sua própria conta do Windows seja de administrador. O botão Ligar Turbo funciona mesmo assim.");
        if (!Ver().Ligado) Instalar();
        Tarefas.Criar(Tarefa, $@"<Task version=""1.4"" xmlns=""http://schemas.microsoft.com/windows/2004/02/mit/task"">
<Triggers><LogonTrigger><UserId>{SecurityElement.Escape(eu.Name)}</UserId></LogonTrigger></Triggers>
<Principals><Principal id=""eu""><UserId>{eu.User.Value}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT0S</ExecutionTimeLimit></Settings>
<Actions Context=""eu""><Exec><Command>""{Exe}""</Command><Arguments>{Argumento}</Arguments></Exec></Actions></Task>");
        File.WriteAllText(Marca, ""); Abrir();
    }
}
