// O que mexe em arquivos e apps: limpeza de pastas e remoção de apps da Loja.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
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
    const string Lista = @"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages";

    // Nome completo: Nome_versão_arquitetura_recurso_editora. Pacotes de recurso (idioma, escala) vêm com o campo do meio preenchido.
    public static List<(string Nome, string Completo)> Pacotes() => Reg.Chaves(Lista).Select(p => (p, x: p.Split('_'))).Where(p => p.x.Length == 5 && p.x[3] is "" or "neutral").Select(p => (p.x[0], p.p)).ToList();

    static Type Tipo(string nome, string area) => Type.GetType($"{nome}, {area}, ContentType=WindowsRuntime", true);
    public static void Remover(string pacote)
    {
        var t = Tipo("Windows.Management.Deployment.PackageManager", "Windows.Management.Deployment"); var info = Tipo("Windows.Foundation.IAsyncInfo", "Windows.Foundation");
        object op = t.GetMethod("RemovePackageAsync", new[] { typeof(string) }).Invoke(Activator.CreateInstance(t), new object[] { pacote });
        int Estado() => Convert.ToInt32(info.GetProperty("Status").GetValue(op));
        for (int n = 0; Estado() == 0 && n < 1200; n++) Thread.Sleep(100);
        if (Estado() != 1) throw new Falha("O Windows não removeu o app. " + (info.GetProperty("ErrorCode").GetValue(op) as Exception)?.Message);
    }
}
