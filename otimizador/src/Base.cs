// Peças de base: registro, JSON, WMI, COM e programas do próprio Windows.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using Microsoft.Win32;

namespace Thausem;

// Erro que a pessoa pode ler: não é defeito do app.
sealed class Falha : Exception { public Falha(string texto) : base(texto) { } }

static class Reg
{
    // Se outra conta de administrador autorizou o app, HKCU seria o dela. Aqui vale quem está usando a tela.
    public static string Sid = WindowsIdentity.GetCurrent().User.Value;

    public static string Real(string caminho) => caminho.StartsWith(@"HKCU\") ? $@"HKU\{Sid}\{caminho.Substring(5)}" : caminho;

    static RegistryKey Colmeia(ref string caminho)
    {
        caminho = Real(caminho);
        int i = caminho.IndexOf('\\');
        var colmeia = caminho.Substring(0, i) switch
        {
            "HKLM" => RegistryHive.LocalMachine,
            "HKU" => RegistryHive.Users,
            _ => throw new ArgumentException("Caminho de registro inválido: " + caminho)
        };
        caminho = caminho.Substring(i + 1);
        return RegistryKey.OpenBaseKey(colmeia, RegistryView.Registry64);
    }
    public static RegistryKey Abrir(string caminho, bool escrita = false)
    {
        using var b = Colmeia(ref caminho);
        return escrita ? b.CreateSubKey(caminho) : b.OpenSubKey(caminho);
    }
    public static void ApagarChave(string caminho)
    {
        using var b = Colmeia(ref caminho);
        b.DeleteSubKey(caminho, false);
    }

    static T Com<T>(string caminho, Func<RegistryKey, T> f, T senao)
    {
        try { using var k = Abrir(caminho); return k == null ? senao : f(k); }
        catch (Exception e) when (e is System.Security.SecurityException or UnauthorizedAccessException or IOException) { return senao; }
    }
    public static object Ler(string caminho, string nome) => Com(caminho, k => k.GetValue(nome, null, RegistryValueOptions.DoNotExpandEnvironmentNames), null);
    public static int? Num(string caminho, string nome) => Ler(caminho, nome) as int?;
    public static string Texto(string caminho, string nome) => Ler(caminho, nome) as string ?? "";
    public static string[] Nomes(string caminho) => Com(caminho, k => k.GetValueNames().Where(n => n != "").ToArray(), new string[0]);
    public static string[] Chaves(string caminho) => Com(caminho, k => k.GetSubKeyNames(), new string[0]);
    public static bool Existe(string caminho) => Com(caminho, _ => true, false);

    static string Plano(object v) => v is string || v is not IEnumerable e ? Convert.ToString(v, CultureInfo.InvariantCulture) : string.Join("|", e.Cast<object>().Select(Plano));
    public static bool Igual(object a, object b) => a == null || b == null ? a == null && b == null : Plano(a) == Plano(b);
}

// JSON mínimo: lê e grava o histórico sem carregar nenhuma biblioteca a mais.
static class Json
{
    public static object Ler(string s) { int i = 0; return Valor(s, ref i); }

    static void Pular(string s, ref int i) { while (i < s.Length && (char.IsWhiteSpace(s[i]) || s[i] == '\uFEFF')) i++; }
    static object Valor(string s, ref int i)
    {
        Pular(s, ref i);
        switch (s[i])
        {
            case '{':
                var d = new Dictionary<string, object>();
                for (i++; ;)
                {
                    Pular(s, ref i);
                    if (s[i] == '}') { i++; return d; }
                    if (s[i] == ',') { i++; continue; }
                    string k = Cadeia(s, ref i); Pular(s, ref i);
                    if (s[i++] != ':') throw new FormatException("JSON inválido");
                    d[k] = Valor(s, ref i);
                }
            case '[':
                var l = new List<object>();
                for (i++; ;)
                {
                    Pular(s, ref i);
                    if (s[i] == ']') { i++; return l; }
                    if (s[i] == ',') { i++; continue; }
                    l.Add(Valor(s, ref i));
                }
            case '"': return Cadeia(s, ref i);
            case 't': i += 4; return true;
            case 'f': i += 5; return false;
            case 'n': i += 4; return null;
        }
        int ini = i;
        while (i < s.Length && (char.IsDigit(s[i]) || "+-.eE".IndexOf(s[i]) >= 0)) i++;
        string n = s.Substring(ini, i - ini);
        if (long.TryParse(n, NumberStyles.Integer, CultureInfo.InvariantCulture, out long inteiro)) return inteiro;
        return double.Parse(n, CultureInfo.InvariantCulture);
    }
    static string Cadeia(string s, ref int i)
    {
        if (s[i++] != '"') throw new FormatException("JSON inválido");
        var b = new StringBuilder();
        for (; s[i] != '"'; i++)
        {
            if (s[i] != '\\') { b.Append(s[i]); continue; }
            switch (s[++i])
            {
                case 'n': b.Append('\n'); break;
                case 'r': b.Append('\r'); break;
                case 't': b.Append('\t'); break;
                case 'b': b.Append('\b'); break;
                case 'f': b.Append('\f'); break;
                case 'u': b.Append((char)int.Parse(s.Substring(i + 1, 4), NumberStyles.HexNumber)); i += 4; break;
                default: b.Append(s[i]); break;
            }
        }
        i++; return b.ToString();
    }

