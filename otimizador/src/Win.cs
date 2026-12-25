// Chamadas diretas ao Windows. É o que torna o app rápido: nada de abrir outro programa para ler um número.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;

namespace Thausem;

static class Energia
{
    public const string Equilibrado = "381b4222-f694-41f0-9685-ff5bb260df2e", Economia = "a1841308-3541-4fab-bc81-f71556f20b4a",
        AltoDesempenho = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", Thausem = "7a4e5d10-5a1c-4d6e-9b1f-746861757365",
        MelhorDesempenho = "ded574b5-45a0-4f42-8737-46345c09c238",
        Cpu = "54533251-82be-4824-96c1-47b60b740d00", CpuMax = "bc5038f7-23e0-4960-96da-33abaf5935ec";

    [DllImport("powrprof.dll")] static extern int PowerGetActiveScheme(IntPtr r, out IntPtr g);
    [DllImport("powrprof.dll")] static extern int PowerSetActiveScheme(IntPtr r, ref Guid g);
    [DllImport("powrprof.dll")] static extern int PowerReadACValueIndex(IntPtr r, ref Guid p, ref Guid s, ref Guid c, out uint v);
    [DllImport("powrprof.dll")] static extern int PowerWriteACValueIndex(IntPtr r, ref Guid p, ref Guid s, ref Guid c, uint v);
    [DllImport("powrprof.dll")] static extern int PowerDuplicateScheme(IntPtr r, ref Guid de, ref IntPtr para);
    [DllImport("powrprof.dll")] static extern int PowerDeleteScheme(IntPtr r, ref Guid g);
    [DllImport("powrprof.dll", CharSet = CharSet.Unicode)] static extern int PowerWriteFriendlyName(IntPtr r, ref Guid p, IntPtr s, IntPtr c, string t, int bytes);
    [DllImport("powrprof.dll", CharSet = CharSet.Unicode)] static extern int PowerWriteDescription(IntPtr r, ref Guid p, IntPtr s, IntPtr c, string t, int bytes);
    // Modo de energia do Windows 11. As "Overlay" são o plano B em versões sem a chamada nova.
    [DllImport("powrprof.dll")] static extern int PowerGetUserConfiguredACPowerMode(out Guid m);
    [DllImport("powrprof.dll")] static extern int PowerSetUserConfiguredACPowerMode(ref Guid m);
    [DllImport("powrprof.dll")] static extern int PowerGetActualOverlayScheme(out Guid m);
    [DllImport("powrprof.dll")] static extern int PowerSetActiveOverlayScheme(Guid m);
    [DllImport("powrprof.dll")] static extern int PowerDeterminePlatformRoleEx(uint versao);
    [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr p);
    [StructLayout(LayoutKind.Sequential)] struct SITUACAO { public byte Tomada, Bateria, Carga, Economia; public int Resta, Cheia; }
    [DllImport("kernel32.dll")] static extern bool GetSystemPowerStatus(out SITUACAO s);

    static void Conferir(int r, string o) { if (r != 0) throw new Win32Exception(r, $"{o} (erro {r})"); }

