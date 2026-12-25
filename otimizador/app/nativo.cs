// Compilado pelo Add-Type do PowerShell 5.1: use somente C# 5.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;

namespace Otimizador
{
    // Uma linha da lista na janela.
    public class Linha : INotifyPropertyChanged
    {
        public event PropertyChangedEventHandler PropertyChanged;
        private void Mudou(string n) { var h = PropertyChanged; if (h != null) h(this, new PropertyChangedEventArgs(n)); }

        private bool _marcado; private string _situacao = "", _detalhe = "", _cor = "#8B93A7", _dica = "";
        private bool _podeMarcar;
        public string Id { get; set; }
        public string Categoria { get; set; }
        public string Nome { get; set; }
        public string Porque { get; set; }
        public string Link { get; set; }
        public string Grupo { get; set; }
        public string Nivel { get; set; }
        public string Fps { get; set; }
        public string TextoFps { get { return Fps == "alto" ? "FPS: ganho alto" : Fps == "medio" ? "FPS: ganho médio" : Fps == "estavel" ? "FPS mais estável" : ""; } }
        public bool TemFps { get { return !String.IsNullOrEmpty(Fps); } }
        public bool Demorado { get; set; }
        public bool TemPorque { get { return !String.IsNullOrEmpty(Porque); } }
        public bool TemLink { get { return !String.IsNullOrEmpty(Link); } }
        public bool TemDica { get { return !String.IsNullOrEmpty(_dica); } }
        public bool Marcado { get { return _marcado; } set { _marcado = value; Mudou("Marcado"); } }
        public bool PodeMarcar { get { return _podeMarcar; } set { _podeMarcar = value; Mudou("PodeMarcar"); } }
        public string Situacao { get { return _situacao; } set { _situacao = value; Mudou("Situacao"); } }
        public string Detalhe { get { return _detalhe; } set { _detalhe = value; Mudou("Detalhe"); } }
        public string Cor { get { return _cor; } set { _cor = value; Mudou("Cor"); } }
        public string Dica { get { return _dica; } set { _dica = value; Mudou("Dica"); Mudou("TemDica"); } }
    }

    public static class Energia
    {
        [DllImport("powrprof.dll")] static extern uint PowerGetActiveScheme(IntPtr root, out IntPtr guid);
        [DllImport("powrprof.dll")] static extern uint PowerReadACValueIndex(IntPtr root, ref Guid scheme, ref Guid sub, ref Guid setting, out uint value);
        // API documentada do Windows 11; as "Overlay" sao o plano B em versoes que nao a tem.
        [DllImport("powrprof.dll")] static extern uint PowerGetUserConfiguredACPowerMode(out Guid mode);
        [DllImport("powrprof.dll")] static extern uint PowerSetUserConfiguredACPowerMode(ref Guid mode);
        [DllImport("powrprof.dll")] static extern uint PowerGetActualOverlayScheme(out Guid mode);
        [DllImport("powrprof.dll")] static extern uint PowerSetActiveOverlayScheme(Guid mode);
        [DllImport("kernel32.dll")] static extern IntPtr LocalFree(IntPtr p);

        [StructLayout(LayoutKind.Sequential)]
        struct SYSTEM_POWER_STATUS { public byte AC; public byte Flag; public byte Percent; public byte Saver; public int Life; public int Full; }
        [DllImport("kernel32.dll")] static extern bool GetSystemPowerStatus(out SYSTEM_POWER_STATUS s);

        static void Conferir(uint r, string o) { if (r != 0) throw new Win32Exception((int)r, o + " (erro " + r + ")"); }

        public static bool NaTomada()
        {
            SYSTEM_POWER_STATUS s;
            return !GetSystemPowerStatus(out s) || s.AC != 0;
        }
        public static string PlanoAtivo()
        {
            IntPtr p; Conferir(PowerGetActiveScheme(IntPtr.Zero, out p), "PowerGetActiveScheme");
            try { return ((Guid)Marshal.PtrToStructure(p, typeof(Guid))).ToString(); } finally { LocalFree(p); }
        }
        public static uint ValorNaTomada(string plano, string sub, string conf)
        {
            Guid a = new Guid(plano), b = new Guid(sub), c = new Guid(conf); uint v;
            Conferir(PowerReadACValueIndex(IntPtr.Zero, ref a, ref b, ref c, out v), "PowerReadACValueIndex");
            return v;
        }
        public static string Modo()
        {
            Guid g; uint r;
            try { r = PowerGetUserConfiguredACPowerMode(out g); }
            catch (EntryPointNotFoundException) { r = PowerGetActualOverlayScheme(out g); }
            Conferir(r, "Ler modo de energia"); return g.ToString();
        }
        public static void DefinirModo(string modo)
        {
            Guid g = new Guid(modo); uint r;
            try { r = PowerSetUserConfiguredACPowerMode(ref g); }
            catch (EntryPointNotFoundException) { r = PowerSetActiveOverlayScheme(g); }
            Conferir(r, "Definir modo de energia");
        }
    }

