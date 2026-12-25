// O que mexe em arquivos e apps: limpeza de pastas e remoção de apps da Loja.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;

namespace Thausem;

static class Limpador
{
    public static long Andar(string pasta, int dias, bool apagar) => Andar(new DirectoryInfo(pasta), DateTime.UtcNow.AddDays(-dias), apagar);

    // Nunca segue atalhos de pasta. Arquivo em uso ou protegido fica onde está.
    static long Andar(DirectoryInfo pasta, DateTime corte, bool apagar)
    {
        long total = 0;
        try
        {
            if (!pasta.Exists || (pasta.Attributes & FileAttributes.ReparsePoint) != 0) return 0;
            foreach (var i in pasta.EnumerateFileSystemInfos())
                try
                {
                    if ((i.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                    bool velho = i.LastWriteTimeUtc < corte && i.CreationTimeUtc < corte;
                    if (i is DirectoryInfo d) { total += Andar(d, corte, apagar); if (apagar && velho && !d.EnumerateFileSystemInfos().Any()) d.Delete(false); continue; }
                    if (!velho) continue;
                    long t = ((FileInfo)i).Length;
                    if (apagar) { if ((i.Attributes & FileAttributes.ReadOnly) != 0) i.Attributes = FileAttributes.Normal; i.Delete(); }
                    total += t;
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        return total;
    }
}

static class Loja
{
    const string Area = "Windows.Management.Deployment";
    static Type Tipo(string nome, string area) => Type.GetType($"{nome}, {area}, ContentType=WindowsRuntime", true);

    // Os apps desta conta, pela mesma API do Get-AppxPackage. O registro não lista todos.
    public static List<(string Nome, string Completo)> Pacotes()
    {
        Type g = Tipo(Area + ".PackageManager", Area), tipos = Tipo(Area + ".PackageTypes", Area); var id = Tipo("Windows.ApplicationModel.Package", "Windows.ApplicationModel").GetProperty("Id");
        PropertyInfo nome = id.PropertyType.GetProperty("Name"), completo = id.PropertyType.GetProperty("FullName"); var l = new List<(string, string)>();
        var todos = (IEnumerable)g.GetMethod("FindPackagesForUserWithPackageTypes", new[] { typeof(string), tipos }).Invoke(Activator.CreateInstance(g), new[] { "", Enum.ToObject(tipos, 1) });   // 1 = só os apps, sem bibliotecas nem idiomas
        foreach (object p in todos) { object x = id.GetValue(p); l.Add(((string)nome.GetValue(x), (string)completo.GetValue(x))); }
        return l;
    }
    public static void Remover(string pacote)
    {
        var t = Tipo(Area + ".PackageManager", Area); var info = Tipo("Windows.Foundation.IAsyncInfo", "Windows.Foundation");
        object op = t.GetMethod("RemovePackageAsync", new[] { typeof(string) }).Invoke(Activator.CreateInstance(t), new object[] { pacote });
        int Estado() => Convert.ToInt32(info.GetProperty("Status").GetValue(op));
        for (int n = 0; Estado() == 0 && n < 1200; n++) Thread.Sleep(100);
        if (Estado() != 1) throw new Falha("O Windows não removeu o app. " + (info.GetProperty("ErrorCode").GetValue(op) as Exception)?.Message);
    }
}