    public static bool NaTomada => !GetSystemPowerStatus(out var s) || s.Tomada != 0;
    public static bool Portatil => PowerDeterminePlatformRoleEx(2) is 2 or 8;
    public static string Ativo
    {
        get
        {
            Conferir(PowerGetActiveScheme(IntPtr.Zero, out var p), "Ler o plano de energia");
            try { return ((Guid)Marshal.PtrToStructure(p, typeof(Guid))).ToString(); } finally { LocalFree(p); }
        }
    }
    public static bool Existe(string plano) => Reg.Existe(@"HKLM\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes\" + plano);
    public static void Usar(string plano) { var g = new Guid(plano); Conferir(PowerSetActiveScheme(IntPtr.Zero, ref g), "Trocar o plano de energia"); }
    // null quando este PC não tem o ajuste.
    public static int? Ler(string plano, string sub, string conf)
    {
        Guid p = new(plano), s = new(sub), c = new(conf);
        return PowerReadACValueIndex(IntPtr.Zero, ref p, ref s, ref c, out uint v) == 0 ? (int)v : null;
    }
    public static void Gravar(string plano, string sub, string conf, int valor)
    {
        Guid p = new(plano), s = new(sub), c = new(conf);
        Conferir(PowerWriteACValueIndex(IntPtr.Zero, ref p, ref s, ref c, (uint)valor), "Gravar no plano de energia");
    }
    public static void Copiar(string de, string para, string nome, string descricao)
    {
        Guid a = new(de), b = new(para);
        IntPtr m = Marshal.AllocHGlobal(16);
        try { Marshal.StructureToPtr(b, m, false); Conferir(PowerDuplicateScheme(IntPtr.Zero, ref a, ref m), "Criar o plano de energia"); } finally { Marshal.FreeHGlobal(m); }
        PowerWriteFriendlyName(IntPtr.Zero, ref b, IntPtr.Zero, IntPtr.Zero, nome, 2 * nome.Length + 2);
        PowerWriteDescription(IntPtr.Zero, ref b, IntPtr.Zero, IntPtr.Zero, descricao, 2 * descricao.Length + 2);
    }
    public static void Apagar(string plano) { var g = new Guid(plano); Conferir(PowerDeleteScheme(IntPtr.Zero, ref g), "Apagar o plano de energia"); }

    public static string Modo
    {
        get
        {
            Guid g; int r;
            try { r = PowerGetUserConfiguredACPowerMode(out g); } catch (EntryPointNotFoundException) { r = PowerGetActualOverlayScheme(out g); }
            Conferir(r, "Ler o modo de energia"); return g.ToString();
        }
    }
    public static void UsarModo(string modo)
    {
        var g = new Guid(modo); int r;
        try { r = PowerSetUserConfiguredACPowerMode(ref g); } catch (EntryPointNotFoundException) { r = PowerSetActiveOverlayScheme(g); }
        Conferir(r, "Trocar o modo de energia");
    }
}

sealed class Monitor { public string Dispositivo; public int Largura, Altura, Hz, MaxHz; }

static class Tela
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DEVMODE
    {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmDeviceName;
        public ushort dmSpecVersion, dmDriverVersion, dmSize, dmDriverExtra;
        public uint dmFields;
        public int dmPositionX, dmPositionY;
        public uint dmDisplayOrientation, dmDisplayFixedOutput;
        public short dmColor, dmDuplex, dmYResolution, dmTTOption, dmCollate;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmFormName;
        public ushort dmLogPixels;
        public uint dmBitsPerPel, dmPelsWidth, dmPelsHeight, dmDisplayFlags, dmDisplayFrequency;
        public uint dmICMMethod, dmICMIntent, dmMediaType, dmDitherType, dmReserved1, dmReserved2, dmPanningWidth, dmPanningHeight;
    }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct DISPLAY_DEVICE
    {
        public int cb;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string DeviceName;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string DeviceString;
        public int StateFlags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string DeviceID;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string DeviceKey;
    }
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool EnumDisplayDevicesW(string d, uint i, ref DISPLAY_DEVICE dd, uint f);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool EnumDisplaySettingsW(string d, int m, ref DEVMODE dm);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int ChangeDisplaySettingsExW(string d, ref DEVMODE dm, IntPtr h, uint f, IntPtr p);

    static DEVMODE Novo() => new() { dmSize = (ushort)Marshal.SizeOf(typeof(DEVMODE)) };