    public class Monitor
    {
        public string Dispositivo; public string Placa;
        public int Largura; public int Altura; public int Hz; public int MaxHz;
    }

    public static class Tela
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

        static DEVMODE Novo() { var d = new DEVMODE(); d.dmSize = (ushort)Marshal.SizeOf(typeof(DEVMODE)); return d; }

        public static List<Monitor> Listar()
        {
            var lista = new List<Monitor>();
            var dd = new DISPLAY_DEVICE(); dd.cb = Marshal.SizeOf(typeof(DISPLAY_DEVICE));
            for (uint i = 0; EnumDisplayDevicesW(null, i, ref dd, 0); i++)
            {
                // 1 = faz parte da area de trabalho
                if ((dd.StateFlags & 1) != 0)
                {
                    var at = Novo();
                    if (EnumDisplaySettingsW(dd.DeviceName, -1, ref at))
                    {
                        var m = new Monitor();
                        m.Dispositivo = dd.DeviceName; m.Placa = dd.DeviceString;
                        m.Largura = (int)at.dmPelsWidth; m.Altura = (int)at.dmPelsHeight;
                        m.Hz = (int)at.dmDisplayFrequency; m.MaxHz = m.Hz;
                        var dm = Novo();
                        // Sem o modo "bruto": so entram frequencias que o Windows diz que o monitor aceita.
                        for (int k = 0; EnumDisplaySettingsW(dd.DeviceName, k, ref dm); k++)
                            if (dm.dmPelsWidth == at.dmPelsWidth && dm.dmPelsHeight == at.dmPelsHeight && dm.dmBitsPerPel == at.dmBitsPerPel
                                && (dm.dmDisplayFlags & 2) == 0 && dm.dmDisplayFrequency > m.MaxHz)
                                m.MaxHz = (int)dm.dmDisplayFrequency;
                        lista.Add(m);
                    }
                }
                dd.cb = Marshal.SizeOf(typeof(DISPLAY_DEVICE));
            }
            return lista;
        }