    public static string Escrever(object v) { var b = new StringBuilder(); Por(b, v); return b.ToString(); }
    static void Por(StringBuilder b, object v)
    {
        switch (v)
        {
            case null: b.Append("null"); break;
            case bool x: b.Append(x ? "true" : "false"); break;
            case string x:
                b.Append('"');
                foreach (char c in x)
                    if (c is '"' or '\\') b.Append('\\').Append(c);
                    else if (c < ' ') b.Append("\\u").Append(((int)c).ToString("x4"));
                    else b.Append(c);
                b.Append('"'); break;
            case IDictionary d:
                b.Append('{'); bool um = true;
                foreach (DictionaryEntry e in d) { b.Append(um ? "" : ","); um = false; Por(b, e.Key); b.Append(':'); Por(b, e.Value); }
                b.Append('}'); break;
            case IEnumerable l:
                b.Append('['); bool pri = true;
                foreach (var e in l) { b.Append(pri ? "" : ",\n"); pri = false; Por(b, e); }
                b.Append(']'); break;
            case IFormattable f: b.Append(f.ToString(null, CultureInfo.InvariantCulture)); break;
            default: Por(b, v.ToString()); break;
        }
    }

    public static Dictionary<string, object> LerArquivo(string arquivo) => File.Exists(arquivo) ? Ler(File.ReadAllText(arquivo)) as Dictionary<string, object> : null;
    // Grava ao lado e troca: uma queda de luz deixa o arquivo antigo ou o novo, nunca um pela metade.
    public static void Gravar(string arquivo, object v)
    {
        string tmp = arquivo + ".tmp";
        using (var f = new FileStream(tmp, FileMode.Create, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough))
        {
            var b = new UTF8Encoding(false).GetBytes(Escrever(v));
            f.Write(b, 0, b.Length);
        }
        if (File.Exists(arquivo)) File.Replace(tmp, arquivo, null); else File.Move(tmp, arquivo);
    }
}

static class Wmi
{
    public const string Cim = @"root\cimv2", Net = @"root\StandardCimv2", Discos = @"root\Microsoft\Windows\Storage", Defender = @"root\Microsoft\Windows\Defender", Raiz = @"root\wmi";