    public static List<Monitor> Listar()
    {
        var lista = new List<Monitor>();
        var dd = new DISPLAY_DEVICE { cb = Marshal.SizeOf(typeof(DISPLAY_DEVICE)) };
        for (uint i = 0; EnumDisplayDevicesW(null, i, ref dd, 0); i++, dd.cb = Marshal.SizeOf(typeof(DISPLAY_DEVICE)))
        {
            var at = Novo();
            if ((dd.StateFlags & 1) == 0 || !EnumDisplaySettingsW(dd.DeviceName, -1, ref at)) continue;   // 1 = faz parte da área de trabalho
            var m = new Monitor { Dispositivo = dd.DeviceName, Largura = (int)at.dmPelsWidth, Altura = (int)at.dmPelsHeight, Hz = (int)at.dmDisplayFrequency, MaxHz = (int)at.dmDisplayFrequency };
            var dm = Novo();
            // Sem o modo "bruto": só entram frequências que o Windows diz que o monitor aceita.
            for (int k = 0; EnumDisplaySettingsW(dd.DeviceName, k, ref dm); k++)
                if (dm.dmPelsWidth == at.dmPelsWidth && dm.dmPelsHeight == at.dmPelsHeight && dm.dmBitsPerPel == at.dmBitsPerPel && (dm.dmDisplayFlags & 2) == 0)
                    m.MaxHz = Math.Max(m.MaxHz, (int)dm.dmDisplayFrequency);
            lista.Add(m);
        }
        return lista;
    }
    public static void UsarHz(string dispositivo, int hz)
    {
        var dm = Novo();
        if (!EnumDisplaySettingsW(dispositivo, -1, ref dm)) throw new Exception("Monitor não encontrado: " + dispositivo);
        dm.dmDisplayFrequency = (uint)hz; dm.dmFields = 0x400000 | 0x80000 | 0x100000;
        int r = ChangeDisplaySettingsExW(dispositivo, ref dm, IntPtr.Zero, 2, IntPtr.Zero);   // só testa
        if (r == 0) r = ChangeDisplaySettingsExW(dispositivo, ref dm, IntPtr.Zero, 1, IntPtr.Zero);   // aplica e grava
        if (r != 0) throw new Exception($"O monitor recusou {hz} Hz (código {r})");
    }
}

struct Servico { public string Nome, Titulo; public bool Rodando, NuncaRodou; }

static class Servicos
{
    [StructLayout(LayoutKind.Sequential)] struct ESTADO { public uint Tipo, Estado, Aceita, Saida, SaidaPropria, Ponto, Espera; }
    [StructLayout(LayoutKind.Sequential)] struct LINHA { public IntPtr Nome, Titulo; public ESTADO S; public uint Pid, Marcas; }
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr OpenSCManagerW(string m, string b, uint a);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr OpenServiceW(IntPtr g, string n, uint a);
    [DllImport("advapi32.dll")] static extern bool CloseServiceHandle(IntPtr h);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool EnumServicesStatusExW(IntPtr g, int nivel, uint tipo, uint estado, IntPtr b, int t, out int falta, out int n, ref int volta, string grupo);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern bool ChangeServiceConfigW(IntPtr s, uint tipo, uint inicio, uint erro, string exe, string grupo, IntPtr id, string dep, string conta, string senha, string titulo);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool ChangeServiceConfig2W(IntPtr s, uint nivel, ref int atrasado);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool QueryServiceStatus(IntPtr s, out ESTADO e);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool ControlService(IntPtr s, uint c, out ESTADO e);
    [DllImport("advapi32.dll", SetLastError = true)] static extern bool StartServiceW(IntPtr s, uint n, IntPtr a);

    static T Com<T>(string nome, uint acesso, Func<IntPtr, T> f)
    {
        IntPtr g = OpenSCManagerW(null, null, 1), s = IntPtr.Zero;
        try
        {
            if (g == IntPtr.Zero || (s = OpenServiceW(g, nome, acesso)) == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error(), "Serviço " + nome);
            return f(s);
        }
        finally { if (s != IntPtr.Zero) CloseServiceHandle(s); if (g != IntPtr.Zero) CloseServiceHandle(g); }
    }