        public static void DefinirHz(string dispositivo, int hz)
        {
            var dm = Novo();
            if (!EnumDisplaySettingsW(dispositivo, -1, ref dm)) throw new Exception("Monitor nao encontrado: " + dispositivo);
            dm.dmDisplayFrequency = (uint)hz; dm.dmFields = 0x400000 | 0x80000 | 0x100000;
            int r = ChangeDisplaySettingsExW(dispositivo, ref dm, IntPtr.Zero, 2, IntPtr.Zero); // so testa
            if (r == 0) r = ChangeDisplaySettingsExW(dispositivo, ref dm, IntPtr.Zero, 1, IntPtr.Zero); // aplica e grava
            if (r != 0) throw new Exception("O monitor recusou " + hz + " Hz (codigo " + r + ")");
        }
    }

    public static class Sistema
    {
        [DllImport("user32.dll", SetLastError = true)] static extern bool SystemParametersInfoW(uint a, uint b, int[] c, uint d);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeoutW(IntPtr h, uint m, IntPtr w, string l, uint f, uint t, out IntPtr r);
        // Avisa os programas abertos que as configuracoes mudaram.
        public static void Avisar(string area)
        {
            IntPtr r; SendMessageTimeoutW((IntPtr)0xffff, 0x1A, IntPtr.Zero, area, 2, 2000, out r);
        }
        public static void Mouse(int limite1, int limite2, int velocidade)
        {
            SystemParametersInfoW(4, 0, new int[] { limite1, limite2, velocidade }, 2);
        }
    }

    // Limpeza que nunca segue atalhos de pasta (junctions/symlinks) nem mexe em arquivo recente ou em uso.
    public static class Limpador
    {
        public static long Medir(string pasta, int dias) { return Andar(pasta, DateTime.UtcNow.AddDays(-dias), false); }
        public static long Apagar(string pasta, int dias) { return Andar(pasta, DateTime.UtcNow.AddDays(-dias), true); }

        static long Andar(string pasta, DateTime corte, bool apagar)
        {
            long total = 0;
            var raiz = new DirectoryInfo(pasta);
            if (!raiz.Exists || (raiz.Attributes & FileAttributes.ReparsePoint) != 0) return 0;
            FileSystemInfo[] itens;
            try { itens = raiz.GetFileSystemInfos(); } catch (Exception) { return 0; }
            foreach (var i in itens)
            {
                try
                {
                    if ((i.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                    var d = i as DirectoryInfo;
                    if (d != null)
                    {
                        DateTime mexida = d.LastWriteTimeUtc, criada = d.CreationTimeUtc;
                        total += Andar(d.FullName, corte, apagar);
                        if (apagar && mexida < corte && criada < corte)
                            try { d.Delete(false); } catch (Exception) { }
                        continue;
                    }
                    var f = (FileInfo)i;
                    if (f.LastWriteTimeUtc >= corte || f.CreationTimeUtc >= corte) continue;
                    long t = f.Length;
                    if (apagar)
                    {
                        if ((f.Attributes & FileAttributes.ReadOnly) != 0) f.Attributes = FileAttributes.Normal;
                        f.Delete();
                    }
                    total += t;
                }
                catch (Exception) { }
            }
            return total;
        }
    }

    // Medições curtas, para comparar o mesmo PC antes e depois.
    public static class Medidor
    {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern IntPtr CreateFileW(string n, uint a, uint s, IntPtr sec, uint c, uint f, IntPtr t);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool ReadFile(IntPtr h, IntPtr b, uint n, out uint lidos, IntPtr o);
        [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetFilePointerEx(IntPtr h, long d, IntPtr novo, uint m);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
        [DllImport("kernel32.dll")] static extern IntPtr VirtualAlloc(IntPtr a, UIntPtr t, uint tipo, uint p);
        [DllImport("kernel32.dll")] static extern bool VirtualFree(IntPtr a, UIntPtr t, uint tipo);

        static double _lixo;
        static double Conta() { double x = 1; for (int i = 1; i < 60000; i++) x += Math.Sqrt(i) / (x + 1); return x; }
        static double Us(long ticks) { return ticks * 1000000.0 / System.Diagnostics.Stopwatch.Frequency; }
        static double Mediana(List<double> l) { l.Sort(); return l[l.Count / 2]; }

        // Tempo para fazer uma conta fixa logo depois de o processador ficar parado (microssegundos).
        public static double RespostaCpu()
        {
            for (int i = 0; i < 50; i++) _lixo += Conta();
            var l = new List<double>();
            for (int i = 0; i < 40; i++)
            {
                System.Threading.Thread.Sleep(40);
                long a = System.Diagnostics.Stopwatch.GetTimestamp(); _lixo += Conta();
                l.Add(Us(System.Diagnostics.Stopwatch.GetTimestamp() - a));
            }
            return Mediana(l);
        }
        // Quanto tempo o Windows "roubou" de um programa que queria rodar sem parar (partes por mil).
        public static double Interferencia(int ms)
        {
            long f = System.Diagnostics.Stopwatch.Frequency, ini = System.Diagnostics.Stopwatch.GetTimestamp(), fim = ini + f * ms / 1000, ant = ini, roubado = 0;
            while (ant < fim)
            {
                long t = System.Diagnostics.Stopwatch.GetTimestamp();
                if (t - ant > f / 50000) roubado += t - ant;   // buracos maiores que 20 microssegundos
                ant = t;
            }
            return 1000.0 * roubado / (ant - ini);
        }
        // Leitura aleatoria de 4 KB direto do disco, sem cache (microssegundos por leitura).
        public static double Disco4K(string arquivo)
        {
            const int MB = 64;
            var b = new byte[1 << 20]; var r = new Random(1);
            using (var fs = new FileStream(arquivo, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 20, FileOptions.WriteThrough))
                for (int i = 0; i < MB; i++) { r.NextBytes(b); fs.Write(b, 0, b.Length); }
            IntPtr h = CreateFileW(arquivo, 0x80000000, 1, IntPtr.Zero, 3, 0x20000000 | 0x10000000, IntPtr.Zero);
            if (h == (IntPtr)(-1)) throw new Win32Exception(Marshal.GetLastWin32Error());
            IntPtr m = VirtualAlloc(IntPtr.Zero, (UIntPtr)4096, 0x3000, 4);
            try
            {
                var l = new List<double>(); var tudo = System.Diagnostics.Stopwatch.StartNew();
                for (int i = 0; i < 3000 && tudo.ElapsedMilliseconds < 2500; i++)
                {
                    uint n; long a = System.Diagnostics.Stopwatch.GetTimestamp();
                    if (!SetFilePointerEx(h, 4096L * r.Next(MB * 256), IntPtr.Zero, 0) || !ReadFile(h, m, 4096, out n, IntPtr.Zero)) throw new Win32Exception(Marshal.GetLastWin32Error());
                    l.Add(Us(System.Diagnostics.Stopwatch.GetTimestamp() - a));
                }
                return Mediana(l);
            }
            finally { VirtualFree(m, UIntPtr.Zero, 0x8000); CloseHandle(h); File.Delete(arquivo); }
        }
    }
}
