// Catálogo: tudo que o app verifica e corrige. Toda mudança passa por Mudar.* e pode ser desfeita,
// menos o que está marcado como Definitivo. Nada aqui toca em configuração de jogo.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Management;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace Thausem;

static class Catalogo
{
    const string Cv = @"Software\Microsoft\Windows\CurrentVersion", Avancado = $@"HKCU\{Cv}\Explorer\Advanced", Politicas = @"HKLM\SOFTWARE\Policies\Microsoft\Windows",
        Controle = @"HKLM\SYSTEM\CurrentControlSet\Control", Nucleo = Controle + @"\Session Manager", Arquivos = Controle + @"\FileSystem", Servicos_ = @"HKLM\SYSTEM\CurrentControlSet\Services";
    static Pc P => Ctx.Pc;
    static Coleta C => Ctx.Coleta;

    static Resposta Ok(string t) => new(Estado.Ok, t);
    static Resposta Falta(string t, string dica = "") => new(Estado.Pendente, t, dica);
    static Resposta Avisa(string t, string dica, string link = "") => new(Estado.Aviso, t, dica, link);
    static Resposta Na(string t) => new(Estado.Na, t);
    static bool Bate(string t, string padrao) => Regex.IsMatch(t, padrao, RegexOptions.IgnoreCase);

    // alto = pode mudar muito; médio = alguns por cento; estável = menos travadinhas, FPS médio quase igual.
    static readonly Dictionary<Fps, string[]> Peso = new()
    {
        [Fps.Alto] = new[] { "cpumax", "boot", "plano", "ram", "placaamd", "freio" },
        [Fps.Medio] = new[] { "modo", "planopro", "memint", "virtual", "hags", "gamemode", "gravacao", "janela", "nvidia", "driver", "pesados" },
        [Fps.Estavel] = new[] { "throttling", "mmcss", "quantum", "msi", "limiterede", "defenderleve", "defenderjogos", "segundoplano", "edgefundo", "tarefas", "pagefile", "servextremo", "servinuteis", "indexacao",
            "timer", "fth", "gamebar", "usbenergia", "latenciarede", "driverupdate" }
    };

    public static List<Item> Montar()
    {
        var l = new List<Item>(140);
        foreach (var parte in new Func<IEnumerable<Item>>[] { Desempenho, Nucleo_, Jogos, Memoria, Partidas, ServicosETarefas, Rede_, Interface_, Apps, Limpeza, Reparos, Saude, Seguranca })
            try { l.AddRange(parte()); }
            catch (Exception e) { l.Add(new() { Id = "erro:" + parte.Method.Name, Categoria = "Não verificado", Nome = parte.Method.Name.Trim('_'), Porque = "O Windows não respondeu a esta parte da análise. O resto continua valendo.", Verificar = () => throw e }); }
        for (int n = 0; n < l.Count; n++)
        {
            l[n].Ordem = n;
            l[n].Fps = l[n].Id.StartsWith("hz:") ? Fps.Alto : Peso.FirstOrDefault(p => p.Value.Contains(l[n].Id)).Key;
        }
        return l;
    }

    // O caso mais comum: valores de registro que precisam ser X.
    static Item DeRegistro(string id, string categoria, Nivel nivel, string nome, string porque, string bom, string ruim, bool reinicia, params Valor[] v) => new()
    {
        Id = id, Categoria = categoria, Nivel = nivel, Nome = nome, Porque = porque, Reinicia = reinicia, Valores = v,
        Verificar = () => v.All(x => x.Ok) ? Ok(bom) : Falta(ruim), Aplicar = _ => Gravar(v)
    };
    static void Gravar(IEnumerable<Valor> l) { foreach (var v in l) if (!v.Ok) Mudar.Valor(v.Chave, v.Nome, v.Certo); }

    // ==================== Desempenho ====================
    // Início padrão de serviços que "otimizadores" costumam desligar e que fazem falta.
    static readonly (string Nome, int Inicio, string Para)[] Essenciais =
    {
        ("SysMain", 2, "pré-carrega programas na memória"), ("wuauserv", 3, "Windows Update"), ("UsoSvc", 2, "Windows Update"), ("BITS", 3, "downloads do Windows"), ("CryptSvc", 2, "assinaturas e atualizações"),
        ("TrustedInstaller", 3, "instalação de atualizações"), ("msiserver", 3, "instalador de programas"), ("Schedule", 2, "manutenção automática"), ("EventLog", 2, "registro de erros"), ("Winmgmt", 2, "informações do sistema"),
        ("W32Time", 3, "relógio certo"), ("AppXSVC", 3, "aplicativos da Loja"), ("VSS", 3, "pontos de restauração"), ("swprv", 3, "pontos de restauração"), ("Audiosrv", 2, "som"), ("Themes", 2, "aparência"),
        ("DPS", 2, "mede o tempo para ligar"), ("WdiServiceHost", 3, "mede o tempo para ligar"), ("WdiSystemHost", 3, "mede o tempo para ligar")
    };
    static readonly Regex LimitesBoot = new(@"(?im)^(numproc|truncatememory|removememory|onecpu|useplatformclock|useplatformtick|disabledynamictick)\s+(\S+)");
    static string LerBoot() => Externo.Exigir("bcdedit.exe", "/enum {current}");