    public static List<Servico> Listar()
    {
        var l = new List<Servico>(300);
        IntPtr g = OpenSCManagerW(null, null, 5), b = Marshal.AllocHGlobal(256 * 1024);   // 5 = conectar e listar
        try
        {
            int volta = 0, passo = Marshal.SizeOf(typeof(LINHA)); bool ok;
            do
            {
                ok = EnumServicesStatusExW(g, 0, 0x30, 3, b, 256 * 1024, out _, out int n, ref volta, null);
                if (!ok && Marshal.GetLastWin32Error() != 234) throw new Win32Exception();   // 234 = há mais
                for (int i = 0; i < n; i++)
                {
                    var x = (LINHA)Marshal.PtrToStructure(b + i * passo, typeof(LINHA));
                    // 1077 = nenhuma tentativa de iniciar desde que o PC ligou
                    l.Add(new Servico { Nome = Marshal.PtrToStringUni(x.Nome), Titulo = Marshal.PtrToStringUni(x.Titulo), Rodando = x.S.Estado == 4, NuncaRodou = x.S.Estado == 1 && x.S.Saida == 1077 });
                }
            } while (!ok);
        }
        finally { Marshal.FreeHGlobal(b); if (g != IntPtr.Zero) CloseServiceHandle(g); }
        return l;
    }