    public static List<ManagementObject> Ler(string espaco, string consulta)
    {
        var o = new EnumerationOptions { ReturnImmediately = true, Rewindable = false, Timeout = TimeSpan.FromSeconds(40) };
        using var b = new ManagementObjectSearcher(new ManagementScope(espaco), new ObjectQuery(consulta), o);
        using var r = b.Get();
        return r.Cast<ManagementObject>().ToList();
    }
    // Para o que pode não existir neste PC.
    public static List<ManagementObject> Tentar(string espaco, string consulta)
    {
        try { return Ler(espaco, consulta); }
        catch (Exception e) when (e is ManagementException or COMException or UnauthorizedAccessException) { return new List<ManagementObject>(); }
    }
    public static uint Chamar(string espaco, string classe, string metodo, params (string Nome, object Valor)[] args)
    {
        using var c = new ManagementClass(new ManagementScope(espaco), new ManagementPath(classe), null);
        using var p = c.GetMethodParameters(metodo);
        foreach (var a in args) p[a.Nome] = a.Valor;
        using var r = c.InvokeMethod(metodo, p, null);
        return Convert.ToUInt32(r?["ReturnValue"] ?? 0u);
    }
    public static ManagementBaseObject Chamar(this ManagementObject o, string metodo, params (string Nome, object Valor)[] args)
    {
        using var p = o.GetMethodParameters(metodo);
        foreach (var a in args) p[a.Nome] = a.Valor;
        var r = o.InvokeMethod(metodo, p, null);
        if (r.Num("ReturnValue") != 0) throw new Falha($"{metodo} não funcionou (código {r.Num("ReturnValue")})");
        return r;
    }
    public static long Num(this ManagementBaseObject o, string p) => o[p] == null ? 0 : Convert.ToInt64(o[p]);
    public static string Texto(this ManagementBaseObject o, string p) => (o[p]?.ToString() ?? "").Trim();
}

// Objetos COM do Windows chamados pelo nome, sem precisar de biblioteca extra.
static class Com
{
    public static object Criar(string nome) => Activator.CreateInstance(Type.GetTypeFromProgID(nome, true));
    static object Ir(object o, string m, BindingFlags f, object[] a)
    {
        try { return o.GetType().InvokeMember(m, f, null, o, a); }
        catch (TargetInvocationException e) when (e.InnerException != null) { throw e.InnerException; }
    }
    public static object Chamar(this object o, string m, params object[] a) => Ir(o, m, BindingFlags.InvokeMethod, a);
    public static object Pegar(this object o, string p) => Ir(o, p, BindingFlags.GetProperty, null);
    public static void Por(this object o, string p, object v) => Ir(o, p, BindingFlags.SetProperty, new[] { v });
}

static class Externo
{
    static readonly string Sistema = Environment.SystemDirectory;

    // Programas do Windows, sempre pelo caminho completo.
    public static (int Codigo, string Saida) Rodar(string exe, string args, Encoding texto = null, Action<int> progresso = null)
    {
        var i = new ProcessStartInfo(Path.Combine(Sistema, exe), args) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true, StandardOutputEncoding = texto };
        using var p = Process.Start(i);
        var erro = p.StandardError.ReadToEndAsync(); var saida = new StringBuilder(); int numero = 0, ultimo = -1; bool fracao = false;
        for (int c; (c = p.StandardOutput.Read()) >= 0;)
        {
            saida.Append((char)c);
            // Lê o andamento que o programa escreve: "Verificação 37% concluída", "[== 12.5% ==]".
            if (c is >= '0' and <= '9') { if (!fracao) numero = numero * 10 % 1000 + c - '0'; continue; }
            if (c is '.' or ',') { fracao = true; continue; }
            if (c == '%' && numero <= 100 && numero != ultimo) progresso?.Invoke(ultimo = numero);
            numero = 0; fracao = false;
        }
        p.WaitForExit();
        return (p.ExitCode, saida + erro.Result);
    }
    // 3010 = deu certo, falta reiniciar.
    public static string Exigir(string exe, string args, Action<int> progresso = null)
    {
        var r = Rodar(exe, args, null, progresso);
        if (r.Codigo is not (0 or 3010)) throw new Falha($"{exe} {args} falhou ({r.Codigo}): {r.Saida.Trim()}");
        return r.Saida;
    }
    // Pelo Explorer, para o navegador não abrir com poder de administrador.
    public static void AbrirLink(string alvo) => Process.Start(new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe"), $"\"{alvo}\"") { UseShellExecute = false })?.Dispose();
}

static class Texto
{
    public static readonly CultureInfo Br = CultureInfo.GetCultureInfo("pt-BR");
    public static string Tamanho(double b) => b >= 1L << 30 ? (b / (1L << 30)).ToString("N1", Br) + " GB" : (b / (1 << 20)).ToString("N0", Br) + " MB";
    public static bool Iguais(byte[] a, byte[] b) { if (a.Length != b.Length) return false; for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false; return true; }
    public static string Conta(int n, string um, string varios) => $"{n} {(n == 1 ? um : varios)}";
    public static string Juntar(this IEnumerable<string> l, string s = ", ") => string.Join(s, l);
    public static bool Tem(this string s, string t) => s.IndexOf(t, StringComparison.OrdinalIgnoreCase) >= 0;
    public static string SemExe(this string n) => n.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) ? n.Substring(0, n.Length - 4) : n;
    public static bool Eh(this string s, string t) => string.Equals(s, t, StringComparison.OrdinalIgnoreCase);
}