    static IEnumerable<Item> Desempenho()
    {
        const string c = "Desempenho";
        yield return new()
        {
            Id = "plano", Categoria = c, Nivel = Nivel.Auto, Nome = "Plano de energia", Porque = "O plano \"Economia de energia\" segura o processador mesmo com o PC na tomada.",
            Verificar = () => Energia.Ativo switch
            {
                Energia.Economia => Falta("Economia de energia: vai para Equilibrado"), Energia.Equilibrado => Ok("Equilibrado"), Energia.Thausem => Ok("Thausem Desempenho"),
                _ => Ok("Alto desempenho ou plano do fabricante")
            },
            Aplicar = _ => Mudar.Plano(Energia.Equilibrado)
        };
        yield return new()
        {
            Id = "modo", Categoria = c, Nivel = Nivel.Auto, Nome = "Modo de energia \"Melhor desempenho\"", Porque = "Faz o processador subir para a velocidade máxima mais rápido. Vale só na tomada; na bateria nada muda.",
            Verificar = () =>
            {
                string p = Energia.Ativo, m;
                if (p == Energia.Thausem) return Ok("Já incluído no plano Thausem Desempenho");
                // Com o plano Economia, a correção acima troca para Equilibrado antes de chegar aqui.
                if (p is not (Energia.Equilibrado or Energia.Economia)) return Na("O plano atual não usa esse modo");
                if (Pc.EhX3DDuplo) return Ok("Mantido: seu Ryzen X3D precisa do modo Equilibrado para pôr os jogos nos núcleos certos");
                try { m = Energia.Modo; } catch (System.ComponentModel.Win32Exception) { return Na("Este PC não tem esse modo"); }
                if (m == Energia.MelhorDesempenho) return Ok("Melhor desempenho");
                return P.NaTomada ? Falta("Equilibrado ou econômico") : Avisa("O notebook está na bateria", "Ligue na tomada e analise de novo.");
            },
            Aplicar = _ => Mudar.Modo(Energia.MelhorDesempenho)
        };
        yield return new()
        {
            Id = "cpumax", Categoria = c, Nivel = Nivel.Auto, Nome = "Limite de velocidade do processador", Porque = "Um limite abaixo de 100% desliga o turbo do processador.",
            Verificar = () =>
            {
                string p = Energia.Ativo;
                return Energia.Ler(p == Energia.Economia ? Energia.Equilibrado : p, Energia.Cpu, Energia.CpuMax) switch { null => Na("Não informado por este PC"), >= 100 => Ok("Sem limite (100%)"), var v => Falta($"Limitado a {v}%") };
            },
            Aplicar = _ => Mudar.ValorEnergia(Energia.Cpu, Energia.CpuMax, 100)
        };
        yield return new()
        {
            Id = "boot", Categoria = c, Nivel = Nivel.Auto, Reinicia = true, Nome = "Limites escondidos na inicialização", Porque = "Núcleos ou memória limitados no msconfig e temporizadores forçados por \"dicas de otimização\" deixam o PC mais lento.",
            Verificar = () =>
            {
                var a = LimitesBoot.Matches(LerBoot()).Cast<Match>().Select(m => m.Groups[1].Value).ToList();
                if (a.Count == 0) return Ok("Nenhum limite");
                return P.BitLocker == false ? Falta("Encontrado: " + a.Juntar()) : Avisa("Encontrado: " + a.Juntar(),
                    "Seu disco pode estar criptografado e mexer aqui poderia pedir a chave de recuperação. Abra o msconfig > Inicialização do Sistema > Opções avançadas e desmarque os limites.");
            },
            Aplicar = _ =>
            {
                foreach (Match m in LimitesBoot.Matches(LerBoot()))
                {
                    string v = m.Groups[2].Value;   // o bcdedit traduz "Yes" para "Sim", mas só aceita em inglês
                    Mudar.Boot(m.Groups[1].Value, Bate(v, "^[ys]") ? "yes" : Bate(v, "^n") ? "no" : v, null);
                }
            }
        };
        yield return new()
        {
            Id = "servicos", Categoria = c, Nivel = Nivel.Auto, Reinicia = true, Nome = "Serviços essenciais do Windows", Porque = "Muitos \"otimizadores\" desligam serviços que o Windows usa para ser rápido, se atualizar e se consertar.",
            Verificar = () =>
            {
                var d = Essenciais.Where(s => Servicos.Inicio(s.Nome) == 4).Select(s => $"{s.Nome} ({s.Para})").ToList();
                return d.Count > 0 ? Falta("Desligados: " + d.Juntar()) : Ok("Todos no lugar");
            },
            Aplicar = _ => Mudar.VariosServicos(Essenciais.Where(s => Servicos.Inicio(s.Nome) == 4).Select(s => (s.Nome, s.Inicio)))
        };
        yield return DeRegistro("trim", c, Nivel.Auto, "TRIM do SSD", "Sem TRIM o SSD vai ficando lento para gravar.", "Ligado", "Desligado", false, new Valor(Arquivos, "DisableDeleteNotification", 0, 0));
        yield return new()
        {
            Id = "defrag", Categoria = c, Nivel = Nivel.Auto, Nome = "Otimização semanal dos discos", Porque = "É a tarefa do Windows que cuida dos SSDs (TRIM) e desfragmenta os HDs.",
            Verificar = () => { var t = Tarefas.Listar((@"\Microsoft\Windows\Defrag\", "ScheduledDefrag")); return t.Count == 0 ? Na("Tarefa não existe neste Windows") : t[0].Ligada ? Ok("Ligada") : Falta("Desligada"); },
            Aplicar = _ => Mudar.Tarefa(@"\Microsoft\Windows\Defrag\", "ScheduledDefrag", true)
        };
        var visual = DeRegistro("visual", c, P.Fraco ? Nivel.Auto : Nivel.Maximo, "Menos transparência e animações", "Alivia PCs com pouca memória ou processador simples. Num PC forte a diferença é só visual.", "Já reduzidas", "Ligadas", false,
            new Valor($@"HKCU\{Cv}\Themes\Personalize", "EnableTransparency", 0, 1), new Valor(@"HKCU\Control Panel\Desktop\WindowMetrics", "MinAnimate", "0", "1"), new Valor(Avancado, "TaskbarAnimations", 0, 1));
        visual.Aplicar = i => { Gravar(i.Valores); Sistema.Avisar("ImmersiveColorSet"); };
        yield return visual;
    }

    // ==================== Processador e núcleo do Windows ====================
    const string SubDisco = "0012ee47-9041-4b5d-9b77-535fba8b1442", SubUsb = "2a737441-1930-4402-8d77-b2bebba308a3", Dg = Controle + @"\DeviceGuard", Hvci = Dg + @"\Scenarios\HypervisorEnforcedCodeIntegrity";
    public static readonly (string Sub, string Conf, int Valor)[] AjustesPlano =
    {
        (Energia.Cpu, Energia.CpuMax, 100),
        (Energia.Cpu, "893dee8e-2bef-41e0-89c6-b55d0929964c", 100),   // velocidade mínima
        (Energia.Cpu, "0cc5b647-c1df-4637-891a-dec35c318583", 100),   // núcleos sempre acordados
        (Energia.Cpu, "0cc5b647-c1df-4637-891a-dec35c318584", 100),   // idem, segundo tipo de núcleo
        (Energia.Cpu, "36687f9e-e3a5-4dbf-b1dc-15eb381c6863", 0),     // preferência: desempenho
        (Energia.Cpu, "36687f9e-e3a5-4dbf-b1dc-15eb381c6864", 0),
        (Energia.Cpu, "be337238-0d82-4146-a960-4f3749d470c7", 2),     // turbo agressivo
        (Energia.Cpu, "94d3a615-a899-4ac5-ae2b-e4d8f634367f", 1),     // ventoinha acelera antes de o processador reduzir
        ("501a4d13-42af-4429-9fd1-a8218c268e20", "ee12f906-d277-404b-b6da-e5fa1a576df5", 0),   // PCI Express sem economia
        (SubUsb, "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", 0),          // USB sem suspensão
        (SubUsb, "d4e98f31-5ffe-4ce1-be31-1b38b384c009", 0),          // USB 3 sem economia
        ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "bd3b718a-0680-4d9d-8ab2-e1d2b4ac806d", 0),   // tarefas não acordam o PC
        ("19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a", 0),   // Wi-Fi no máximo
        (SubDisco, "6738e2c4-e8a5-4a42-b16a-e040e769756e", 0),        // disco não dorme
        (SubDisco, "0b2d69d7-a2a1-449c-9680-f91c70521c60", 0),        // conexão SATA sempre ativa
        (SubDisco, "fc95af4d-40e7-4b6d-835a-56d131dbc80e", 0),        // SSD NVMe não cochila entre leituras
        (SubDisco, "dbc9e238-6de9-49e3-92cd-8c2b4946b472", 0)
    };
    // Um plano criado por versão anterior do app pode não ter todos os ajustes.
    static List<(string Sub, string Conf, int Valor)> FaltamNoPlano() => AjustesPlano.Where(a => Energia.Ler(Energia.Thausem, a.Sub, a.Conf) is { } v && v != a.Valor).ToList();

    static readonly string[] RecursosVirtuais = { "VirtualMachinePlatform", "HypervisorPlatform", "Microsoft-Hyper-V-All", "Microsoft-Hyper-V", "Containers-DisposableClientVM" };
    // VirtualBox e VMware ficam de fora: eles rendem mais sem essa camada.
    static List<string> UsaVirtualizacao()
    {
        var l = Reg.Chaves(Servicos_).Where(s => Bate(s, "^(com\\.docker|BstHdDrv|BlueStacks)")).ToList();
        if (Reg.Chaves($@"HKCU\{Cv}\Lxss").Length > 0) l.Insert(0, "WSL (Linux dentro do Windows)");
        return l;
    }
    static string Hipervisor() => Regex.Match(LerBoot(), @"(?im)^hypervisorlaunchtype\s+(\S+)") is { Success: true } m ? Bate(m.Groups[1].Value, "^(off|des)") ? "off" : "auto" : null;

    static IEnumerable<Item> Nucleo_()
    {
        const string c = "Processador e núcleo", mm = @"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile";
        bool faceit = Reg.Chaves(Servicos_).Any(s => Bate(s, "^FACEIT")); var usos = UsaVirtualizacao();
        yield return new()
        {
            Id = "planopro", Categoria = c, Nivel = P.Portatil ? Nivel.Opcional : Nivel.Pro, Nome = "Plano de energia \"Thausem Desempenho\"",
            Porque = "Plano próprio: núcleos sempre acordados, turbo agressivo, e PCI Express, USB, Wi-Fi e SSD sem economia. Vale só na tomada. Gasta um pouco mais de luz e esquenta mais.",
            Verificar = () =>
            {
                if (Pc.EhX3DDuplo) return Na("Seu Ryzen X3D de dois blocos rende mais no Equilibrado, que põe os jogos no bloco certo");
                if (Energia.Ativo != Energia.Thausem) return Falta("Usando um plano genérico do Windows");
                int n = FaltamNoPlano().Count;
                return n > 0 ? Falta($"Ativo, com {Texto.Conta(n, "ajuste novo", "ajustes novos")} para incluir") : Ok("Ativo");
            },
            Aplicar = _ => { if (Energia.Ativo == Energia.Thausem) foreach (var a in FaltamNoPlano()) Mudar.ValorEnergia(a.Sub, a.Conf, a.Valor); else Mudar.PlanoThausem(); }
        };
        // Virtualização de segurança. No 24H2 e no 25H2 ela às vezes continua mesmo com tudo desligado nas Configurações: o hipervisor sai pela inicialização.
        Valor[] vbs = { new(Hvci, "Enabled", 0, 1), new(Dg, "EnableVirtualizationBasedSecurity", 0, 1), new(Dg + @"\Scenarios\WindowsHello", "Enabled", 0, 0), new(Dg + @"\Scenarios\CredentialGuard", "Enabled", 0, 0) };
        yield return new()
        {
            Id = "memint", Categoria = c, Nivel = faceit ? Nivel.Opcional : Nivel.Extremo, Reinicia = true, Nome = "Virtualização de segurança (VBS) e integridade de memória", Valores = vbs,
            Porque = "O Windows 11 roda dentro de uma camada de virtualização que confere cada driver. Tirar essa camada costuma ser o maior ganho de FPS entre as configurações do Windows, principalmente quando o processador é o limite. Em troca, o PC fica mais exposto a vírus que atacam drivers.",
            Verificar = () =>
            {
                var d = Wmi.Tentar(@"root\Microsoft\Windows\DeviceGuard", "SELECT VirtualizationBasedSecurityStatus FROM Win32_DeviceGuard").FirstOrDefault();
                long rodando = d?.Num("VirtualizationBasedSecurityStatus") ?? 0; bool certo = vbs.All(v => v.Ok);   // 2 = rodando, 1 = pedida, mas parada
                if (rodando == 0 || rodando == 1 && certo) return Ok("Desligada");
                if (new[] { Hvci, Dg }.Any(k => Reg.Num(k, "Locked") == 1)) return Na("Travada pela BIOS ou pela empresa");
                string dica = faceit ? "Você tem o FACEIT, que exige isto ligado de parte dos jogadores. Só marque se não joga nele; se ele reclamar, use Desfazer." : "";
                if (!certo) return Falta(rodando == 2 ? "Ligada" : "Parada agora, mas o Windows pede para ligar", dica);
                if (Historico.Quando("memint") > P.LigadoDesde) return Ok("Desligada a partir do próximo reinício");
                if (PodeTirarHipervisor(usos) && Hipervisor() != "off") return Falta("Continua ligada depois de reiniciar", dica);
                return Avisa("Continua ligada, mesmo com tudo desligado no Windows", $"Falta desligar a virtualização na BIOS ({(P.Cpu.Tem("AMD") ? "\"SVM Mode\"" : "\"Intel Virtualization Technology\"")}). Só faça se não usa máquina virtual nem emulador de Android.{(P.BitLocker == false ? "" : " Seu disco pode estar criptografado: tenha a chave de recuperação do BitLocker em mãos antes.")}");
            },
            Aplicar = _ => { Gravar(vbs); if (PodeTirarHipervisor(usos) && Hipervisor() is var h && h != "off") Mudar.Boot("hypervisorlaunchtype", h, "off"); }
        };
        yield return new()
        {
            Id = "virtual", Categoria = c, Nivel = faceit || usos.Count > 0 ? Nivel.Opcional : Nivel.Extremo, Vez = Vez.Depois, Reinicia = true, Nome = "Plataforma de máquina virtual",
            Porque = "Mantém o hipervisor ligado embaixo do Windows mesmo sem nenhuma máquina virtual. A própria Microsoft sugere desligar para jogos. WSL, Docker e alguns emuladores de Android precisam dela.",
            Verificar = () => { var r = Imagem.Ligados(RecursosVirtuais); return r.Count == 0 ? Ok("Desligada") : Falta("Ligada: " + r.Juntar(), usos.Count > 0 ? $"Em uso por: {usos.Juntar()}." : ""); },
            Aplicar = _ => { foreach (string r in Imagem.Ligados(RecursosVirtuais)) Mudar.Recurso(r, false); }
        };
        yield return new()
        {
            Id = "throttling", Categoria = c, Nivel = Nivel.Auto, Reinicia = true, Nome = "Modo econômico dos programas de fundo",
            Porque = "É o que deixa o Windows e o Turbo segurarem navegador e launchers enquanto você joga. Uma \"dica\" comum desliga isso, e aí eles disputam velocidade com o jogo.",
            Verificar = () => Reg.Num(Controle + @"\Power\PowerThrottling", "PowerThrottlingOff") is 1 ? Falta("Desligado por um otimizador") : Ok("Ligado"),
            Aplicar = _ => Mudar.Valor(Controle + @"\Power\PowerThrottling", "PowerThrottlingOff", null)
        };
        yield return DeRegistro("mmcss", c, Nivel.Pro, "Prioridade de jogos e áudio", "Reserva 10% do processador para tarefas de fundo em vez de 20% e sobe a prioridade de jogos que usam o agendador multimídia. Efeito pequeno.", "Jogos na frente", "Padrão do Windows", true,
            new Valor(mm, "SystemResponsiveness", 10, 20), new Valor(mm + @"\Tasks\Games", "GPU Priority", 8, 2), new Valor(mm + @"\Tasks\Games", "Priority", 6, 2), new Valor(mm + @"\Tasks\Games", "Scheduling Category", "High", "Medium"), new Valor(mm + @"\Tasks\Games", "SFIO Priority", "High", "Normal"));
        yield return new()
        {
            Id = "quantum", Categoria = c, Nivel = Nivel.Auto, Nome = "Divisão do processador entre programas", Porque = "Valores estranhos aqui vêm de \"tweaks\" antigos. O padrão do Windows já favorece a janela que você está usando.",
            Verificar = () => Reg.Num(Controle + @"\PriorityControl", "Win32PrioritySeparation") is null or 2 or 38 ? Ok("Favorece a janela em uso") : Falta($"Alterada (valor {Reg.Num(Controle + @"\PriorityControl", "Win32PrioritySeparation")})"),
            Aplicar = _ => Mudar.Valor(Controle + @"\PriorityControl", "Win32PrioritySeparation", 2)
        };
        yield return DeRegistro("timer", c, Nivel.Extremo, "Temporizador preciso para todos os programas", "O Windows 11 deixa cada programa com um relógio próprio, às vezes impreciso. Com isto, o Turbo consegue pedir 0,5 ms para o PC inteiro. Ajuda na regularidade dos quadros em alguns jogos; não aumenta o FPS médio.",
            "Vale para todos", "Um para cada programa", true, new Valor(Nucleo + @"\kernel", "GlobalTimerResolutionRequests", 1, 0));
        const string fth = @"HKLM\SOFTWARE\Microsoft\FTH"; Valor[] vf = { new(fth, "Enabled", 0, 1) };
        yield return new()
        {
            Id = "fth", Categoria = c, Nivel = Nivel.Pro, Reinicia = true, Nome = "Modo de tolerância a travamentos (Fault Tolerant Heap)", Valores = vf,
            Porque = "Quando um jogo trava algumas vezes, o Windows passa a rodá-lo com uma proteção de memória mais lenta, sem avisar e para sempre. Desliga isso e esquece os programas já marcados.",
            Verificar = () =>
            {
                if (!Reg.Existe(fth)) return Na("Este Windows não tem");
                int n = Reg.Nomes(fth + @"\State").Length;
                return vf[0].Ok ? Ok("Desligado") : Falta("Ligado" + (n > 0 ? $", com {Texto.Conta(n, "programa marcado", "programas marcados")}" : ""));
            },
            Aplicar = _ => { if (Reg.Nomes(fth + @"\State").Length > 0) Externo.Rodar("rundll32.exe", "fthsvc.dll,FthSysprepSpecialize"); Gravar(vf); }   // forma documentada de zerar a lista
        };
        yield return DeRegistro("spectre", c, Nivel.Opcional, "Proteções Spectre e Meltdown", "É o \"mitigations=off\" do Linux. Em Ryzen recente o ganho em jogos é quase zero, e alguns anticheats reclamam. Por isso nenhum modo marca.", "Desligadas", "Ligadas", true,
            new Valor(Nucleo + @"\Memory Management", "FeatureSettingsOverride", 3, 0), new Valor(Nucleo + @"\Memory Management", "FeatureSettingsOverrideMask", 3, 0));
    }
    // Mudar a inicialização com o disco criptografado poderia pedir a chave de recuperação.
    static bool PodeTirarHipervisor(List<string> usos) => P.BitLocker == false && usos.Count == 0;

    // ==================== Jogos e tela ====================
    const string SlotErrado = "Confira se a placa está no primeiro slot (o mais perto do processador) e bem encaixada.";
    const string AbrirAmd = "Confira no AMD Software, em Desempenho > Ajuste.";

    static IEnumerable<Item> Jogos()
    {
        const string c = "Jogos e tela", dx = @"HKCU\Software\Microsoft\DirectX\UserGpuPreferences", video = Controle + @"\GraphicsDrivers";
        foreach (var m in Tela.Listar())
            yield return new()
            {
                Id = "hz:" + m.Dispositivo, Categoria = c, Nivel = Nivel.Auto, Nome = $"Taxa de atualização: {m.Dispositivo.Replace(@"\\.\", "")} ({m.Largura}×{m.Altura})",
                Porque = "Monitor de 144 Hz ou mais rodando a 60 Hz é um dos erros mais comuns, e o que mais se nota ao corrigir.",
                Verificar = () => Tela.Listar().FirstOrDefault(x => x.Dispositivo == m.Dispositivo) switch { null => Na("Monitor desligado"), var a when a.MaxHz - a.Hz > 2 => Falta($"{a.Hz} Hz: vai para {a.MaxHz} Hz"), var a => Ok($"{a.Hz} Hz, o máximo nesta resolução") },
                Aplicar = _ => { var a = Tela.Listar().First(x => x.Dispositivo == m.Dispositivo); Mudar.Hz(a.Dispositivo, a.Hz, a.MaxHz); }
            };
        yield return DeRegistro("gamemode", c, Nivel.Auto, "Modo de Jogo", "Segura atualizações e tarefas de fundo enquanto você joga.", "Ligado", "Desligado", false,
            new Valor(@"HKCU\Software\Microsoft\GameBar", "AutoGameModeEnabled", 1, 1), new Valor(@"HKCU\Software\Microsoft\GameBar", "AllowAutoGameMode", 1, 1));
        yield return new()
        {
            Id = "janela", Categoria = c, Nivel = Nivel.Auto, Nome = "Otimizações para jogos em janela", Porque = "Recurso do Windows 11 que diminui o atraso em jogos DirectX 10/11 em janela ou sem borda.",
            Verificar = () => Reg.Texto(dx, "DirectXUserGlobalSettings").Tem("SwapEffectUpgradeEnable=1") ? Ok("Ligadas") : Falta("Desligadas"),
            Aplicar = _ =>
            {
                string v = Regex.Replace(Reg.Texto(dx, "DirectXUserGlobalSettings"), @"SwapEffectUpgradeEnable=\d;?", "");
                Mudar.Valor(dx, "DirectXUserGlobalSettings", (v == "" || v.EndsWith(";") ? v : v + ";") + "SwapEffectUpgradeEnable=1;");
            }
        };
        yield return DeRegistro("gravacao", c, Nivel.Opcional, "Gravação em segundo plano", "Gravar o tempo todo custa FPS. Só marque se você não usa o \"gravar o que aconteceu\" da Game Bar; gravar com Win+Alt+R continua funcionando.",
            "Desligada", "Ligada: gravando durante todo o jogo", false, new Valor($@"HKCU\{Cv}\GameDVR", "HistoricalCaptureEnabled", 0, 0));
        // Quem já gravou pela Game Bar provavelmente quer continuar gravando.
        string videos = P.Perfil + @"\Videos\Captures"; bool gravou = Directory.Exists(videos) && Directory.EnumerateFiles(videos, "*.mp4").Any();
        yield return DeRegistro("gamebar", c, gravou ? Nivel.Opcional : Nivel.Extremo, "Captura de jogos da Game Bar", "O gravador do Windows acompanha todo jogo que abre, mesmo sem gravar. Desligado, Win+Alt+R para de funcionar; OBS e AMD Software continuam gravando.",
            "Desligada", gravou ? "Ligada, e você já gravou por ela" : "Ligada, sem nenhuma gravação sua", false, new Valor(@"HKCU\System\GameConfigStore", "GameDVR_Enabled", 0, 1), new Valor($@"HKCU\{Cv}\GameDVR", "AppCaptureEnabled", 0, 1));
        yield return new()
        {
            Id = "mouse", Categoria = c, Nivel = Nivel.Opcional, Nome = "Aceleração do mouse", Porque = "Desligar deixa a mira igual em qualquer velocidade de movimento. Muda a sensação do mouse, então é escolha sua.",
            Verificar = () => Reg.Texto(@"HKCU\Control Panel\Mouse", "MouseSpeed") == "0" ? Ok("Desligada") : Falta("Ligada"),
            Aplicar = _ => { foreach (string n in new[] { "MouseSpeed", "MouseThreshold1", "MouseThreshold2" }) Mudar.Valor(@"HKCU\Control Panel\Mouse", n, "0"); if (P.MesmoUsuario) Sistema.Mouse(0, 0, 0); }
        };
        yield return new()
        {
            Id = "hags", Categoria = c, Nivel = P.Placas.Any(p => Bate(p.Nome, @"RTX [45]0\d\d")) ? Nivel.Pro : Nivel.Opcional, Reinicia = true, Nome = "Agendamento de GPU por hardware",
            Porque = "Necessário para o Frame Generation (DLSS 3+). Em alguns PCs piora a gravação de tela, por isso é opcional.",
            Verificar = () => Reg.Num(video, "HwSchMode") switch { 2 => Ok("Ligado"), 1 => Falta("Desligado"), _ => Na("O driver de vídeo decide sozinho") },
            Aplicar = _ => Mudar.Valor(video, "HwSchMode", 2)
        };
        yield return new()
        {
            Id = "msi", Categoria = c, Nivel = Nivel.Pro, Reinicia = true, Nome = "Interrupções da placa de vídeo", Porque = "No modo antigo a placa divide a linha de aviso com outras peças e gera atrasos. O modo MSI dá uma linha só para ela.",
            Verificar = () =>
            {
                var g = P.Placas.Where(p => Bate(p.Id, "VEN_(10DE|1002)")).ToList(); var r = g.FirstOrDefault(p => Reg.Num(ChaveMsi(p.Id), "MSISupported") == 0);
                return g.Count == 0 ? Na("Sem placa NVIDIA ou AMD") : r != null ? Falta("Modo antigo em " + r.Nome) : Ok("Modo MSI, ou decidido pelo driver");
            },
            Aplicar = _ => { foreach (var p in P.Placas.Where(p => Bate(p.Id, "VEN_(10DE|1002)") && Reg.Num(ChaveMsi(p.Id), "MSISupported") == 0)) Mudar.Valor(ChaveMsi(p.Id), "MSISupported", 1); }
        };
        yield return new() { Id = "placaamd", Categoria = c, Nome = "Placa AMD: Smart Access Memory e conexão", Porque = "Com o Smart Access Memory o processador enxerga toda a memória da placa de uma vez. Só liga na BIOS, e em vários jogos rende mais que qualquer ajuste do Windows.", Verificar = VerPlacaAmd };
        yield return new() { Id = "nvidia", Categoria = c, Nome = "Placa NVIDIA: Resizable BAR e conexão", Porque = "Placa no slot errado ou Resizable BAR desligado na BIOS tira desempenho sem dar nenhum sinal.", Verificar = VerPlacaNvidia };
        yield return new()
        {
            Id = "driver", Categoria = c, Nome = "Driver de vídeo", Porque = "Driver antigo perde desempenho e correções para jogos novos.",
            Verificar = () =>
            {
                if (P.Placas.Count == 0) return Na("Nenhuma placa física encontrada");
                if (P.Placas.Any(p => Bate(p.Nome, "Microsoft Basic|Básico da Microsoft"))) return Avisa("Sem driver: vídeo no modo básico", "Instale o driver da placa de vídeo pelo site do fabricante ou pelo Windows Update.");
                string t = P.Placas.Select(p => p.Nome + (p.Driver is { } d ? $" ({d:dd/MM/yyyy})" : "")).Juntar("; ");
                var velha = P.Placas.FirstOrDefault(p => p.Driver < DateTime.Now.AddYears(-1));
                if (velha == null) return Ok(t);
                return Avisa(t, "O driver tem mais de um ano. Baixe o novo direto do fabricante.", velha.Nome.Tem("NVIDIA") ? "https://www.nvidia.com/pt-br/drivers/" : Bate(velha.Nome, "AMD|Radeon") ? "https://www.amd.com/pt/support" : velha.Nome.Tem("Intel") ? "https://www.intel.com.br/content/www/br/pt/support/detect.html" : "ms-settings:windowsupdate");
            }
        };
        yield return DeRegistro("driverupdate", c, Nivel.Extremo, "Windows Update trocando o driver de vídeo", "O Windows Update costuma pôr um driver AMD mais velho por cima do que você instalou, e o AMD Software para de abrir. As atualizações de segurança continuam, mas os drivers passam a ser por sua conta. Também impede o PC de reiniciar sozinho com você usando.",
            "Bloqueado", "Permitido", true, new Valor(Politicas + @"\WindowsUpdate", "ExcludeWUDriversInQualityUpdate", 1, 0), new Valor(Politicas + @"\WindowsUpdate\AU", "NoAutoRebootWithLoggedOnUsers", 1, 0));
        yield return new()
        {
            Id = "usbenergia", Categoria = c, Nivel = P.Portatil ? Nivel.Opcional : Nivel.Extremo, Nome = "USB que dorme para economizar", Porque = "O Windows pode desligar portas USB paradas. Isso causa mouse que demora a responder e fone ou controle que some por um instante.",
            Verificar = () => { int n = UsbQueDorme().Count; return n > 0 ? Falta(Texto.Conta(n, "dispositivo pode", "dispositivos podem") + " ser desligado pelo Windows") : Ok("Nenhum dorme"); },
            Aplicar = _ => { foreach (string u in UsbQueDorme()) Mudar.Usb(u, false); }
        };
        yield return DeRegistro("mpo", c, Nivel.Opcional, "Sobreposição de planos (MPO)", "Só marque se a tela pisca ou o vídeo engasga ao lado do jogo, comum com dois monitores de Hz diferentes. Sem o problema, deixe como está.", "Desligada", "Ligada (normal)", true,
            new Valor(@"HKLM\SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", 5, 0));
    }
    static string ChaveMsi(string id) => $@"HKLM\SYSTEM\CurrentControlSet\Enum\{id}\Device Parameters\Interrupt Management\MessageSignaledInterruptProperties";
    static List<string> UsbQueDorme() => Wmi.Tentar(Wmi.Raiz, "SELECT Enable, InstanceName FROM MSPower_DeviceEnable").Where(d => d["Enable"] is true && d.Texto("InstanceName").StartsWith(@"USB\", StringComparison.OrdinalIgnoreCase)).Select(d => d.Texto("InstanceName")).ToList();

    static Resposta VerPlacaAmd()
    {
        var g = P.Placas.FirstOrDefault(p => p.Id.Tem("VEN_1002") && p.Nome.Tem("RX"));
        if (g == null) return Na("Sem placa Radeon RX");
        // A placa tem pontes internas que sempre dizem x16. A conexão com a placa-mãe é a da ponte AMD mais de fora.
        string id = g.Id; int pontes = 0;
        for (string pai; pontes < 4 && (pai = Dispositivos.Pai(id)).Tem("VEN_1002"); pontes++) id = pai;
        int agora = Dispositivos.Ler(id, Dispositivos.Largura) as int? ?? 0, max = Dispositivos.Ler(id, Dispositivos.LarguraMax) as int? ?? 0; long janela = Dispositivos.MaiorJanela(g.Id) >> 20;
        var p = new List<string>(); var d = new List<string>();
        if (pontes > 0 && agora > 0 && max > agora) { p.Add($"conexão x{agora} de x{max}"); d.Add(SlotErrado); }
        if (janela is > 0 and <= 256 && Bate(g.Nome, @"RX (5[3-9]|6|7|9)\d\d")) { p.Add("Smart Access Memory desligado"); d.Add("Na BIOS, ligue \"Above 4G Decoding\" e \"Re-Size BAR Support\" (e deixe o CSM desligado). Depois confira no AMD Software, em Desempenho > Ajuste."); }
        if (p.Count > 0) return Avisa($"{g.Nome}: {p.Juntar("; ")}", d.Juntar(" "));
        string t = g.Nome + (pontes > 0 && agora > 0 ? $", x{agora}" : "") + (janela > 256 ? ", Smart Access Memory ligado" : "");
        return janela > 0 ? Ok(t) : Avisa(t + ". O Windows não informou o Smart Access Memory", AbrirAmd + " Se estiver indisponível, ligue \"Above 4G Decoding\" e \"Re-Size BAR Support\" na BIOS.");
    }
    static Resposta VerPlacaNvidia()
    {
        if (!P.Placas.Any(p => p.Id.Tem("VEN_10DE")) || !File.Exists(Path.Combine(Environment.SystemDirectory, "nvidia-smi.exe"))) return Na("Sem placa NVIDIA");
        var c = Regex.Split(Externo.Exigir("nvidia-smi.exe", "--query-gpu=name,pcie.link.width.current,pcie.link.width.max --format=csv,noheader,nounits").Split('\n')[0].Trim(), @",\s*");
        int N(string s) => int.TryParse(s, out int v) ? v : 0;
        int agora = N(c[1]), max = N(c[2]), bar = N(Regex.Match(Externo.Exigir("nvidia-smi.exe", "-q -d MEMORY"), @"BAR1 Memory Usage\s+Total\s+:\s+(\d+)").Groups[1].Value);
        var p = new List<string>(); var d = new List<string>();
        if (agora > 0 && max > agora) { p.Add($"conexão x{agora} de x{max}"); d.Add(SlotErrado); }
        if (Bate(c[0], @"RTX (30|40|50)\d\d") && bar is > 0 and <= 256) { p.Add("Resizable BAR desligado"); d.Add("Ligue \"Above 4G Decoding\" e \"Resizable BAR\" na BIOS."); }
        return p.Count > 0 ? Avisa($"{c[0]}: {p.Juntar("; ")}", d.Juntar(" ")) : Ok($"{c[0]}, x{agora}");
    }

    // ==================== Memória e disco ====================
    static IEnumerable<Item> Memoria()
    {
        const string c = "Memória e disco", mem = Nucleo + @"\Memory Management", ps = @"WindowsPowerShell\v1.0\powershell.exe";
        yield return new()
        {
            Id = "pagefile", Categoria = c, Nivel = Nivel.Auto, Reinicia = true, Nome = "Memória virtual", Porque = "Sem arquivo de paginação, jogos e programas fecham sozinhos quando a memória aperta.",
            Verificar = () => ((Reg.Ler(mem, "PagingFiles") as string[] ?? new string[0]).FirstOrDefault(p => p.Trim() != "")) switch { null => Falta("Desligada: vai para o controle automático do Windows"), var p when p.StartsWith(@"?:\pagefile.sys") => Ok("Controlada pelo Windows"), _ => Ok("Tamanho definido por você") },
            Aplicar = _ => Mudar.Valor(mem, "PagingFiles", new[] { @"?:\pagefile.sys" })
        };
        yield return DeRegistro("svchost", c, Nivel.Maximo, "Agrupar os serviços do Windows", "Junta os serviços em menos processos e economiza memória. Se um travar, derruba os vizinhos junto.", "Agrupados", "Um processo para cada serviço", true,
            new Valor(Controle, "SvcHostSplitThresholdInKB", (int)(P.RamBytes >> 10), 3670016));
        yield return new()
        {
            Id = "compressao", Categoria = c, Nivel = Nivel.Maximo, Reinicia = true, Nome = "Compressão de memória", Porque = "Com 32 GB ou mais, comprimir memória só gasta processador. Com menos que isso ela ajuda, e o app não mexe.",
            Verificar = () => P.Ram < 31 ? Na($"Com {P.Ram} GB ela ajuda; mantida") : Externo.Exigir(ps, "-NoProfile -Command \"(Get-MMAgent).MemoryCompression\"").Tem("True") ? Falta("Ligada") : Ok("Desligada"),
            Aplicar = _ => Mudar.Compressao(false)
        };
        yield return new()
        {
            Id = "ultimoacesso", Categoria = c, Nivel = Nivel.Pro, Reinicia = true, Nome = "Anotar a data de cada leitura de arquivo", Porque = "O Windows grava no disco toda vez que um arquivo é lido, só para guardar a data. Desligar evita essas gravações.",
            Verificar = () => Reg.Num(Arquivos, "NtfsDisableLastAccessUpdate") is { } v && (v & 1) != 0 ? Ok("Desligado") : Falta("Ligado"),
            Aplicar = _ => Mudar.Valor(Arquivos, "NtfsDisableLastAccessUpdate", int.MinValue + 1)   // 0x80000001: desligado pelo usuário
        };
        yield return DeRegistro("nomescurtos", c, Nivel.Pro, "Nomes de arquivo do tempo do MS-DOS", "Para cada arquivo novo o Windows ainda cria um segundo nome curto (PROGRA~1), o que pesa em pastas com milhares de arquivos.", "Não cria mais", "Cria nos discos que pedem", true,
            new Valor(Arquivos, "NtfsDisable8dot3NameCreation", 1, 2));
        yield return new()
        {
            Id = "hibernar", Categoria = c, Nivel = P.Portatil ? Nivel.Opcional : Nivel.Pro, Nome = "Hibernação", Porque = "Reserva vários GB do disco para guardar a memória. Num PC de mesa quase ninguém usa. \"Suspender\" continua funcionando.",
            Verificar = () =>
            {
                int? h = Reg.Num(Controle + @"\Power", "HibernateEnabled"); var f = new FileInfo(Ctx.Unidade + @":\hiberfil.sys");
                return h == 0 || h == null && !f.Exists ? Ok("Desligada") : Falta("Ligada, ocupando " + Texto.Tamanho(f.Exists ? f.Length : 0));
            },
            Aplicar = _ => Mudar.Hibernacao(false)
        };
    }

    // ==================== Inicialização ====================
    const string Intocavel = @"SecurityHealth|Vanguard|vgtray|Realtek|RtkAud|RtHD|Synaptics|SynTP|ETDCtrl|Elan|Waves|Maxx|Dolby|Defender|Kaspersky|Avast|AVG|Bitdefender|\bESET\b|egui|Norton|McAfee|Malwarebytes|Sophos|FACEIT";
    const string Dispensavel = @"^Steam$|EpicGames|EADM|EA ?Desktop|EALauncher|Battle\.net|GogGalaxy|GalaxyClient|Ubisoft|RiotClient|MicrosoftEdgeAutoLaunch|GoogleChromeAutoLaunch|Opera|Brave|Vivaldi|Spotify|iTunesHelper|CCleaner|CCXProcess|Creative Cloud|AdobeGCInvoker|AdobeAAM|SunJavaUpdate|uTorrent|BitTorrent|Cortana|XboxAppServices|GamingApp|PowerAutomateDesktop";

    static IEnumerable<Item> Partidas()
    {
        const string c = "Inicialização";
        foreach (var e in Partida.Listar())
        {
            bool facil = Bate(e.Nome, Dispensavel), fica = Bate($"{e.Nome} {e.Comando}", Intocavel);
            yield return new()
            {
                Id = $"inicio:{e.Chave}|{e.Valor}", Categoria = c, Nivel = facil ? Nivel.Auto : Nivel.Extremo, Nome = "Abre com o Windows: " + e.Nome,
                Porque = facil ? "Não precisa abrir sozinho: funciona normal quando você abrir." : "Se você não usa logo que liga o PC, marque para não abrir sozinho. O programa continua instalado.",
                Verificar = () => !e.Ligada ? Ok("Não abre sozinho") : fica ? Ok("Mantido: faz parte do som, do touchpad, da segurança ou do anticheat") : Falta("Abre toda vez que o PC liga"),
                // Mesmo formato que o Gerenciador de Tarefas grava: 03 + data.
                Aplicar = _ => Mudar.Valor(e.Chave, e.Valor, e.Loja ? 1 : new byte[] { 3, 0, 0, 0 }.Concat(BitConverter.GetBytes(DateTime.UtcNow.ToFileTimeUtc())).ToArray())
            };
        }
        yield return DeRegistro("faststartup", c, P.Portatil ? Nivel.Opcional : Nivel.Pro, "Inicialização rápida", "Com ela, \"Desligar\" não desliga de verdade e problemas de driver se acumulam. Sem ela, ligar leva alguns segundos a mais.", "Desligada", "Ligada", true, new Valor(Nucleo + @"\Power", "HiberbootEnabled", 0, 0));
        yield return DeRegistro("desligarrapido", c, Nivel.Pro, "Desligar sem demora", "Espera menos por programas e serviços que não respondem na hora de desligar. Programa com arquivo não salvo continua perguntando.", "Espera curta", "Espera longa", true,
            new Valor(Controle, "WaitToKillServiceTimeout", "2500", "5000"), new Valor(@"HKCU\Control Panel\Desktop", "WaitToKillAppTimeout", "5000", "20000"));
        yield return new()
        {
            Id = "ligado", Categoria = c, Nome = "Último reinício", Porque = "Reiniciar limpa a memória e conclui atualizações. \"Desligar\" nem sempre faz isso.",
            Verificar = () =>
            {
                int d = (int)(DateTime.Now - P.LigadoDesde).TotalDays; string t = d == 0 ? "Hoje" : "Há " + Texto.Conta(d, "dia", "dias");
                return P.Reinicio ? Avisa("O Windows está esperando um reinício para concluir atualizações", "Use Iniciar > Reiniciar.") : d >= 7 ? Avisa(t, "Use Iniciar > Reiniciar.") : Ok(t);
            }
        };
    }

    // ==================== Serviços e tarefas ====================
    // Serviço, início desejado (4 = desligado, 3 = só quando pedirem), o que é
    static readonly (string Nome, int Alvo, string Oque)[] Dispensaveis =
    {
        ("DiagTrack", 4, "telemetria"), ("dmwappushservice", 4, "telemetria"), ("MapsBroker", 4, "mapas offline"), ("RetailDemo", 4, "modo de loja"), ("RemoteRegistry", 4, "registro remoto"),
        ("WMPNetworkSvc", 4, "compartilhamento do Media Player"), ("Fax", 4, "fax"), ("WalletService", 4, "carteira"), ("TrkWks", 3, "rastreio de atalhos em rede"), ("InventorySvc", 3, "inventário de programas")
    };
    // Serviço, início desejado, o que se perde, quem usa fica com ele
    static readonly (string Nome, int Alvo, string Perde, string Usa)[] SoExtremo =
    {
        ("PcaSvc", 4, "assistente de programas antigos", ""), ("WerSvc", 4, "relatório de erros", ""), ("diagsvc", 4, "solução de problemas", ""), ("SSDPSRV", 4, "achar TVs na rede", ""), ("upnphost", 4, "achar TVs na rede", ""),
        ("FDResPub", 4, "aparecer na rede local", ""), ("fdPHost", 4, "achar PCs na rede local", ""), ("lfsvc", 4, "localização", ""), ("PhoneSvc", 4, "telefonia", ""), ("icssvc", 4, "roteador Wi-Fi do Windows", ""), ("SEMgrSvc", 4, "pagamento por aproximação", ""),
        ("WpcMonSvc", 4, "controle dos pais", ""), ("wisvc", 4, "Windows Insider", ""), ("DusmSvc", 4, "contagem de dados usados", ""), ("InventorySvc", 4, "inventário de programas", ""), ("TrkWks", 4, "rastreio de atalhos em rede", ""),
        ("OneSyncSvc", 4, "sincronia do Email e Calendário", ""), ("PimIndexMaintenanceSvc", 4, "busca de contatos", ""), ("UnistoreSvc", 4, "dados de contatos", ""), ("UserDataSvc", 4, "dados de contatos", ""), ("MessagingService", 4, "SMS", ""),
        ("LanmanServer", 4, "compartilhar pastas deste PC", "pastas"), ("stisvc", 3, "scanner", ""), ("WbioSrvc", 4, "digital e rosto", "biometria"), ("bthserv", 4, "Bluetooth", "bluetooth"), ("BTAGService", 4, "Bluetooth", "bluetooth"), ("BthAvctpSvc", 4, "Bluetooth", "bluetooth")
    };
    static bool Sobra(string nome, int alvo) => Servicos.Inicio(nome) is { } i && i < alvo && C.Atua(nome);
    static List<(string Nome, int Alvo, string Perde, string Usa)> SobramExtremo()
    {
        var usa = new Dictionary<string, Func<bool>>
        {
            [""] = () => false, ["pastas"] = () => Reg.Nomes(Servicos_ + @"\LanmanServer\Shares").Length > 0,
            ["biometria"] = () => Dispositivos.Listar("{53d29ef7-377c-4d14-864b-eb3a85769359}").Count > 0, ["bluetooth"] = () => Dispositivos.Listar("{e0cbf06c-cd8b-4647-bb8a-263b43f0f974}").Count > 0
        };
        return SoExtremo.Where(s => Sobra(s.Nome, s.Alvo) && !usa[s.Usa]()).ToList();
    }
    const string App = @"\Microsoft\Windows\Application Experience\", Mw = @"\Microsoft\Windows\";
    static readonly (string, string)[] TarefasDispensaveis =
    {
        (App, "Microsoft Compatibility Appraiser*"), (App, "ProgramDataUpdater"), (App, "MareBackup"), (App, "PcaPatchDbTask"), (Mw + @"Autochk\", "Proxy"), (Mw + @"Customer Experience Improvement Program\", "*"), (Mw + @"DiskDiagnostic\", "Microsoft-Windows-DiskDiagnosticDataCollector"),
        (Mw + @"Feedback\Siuf\", "*"), (Mw + @"Windows Error Reporting\", "QueueReporting"), (Mw + @"Maps\", "*"), (Mw + @"Device Information\", "*"), (Mw + @"PI\", "Sqm-Tasks"), (Mw + @"Power Efficiency Diagnostics\", "AnalyzeSystem"), (Mw + @"NetTrace\", "GatherNetworkInfo"),
        (Mw + @"Shell\", "FamilySafety*"), (Mw + @"Flighting\FeatureConfig\", "UsageData*"), (Mw + @"Location\", "*"), (@"\Microsoft\Office\", "OfficeTelemetry*"), (@"\", "NvTmRep*"), (@"\", "NvTmMon*"), (@"\", "StartAUEP*"), (@"\", "AUEP*")
    };
    static List<(string Pasta, string Nome, bool Ligada)> TarefasLigadas() => Tarefas.Listar(TarefasDispensaveis).Where(t => t.Ligada).ToList();

    const string ServicoFica = @"NVDisplay|NvContainer|AMD External|AMDRyzen|amdfendr|Intel|igfx|igcc|Realtek|RtkAudio|Synaptics|SynTP|ETD|Elan|Dolby|Waves|DTS|Bluetooth|Fingerprint|Goodix|vgc|vgk|Vanguard|FACEIT|EasyAntiCheat|BEService|BattlEye|Defender|Kaspersky|Avast|AVG|Bitdefender|\bESET\b|ekrn|Norton|McAfee|Malwarebytes|MBAM|Sophos|CrowdStrike|Sentinel|VPN|WireGuard|Tailscale|ZeroTier|docker|Hyper-V|VMware|VBox|SQL|postgres|Backup|Veeam|Acronis|Citrix|Topaz|Warsaw|GAS Tecnologia";
    const string ServicoVilao = @"Nahimic|Killer|RzKLService|Razer Game Scanner|GameManagerService|AdobeARM|AGSService|AGMService|AdobeUpdate|gupdate|GoogleUpdater|edgeupdate|MozillaMaintenance|Bonjour|Apple Mobile Device|iPod|AsusUpdateCheck|WebAdvisor|Wondershare|IObit|AdvancedSystemCare|Driver Booster|CCleaner|CyberLink|HPAppHelperCap|HPDiagsCap|HpTouchpointAnalytics|DellTechHub|SupportAssist|DDVDataCollector|Overwolf Updater|Wallpaper Engine";

    // Serviços que programas instalados deixam ligados desde o boot.
    static IEnumerable<Item> DeTerceiros()
    {
        foreach (var s in C.Serv.Values.Where(s => Servicos.Inicio(s.Nome) == 2).OrderBy(s => s.Titulo))
        {
            string exe = Environment.ExpandEnvironmentVariables(Reg.Ler($@"{Servicos_}\{s.Nome}", "ImagePath") as string ?? "");
            var m = Regex.Match(exe, "^\\s*\"([^\"]+)\"|^\\s*(.+?\\.exe)", RegexOptions.IgnoreCase); if (!m.Success) continue;
            exe = m.Groups[m.Groups[1].Success ? 1 : 2].Value;
            string empresa = ""; try { empresa = FileVersionInfo.GetVersionInfo(exe).CompanyName ?? ""; } catch (Exception e) when (e is IOException or ArgumentException or NotSupportedException) { }
            string texto = $"{s.Nome} {s.Titulo} {empresa} {exe}"; bool vilao = Bate(texto, ServicoVilao);
            if (!vilao && (exe.StartsWith(Ctx.Win + "\\", StringComparison.OrdinalIgnoreCase) || empresa.StartsWith("Microsoft") || Bate(texto, ServicoFica))) continue;
            yield return new()
            {
                Id = "servico:" + s.Nome, Categoria = "Serviços e tarefas", Nivel = vilao ? Nivel.Pro : Nivel.Opcional, Reinicia = true, Nome = "Serviço sempre ligado: " + s.Titulo,
                Porque = vilao ? "Conhecido por pesar sem necessidade. Passa a ligar só quando algum programa pedir." : "De um programa que você instalou. Se não usa sempre, marque para ligar só quando ele pedir.",
                Verificar = () => Servicos.Inicio(s.Nome) == 2 ? Falta("Liga junto com o PC. Fabricante: " + (empresa == "" ? "não informado" : empresa)) : Ok("Liga só quando precisa"),
                Aplicar = _ => Mudar.Servico(s.Nome, 3)
            };
        }
    }

    static IEnumerable<Item> ServicosETarefas()
    {
        const string c = "Serviços e tarefas", rastros = Controle + @"\WMI\Autologger", semDefender = "O Defender não é o antivírus em uso";
        yield return new()
        {
            Id = "servinuteis", Categoria = c, Nivel = Nivel.Pro, Reinicia = true, Nome = "Serviços do Windows que quase ninguém usa", Porque = "Telemetria, mapas offline, fax, modo de loja. Só entram os que rodam mesmo neste PC e não fazem falta para jogos, rede, som ou atualização.",
            Verificar = () => { var l = Dispensaveis.Where(s => Sobra(s.Nome, s.Alvo)).Select(s => $"{s.Oque} ({s.Nome})").ToList(); return l.Count > 0 ? Falta("Para desligar: " + l.Juntar()) : Ok("Nenhum rodando"); },
            Aplicar = _ => Mudar.VariosServicos(Dispensaveis.Where(s => Sobra(s.Nome, s.Alvo)).Select(s => (s.Nome, s.Alvo)).ToList())
        };
        yield return new()
        {
            Id = "servextremo", Categoria = c, Nivel = Nivel.Extremo, Reinicia = true, Nome = "Serviços de recursos que um PC de jogos não usa", Porque = "Deixa só rede, som, vídeo, segurança, atualização e jogos. Bluetooth, digital e compartilhamento só saem se este PC não os tiver.",
            Verificar = () => { var l = SobramExtremo(); return l.Count > 0 ? Falta($"{Texto.Conta(l.Count, "serviço", "serviços")} rodando à toa. Você perde: {l.Select(s => s.Perde).Distinct().Juntar()}") : Ok("Nenhum rodando"); },
            Aplicar = _ => Mudar.VariosServicos(SobramExtremo().Select(s => (s.Nome, s.Alvo)).ToList())
        };
        foreach (var i in DeTerceiros()) yield return i;
        yield return new()
        {
            Id = "tarefas", Categoria = c, Nivel = Nivel.Pro, Nome = "Tarefas agendadas de telemetria", Porque = "Coletas de uso do Windows, da AMD, da NVIDIA e do Office que acordam disco e processador em horas aleatórias. O \"Compatibility Appraiser\" é o mais pesado.",
            Verificar = () => { var t = TarefasLigadas(); return t.Count > 0 ? Falta($"{Texto.Conta(t.Count, "ativa", "ativas")}: {t.Select(x => x.Nome).Juntar()}") : Ok("Nenhuma ativa"); },
            Aplicar = _ =>
            {
                var erros = new List<string>();
                foreach (var t in TarefasLigadas()) try { Mudar.Tarefa(t.Pasta, t.Nome, false); } catch (Exception e) when (e is UnauthorizedAccessException or COMException) { erros.Add(t.Nome); }
                if (erros.Count > 0) throw new Falha("O Windows não deixou desligar: " + erros.Juntar());
            }
        };
        // Gravadores de diagnóstico que ligam junto com o Windows. O que mede o tempo para ligar (WdiContextLog) fica.
        var logs = new[] { "AutoLogger-Diagtrack-Listener", "Diagtrack-Listener", "SQMLogger", "CloudExperienceHostOobe", "LwtNetLog", "WiFiSession" }.Where(n => Reg.Ler($@"{rastros}\{n}", "Start") != null).ToArray();
        if (logs.Length > 0)
            yield return DeRegistro("rastros", c, Nivel.Extremo, "Gravadores de diagnóstico", "Registram rede e uso o tempo todo para relatórios que ninguém lê. O registro de erros do Windows continua.", "Desligados", "Ligados: " + logs.Juntar(), true, logs.Select(n => new Valor($@"{rastros}\{n}", "Start", 0, 0)).ToArray());
        yield return new()
        {
            Id = "defenderleve", Categoria = c, Nivel = Nivel.Pro, Nome = "Verificações do antivírus mais leves", Porque = "A proteção continua ligada. Só as verificações agendadas passam a usar no máximo 20% do processador, em prioridade baixa.",
            Verificar = () =>
            {
                if (!C.DefenderLigado || C.DefenderOpcoes is not { } p) return Na(semDefender);
                long n = p.Num("ScanAvgCPULoadFactor"); bool baixa = p["EnableLowCpuPriority"] is true; string t = n == 0 ? "Sem limite de processador" : $"Até {n}% do processador";   // 0 = sem limite
                return n is > 0 and <= 20 && baixa ? Ok(t) : Falta(t + (baixa ? "" : ", em prioridade normal"));
            },
            Aplicar = _ =>
            {
                var p = C.DefenderOpcoes; long n = p.Num("ScanAvgCPULoadFactor");
                if (n is 0 or > 20) Mudar.Defender("ScanAvgCPULoadFactor", (int)n, 20);
                if (p["EnableLowCpuPriority"] is not true) Mudar.Defender("EnableLowCpuPriority", false, true);
            }
        };
        yield return new()
        {
            Id = "defenderjogos", Categoria = c, Nivel = Nivel.Extremo, Nome = "Antivírus fora das pastas de jogos", Porque = "O Defender confere cada arquivo que o jogo abre, o que atrasa carregamentos e causa engasgos. Ele continua ligado no resto do PC. Em troca, um vírus dentro dessas pastas passaria batido: não ponha mods ou cheats de origem duvidosa nelas.",
            Verificar = () =>
            {
                if (!C.DefenderLigado) return Na(semDefender);
                if (C.Jogos.Count == 0) return Na("Nenhuma pasta da Steam, da Epic ou da Riot encontrada");
                var f = Vigiadas(); return f.Count > 0 ? Falta("Conferindo: " + f.Juntar()) : Ok("Já fora");
            },
            Aplicar = _ => { foreach (string p in Vigiadas()) Mudar.Excluir(p); }
        };
        yield return DeRegistro("segundoplano", c, Nivel.Maximo, "Apps da Loja em segundo plano", "Nenhum app da Loja roda sem estar aberto. WhatsApp, Mail e parecidos deixam de avisar quando fechados.", "Bloqueados", "Permitidos", true, new Valor(Politicas + @"\AppPrivacy", "LetAppsRunInBackground", 2, 0));
        yield return DeRegistro("edgefundo", c, Nivel.Pro, "Edge rodando sem estar aberto", "O Edge fica na memória para abrir mais rápido. Se não é o seu navegador, é memória perdida. (O Edge passa a mostrar \"gerenciado pela organização\".)", "Bloqueado", "Permitido", false,
            new Valor(@"HKLM\SOFTWARE\Policies\Microsoft\Edge", "StartupBoostEnabled", 0, 1), new Valor(@"HKLM\SOFTWARE\Policies\Microsoft\Edge", "BackgroundModeEnabled", 0, 1));
        if (Reg.Existe($@"HKLM\{Cv}\App Paths\chrome.exe") || Reg.Existe($@"HKCU\{Cv}\App Paths\chrome.exe"))
            yield return DeRegistro("chromefundo", c, Nivel.Extremo, "Chrome rodando depois de fechado", "O Chrome continua na memória depois que você fecha a janela. (Ele passa a mostrar \"gerenciado pela sua organização\".)", "Bloqueado", "Permitido", false, new Valor(@"HKLM\SOFTWARE\Policies\Google\Chrome", "BackgroundModeEnabled", 0, 1));
        yield return new()
        {
            Id = "indexacao", Categoria = c, Nivel = Nivel.Maximo, Reinicia = true, Nome = "Indexação de arquivos", Porque = "Lê seus arquivos em segundo plano para a busca ser rápida. Desligada, a busca no Iniciar e nas pastas fica bem mais lenta.",
            Verificar = () => Servicos.Inicio("WSearch") switch { null => Na("Não instalada"), 4 => Ok("Desligada"), _ => Falta("Ligada") }, Aplicar = _ => Mudar.Servico("WSearch", 4)
        };
        yield return new()
        {
            Id = "impressora", Categoria = c, Nivel = Nivel.Maximo, Reinicia = true, Nome = "Serviço de impressão", Porque = "Sem impressora, não faz falta. Desligado, \"Imprimir em PDF\" também para.",
            Verificar = () =>
            {
                if (Servicos.Inicio("Spooler") is null or 4) return Ok("Desligado");
                const string k = Controle + @"\Print\Printers"; string minha = Reg.Chaves(k).FirstOrDefault(n => !Bate($"{n} {Reg.Texto($@"{k}\{n}", "Printer Driver")}", "PDF|XPS|OneNote|Fax|Remote Desktop")) ?? Reg.Chaves(@"HKCU\Printers\Connections").FirstOrDefault()?.Trim(',');
                return minha != null ? Na("Você tem impressora: " + minha) : Falta("Ligado, sem nenhuma impressora");
            },
            Aplicar = _ => Mudar.Servico("Spooler", 4)
        };
        // Quem já está em 0 (só em edições Enterprise) fica em 0.
        yield return DeRegistro("telemetria", c, Nivel.Pro, "Coleta de dados de uso", "Deixa só o mínimo que o Windows exige e para de guardar histórico de atividades e de pedir opinião. (As Configurações passam a mostrar \"gerenciado pela organização\".)", "No mínimo", "Acima do mínimo", true,
            new Valor(Politicas + @"\DataCollection", "AllowTelemetry", Reg.Num(Politicas + @"\DataCollection", "AllowTelemetry") == 0 ? 0 : 1, 3), new Valor(Politicas + @"\System", "EnableActivityFeed", 0, 1), new Valor(Politicas + @"\System", "PublishUserActivities", 0, 1),
            new Valor(@"HKCU\Software\Microsoft\Siuf\Rules", "NumberOfSIUFInPeriod", 0, 1), new Valor($@"HKCU\{Cv}\Privacy", "TailoredExperiencesWithDiagnosticDataEnabled", 0, 1));
        yield return DeRegistro("recall", c, Nivel.Pro, "Recall e análise de tela por IA", "Em PCs Copilot+, o Windows fotografa a tela e analisa as imagens. Nos outros isto não muda nada.", "Bloqueados", "Permitidos", true,
            new Valor(Politicas + @"\WindowsAI", "DisableAIDataAnalysis", 1, 0), new Valor(Politicas + @"\WindowsAI", "AllowRecallEnablement", 0, 1));
        yield return DeRegistro("extras", c, Nivel.Extremo, "Copilot e sincronização com a nuvem", "Tira o Copilot da barra e para de enviar preferências e área de transferência para a nuvem.", "Desligados", "Ligados", true,
            new Valor(@"HKCU\Software\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", 1, 0), new Valor(Politicas + @"\SettingSync", "DisableSettingSync", 2, 0), new Valor(Politicas + @"\SettingSync", "DisableSettingSyncUserOverride", 1, 0), new Valor(Politicas + @"\System", "AllowCrossDeviceClipboard", 0, 1));
    }
    static List<string> Vigiadas() { var tem = C.DefenderOpcoes?["ExclusionPath"] as string[] ?? new string[0]; return C.Jogos.Where(p => !tem.Contains(p, StringComparer.OrdinalIgnoreCase)).ToList(); }

    // ==================== Propaganda e rede ====================
    static readonly string[] EconomiaPlaca = { "*EEE", "EEELinkAdvertisement", "AdvancedEEE", "EnableGreenEthernet", "GreenEthernet", "GigaLite", "PowerSavingMode", "EnablePowerManagement", "ULPMode", "ReduceSpeedOnPowerDown", "AutoPowerSaveModeEnabled", "EnableConnectedPowerGating", "EnableDynamicPowerGating", "EnableSavePowerNow", "*SelectiveSuspend" };
    static readonly string[] AtrasoPlaca = { "*InterruptModeration", "*FlowControl" };
    static Item DaPlaca(string id, Nivel nivel, string nome, string porque, string ruim, string bom, string[] chaves) => new()
    {
        Id = id, Categoria = "Propaganda e rede", Nivel = P.Portatil ? Nivel.Opcional : nivel, Reinicia = true, Nome = nome, Porque = porque,
        Verificar = () => { var e = Rede.Ligados(chaves); return e.Count > 0 ? Falta($"{ruim}: {e.Select(x => x.Nome).Distinct().Juntar()}") : Ok(bom + ", ou sem rede por cabo"); },
        Aplicar = _ => { foreach (var e in Rede.Ligados(chaves)) Mudar.Placa(e.Placa, e.Chave, e.Valor, "0"); }
    };

    static IEnumerable<Item> Rede_()
    {
        const string c = "Propaganda e rede", cdm = $@"HKCU\{Cv}\ContentDeliveryManager", entrega = $@"HKU\S-1-5-20\{Cv}\DeliveryOptimization\Settings";
        yield return DeRegistro("appsprop", c, Nivel.Auto, "Apps e sugestões instalados sem pedir", "O Windows pode baixar apps patrocinados e mostrar anúncios no Iniciar, nas Configurações e na tela de bloqueio.", "Bloqueados", "Permitidos", false,
            new[] { "SilentInstalledAppsEnabled", "SystemPaneSuggestionsEnabled", "SoftLandingEnabled", "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled", "SubscribedContent-338393Enabled", "SubscribedContent-353694Enabled", "SubscribedContent-353696Enabled" }
                .Select(n => new Valor(cdm, n, 0, 1)).Concat(new[] { new Valor(Avancado, "Start_IrisRecommendations", 0, 1), new Valor($@"HKCU\{Cv}\AdvertisingInfo", "Enabled", 0, 1) }).ToArray());
        yield return DeRegistro("distracoes", c, Nivel.Pro, "Destaques na busca e avisos de conta no Iniciar", "Tira as figuras e notícias da busca, que ele baixa da internet toda vez, e os avisos para assinar serviços da Microsoft.", "Desligados", "Ligados", false,
            new Valor($@"HKCU\{Cv}\SearchSettings", "IsDynamicSearchBoxEnabled", 0, 1), new Valor(Avancado, "Start_AccountNotifications", 0, 1));
        yield return DeRegistro("bing", c, Nivel.Pro, "Pesquisa da web no menu Iniciar", "Sem ela a busca mostra só o que está no seu PC, mais direto. Você perde os resultados do Bing no Iniciar.", "Desligada", "Ligada", true, new Valor(@"HKCU\Software\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions", 1, 0));
        yield return new()
        {
            Id = "entrega", Categoria = c, Nivel = Nivel.Auto, Nome = "Sua internet enviando atualizações para estranhos", Porque = "O Windows pode usar seu upload para mandar atualizações a outros PCs da internet, o que sobe o ping.",
            Verificar = () => Reg.Num(entrega, "DownloadMode") == 3 ? Falta("Ligado: fica só na rede da sua casa") : Ok("Não envia para a internet"), Aplicar = _ => Mudar.Valor(entrega, "DownloadMode", 1)
        };
        yield return new()
        {
            Id = "tcp", Categoria = c, Nivel = Nivel.Auto, Nome = "Ajuste automático da rede", Porque = "Desligar o ajuste automático é uma \"dica\" antiga que limita a velocidade de download.",
            Verificar = () => AjusteTcp() switch { null => Na("Não informado"), "Normal" => Ok("Normal"), var a => Falta("Limitado: " + a) }, Aplicar = _ => Mudar.Tcp(AjusteTcp(), "Normal")
        };
        yield return DeRegistro("limiterede", c, Nivel.Pro, "Limite de rede durante som e vídeo", "O Windows segura o processamento da rede quando algo toca som. Pesa em redes de 1 Gb ou mais, com live ou Discord abertos.", "Sem limite", "Com limite", true,
            new Valor(@"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "NetworkThrottlingIndex", -1, 10));
        yield return DaPlaca("placarede", Nivel.Pro, "Economia de energia da placa de rede", "A placa cochila entre os pacotes e isso causa picos de ping. Não aumenta a velocidade de download.", "Ligada", "Desligada", EconomiaPlaca);
        yield return DaPlaca("latenciarede", Nivel.Extremo, "Placa de rede sem juntar pacotes", "Para poupar processador, a placa segura os pacotes e avisa o Windows de vez em quando. Avisar na hora tira uma fração de milissegundo e deixa o ping mais constante. Em downloads muito rápidos usa um pouco mais de processador.", "Segurando", "Avisa na hora", AtrasoPlaca);
        var faces = C.Rede.Where(r => r.Ativa && r.Roteador != null).ToList();
        if (faces.Count > 0)
            yield return DeRegistro("nagle", c, Nivel.Maximo, "Envio imediato de pacotes TCP", "Ajuda jogos que usam TCP (alguns MMOs). CS2 e LoL usam UDP e não mudam.", "Imediato", "Espera juntar pacotes", true, faces.SelectMany(f => new[] { new Valor(f.Interface, "TcpAckFrequency", 1, 2), new Valor(f.Interface, "TCPNoDelay", 1, 0) }).ToArray());
        yield return new()
        {
            Id = "cabo", Categoria = c, Nome = "Velocidade da conexão", Porque = "Um cabo ruim derruba uma rede de 1 Gb para 100 Mb sem avisar.",
            Verificar = () =>
            {
                var a = C.Rede.Where(r => r.Ativa).ToList(); if (a.Count == 0) return Na("Nenhuma placa de rede ativa");
                string t = a.Select(r => $"{r.Nome}: {(r.Velocidade >= 1e9 ? (r.Velocidade / 1e9).ToString("0.#", Texto.Br) + " Gb/s" : r.Velocidade / 1000000 + " Mb/s")}").Juntar("; ");
                return a.Any(r => r.Cabo && r.Velocidade <= 100000000 && Bate(r.Descricao, @"Gb|Gigabit|2\.5G|I2\d\d")) ? Avisa(t, "A placa aceita 1 Gb ou mais, mas conectou a 100 Mb. Troque o cabo (Cat5e ou melhor) ou teste outra porta do roteador.") : Ok(t);
            }
        };
        yield return new() { Id = "roteador", Categoria = c, Nome = "Estabilidade até o roteador", Porque = "Perda ou variação já dentro de casa vira lag em qualquer jogo, e nenhum ajuste do Windows resolve.", Verificar = VerRoteador };
        yield return new() { Id = "dns", Categoria = c, Nome = "Velocidade do DNS", Porque = "DNS lento atrasa a abertura de sites. Não muda o ping dentro do jogo.", Verificar = VerDns };
    }
    static string AjusteTcp() => Wmi.Tentar(Wmi.Net, "SELECT AutoTuningLevelLocal FROM MSFT_NetTCPSetting WHERE SettingName='Internet'").Select(t => new[] { "Disabled", "HighlyRestricted", "Restricted", "Normal", "Experimental" }.ElementAtOrDefault((int)t.Num("AutoTuningLevelLocal"))).FirstOrDefault();
    static Resposta VerRoteador()
    {
        string g = C.Rede.FirstOrDefault(r => r.Ativa && r.Roteador != null)?.Roteador; if (g == null) return Na("Sem conexão");
        using var p = new Ping(); var t = new List<long>(); int perda = 0;
        for (int n = 0; n < 30; n++)
        {
            try { var r = p.Send(g, 500); if (r.Status == IPStatus.Success) t.Add(r.RoundtripTime); else perda++; } catch (PingException) { perda++; }
            if (n == 2 && t.Count == 0) return Na("O roteador não responde a ping");
            Thread.Sleep(30);
        }
        string x = $"Média {t.Average().ToString("0.#", Texto.Br)} ms, pior {t.Max()} ms, {perda} de 30 perdidos";
        return perda > 0 || t.Average() > 10 || t.Max() > 40 ? Avisa(x, "Se está no Wi-Fi, use cabo ou a rede de 5/6 GHz perto do roteador. Se já é cabo, troque o cabo ou a porta.") : Ok(x);
    }
    static Resposta VerDns()
    {
        string meu = C.Rede.Where(r => r.Ativa).SelectMany(r => r.Dns).FirstOrDefault(); if (meu == null) return Na("Não identificado");
        double Tempo(string s) => new[] { "www.microsoft.com", "www.google.com", "store.steampowered.com", "www.youtube.com" }.Select(d => Rede.TempoDns(s, d)).OrderBy(x => x).ElementAt(1);
        var outros = new[] { ("Cloudflare", "1.1.1.1"), ("Google", "8.8.8.8"), ("Quad9", "9.9.9.9") }.Where(o => o.Item2 != meu).Select(o => (o.Item1, o.Item2, T: Task.Run(() => Tempo(o.Item2)))).ToList();
        double eu = Tempo(meu); var (nome, ip, tempo) = outros.OrderBy(o => o.T.Result).First();
        string t = $"O seu ({meu}) responde em {eu:0} ms; o melhor testado, {nome} ({ip}), em {tempo.Result:0} ms";
        return eu - tempo.Result >= 15 && tempo.Result < 500 ? Avisa(t, "Troque em Configurações > Rede e Internet > sua conexão > Atribuição do servidor DNS.", "ms-settings:network") : Ok(t);
    }

    // ==================== Interface ====================
    static IEnumerable<Item> Interface_()
    {
        const string c = "Interface", ac = @"HKCU\Control Panel\Accessibility\";
        yield return DeRegistro("interface", c, Nivel.Pro, "Menus, pastas e programas de início sem espera", "Tira a espera proposital dos menus e da abertura dos programas ao ligar, e a análise do conteúdo de cada pasta, que faz pastas grandes demorarem.", "Sem espera", "Com espera", true,
            new Valor(@"HKCU\Control Panel\Desktop", "MenuShowDelay", "50", "400"), new Valor($@"HKCU\{Cv}\Explorer\Serialize", "StartupDelayInMSec", 0, -1), new Valor(@"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\Bags\AllFolders\Shell", "FolderType", "NotSpecified", ""));
        Valor[] teclas = { new(ac + "StickyKeys", "Flags", "506", "510"), new(ac + "ToggleKeys", "Flags", "58", "62"), new(ac + "Keyboard Response", "Flags", "122", "126") };
        yield return new()
        {
            Id = "aderencia", Categoria = c, Nivel = Nivel.Pro, Reinicia = true, Nome = "Atalhos das teclas de aderência", Porque = "Apertar Shift 5 vezes no meio do jogo abre uma janela e tira você da partida.", Valores = teclas,
            Verificar = () =>
            {
                var f = teclas.Select(v => int.TryParse((Reg.Ler(v.Chave, v.Nome) ?? v.SemNada).ToString(), out int n) ? n : 0).ToList();   // bit 1 = recurso em uso; bit 4 = atalho do teclado
                return f.Any(n => (n & 1) != 0) ? Na("Você usa um desses recursos; deixei quieto") : f.Any(n => (n & 4) != 0) ? Falta("Ligados") : Ok("Desligados");
            },
            Aplicar = _ => Gravar(teclas)
        };
        yield return DeRegistro("teclado", c, Nivel.Opcional, "Repetição do teclado no máximo", "A tecla segurada começa a repetir antes e mais rápido. É gosto pessoal; não muda o atraso do teclado.", "No máximo", "Mais lenta", true, new Valor(@"HKCU\Control Panel\Keyboard", "KeyboardDelay", "0", "1"), new Valor(@"HKCU\Control Panel\Keyboard", "KeyboardSpeed", "31", "31"));
        yield return DeRegistro("barra", c, Nivel.Opcional, "Barra de tarefas enxuta", "Tira os botões de Pesquisa e Visão de Tarefas. A busca continua ao abrir o Iniciar e digitar.", "Enxuta", "Com botões extras", false, new Valor($@"HKCU\{Cv}\Search", "SearchboxTaskbarMode", 0, 2), new Valor(Avancado, "ShowTaskViewButton", 0, 1));
        yield return DeRegistro("volumecall", c, Nivel.Opcional, "Windows abaixando o jogo durante chamadas", "Quando alguém fala numa chamada, o Windows pode baixar o volume do resto em 80%. É gosto pessoal.", "Não mexe no volume", "Abaixa os outros sons", false, new Valor(@"HKCU\Software\Microsoft\Multimedia\Audio", "UserDuckingPreference", 3, 1));
    }

    // ==================== Apps de fábrica ====================
    static readonly (string Pacote, string Nome, Nivel Nivel)[] DeFabrica =
    {
        // O Windows 11 protege a política que desliga os Widgets; remover o app é o caminho suportado.
        ("^MicrosoftWindows.Client.WebExperience$", "Widgets (notícias e clima na barra de tarefas)", Nivel.Pro), ("^Microsoft.BingNews$", "Notícias", Nivel.Pro), ("^Microsoft.GetHelp$", "Obter Ajuda", Nivel.Pro), ("^Microsoft.Getstarted$", "Dicas", Nivel.Pro),
        ("^Microsoft.WindowsFeedbackHub$", "Hub de Comentários", Nivel.Pro), ("^Microsoft.WindowsMaps$", "Mapas", Nivel.Pro), ("^Microsoft.People$", "Pessoas", Nivel.Pro), ("^Microsoft.MixedReality.Portal$", "Realidade Misturada", Nivel.Pro),
        ("^Microsoft.Microsoft3DViewer$", "Visualizador 3D", Nivel.Pro), ("^Microsoft.SkypeApp$", "Skype", Nivel.Pro), ("^Microsoft.PowerAutomateDesktop$", "Power Automate", Nivel.Pro), ("^Microsoft.Windows.DevHome$", "Dev Home", Nivel.Pro),
        ("^Microsoft.MicrosoftOfficeHub$", "Propaganda do Microsoft 365", Nivel.Pro), ("^Microsoft.549981C3F5F10$", "Cortana", Nivel.Pro), ("LinkedIn", "LinkedIn", Nivel.Pro), ("^king.com", "Candy Crush e afins", Nivel.Pro), ("Facebook", "Facebook", Nivel.Pro),
        ("TikTok", "TikTok", Nivel.Pro), ("Disney", "Disney+", Nivel.Pro), ("^Microsoft.Todos$", "To Do", Nivel.Extremo), ("^Microsoft.MicrosoftSolitaireCollection$", "Paciência", Nivel.Extremo), ("^Microsoft.BingWeather$", "Clima", Nivel.Extremo),
        ("^Microsoft.Copilot$", "Copilot", Nivel.Extremo), ("^MicrosoftCorporationII.QuickAssist$", "Assistência Rápida", Nivel.Extremo), ("^Clipchamp.Clipchamp$", "Clipchamp", Nivel.Opcional), ("^Microsoft.OutlookForWindows$", "Outlook (novo)", Nivel.Opcional),
        ("^MSTeams$", "Teams", Nivel.Opcional), ("^Microsoft.YourPhone$", "Vincular ao Celular", Nivel.Opcional), ("Instagram", "Instagram", Nivel.Opcional), ("AmazonPrimeVideo", "Prime Video", Nivel.Opcional)
    };
    const string Pesados = "Advanced SystemCare|IObit|Driver Booster|DriverPack|Driver Easy|DriverMax|WebAdvisor|Wise Care|Glary|Auslogics|PC Accelerate|Baidu|Hao123|360 Total|Segurazo|Restoro|Reimage|MyCleanPC|Avast Cleanup|AVG TuneUp|CCleaner|Ask Toolbar|Norton Utilities|Razer Cortex|Wondershare Helper";

    static IEnumerable<Item> Apps()
    {
        const string c = "Apps de fábrica";
        if (P.MesmoUsuario)
        {
            foreach (var a in DeFabrica.Where(a => C.Apps.Any(p => Bate(p.Nome, a.Pacote))))
                yield return new()
                {
                    Id = "app:" + a.Pacote.Trim('^', '$'), Categoria = c, Nivel = a.Nivel, Definitivo = true, Nome = "Remover: " + a.Nome, Porque = "Libera espaço e evita atualizações e processos de fundo. O Desfazer não traz de volta; para isso, instale pela Microsoft Store.",
                    Verificar = () => C.Apps.Any(p => Bate(p.Nome, a.Pacote)) ? Falta("Instalado") : Ok("Removido"),
                    Aplicar = _ => { foreach (var p in C.Apps.Where(p => Bate(p.Nome, a.Pacote))) Loja.Remover(p.Completo); }
                };
        }
        yield return new()
        {
            Id = "programas", Categoria = c, Nome = "Programas que costumam pesar", Porque = "Outros \"otimizadores\", instaladores de driver e barras de navegador brigam com o Windows e deixam processos abertos.",
            Verificar = () =>
            {
                var l = new[] { $@"HKLM\{Cv}", @"HKLM\Software\WOW6432Node\Microsoft\Windows\CurrentVersion", $@"HKCU\{Cv}" }.Select(k => k + @"\Uninstall").SelectMany(k => Reg.Chaves(k).Select(n => Reg.Texto($@"{k}\{n}", "DisplayName"))).Where(n => Bate(n, Pesados)).Distinct().ToList();
                return l.Count > 0 ? Avisa(l.Juntar(), "Desinstale os que você não faz questão de manter.", "ms-settings:appsfeatures") : Ok("Nenhum encontrado");
            }
        };
    }

    // ==================== Limpeza ====================
    static Item Limpar(string id, string nome, string porque, int dias, string servico, params string[] pastas) => new()
    {
        Id = id, Categoria = "Limpeza", Nivel = Nivel.Auto, Definitivo = true, Nome = nome, Porque = porque,
        Verificar = () =>
        {
            if (servico != null && P.Reinicio) return Na("Há atualização esperando reinício; deixei quieto.");
            long t = pastas.Sum(p => Limpador.Andar(p, dias, false)); return t < 50 << 20 ? Ok("Nada relevante para limpar") : Falta(Texto.Tamanho(t) + " para liberar");
        },
        Aplicar = i =>
        {
            bool parou = servico != null && Servicos.Parar(servico); if (parou) Servicos.Esperar(servico, 1, 30);
            try { i.Nota = "Liberou " + Texto.Tamanho(pastas.Sum(p => Limpador.Andar(p, dias, true))) + "."; } finally { if (parou) Servicos.Iniciar(servico); }
        }
    };
    static IEnumerable<DriveInfo> Discos() => DriveInfo.GetDrives().Where(d => d.DriveType == DriveType.Fixed && d.IsReady);

    static IEnumerable<Item> Limpeza()
    {
        const string c = "Limpeza"; string local = P.Perfil + @"\AppData\Local", w = Ctx.Win, wer = Ctx.ProgramData + @"\Microsoft\Windows\WER";
        yield return Limpar("temp", "Arquivos temporários seus", "Sobras de programas com mais de 2 dias.", 2, null, local + @"\Temp");
        yield return Limpar("tempwin", "Arquivos temporários do Windows", "Sobras de instalações com mais de 2 dias.", 2, null, w + @"\Temp");
        yield return Limpar("erros", "Relatórios de erro antigos", "Relatórios com mais de 30 dias.", 30, null, wer + @"\ReportArchive", wer + @"\ReportQueue", local + @"\Microsoft\Windows\WER", local + @"\CrashDumps", w + @"\LiveKernelReports");
        yield return Limpar("wucache", "Instaladores antigos do Windows Update", "Atualizações já instaladas, com mais de 30 dias.", 30, "wuauserv", w + @"\SoftwareDistribution\Download");
        yield return Limpar("driversvelhos", "Instaladores antigos do driver de vídeo", "Os instaladores da AMD e da NVIDIA se descompactam no disco e ficam lá, com 1 GB ou mais cada um. O driver instalado não usa essas pastas.", 30, null, Ctx.Unidade + @":\AMD", Ctx.Unidade + @":\NVIDIA");
        yield return new()
        {
            Id = "lixeira", Categoria = c, Nivel = Nivel.Opcional, Definitivo = true, Nome = "Esvaziar a Lixeira", Porque = "Não dá para desfazer, então só acontece se você marcar.",
            Verificar = () =>
            {
                if (!P.MesmoUsuario) return Na("Esvazie pela sua conta");
                long t = Discos().Sum(d => Limpador.Andar($@"{d.Name}$Recycle.Bin\{Reg.Sid}", 0, false)); return t < 10 << 20 ? Ok("Vazia ou quase") : Falta(Texto.Tamanho(t));
            },
            Aplicar = _ => Sistema.EsvaziarLixeira()
        };
        yield return new()
        {
            Id = "windowsold", Categoria = c, Nome = "Versão anterior do Windows", Porque = "A pasta Windows.old ocupa vários GB, mas é ela que permite voltar para a versão anterior.",
            Verificar = () => Directory.Exists(Ctx.Unidade + @":\Windows.old") ? Avisa("Existe uma pasta Windows.old", "Se está tudo bem com o Windows atual, remova em Arquivos temporários > Instalações anteriores do Windows.", "ms-settings:storagesense") : Ok("Não há")
        };
        yield return new()
        {
            Id = "espaco", Categoria = c, Nome = "Espaço livre", Porque = "SSD quase cheio grava mais devagar, e o Windows precisa de folga para atualizar.",
            Verificar = () =>
            {
                var l = Discos().Where(d => d.TotalSize >= 8L << 30).Select(d => (Letra: d.Name[0], Livre: d.AvailableFreeSpace, Parte: Math.Round(100.0 * d.AvailableFreeSpace / d.TotalSize))).ToList();
                string t = l.Select(d => $"{d.Letra}: {Texto.Tamanho(d.Livre)} livres ({d.Parte}%)").Juntar("; ");
                return l.Any(d => d.Parte < (d.Letra == Ctx.Unidade ? 15 : 10)) ? Avisa(t, "Veja o que mais ocupa espaço e mova ou desinstale o que não usa.", "ms-settings:storagesense") : Ok(t);
            }
        };
    }

    // ==================== Reparos (demorados) ====================
    // O que deu errado vale só até o próximo reinício: depois dele, tenta de novo.
    static bool Recente((DateTime Data, bool Ok, string Texto)? m, int dias) => m is { } x && x.Data > DateTime.Now.AddDays(-dias) && (x.Ok || x.Data > P.LigadoDesde);
    static void Progresso(string t, int p) => Ctx.Avisar($"{t}: {p}%");

    static IEnumerable<Item> Reparos()
    {
        const string c = "Reparos"; string u = Ctx.Unidade + ":";
        yield return new()
        {
            Id = "integridade", Categoria = c, Nivel = Nivel.Auto, Demorado = true, Definitivo = true, Nome = "Arquivos do Windows", Porque = "Procura e conserta arquivos corrompidos do sistema (DISM e SFC). É a parte mais demorada.",
            Verificar = () =>
            {
                var m = Marcas.Ler("integridade"); if (!Recente(m, 30)) return P.Reinicio ? Avisa("O Windows só deixa verificar depois de reiniciar", "Há uma atualização esperando. Reinicie, abra o app de novo e otimize.") : Falta("Não verificados nos últimos 30 dias");
                return m.Value.Ok ? Ok($"{m.Value.Texto} ({m.Value.Data:dd/MM})") : Avisa(m.Value.Texto, "Reinicie e rode o app de novo. Se continuar, use Configurações > Sistema > Recuperação > Corrigir problemas usando o Windows Update.", "ms-settings:recovery");
            },
            Aplicar = _ =>
            {
                int e = Imagem.Saude(p => Progresso("Verificando a imagem do Windows (DISM)", p)); bool consertou = e != 0;
                if (consertou) e = Imagem.Consertar(p => Progresso("Encontrei problemas. Baixando arquivos bons da Microsoft", p));
                var (codigo, saida) = Externo.Rodar("sfc.exe", "/scannow", Encoding.Unicode, p => Progresso("Verificando cada arquivo do sistema (SFC)", p));
                string fim = saida.Split('\r', '\n').Select(x => x.Trim()).Where(x => x != "" && !x.Contains("%")).Reverse().Take(3).Reverse().Juntar(" ");
                if (e == 0 && codigo == 0) Marcas.Gravar("integridade", true, consertou ? "Problemas encontrados e consertados" : "Verificados");
                else Marcas.Gravar("integridade", false, $"DISM: {(e == 0 ? "saudável" : e == 1 ? "ainda com defeito" : "sem conserto")}. SFC: {fim}");
            }
        };
        yield return new()
        {
            Id = "chkdsk", Categoria = c, Nivel = Nivel.Auto, Vez = Vez.AoLado, Demorado = true, Definitivo = true, Nome = "Sistema de arquivos do disco", Porque = $"Procura erros no disco {u} sem precisar reiniciar.",
            Verificar = () =>
            {
                var m = Marcas.Ler("chkdsk"); if (!Recente(m, 30)) return Falta("Não verificado nos últimos 30 dias");
                return m.Value.Ok ? Ok($"Sem erros ({m.Value.Data:dd/MM})") : Avisa("Encontrou erros no disco", $"Faça backup do que é importante. Depois abra o Terminal como administrador, digite chkdsk {u} /spotfix, confirme e reinicie.");
            },
            Aplicar = _ =>
            {
                using var v = Wmi.Ler(Wmi.Discos, $"SELECT * FROM MSFT_Volume WHERE DriveLetter='{Ctx.Unidade}'").Single();
                var r = v.Chamar("Repair", ("Scan", true)); Marcas.Gravar("chkdsk", r.Num("Output") == 0, "Código " + r.Num("Output"));   // 0 = nenhum erro encontrado
            }
        };
        yield return new()
        {
            Id = "componentes", Categoria = c, Nivel = Nivel.Auto, Demorado = true, Definitivo = true, Nome = "Componentes antigos do Windows", Porque = "Remove versões de arquivos que atualizações já substituíram. As atualizações recentes ainda podem ser desinstaladas.",
            Verificar = () => { var m = Marcas.Ler("componentes"); return P.Reinicio ? Na("Há atualização esperando reinício; deixei quieto.") : Recente(m, 30) ? Ok($"Limpos em {m.Value.Data:dd/MM}") : Falta("Não limpos nos últimos 30 dias"); },
            Aplicar = _ => { Externo.Exigir("dism.exe", "/Online /Cleanup-Image /StartComponentCleanup /NoRestart", p => Progresso("Removendo componentes antigos do Windows", p)); Marcas.Gravar("componentes", true); }
        };
        yield return new()
        {
            Id = "retrim", Categoria = c, Nivel = Nivel.Auto, Vez = Vez.Fim, Definitivo = true, Nome = "TRIM agora nos SSDs", Porque = "Depois da limpeza, avisa o SSD do que ficou livre para ele voltar a gravar rápido.",
            Verificar = () => { var m = Marcas.Ler("retrim"); return Recente(m, 7) ? Ok($"Feito em {m.Value.Data:dd/MM}") : Ssds().Any() ? Falta("Não feito nos últimos 7 dias") : Na("Nenhum SSD identificado"); },
            Aplicar = _ =>
            {
                int n = 0;
                foreach (char d in Ssds())
                {
                    Ctx.Avisar($"TRIM na unidade {d}:");
                    try { foreach (var v in Wmi.Ler(Wmi.Discos, $"SELECT * FROM MSFT_Volume WHERE DriveLetter='{d}'")) using (v) { v.Chamar("Optimize", ("ReTrim", true)); n++; } } catch (Exception e) when (e is ManagementException or Falha) { Ctx.Avisar($"{d}: não aceita TRIM"); }
                }
                if (n == 0) throw new Falha("Nenhuma unidade aceitou o TRIM.");
                Marcas.Gravar("retrim", true, n.ToString());
            }
        };
    }
    static IEnumerable<char> Ssds() => Discos().Select(d => d.Name[0]).Where(d => Sistema.TemAgulha(d) == false).ToList();

    // ==================== Saúde do PC ====================
    static IEnumerable<Item> Saude()
    {
        const string c = "Saúde do PC";
        yield return new() { Id = "ram", Categoria = c, Nome = "Velocidade e canais da memória", Porque = "Memória sem o perfil XMP/EXPO, ou com um pente só, tira FPS principalmente em CS2 e LoL.", Verificar = VerMemoria };
        yield return new()
        {
            Id = "freio", Categoria = c, Nome = "Processador segurado pela placa-mãe", Porque = "Quando esquenta demais ou bate num limite de energia, a placa-mãe corta a velocidade do processador e o FPS despenca sem aviso.",
            Verificar = () => C.Erros["freio"] is var n && n == 0 ? Ok("Nenhuma vez nos últimos 30 dias") : Avisa($"O Windows registrou {Texto.Conta(n, "corte", "cortes")} de velocidade em 30 dias", "Costuma ser calor, limite de energia na BIOS ou fonte fraca. Veja a temperatura jogando, limpe o cooler e confira a pasta térmica.")
        };
        yield return new()
        {
            Id = "pesados", Categoria = c, Nome = "Programas pesando agora", Porque = "Mostra o que está consumindo processador ou memória neste momento.",
            Verificar = () =>
            {
                double livre = Math.Round(100.0 * Sistema.RamLivre / P.RamBytes);
                string t = $"Memória livre: {livre}%. Maiores: {Medidas.Abertos.GroupBy(p => p.Nome).Select(g => (g.Key, M: g.Sum(p => p.Memoria))).OrderByDescending(g => g.M).Take(3).Select(g => $"{g.Key.SemExe()} {Texto.Tamanho(g.M)}").Juntar()}";
                if (Medidas.Pesados.Count > 0) return Avisa($"{Medidas.Pesados.Select(p => $"{p.Nome.SemExe()} usando {p.Uso:0}% do processador").Juntar()}. {t}", "Se não é algo que você está usando agora, feche o programa ou passe o antivírus.");
                return livre < 15 ? Avisa(t, "Feche o que não está usando. Se isso é comum, vale ter mais memória.") : Ok(t);
            }
        };
        yield return new() { Id = "disco", Categoria = c, Nome = "Saúde dos discos", Porque = "Disco com defeito trava o PC inteiro e pode levar seus arquivos junto.", Verificar = VerDiscos };
        yield return new()
        {
            Id = "ssd", Categoria = c, Nome = "Windows no SSD", Porque = "Trocar o HD do sistema por um SSD é a melhoria que mais se sente num PC.",
            Verificar = () =>
            {
                string n = C.Discos.FirstOrDefault(d => d.Texto("DeviceId") == Sistema.Disco(Ctx.Unidade).ToString())?.Texto("FriendlyName") ?? "";
                return Sistema.TemAgulha(Ctx.Unidade) switch { true => Avisa($"O Windows está no HD {n}", "Coloque um SSD para o Windows e os jogos."), false => Ok(n == "" ? "Está no SSD" : n), _ => Na("Tipo do disco não informado") };
            }
        };
        yield return new()
        {
            Id = "dispositivos", Categoria = c, Nome = "Dispositivos com problema", Porque = "Peça sem driver ou com erro aparece aqui.",
            Verificar = () =>
            {
                var d = Dispositivos.Listar().Select(id => (Id: id, Erro: Dispositivos.Problema(id))).Where(x => x.Erro is not (0 or 22 or 45)).Select(x => $"{(Dispositivos.NomeDe(x.Id) is var n && n != "" ? n : "Dispositivo sem nome " + x.Id)} (código {x.Erro})").ToList();   // 22 = desativado de propósito, 45 = desconectado
                return d.Count > 0 ? Avisa(d.Juntar("; "), "Procure o driver em Windows Update > Opções avançadas > Atualizações opcionais ou no site da placa-mãe/notebook.", "ms-settings:windowsupdate-optionalupdates") : Ok("Nenhum");
            }
        };
        yield return new()
        {
            Id = "travamentos", Categoria = c, Nome = "Travamentos nos últimos 30 dias", Porque = "Telas azuis, desligamentos repentinos e erros de hardware que o Windows registrou.",
            Verificar = () =>
            {
                int tela = C.Erros["tela"], queda = C.Erros["queda"], hw = C.Erros["hw"], disco = C.Erros["disco"]; if (tela + queda + hw + disco == 0) return Ok("Nenhum");
                var d = new List<string>();
                if (hw > 0) d.Add("Erro de hardware: volte overclock e XMP ao padrão para testar e confira temperaturas.");
                if (disco > 0) d.Add("Erro de leitura no disco: faça backup e confira o cabo ou o disco.");
                if (tela + queda > 0) d.Add("Tela azul ou queda repetida costuma ser driver, memória, fonte ou calor.");
                return Avisa(new[] { (tela, "tela azul", "telas azuis"), (queda, "desligamento repentino", "desligamentos repentinos"), (hw, "erro de hardware", "erros de hardware"), (disco, "erro de disco", "erros de disco") }.Where(x => x.Item1 > 0).Select(x => Texto.Conta(x.Item1, x.Item2, x.Item3)).Juntar(), d.Juntar(" "));
            }
        };
        yield return new()
        {
            Id = "bateria", Categoria = c, Nome = "Desgaste da bateria", Porque = "Compara a carga máxima de hoje com a de fábrica.",
            Verificar = () =>
            {
                if (!P.Portatil) return Na("Este PC não é notebook");
                long cheia = Wmi.Tentar(Wmi.Raiz, "SELECT FullChargedCapacity FROM BatteryFullChargedCapacity").Sum(b => b.Num("FullChargedCapacity")), nova = Wmi.Tentar(Wmi.Raiz, "SELECT DesignedCapacity FROM BatteryStaticData").Sum(b => b.Num("DesignedCapacity"));
                if (cheia == 0 || nova == 0) return Na("Não informado pela bateria");
                long s = Math.Min(100, 100 * cheia / nova); return s < 60 ? Avisa($"{s}% da capacidade original", "A bateria está gasta. Considere trocar.") : Ok($"{s}% da capacidade original");
            }
        };
    }
    static Resposta VerMemoria()
    {
        var p = Wmi.Tentar(Wmi.Cim, "SELECT Capacity, Speed, ConfiguredClockSpeed, SMBIOSMemoryType, BankLabel FROM Win32_PhysicalMemory"); if (p.Count == 0) return Na("Não informada");
        long usa = p.Min(m => m.Num("ConfiguredClockSpeed")), pode = p.Min(m => m.Num("Speed")); string pentes = Texto.Conta(p.Count, "pente", "pentes");
        if (usa == 0) return Na(pentes + ", velocidade não informada");
        string tipo = p[0].Num("SMBIOSMemoryType") switch { 26 => "DDR4", 34 => "DDR5", 24 => "DDR3", _ => "" }, t = $"{P.Ram} GB {tipo}, {pentes} a {usa} MT/s"; var d = new List<string>();
        if (pode > usa) d.Add($"A memória aceita {pode} MT/s: ligue o perfil XMP/EXPO (ou DOCP) na BIOS.");
        else if (!P.Portatil && (tipo == "DDR4" && usa <= 2666 || tipo == "DDR5" && usa <= 4800)) d.Add("Essa é a velocidade de fábrica. Veja na etiqueta do pente se ele é mais rápido e, se for, ligue o XMP/EXPO na BIOS.");
        if (p.Count == 2 && p[0].Texto("BankLabel").Tem("CHANNEL") && p[0].Texto("BankLabel") == p[1].Texto("BankLabel")) d.Add("Os dois pentes estão no mesmo canal: ponha no 2º e no 4º slot, contando a partir do processador.");
        var g = p.Select(m => m.Num("Capacity") >> 30).OrderByDescending(x => x).ToList();
        if (p.Count == 2 && g[0] != g[1])
        {
            t += $" ({g[0]} + {g[1]} GB: {2 * g[1]} GB em dois canais e {g[0] - g[1]} GB em um só)";
            if (d.Count > 0) d.Add("Um par igual (2x8 ou 2x16 GB, 3200 ou 3600 no DDR4) deixaria toda a memória em dois canais.");
        }
        if (p.Count == 1) d.Add("Com um segundo pente igual a memória trabalha em dois canais.");
        return d.Count > 0 ? Avisa(t, d.Juntar(" ")) : Ok(t);
    }
    static Resposta VerDiscos()
    {
        var l = new List<string>(); bool ruim = false, quente = false;
        foreach (var d in C.Discos)
        {
            long s = d.Num("HealthStatus"); string t = $"{d.Texto("FriendlyName")}: {s switch { 0 => "saudável", 1 => "com avisos", 2 => "com defeito", _ => "estado não informado" }}"; ruim |= s is 1 or 2;
            try
            {
                foreach (ManagementObject r in d.GetRelated("MSFT_StorageReliabilityCounter"))
                {
                    long gasto = r.Num("Wear"), calor = r.Num("Temperature");
                    if (gasto > 0) { t += $", {gasto}% da vida útil usada"; ruim |= gasto >= 90; }
                    if (calor > 0) { t += $", {calor} °C"; quente |= calor >= 75; }
                }
            }
            catch (ManagementException) { }   // muitos discos não informam
            l.Add(t);
        }
        if (l.Count == 0) return Na("O Windows não informou");
        return ruim ? Avisa(l.Juntar("; "), "Faça backup agora. Disco gasto ou com defeito precisa ser trocado.") : quente ? Avisa(l.Juntar("; "), "O disco está quente demais e pode ficar lento para se proteger. Melhore a ventilação ou use um dissipador.") : Ok(l.Juntar("; "));
    }

    // ==================== Segurança e atualizações ====================
    // Fim das atualizações de segurança nas edições Home e Pro.
    static readonly Dictionary<string, DateTime> FimSuporte = new() { ["21H2"] = new(2023, 10, 10), ["22H2"] = new(2024, 10, 8), ["23H2"] = new(2025, 11, 11), ["24H2"] = new(2026, 10, 13), ["25H2"] = new(2027, 10, 12), ["26H2"] = new(2028, 10, 10) };
    static List<string> Central(string classe) => Wmi.Tentar(@"root\SecurityCenter2", "SELECT displayName FROM " + classe).Select(a => a.Texto("displayName")).Distinct().ToList();

    static IEnumerable<Item> Seguranca()
    {
        const string c = "Segurança", fw = Servicos_ + @"\SharedAccess\Parameters\FirewallPolicy\", wu = "ms-settings:windowsupdate";
        yield return new()
        {
            Id = "versao", Categoria = c, Nome = "Versão do Windows", Porque = "Versão sem suporte não recebe mais correções de segurança nem de desempenho.",
            Verificar = () =>
            {
                if (!Bate(P.Edicao, "^(Core|Professional)") || !FimSuporte.TryGetValue(P.Versao, out var d)) return Ok(P.Windows);
                return d < DateTime.Now ? Avisa($"{P.Windows}: sem suporte desde {d:dd/MM/yyyy}", "Atualize para a versão mais nova em Configurações > Windows Update.", wu) : Ok($"{P.Windows}, com suporte até {d:dd/MM/yyyy}");
            }
        };
        yield return new()
        {
            Id = "updates", Categoria = c, Nome = "Windows Update em dia", Porque = "A Microsoft lança correções todo mês.",
            Verificar = () =>
            {
                if (Reg.Num(Politicas + @"\WindowsUpdate\AU", "NoAutoUpdate") == 1) return Avisa("Atualizações automáticas bloqueadas por uma política", "Foi você, sua empresa ou outro otimizador. Abra o Windows Update e procure atualizações.", wu);
                object u = null; try { u = Com.Criar("Microsoft.Update.AutoUpdate").Pegar("Results").Pegar("LastInstallationSuccessDate"); } catch (COMException) { }
                if (u is not DateTime q || q.Year < 2015) return Na("Data não informada");
                int d = (int)(DateTime.UtcNow - q).TotalDays; string t = "Última instalação " + (d <= 0 ? "hoje" : "há " + Texto.Conta(d, "dia", "dias")); return d > 35 ? Avisa(t, "Abra o Windows Update e clique em Verificar se há atualizações.", wu) : Ok(t);
            }
        };
        yield return new()
        {
            Id = "antivirus", Categoria = c, Nivel = Nivel.Auto, Vez = Vez.AoLado, Definitivo = true, Nome = "Antivírus ligado e atualizado", Porque = "Vírus e mineradores são causa comum de PC lento. Dois antivírus juntos também.",
            Verificar = () =>
            {
                var outros = Central("AntiVirusProduct").Where(n => !n.Tem("Defender")).ToList(); var d = C.DefenderEstado; bool vigia = d?["RealTimeProtectionEnabled"] is true;
                if (outros.Count > 1) return Avisa("Mais de um: " + outros.Juntar(), "Fique com um só e desinstale os outros.", "ms-settings:appsfeatures");
                if (outros.Count == 1 && !vigia) return Ok(outros[0]);
                if (!C.DefenderLigado || !vigia) return Avisa("O Microsoft Defender está desligado", "Ligue a proteção em tempo real.", "windowsdefender://threatsettings");
                return d.Num("AntivirusSignatureAge") is var n && n > 3 ? Falta($"Microsoft Defender sem atualizar há {n} dias") : Ok("Microsoft Defender ligado e atualizado");
            },
            Aplicar = _ =>
            {
                // O Defender recusa o pedido enquanto já está se atualizando sozinho: espera e confere.
                for (var fim = Stopwatch.StartNew(); ; Thread.Sleep(15000))
                {
                    string erro = ""; try { Wmi.Chamar(Wmi.Defender, "MSFT_MpSignature", "Update"); } catch (Exception e) when (e is ManagementException or COMException) { erro = e.Message; }
                    if ((Ctx.Coleta = new Coleta()).DefenderEstado?.Num("AntivirusSignatureAge") <= 3) return;
                    if (fim.Elapsed.TotalMinutes > 4) throw new Falha("O Defender não conseguiu se atualizar agora. Tente pelo Windows Update. " + erro);
                }
            }
        };
        yield return new()
        {
            Id = "firewall", Categoria = c, Nome = "Firewall", Porque = "Desligar o firewall não deixa a internet mais rápida, só deixa o PC exposto.",
            Verificar = () =>
            {
                var o = Central("FirewallProduct"); if (o.Count > 0) return Ok(o[0]);
                var d = new[] { ("DomainProfile", "Domínio"), ("StandardProfile", "Privada"), ("PublicProfile", "Pública") }.Where(p => Reg.Num(fw + p.Item1, "EnableFirewall") == 0).Select(p => p.Item2).ToList();
                return d.Count > 0 ? Avisa("Desligado em: " + d.Juntar(), "Ligue o firewall em todos os perfis.", "windowsdefender://network") : Ok("Ligado");
            }
        };
        yield return new()
        {
            Id = "protecoes", Categoria = c, Nome = "Proteções do Windows 11", Porque = "Anticheats como Vanguard e FACEIT podem exigir Secure Boot, TPM ou integridade de memória, por isso o app nunca mexe em Secure Boot nem TPM. A integridade de memória só sai no modo Extremo, e só se você não tiver o FACEIT.",
            Verificar = () =>
            {
                bool sb = Reg.Num(Controle + @"\SecureBoot\State", "UEFISecureBootEnabled") == 1, tpm = Sistema.Tpm, hvci = Wmi.Tentar(@"root\Microsoft\Windows\DeviceGuard", "SELECT SecurityServicesRunning FROM Win32_DeviceGuard").Any(d => (d["SecurityServicesRunning"] as uint[] ?? new uint[0]).Contains(2u));
                static string L(bool v) => v ? "ligado" : "desligado"; string t = $"Secure Boot {L(sb)}, TPM {L(tpm)}, integridade de memória {(hvci ? "ligada" : "desligada")}";
                if (Reg.Num($@"HKLM\{Cv}\Policies\System", "EnableLUA") == 0) return Avisa($"Controle de Conta de Usuário (UAC) desligado. {t}", "Pesquise \"UAC\" no Iniciar e volte ao nível padrão.");
                return sb && tpm ? Ok(t) : Avisa(t, "Se algum jogo reclamar, ligue Secure Boot e TPM (fTPM/PTT) na BIOS. Se usa BitLocker, tenha a chave de recuperação em mãos antes.");
            }
        };
    }
}