    // 2 = automático, 3 = manual, 4 = desativado, null = não existe
    public static int? Inicio(string nome) => Reg.Num(@"HKLM\SYSTEM\CurrentControlSet\Services\" + nome, "Start");
    public static bool Atrasado(string nome) => Reg.Num(@"HKLM\SYSTEM\CurrentControlSet\Services\" + nome, "DelayedAutostart") > 0;
    public static void UsarInicio(string nome, int inicio, bool atrasado) => Com(nome, 2, s =>
    {
        void Conferir(bool ok) { if (!ok) throw new Win32Exception(Marshal.GetLastWin32Error(), "Serviço " + nome); }
        // "Atrasado" só vale para quem liga junto com o PC: sai antes de mudar o início e entra depois.
        bool estava = Atrasado(nome); int sim = 1, nao = 0;
        if (estava && !atrasado) Conferir(ChangeServiceConfig2W(s, 3, ref nao));
        Conferir(ChangeServiceConfigW(s, uint.MaxValue, (uint)inicio, uint.MaxValue, null, null, IntPtr.Zero, null, null, null, null));
        if (!estava && atrasado && inicio == 2) Conferir(ChangeServiceConfig2W(s, 3, ref sim));
        return 0;
    });

    public static int Estado(string nome)   // 0 = não existe, 1 = parado, 3 = parando, 4 = rodando
    {
        try { return Com(nome, 4, s => QueryServiceStatus(s, out var e) ? (int)e.Estado : 0); } catch (Win32Exception) { return 0; }
    }
    // Só para o que está rodando e aceita parar. Não espera terminar.
    public static bool Parar(string nome)
    {
        try { return Com(nome, 0x24, s => QueryServiceStatus(s, out var e) && e.Estado == 4 && (e.Aceita & 1) != 0 && ControlService(s, 1, out e)); } catch (Win32Exception) { return false; }
    }
    public static void Esperar(string nome, int estado, int segundos)
    {
        for (var t = Stopwatch.StartNew(); t.Elapsed.TotalSeconds < segundos && Estado(nome) != estado;) Thread.Sleep(100);
    }
    public static void Iniciar(string nome)
    {
        if (Estado(nome) == 3) Esperar(nome, 1, 15);
        try { Com(nome, 0x10, s => StartServiceW(s, 0, IntPtr.Zero)); } catch (Win32Exception) { }   // desativado ou removido nesse meio-tempo
    }
}

struct Processo { public int Pid, Sessao; public string Nome; public long Cpu, Memoria, Nasceu; }

static unsafe class Processos
{
    [DllImport("ntdll.dll")] static extern int NtQuerySystemInformation(int classe, byte* b, int t, out int falta);
    [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint a, bool h, int pid);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("advapi32.dll")] static extern bool OpenProcessToken(IntPtr p, uint a, out IntPtr t);

    static byte[] _b = new byte[512 * 1024];

    // Uma chamada só devolve todos os processos, com tempo de processador e memória.
    public static List<Processo> Listar()
    {
        lock (typeof(Processos))
        {
            int r, falta;
            for (; ; )
            {
                fixed (byte* p = _b) r = NtQuerySystemInformation(5, p, _b.Length, out falta);
                if (r != unchecked((int)0xC0000004)) break;   // buffer pequeno
                _b = new byte[falta + 128 * 1024];
            }
            if (r != 0) throw new Win32Exception("Lista de processos (0x" + r.ToString("x8") + ")");
            var l = new List<Processo>(256);
            fixed (byte* ini = _b)
                for (byte* p = ini; ; p += *(uint*)p)
                {
                    int letras = *(ushort*)(p + 0x38) / 2;
                    l.Add(new Processo
                    {
                        Pid = (int)*(long*)(p + 0x50), Sessao = *(int*)(p + 0x64), Cpu = *(long*)(p + 0x28) + *(long*)(p + 0x30), Memoria = *(long*)(p + 0x90), Nasceu = *(long*)(p + 0x20),
                        Nome = letras == 0 ? "" : new string(*(char**)(p + 0x40), 0, letras)
                    });
                    if (*(uint*)p == 0) break;
                }
            return l;
        }
    }

    // A conta de quem está com a área de trabalho aberta, que pode não ser a do administrador que autorizou.
    public static string DonoDaTela()
    {
        int sessao = Process.GetCurrentProcess().SessionId;
        try { Process.EnterDebugMode(); } catch (Win32Exception) { }
        try
        {
            foreach (var p in Listar().Where(p => p.Sessao == sessao && p.Nome.Eh("explorer.exe")))
            {
                IntPtr h = OpenProcess(0x1000, false, p.Pid), t = IntPtr.Zero;
                try
                {
                    if (h == IntPtr.Zero || !OpenProcessToken(h, 8, out t)) continue;
                    using var w = new WindowsIdentity(t);
                    string sid = w.User.Value;
                    if (sid.StartsWith("S-1-5-21-") || sid.StartsWith("S-1-12-1-")) return sid;
                }
                finally { if (t != IntPtr.Zero) CloseHandle(t); if (h != IntPtr.Zero) CloseHandle(h); }
            }
        }
        finally { try { Process.LeaveDebugMode(); } catch (Win32Exception) { } }
        return WindowsIdentity.GetCurrent().User.Value;
    }
}

// Placas e periféricos, direto do Gerenciador de Dispositivos.
static class Dispositivos
{
    [StructLayout(LayoutKind.Sequential)] public struct PROP { public Guid G; public uint N; public PROP(string g, uint n) { G = new Guid(g); N = n; } }
    public static PROP Nome = new("a45c254e-df1c-4efd-8020-67d146a850e0", 14), Descricao = new("a45c254e-df1c-4efd-8020-67d146a850e0", 2), DataDriver = new("a8b865dd-2e3d-4094-ad97-e593a70c75d6", 2),
        Largura = new("3ab22e31-8264-4b4e-9af5-a8d2d8e33e62", 10), LarguraMax = new("3ab22e31-8264-4b4e-9af5-a8d2d8e33e62", 12);

    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Get_Device_ID_List_SizeW(out int n, string filtro, uint f);
    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Get_Device_ID_ListW(string filtro, char[] b, int n, uint f);
    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Locate_DevNodeW(out uint d, string id, uint f);
    [DllImport("cfgmgr32.dll")] static extern int CM_Get_Parent(out uint pai, uint d, uint f);
    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Get_Device_IDW(uint d, StringBuilder b, int n, uint f);
    [DllImport("cfgmgr32.dll")] static extern int CM_Get_DevNode_Status(out uint estado, out uint problema, uint d, uint f);
    [DllImport("cfgmgr32.dll", CharSet = CharSet.Unicode)] static extern int CM_Get_DevNode_PropertyW(uint d, ref PROP p, out uint tipo, byte[] b, ref int t, uint f);
    [DllImport("cfgmgr32.dll")] static extern int CM_Get_First_Log_Conf(out IntPtr lc, uint d, uint f);
    [DllImport("cfgmgr32.dll")] static extern int CM_Free_Log_Conf_Handle(IntPtr lc);
    [DllImport("cfgmgr32.dll")] static extern int CM_Get_Next_Res_Des(out IntPtr rd, IntPtr de, uint tipo, out uint id, uint f);
    [DllImport("cfgmgr32.dll")] static extern int CM_Free_Res_Des_Handle(IntPtr rd);
    [DllImport("cfgmgr32.dll")] static extern int CM_Get_Res_Des_Data(IntPtr rd, byte[] b, int n, uint f);

