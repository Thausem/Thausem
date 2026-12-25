// Turbo: roda num processo próprio, com ícone perto do relógio. Use somente C# 5.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.ServiceProcess;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Otimizador
{
    public static class Turbo
    {
        public const string PlanoThausem = "7a4e5d10-5a1c-4d6e-9b1f-746861757365";
        const string AltoDesempenho = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c";
        // Pausados durante o jogo e religados depois. Nada de som, rede, segurança ou anticheat.
        static readonly string[] Servicos = { "WSearch", "DoSvc", "BITS", "wuauserv", "DiagTrack" };
        // Saem do caminho do jogo, sem fechar. Discord, OBS, Spotify, som e periféricos ficam de fora de propósito.
        static readonly Regex Fundo = new Regex("^(chrome|msedge|msedgewebview2|firefox|opera|opera_gx|brave|vivaldi|steamwebhelper|EpicGamesLauncher|EpicWebHelper|EADesktop|EACefSubProcess|UbisoftConnect|UplayWebCore|upc|Battle\\.net|GalaxyClient|GalaxyClient Helper|RiotClientUx|RiotClientUxRender|Riot Client|LeagueClientUx|LeagueClientUxRender|OneDrive|Dropbox|GoogleDriveFS|ms-teams|Teams|WhatsApp|WhatsApp\\.Root|Telegram|Slack|SearchIndexer|SearchHost|SearchProtocolHost|SearchFilterHost|Widgets|WidgetService|PhoneExperienceHost|CompatTelRunner|OfficeClickToRun|Creative Cloud|CCXProcess|CCLibrary|AdobeIPCBroker|wallpaper32|wallpaper64|qbittorrent|uTorrent|GoogleUpdate|MicrosoftEdgeUpdate|AcroCEF|NahimicService|NahimicSvc32|NahimicSvc64)$", RegexOptions.IgnoreCase);
        static readonly Regex PastaDeJogo = new Regex(@"\\(steamapps\\common|XboxGames|Epic Games|GOG Galaxy\\Games|GOG Games|EA Games|Origin Games|Ubisoft Game Launcher\\games|Rockstar Games|Battlestate Games)\\", RegexOptions.IgnoreCase);
        static readonly Regex NomeDeJogo = new Regex(@"\\(cs2|League of Legends|VALORANT-Win64-Shipping|FortniteClient-Win64-Shipping|RobloxPlayerBeta|r5apex(_dx12)?|Overwatch|Wow|Diablo IV|GTA5(_Enhanced)?|FiveM_.*GTAProcess|TslGame|RainbowSix(_Vulkan)?)\.exe$|\\[^\\]*minecraft[^\\]*\\.*\\javaw\.exe$", RegexOptions.IgnoreCase);
        static readonly Regex NaoEhJogo = new Regex(@"\\(wallpaper_engine|SteamVR|OBS Studio|Blender|Steamworks Shared|Aseprite|Soundpad|Launcher\\Portal|Epic Games\\Launcher|Rockstar Games\\Launcher|Social Club)\\|(launcher|crash\w*|setup|install\w*|updater?|report\w*|EasyAntiCheat\w*|start_protected_game)\.exe$", RegexOptions.IgnoreCase);

        [StructLayout(LayoutKind.Sequential)] struct ESTADO_ENERGIA { public uint Versao, Controle, Estado; }
        [StructLayout(LayoutKind.Sequential)] struct SYSTEM_POWER_STATUS { public byte AC, Flag, Percent, Saver; public int Life, Full; }
        [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr OpenProcess(uint a, bool h, int pid);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetPriorityClass(IntPtr h, uint c);
        [DllImport("kernel32.dll", SetLastError = true)] static extern uint GetPriorityClass(IntPtr h);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool GetProcessInformation(IntPtr h, int c, ref ESTADO_ENERGIA e, uint t);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetProcessInformation(IntPtr h, int c, ref ESTADO_ENERGIA e, uint t);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool GetProcessTimes(IntPtr h, out long c, out long e, out long k, out long u);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool QueryFullProcessImageNameW(IntPtr h, uint f, StringBuilder s, ref uint n);
        [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(IntPtr h, out uint c);
        [DllImport("kernel32.dll")] static extern bool GetSystemPowerStatus(out SYSTEM_POWER_STATUS s);
        [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr p);
        [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
        [DllImport("ntdll.dll")] static extern int NtSetTimerResolution(uint desejado, bool ligar, out uint atual);
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out int pid);
        [DllImport("powrprof.dll")] static extern uint PowerGetActiveScheme(IntPtr r, out IntPtr g);
        [DllImport("powrprof.dll")] static extern uint PowerSetActiveScheme(IntPtr r, ref Guid g);

        const uint Consultar = 0x1000, Mudar = 0x0200, AbaixoDoNormal = 0x4000;

        // O que foi mudado. Vai para o disco a cada mudança: se faltar luz, dá para restaurar depois.
        class Item { public int Pid; public long Inicio; public uint Prioridade; public uint Controle, Estado; }
        static string _arquivo, _plano = "", _nome = ""; static DateTime _desde;
        static readonly List<string> _parados = new List<string>();
        static readonly Dictionary<int, Item> _itens = new Dictionary<int, Item>();
        public static bool Ligado { get; private set; }

        static void Salvar()
        {
            var s = new StringBuilder();
            s.AppendLine("nome=" + _nome).AppendLine("desde=" + _desde.ToString("s")).AppendLine("plano=" + _plano);
            foreach (var p in _parados) s.AppendLine("servico=" + p);
            foreach (var i in _itens.Values) s.AppendLine(String.Format("processo={0}|{1}|{2}|{3}|{4}", i.Pid, i.Inicio, i.Prioridade, i.Controle, i.Estado));
            File.WriteAllText(_arquivo + ".tmp", s.ToString(), new UTF8Encoding(false));
            if (File.Exists(_arquivo)) File.Replace(_arquivo + ".tmp", _arquivo, null); else File.Move(_arquivo + ".tmp", _arquivo);
        }
        static void Carregar()
        {
            _plano = ""; _nome = ""; _parados.Clear(); _itens.Clear();
            foreach (var l in File.ReadAllLines(_arquivo))
            {
                int k = l.IndexOf('='); if (k < 0) continue;
                string c = l.Substring(0, k), v = l.Substring(k + 1);
                if (c == "plano") _plano = v; else if (c == "nome") _nome = v; else if (c == "servico") _parados.Add(v);
                else if (c == "processo")
                {
                    var p = v.Split('|');
                    var i = new Item { Pid = int.Parse(p[0]), Inicio = long.Parse(p[1]), Prioridade = uint.Parse(p[2]), Controle = uint.Parse(p[3]), Estado = uint.Parse(p[4]) };
                    _itens[i.Pid] = i;
                }
            }
        }

        static string PlanoAtivo()
        {
            IntPtr p; if (PowerGetActiveScheme(IntPtr.Zero, out p) != 0) return "";
            try { return ((Guid)Marshal.PtrToStructure(p, typeof(Guid))).ToString(); } finally { LocalFree(p); }
        }
        static bool UsarPlano(string g) { var x = new Guid(g); return PowerSetActiveScheme(IntPtr.Zero, ref x) == 0; }
        static bool PlanoExiste(string g) { using (var k = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes\" + g)) return k != null; }
        static bool NaTomada() { SYSTEM_POWER_STATUS s; return !GetSystemPowerStatus(out s) || s.AC != 0; }
        static bool X3DDuplo() { return Regex.IsMatch("" + Registry.GetValue(@"HKEY_LOCAL_MACHINE\HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString", ""), "Ryzen 9 (7900X3D|7950X3D|9900X3D|9950X3D|7945HX3D|9955HX3D)"); }
        static bool InstalandoAtualizacao() { return Process.GetProcessesByName("TiWorker").Length > 0; }

        static long Inicio(IntPtr h) { long c, e, k, u; return GetProcessTimes(h, out c, out e, out k, out u) ? c : 0; }
        // O processo do jogo nunca é tocado: com prioridade alta e todos os núcleos ocupados, ele deixaria som, mouse e rede sem vez.
        static void Rebaixar(int pid)
        {
            if (_itens.ContainsKey(pid)) return;
            IntPtr h = OpenProcess(Consultar | Mudar, false, pid);
            if (h == IntPtr.Zero) return;   // protegido (anticheat, sistema): não insiste
            try
            {
                var e = new ESTADO_ENERGIA { Versao = 1 }; uint t = (uint)Marshal.SizeOf(typeof(ESTADO_ENERGIA));
                GetProcessInformation(h, 4, ref e, t);
                var i = new Item { Pid = pid, Inicio = Inicio(h), Prioridade = GetPriorityClass(h), Controle = e.Controle, Estado = e.Estado };
                // Só empurra para baixo quem está no normal: quem já se rebaixou sabe o que faz.
                if (i.Prioridade != 0x20) return;
                _itens[pid] = i; Salvar();
                SetPriorityClass(h, AbaixoDoNormal);
                // Modo econômico do Windows 11.
                var n = new ESTADO_ENERGIA { Versao = 1, Controle = 1, Estado = 1 };
                SetProcessInformation(h, 4, ref n, t);
            }
            finally { CloseHandle(h); }
        }
        static void Devolver(Item i)
        {
            IntPtr h = OpenProcess(Consultar | Mudar, false, i.Pid);
            if (h == IntPtr.Zero) return;
            try
            {
                if (Inicio(h) != i.Inicio) return;   // o número foi reaproveitado por outro programa
                SetPriorityClass(h, i.Prioridade);
                var e = new ESTADO_ENERGIA { Versao = 1, Controle = i.Controle, Estado = i.Estado };
                SetProcessInformation(h, 4, ref e, (uint)Marshal.SizeOf(typeof(ESTADO_ENERGIA)));
            }
            finally { CloseHandle(h); }
        }
        static void AcalmarFundo(int jogo)
        {
            foreach (var p in Process.GetProcesses()) using (p) if (p.Id != jogo && Fundo.IsMatch(p.ProcessName)) Rebaixar(p.Id);
        }

        // Relógio de 0,5 ms enquanto joga. Vale para o PC todo se o item "Temporizador preciso" estiver aplicado.
        static void Relogio(bool ligar)
        {
            // O Windows 11 ignora o pedido de programas sem janela visível, a menos que eles digam que não querem isso.
            var e = new ESTADO_ENERGIA { Versao = 1, Controle = ligar ? 4u : 0u, Estado = 0 };
            SetProcessInformation(GetCurrentProcess(), 4, ref e, (uint)Marshal.SizeOf(typeof(ESTADO_ENERGIA)));
            uint atual; NtSetTimerResolution(5000, ligar, out atual);
        }

        static void Ligar(string nome, int jogo)
        {
            if (Ligado) return;
            _plano = ""; _nome = nome; _desde = DateTime.Now; _parados.Clear(); _itens.Clear(); Ligado = true;
            Salvar(); Relogio(true);
            if (NaTomada() && !X3DDuplo())
            {
                string atual = PlanoAtivo(), novo = PlanoExiste(PlanoThausem) ? PlanoThausem : AltoDesempenho;
                if (atual != "" && atual != novo && PlanoExiste(novo)) { _plano = atual; Salvar(); UsarPlano(novo); }
            }
            bool instalando = InstalandoAtualizacao();
            foreach (var n in Servicos)
            {
                if (instalando && (n == "wuauserv" || n == "BITS")) continue;
                try
                {
                    using (var s = new ServiceController(n))
                        if (s.Status == ServiceControllerStatus.Running && s.CanStop) { _parados.Add(n); Salvar(); s.Stop(); }
                }
                catch (Exception) { if (_parados.Remove(n)) Salvar(); }   // não existe ou o Windows não deixa
            }
            AcalmarFundo(jogo);
            Salvar();
        }
        static void Desligar()
        {
            foreach (var i in _itens.Values) Devolver(i);
            if (_plano != "") UsarPlano(_plano);
            foreach (var n in _parados)
            {
                try
                {
                    using (var s = new ServiceController(n))
                    {
                        if (s.Status == ServiceControllerStatus.StopPending) s.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(15));
                        if (s.Status == ServiceControllerStatus.Stopped) s.Start();
                    }
                }
                catch (Exception) { }
            }
            Relogio(false); Ligado = false; _itens.Clear(); _parados.Clear(); _plano = "";
            File.Delete(_arquivo);
        }
        // Chamado quando o app abre e o Turbo não está rodando: conserta o que uma queda de luz deixou pela metade.
        public static bool RestaurarSobra(string pasta)
        {
            _arquivo = Path.Combine(pasta, "turbo.txt");
            if (!File.Exists(_arquivo)) return false;
            Carregar(); Desligar(); return true;
        }

        static string Caminho(int pid)
        {
            IntPtr h = OpenProcess(Consultar, false, pid); if (h == IntPtr.Zero) return "";
            try { var s = new StringBuilder(1024); uint n = 1024; return QueryFullProcessImageNameW(h, 0, s, ref n) ? s.ToString() : ""; } finally { CloseHandle(h); }
        }
        public static bool EhJogo(string c) { return c != "" && !NaoEhJogo.IsMatch(c) && (NomeDeJogo.IsMatch(c) || PastaDeJogo.IsMatch(c)); }
        static bool Vivo(int pid, long inicio)
        {
            IntPtr h = OpenProcess(Consultar, false, pid); if (h == IntPtr.Zero) return false;
            try { uint c; return GetExitCodeProcess(h, out c) && c == 259 && Inicio(h) == inicio; } finally { CloseHandle(h); }
        }
        static long InicioDe(int pid) { IntPtr h = OpenProcess(Consultar, false, pid); if (h == IntPtr.Zero) return 0; try { return Inicio(h); } finally { CloseHandle(h); } }

        static Icon Desenhar(bool ligado)
        {
            using (var b = new Bitmap(32, 32)) using (var g = Graphics.FromImage(b)) using (var cor = new SolidBrush(ligado ? Color.FromArgb(255, 138, 61) : Color.FromArgb(150, 158, 175)))
            {
                g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                g.FillPolygon(cor, new[] { new Point(19, 1), new Point(6, 18), new Point(14, 18), new Point(11, 31), new Point(26, 12), new Point(17, 12) });
                return Icon.FromHandle(b.GetHicon());
            }
        }

        // Laço principal: uma olhada na janela ativa a cada 2 segundos.
        public static void Rodar(string pasta)
        {
            _arquivo = Path.Combine(pasta, "turbo.txt"); string auto = Path.Combine(pasta, "turbo-automatico");
            bool novo; using (var unico = new Mutex(true, @"Global\ThausemTurbo", out novo))
            {
                if (!novo) return;
                RestaurarSobra(pasta);
                using (var ligar = new EventWaitHandle(false, EventResetMode.AutoReset, @"Global\ThausemTurbo.Ligar"))
                using (var desligar = new EventWaitHandle(false, EventResetMode.AutoReset, @"Global\ThausemTurbo.Desligar"))
                using (var icone = new NotifyIcon()) using (var relogio = new System.Windows.Forms.Timer()) using (var menu = new ContextMenuStrip())
                {
                    Icon frio = Desenhar(false), quente = Desenhar(true);
                    int jogo = 0; long jogoInicio = 0; int ignorado = 0, volta = 0; bool manual = false, sair = false, nasceu = false;
                    Action pintar = delegate { icone.Icon = Ligado ? quente : frio; icone.Text = Ligado ? "Turbo ligado" : "Turbo esperando um jogo"; };
                    Action<bool, string, int> acionar = delegate(bool m, string n, int pid)
                    {
                        manual = m; jogo = pid; jogoInicio = pid == 0 ? 0 : InicioDe(pid); Ligar(n, pid); pintar();
                        icone.ShowBalloonTip(3000, "Turbo ligado", n == "" ? "Força total até você desligar." : "Força total em " + n + ".", ToolTipIcon.None);
                    };
                    Action parar = delegate { ignorado = jogo; jogo = 0; manual = false; Desligar(); pintar(); icone.ShowBalloonTip(3000, "Turbo desligado", "Tudo voltou ao normal.", ToolTipIcon.None); };
                    var bt = menu.Items.Add("Ligar Turbo"); bt.Click += delegate { if (Ligado) parar(); else acionar(true, "", 0); };
                    menu.Items.Add("Sair").Click += delegate { sair = true; };
                    menu.Opening += delegate { bt.Text = Ligado ? "Desligar Turbo" : "Ligar Turbo"; };
                    icone.ContextMenuStrip = menu; pintar(); icone.Visible = true;
                    relogio.Interval = 500;
                    relogio.Tick += delegate
                    {
                        if (desligar.WaitOne(0) && Ligado) parar();
                        if (ligar.WaitOne(0)) { nasceu = true; if (!Ligado) acionar(true, "", 0); }
                        if (++volta % 4 == 0)
                        {
                            bool automatico = File.Exists(auto);
                            if (jogo != 0 && !Vivo(jogo, jogoInicio)) { if (manual) jogo = 0; else parar(); }
                            if (jogo == 0 && (automatico || Ligado))
                            {
                                int pid; GetWindowThreadProcessId(GetForegroundWindow(), out pid);
                                string c = pid > 4 && pid != ignorado ? Caminho(pid) : "";
                                if (EhJogo(c))
                                {
                                    if (!Ligado) acionar(false, Path.GetFileNameWithoutExtension(c), pid);
                                    else { jogo = pid; jogoInicio = InicioDe(pid); _nome = Path.GetFileNameWithoutExtension(c); Salvar(); }
                                }
                            }
                            if (Ligado && volta % 30 == 0) AcalmarFundo(jogo);   // programas abertos no meio do jogo
                            // Sem automático e desligado, não há motivo para continuar aberto (espera o primeiro pedido por 20 s).
                            if (!automatico && !Ligado && (nasceu || volta > 40)) sair = true;
                        }
                        if (sair) { relogio.Stop(); if (Ligado) Desligar(); icone.Visible = false; Application.ExitThread(); }
                    };
                    SystemEvents.SessionEnding += delegate { if (Ligado) Desligar(); };
                    relogio.Start(); Application.Run();
                }
            }
        }
    }
}