    // Todos os presentes, ou só os de uma classe.
    public static List<string> Listar(string classe = null)
    {
        uint f = classe == null ? 0x100u : 0x300u;
        if (CM_Get_Device_ID_List_SizeW(out int n, classe, f) != 0) return new List<string>();
        var b = new char[n];
        return CM_Get_Device_ID_ListW(classe, b, n, f) != 0 ? new List<string>() : new string(b).Split(new[] { '\0' }, StringSplitOptions.RemoveEmptyEntries).ToList();
    }
    static uint No(string id) => CM_Locate_DevNodeW(out uint d, id, 0) == 0 ? d : 0;
    public static object Ler(string id, PROP p)
    {
        uint d = No(id); if (d == 0) return null;
        var b = new byte[1024]; int t = b.Length;
        if (CM_Get_DevNode_PropertyW(d, ref p, out uint tipo, b, ref t, 0) != 0) return null;
        return tipo switch
        {
            0x12 => Encoding.Unicode.GetString(b, 0, Math.Max(0, t - 2)),   // texto
            7 => BitConverter.ToInt32(b, 0),
            0x10 => DateTime.FromFileTimeUtc(BitConverter.ToInt64(b, 0)),
            _ => null
        };
    }
    public static string NomeDe(string id) => Ler(id, Nome) as string ?? Ler(id, Descricao) as string ?? "";
    public static int Problema(string id) => CM_Get_DevNode_Status(out uint e, out uint p, No(id), 0) == 0 && (e & 0x400) != 0 ? (int)p : 0;
    public static string Pai(string id)
    {
        var b = new StringBuilder(260);
        return CM_Get_Parent(out uint pai, No(id), 0) == 0 && CM_Get_Device_IDW(pai, b, b.Capacity, 0) == 0 ? b.ToString() : "";
    }
    // A maior janela de memória que a peça mostra ao processador, em bytes. Numa placa de vídeo, é o que o Resizable BAR aumenta.
    public static long MaiorJanela(string id)
    {
        long maior = 0;
        foreach (uint tipo in new uint[] { 1, 7 })   // memória comum e memória grande
        {
            if (CM_Get_First_Log_Conf(out var lc, No(id), 2) != 0) return 0;
            IntPtr de = lc;
            while (CM_Get_Next_Res_Des(out var rd, de, tipo, out _, 0) == 0)
            {
                var b = new byte[256];
                if (CM_Get_Res_Des_Data(rd, b, b.Length, 0) == 0) maior = Math.Max(maior, BitConverter.ToInt64(b, 16) - BitConverter.ToInt64(b, 8) + 1);
                if (de != lc) CM_Free_Res_Des_Handle(de);
                de = rd;
            }
            if (de != lc) CM_Free_Res_Des_Handle(de);
            CM_Free_Log_Conf_Handle(lc);
        }
        return maior;
    }
}

// Manutenção da imagem do Windows (a mesma biblioteca que o dism.exe usa).
static class Imagem
{
    delegate void Andar(uint feito, uint total, IntPtr dados);
    [DllImport("dismapi.dll", CharSet = CharSet.Unicode)] static extern int DismInitialize(int nivel, string log, string rascunho);
    [DllImport("dismapi.dll")] static extern int DismShutdown();
    [DllImport("dismapi.dll", CharSet = CharSet.Unicode)] static extern int DismOpenSession(string imagem, string win, string disco, out uint s);
    [DllImport("dismapi.dll")] static extern int DismCloseSession(uint s);
    [DllImport("dismapi.dll", CharSet = CharSet.Unicode)] static extern int DismGetFeatureInfo(uint s, string nome, string pacote, int tipo, out IntPtr info);
    [DllImport("dismapi.dll")] static extern int DismDelete(IntPtr p);
    [DllImport("dismapi.dll", CharSet = CharSet.Unicode)] static extern int DismDisableFeature(uint s, string nome, string pacote, bool apagar, IntPtr parar, Andar f, IntPtr d);
    [DllImport("dismapi.dll", CharSet = CharSet.Unicode)] static extern int DismEnableFeature(uint s, string nome, string pacote, int tipo, bool semInternet, IntPtr fontes, uint n, bool todos, IntPtr parar, Andar f, IntPtr d);
    [DllImport("dismapi.dll")] static extern int DismCheckImageHealth(uint s, bool completo, IntPtr parar, Andar f, IntPtr d, out int saude);
    [DllImport("dismapi.dll")] static extern int DismRestoreImageHealth(uint s, IntPtr fontes, uint n, bool semInternet, IntPtr parar, Andar f, IntPtr d);

    static void Conferir(int r) { if (r is not (0 or 1 or 3010) && r != unchecked((int)0x80070BC2)) throw new Win32Exception(r, $"Manutenção do Windows (0x{r:x8})"); }
    static readonly object _um = new();
    static T Com<T>(Func<uint, T> f)
    {
        lock (_um)
        {
            Conferir(DismInitialize(0, null, null));
            try
            {
                Conferir(DismOpenSession("DISM_{53BFAE52-B167-4E2F-A258-0A37B57FF845}", null, null, out uint s));
                try { return f(s); } finally { DismCloseSession(s); }
            }
            finally { DismShutdown(); }
        }
    }
    static Andar Mostrar(Action<int> f) { int ultimo = -1; return (a, b, _) => { int p = b == 0 ? 0 : (int)(100L * a / b); if (p != ultimo) f(ultimo = p); }; }

    public static List<string> Ligados(IEnumerable<string> recursos) => Com(s => recursos.Where(n =>
    {
        if (DismGetFeatureInfo(s, n, null, 0, out var p) != 0) return false;   // não existe nesta edição
        try { return Marshal.ReadInt32(p, IntPtr.Size) is 4 or 5; } finally { DismDelete(p); }   // ligado, ou ligando no próximo reinício
    }).ToList());
    public static void Recurso(string nome, bool ligar) => Com(s =>
    {
        Conferir(ligar ? DismEnableFeature(s, nome, null, 0, false, IntPtr.Zero, 0, true, IntPtr.Zero, null, IntPtr.Zero) : DismDisableFeature(s, nome, null, false, IntPtr.Zero, null, IntPtr.Zero));
        return 0;
    });
    // 0 = saudável, 1 = dá para consertar, 2 = não dá
    public static int Saude(Action<int> progresso) => Com(s => { var f = Mostrar(progresso); Conferir(DismCheckImageHealth(s, true, IntPtr.Zero, f, IntPtr.Zero, out int e)); GC.KeepAlive(f); return e; });
    public static int Consertar(Action<int> progresso) => Com(s =>
    {
        var f = Mostrar(progresso);
        Conferir(DismRestoreImageHealth(s, IntPtr.Zero, 0, false, IntPtr.Zero, f, IntPtr.Zero)); GC.KeepAlive(f);
        Conferir(DismCheckImageHealth(s, false, IntPtr.Zero, null, IntPtr.Zero, out int e)); return e;
    });
}

static class Sistema
{
    [StructLayout(LayoutKind.Sequential)] struct MEMORIA { public int Tamanho; public uint Uso; public ulong Total, Livre, TotalPag, LivrePag, TotalV, LivreV, Extra; }
    [DllImport("kernel32.dll")] static extern bool GlobalMemoryStatusEx(ref MEMORIA m);
    [DllImport("kernel32.dll")] static extern ulong GetTickCount64();
    [DllImport("kernel32.dll")] static extern bool GetLogicalProcessorInformationEx(int tipo, byte[] b, ref int t);
    [DllImport("tbs.dll")] static extern int Tbsi_GetDeviceInfo(uint t, byte[] info);
    [DllImport("user32.dll")] static extern bool SystemParametersInfoW(uint a, uint b, int[] c, uint d);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeoutW(IntPtr h, uint m, IntPtr w, string l, uint f, uint t, out IntPtr r);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern int SHEmptyRecycleBinW(IntPtr h, string raiz, uint f);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr CreateFileW(string n, uint a, uint s, IntPtr sec, uint c, uint f, IntPtr t);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool DeviceIoControl(IntPtr h, uint c, byte[] e, int te, byte[] s, int ts, out int n, IntPtr o);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern bool DeleteFileW(string n);

    static MEMORIA Memoria() { var m = new MEMORIA { Tamanho = Marshal.SizeOf(typeof(MEMORIA)) }; GlobalMemoryStatusEx(ref m); return m; }
    public static ulong RamTotal => Memoria().Total;
    public static ulong RamLivre => Memoria().Livre;
    public static DateTime LigadoDesde => DateTime.Now.AddMilliseconds(-(double)GetTickCount64());
    public static bool Tpm { get { try { return Tbsi_GetDeviceInfo(16, new byte[16]) == 0; } catch (DllNotFoundException) { return false; } } }
    public static int Nucleos
    {
        get
        {
            int t = 0, n = 0; GetLogicalProcessorInformationEx(0, null, ref t);
            var b = new byte[t]; if (!GetLogicalProcessorInformationEx(0, b, ref t)) return Environment.ProcessorCount;
            for (int i = 0; i < t; i += BitConverter.ToInt32(b, i + 4)) n++;
            return n;
        }
    }
    // Diz aos programas abertos que as configurações mudaram.
    public static void Avisar(string area) => SendMessageTimeoutW((IntPtr)0xffff, 0x1A, IntPtr.Zero, area, 2, 2000, out _);
    public static void Mouse(int limite1, int limite2, int velocidade) => SystemParametersInfoW(4, 0, new[] { limite1, limite2, velocidade }, 2);
    public static void EsvaziarLixeira() { int r = SHEmptyRecycleBinW(IntPtr.Zero, null, 7); if (r != 0 && r != unchecked((int)0x8000FFFF)) throw new Win32Exception(r); }   // sem pergunta, janela nem som
    public static void Desbloquear(string arquivo) => DeleteFileW(arquivo + ":Zone.Identifier");

    static byte[] Perguntar(char unidade, uint codigo, byte[] entrada, int tamanho)
    {
        IntPtr h = CreateFileW($@"\\.\{unidade}:", 0, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
        if (h == (IntPtr)(-1)) return null;
        try { var s = new byte[tamanho]; return DeviceIoControl(h, codigo, entrada, entrada?.Length ?? 0, s, s.Length, out _, IntPtr.Zero) ? s : null; } finally { CloseHandle(h); }
    }
    // Número do disco físico de uma unidade, ou -1.
    public static int Disco(char unidade) { var r = Perguntar(unidade, 0x2D1080, null, 12); return r == null ? -1 : BitConverter.ToInt32(r, 4); }
    // true = HD (tem agulha), false = SSD, null = não informado
    public static bool? TemAgulha(char unidade)
    {
        var p = new byte[12]; p[0] = 7;
        var r = Perguntar(unidade, 0x2D1400, p, 12);
        return r == null ? null : r[8] != 0;
    }
}
