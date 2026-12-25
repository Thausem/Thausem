// Janela do app. O trabalho pesado roda em outra linha de execução; aqui só se desenha.
using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Threading;

namespace Thausem;

sealed class Janela
{
    enum Etapa { Analisar, Otimizar, Desfazer }
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int a, ref int v, int t);

    static readonly (Grupo G, string Nome)[] Grupos =
    {
        (Grupo.Fazendo, "Fazendo agora"), (Grupo.Falhou, "Não deu certo"), (Grupo.Feito, "Feito agora"), (Grupo.Fps, "Boost fixo de FPS"), (Grupo.Corrigir, "O resto do Windows"), (Grupo.Medidas, "Medições do seu PC"),
        (Grupo.Voce, "Depende de você"), (Grupo.Opcional, "Fora deste modo: leia antes de marcar"), (Grupo.Certo, "Já está certo"), (Grupo.Na, "Não se aplica a este PC")
    };
    static readonly Dictionary<string, string> TextoDoModo = new()
    {
        ["seguro"] = "Só o que está errado ou desligado sem motivo. Serve para qualquer PC.",
        ["profissional"] = "O que um técnico faria: plano de energia próprio, serviços e tarefas de telemetria, placa de rede, apps de fábrica. Tem custos pequenos, descritos em cada item.",
        ["maximo"] = "Abre mão de recursos do Windows (busca rápida, animações, avisos de apps fechados) para deixar tudo o mais leve possível. Leia a lista antes.",
        ["extremo"] = "O Windows no osso, só para jogar. Além do Máximo, tira a virtualização de segurança, serviços, apps e programas de início. O PC fica mais rápido e menos protegido; cada item diz o que você perde."
    };

    readonly Window _j;
    readonly TextBlock _titulo, _resumo, _andamento, _modoTexto, _turboTitulo, _turboTexto;
    readonly Button _parar, _otimizar, _reiniciar, _relatorio, _analisar, _desfazer, _turbo;
    readonly CheckBox _turboAuto; readonly ProgressBar _barra; readonly Border _cartao; readonly StackPanel _modos;
    readonly Dictionary<Grupo, (Expander Caixa, TextBlock Nome, ObservableCollection<Item> Lista)> _grupos = new();
    readonly HashSet<Item> _itens = new();
    readonly DispatcherTimer _olho = new() { Interval = TimeSpan.FromMilliseconds(700) };
    string _modo = "extremo"; Etapa _etapa; bool _trabalhando, _analisou, _fechando, _turboLigado, _turboMudando; ControleTurbo.Situacao? _turboVisto; volatile bool _pararPedido;

    T Achar<T>(string nome) where T : class => (T)_j.FindName(nome);

    public Janela()
    {
        using (var s = typeof(Janela).Assembly.GetManifestResourceStream("janela.xaml")) _j = (Window)XamlReader.Load(s);
        _titulo = Achar<TextBlock>("Titulo"); _resumo = Achar<TextBlock>("Resumo"); _andamento = Achar<TextBlock>("Andamento"); _modoTexto = Achar<TextBlock>("ModoTexto"); _turboTitulo = Achar<TextBlock>("TurboTitulo"); _turboTexto = Achar<TextBlock>("TurboTexto");
        _parar = Achar<Button>("Parar"); _otimizar = Achar<Button>("Otimizar"); _reiniciar = Achar<Button>("Reiniciar"); _relatorio = Achar<Button>("Relatorio"); _analisar = Achar<Button>("Analisar"); _desfazer = Achar<Button>("Desfazer"); _turbo = Achar<Button>("Turbo");
        _turboAuto = Achar<CheckBox>("TurboAuto"); _barra = Achar<ProgressBar>("Barra"); _cartao = Achar<Border>("TurboCartao"); _modos = Achar<StackPanel>("Modos");

        // Em telas pequenas, cabe acima da barra de tarefas.
        _j.Height = Math.Min(_j.Height, SystemParameters.WorkArea.Height); _j.Width = Math.Min(_j.Width, SystemParameters.WorkArea.Width);
        _j.SourceInitialized += (_, _) => { int sim = 1; DwmSetWindowAttribute(new WindowInteropHelper(_j).Handle, 20, ref sim, 4); };   // barra de título escura

        var linha = (DataTemplate)_j.FindResource("Linha"); var painel = Achar<StackPanel>("Grupos");
        foreach (var (g, _) in Grupos)
        {
            var lista = new ObservableCollection<Item>(); var nome = new TextBlock { FontSize = 17, FontWeight = FontWeights.SemiBold, Margin = new Thickness(6, 4, 0, 8) };
            var caixa = new Expander
            {
                Header = nome, IsExpanded = g is not (Grupo.Certo or Grupo.Na), Foreground = _j.Foreground, FontSize = 14, Margin = new Thickness(0, 10, 0, 6), Visibility = Visibility.Collapsed,
                Content = new ItemsControl { ItemsSource = lista, ItemTemplate = linha, Focusable = false }
            };
            painel.Children.Add(caixa); _grupos[g] = (caixa, nome, lista);
        }
        // Um só tratador para tudo que é clicado nas linhas. O link vem do nosso catálogo.
        painel.AddHandler(ButtonBase.ClickEvent, (RoutedEventHandler)((_, e) =>
        {
            if (e.OriginalSource is CheckBox) AtualizarBotao();
            else if (e.OriginalSource is Button { Tag: string l } && Regex.IsMatch(l, "^(https|ms-settings|windowsdefender):")) Externo.AbrirLink(l);
        }));
        foreach (var b in _modos.Children.OfType<RadioButton>()) b.Checked += (_, _) => UsarModo((string)b.Tag);
        UsarModo(_modo);

        _otimizar.Click += (_, _) => { var ids = new HashSet<string>(_itens.Where(i => i.PodeMarcar && i.Marcado).Select(i => i.Id)); if (ids.Count > 0) Trabalhar(Etapa.Otimizar, ids); };
        _analisar.Click += (_, _) => Trabalhar(Etapa.Analisar);
        _parar.Click += (_, _) => { _pararPedido = true; _parar.IsEnabled = false; _parar.Content = "Terminando esta etapa..."; };
        _desfazer.Click += (_, _) =>
        {
            if (Historico.Sessoes(true).FirstOrDefault() is { } s && Perguntar("Desfazer", $"Voltar {Texto.Conta(s.Restam, "configuração mudada", "configurações mudadas")} em {s.Data:dd/MM/yyyy} ao que eram antes?\n\nLimpezas, reparos e apps removidos não têm volta.")) Trabalhar(Etapa.Desfazer);
        };
        _relatorio.Click += (_, _) => Externo.AbrirLink(Relatorio.Arquivo);
        _reiniciar.Click += (_, _) => { if (Perguntar("Reiniciar", "Salve o que está aberto. Reiniciar o PC agora?")) Externo.Rodar("shutdown.exe", "/r /t 5"); };
        _turbo.Click += (_, _) => MudarTurbo(() => ControleTurbo.Pedir(!_turboLigado), _turboLigado ? "Desligando..." : "Ligando...");
        _turboAuto.Click += (_, _) => { bool v = _turboAuto.IsChecked == true; MudarTurbo(() => ControleTurbo.Automatico(v), null); };
        _j.Closing += (_, e) =>
        {
            if (!_trabalhando || _etapa == Etapa.Analisar || _fechando) return;
            e.Cancel = true;
            if (Perguntar("Fechar", "Ainda estou trabalhando. Parar assim que esta etapa terminar e fechar?") && _trabalhando) _pararPedido = _fechando = true;
        };
        _olho.Tick += (_, _) => AtualizarTurbo();
        _j.ContentRendered += (_, _) => { AtualizarTurbo(); _olho.Start(); if (!_turboLigado) Trabalhar(Etapa.Analisar); };
        _j.Dispatcher.UnhandledException += (_, e) => { e.Handled = true; Programa.Erro(Programa.Anotar(e.Exception)); };
    }
    public void Mostrar() => _j.ShowDialog();
    bool Perguntar(string titulo, string texto) => MessageBox.Show(_j, texto, titulo, MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes;
    void NaTela(Action f) => _j.Dispatcher.BeginInvoke(DispatcherPriority.Background, f);

    // ---------- Turbo ----------
    void MudarTurbo(Action f, string texto)
    {
        if (_turboMudando) return;
        _turboMudando = true; _turboVisto = null; _turbo.IsEnabled = _turboAuto.IsEnabled = false; if (texto != null) _turbo.Content = texto;
        Task.Run(f).ContinueWith(t => NaTela(() => { _turboMudando = false; _turboAuto.IsEnabled = true; if (t.Exception != null) Programa.Erro(Programa.Anotar(t.Exception.InnerException)); AtualizarTurbo(); }));
    }
    void AtualizarTurbo()
    {
        if (_turboMudando) return;
        var s = ControleTurbo.Ver(); if (s.Equals(_turboVisto)) return;
        bool mudou = _turboLigado != s.Ligado; _turboLigado = s.Ligado; _turboVisto = s;
        _cartao.BorderBrush = new SolidColorBrush(s.Ligado ? Color.FromRgb(0xFF, 0x8A, 0x3D) : Color.FromRgb(0x2A, 0x30, 0x40));
        _turbo.IsEnabled = true; _turbo.Content = s.Ligado ? "Desligar Turbo" : "Ligar Turbo"; _turboAuto.IsChecked = s.Automatico;
        _turboTitulo.Text = s.Ligado ? "Turbo ligado" + (s.Nome == "" ? "" : ": " + s.Nome) : "Turbo desligado";
        _turboTexto.Text = s.Ligado
            ? $"{(s.Plano ? "Processador em força total, " : "")}{Texto.Conta(s.Processos, "programa fora do caminho", "programas fora do caminho")}, {Texto.Conta(s.Servicos, "serviço do Windows pausado", "serviços do Windows pausados")}. Tudo volta ao normal quando desligar."
            : "Põe o PC em força total durante o jogo: processador no máximo, navegador e launchers fora do caminho, Windows quieto. Não fecha nada.";
        if (_trabalhando) return;
        if (mudou) AtualizarBotoes();
        if (mudou && !s.Ligado && !_analisou) Trabalhar(Etapa.Analisar);
        if (s.Ligado && !_analisou) { _titulo.Text = "Otimização do Windows"; _barra.IsIndeterminate = false; _andamento.Text = "Desligue o Turbo para analisar e otimizar o Windows."; }
    }

    // ---------- Trabalho ----------
    void Trabalhar(Etapa etapa, HashSet<string> ids = null)
    {
        if (_trabalhando || _turboLigado) return;
        _trabalhando = true; _etapa = etapa; _pararPedido = false;
        if (etapa != Etapa.Otimizar) { foreach (var g in _grupos.Values) g.Lista.Clear(); _itens.Clear(); AtualizarGrupos(); _analisou = false; }
        AtualizarBotoes();
        _reiniciar.Visibility = Visibility.Collapsed; _otimizar.Visibility = Visibility.Visible; _barra.IsIndeterminate = true;
        _titulo.Text = etapa switch { Etapa.Analisar => "Analisando o seu PC", Etapa.Otimizar => "Otimizando o seu PC", _ => "Desfazendo" };
        if (etapa == Etapa.Otimizar)
        {
            _otimizar.Visibility = Visibility.Collapsed; _parar.Visibility = Visibility.Visible; _parar.IsEnabled = true; _parar.Content = "Parar";
            foreach (var i in _itens) i.PodeMarcar = false;
        }
        Ctx.Avisar = t => NaTela(() => _andamento.Text = t);
        Motor.Publicar = i => NaTela(() => { Colocar(i); AtualizarGrupos(); });
        Motor.Andar = (n, de) => NaTela(() => { if (_trabalhando) { _barra.IsIndeterminate = false; _barra.Maximum = de; _barra.Value = n; } });
        Motor.Parar = () => _pararPedido; Motor.ConfirmarTela = ConfirmarTela;
        new Thread(() =>
        {
            object saida = null; Exception erro = null;
            try
            {
                if (etapa == Etapa.Desfazer) { Reg.Sid = Processos.DonoDaTela(); saida = Historico.Desfazer(Historico.Sessoes(true)[0]); }
                if (etapa == Etapa.Otimizar) saida = Motor.Otimizar(ids); else Motor.Analisar();
            }
            catch (Exception e) { erro = e; }
            NaTela(() => Terminar(saida, erro));
        }) { IsBackground = true }.Start();
    }

    void Terminar(object saida, Exception erro)
    {
        _trabalhando = false; _barra.IsIndeterminate = false; _barra.Value = 0; _parar.Visibility = Visibility.Collapsed;
        if (_fechando) { _j.Close(); return; }
        if (erro != null) { AtualizarBotoes(); _titulo.Text = "Algo deu errado"; _andamento.Text = "O que já foi feito está no histórico e pode ser desfeito."; Programa.Erro(Programa.Anotar(erro)); return; }
        _analisou = true; _resumo.Text = $"{Ctx.Pc.Windows}. {Ctx.Pc.Resumo}";
        foreach (var i in _itens) i.PodeMarcar = i.Grupo is Grupo.Corrigir or Grupo.Fps or Grupo.Opcional;
        AtualizarGrupos(); AtualizarBotoes();
        int voce = Quantos(Grupo.Voce); string resto = voce > 0 ? $"{Texto.Conta(voce, "ponto depende", "pontos dependem")} de você; veja a lista." : "";
        if (saida is Resumo x)
        {
            string feitas = Texto.Conta(x.Feitos, "correção feita", "correções feitas");
            _titulo.Text = x.Parado ? "Parado: " + feitas : x.Falhas > 0 ? $"{feitas}, {Texto.Conta(x.Falhas, "não deu certo", "não deram certo")}" : "Pronto: " + feitas;
            _andamento.Text = new[] { x.Reiniciar ? "Reinicie para concluir. Depois abra o app de novo para ver as medições de antes e depois." : "", resto, x.Ponto == "criado" ? "" : "O Windows não criou o ponto de restauração, mas o botão Desfazer funciona." }.Where(t => t != "").Juntar(" ");
            if (x.Feitos > 0) { _reiniciar.Visibility = Visibility.Visible; if (!_otimizar.IsEnabled) _otimizar.Visibility = Visibility.Collapsed; }
        }
        else if (saida is Historico.Resultado u)
        {
            _titulo.Text = "Desfeito: " + Texto.Conta(u.Desfeitos, "configuração voltou ao que era", "configurações voltaram ao que eram"); _andamento.Text = u.Falhas.Concat(u.Mantidos).Juntar(" | ");
        }
        else { AtualizarTitulo(); _andamento.Text = $"{_itens.Count - Quantos(Grupo.Medidas)} pontos verificados. {resto}"; }
        Achar<ScrollViewer>("Rolagem").ScrollToTop();
    }

    // Sem resposta em 20 s, volta sozinho: a tela pode ter ficado preta.
    bool ConfirmarTela()
    {
        using var respondeu = new ManualResetEventSlim(); bool boa = false; Window w = null;
        _j.Dispatcher.Invoke(() =>
        {
            w = new Window { Title = "A imagem está boa?", Topmost = true, SizeToContent = SizeToContent.WidthAndHeight, ResizeMode = ResizeMode.NoResize, WindowStartupLocation = WindowStartupLocation.CenterScreen, Background = _j.Background, Foreground = _j.Foreground, FontFamily = _j.FontFamily, FontSize = 15 };
            var botoes = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            foreach (var (texto, estilo, valor) in new[] { ("Voltar", "Botao", false), ("Está boa", "Principal", true) }) { var b = new Button { Content = texto, Style = (Style)_j.FindResource(estilo) }; b.Click += (_, _) => { boa = valor; respondeu.Set(); }; botoes.Children.Add(b); }
            var p = new StackPanel { Margin = new Thickness(24), MaxWidth = 420 };
            p.Children.Add(new TextBlock { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 18), Text = "Aumentei a taxa de atualização do monitor. A imagem está boa?\n\nSem resposta em 20 segundos, volto ao que era." }); p.Children.Add(botoes);
            w.Content = p; w.Show(); w.Activate();
        });
        respondeu.Wait(TimeSpan.FromSeconds(20)); _j.Dispatcher.Invoke(w.Close); return boa;
    }

    // ---------- Lista ----------
    int Quantos(Grupo g) => _grupos[g].Lista.Count;
    Grupo GrupoDe(Item i) => i.Fase switch
    {
        Fase.Fazendo => Grupo.Fazendo, Fase.Feito => Grupo.Feito, Fase.Falhou or Fase.Pulado => Grupo.Falhou,
        _ => i.Estado switch
        {
            Estado.Medida => Grupo.Medidas, Estado.Aviso or Estado.Erro => Grupo.Voce, Estado.Ok => Grupo.Certo,
            Estado.Pendente => !Motor.NoModo(i, _modo) ? Grupo.Opcional : i.Fps != Fps.Nada ? Grupo.Fps : Grupo.Corrigir, _ => Grupo.Na
        }
    };
    void Colocar(Item i)
    {
        var g = GrupoDe(i); bool novo = _itens.Add(i);
        if (!novo) _grupos[i.Grupo].Lista.Remove(i);
        i.Grupo = g;
        if (novo) i.Marcado = g is Grupo.Corrigir or Grupo.Fps;
        i.PodeMarcar = g is Grupo.Corrigir or Grupo.Fps or Grupo.Opcional && _etapa != Etapa.Otimizar;
        // No boost de FPS, o que rende mais vem primeiro.
        int Vez(Item x) => (g == Grupo.Fps ? 1000 * (int)x.Fps : 0) + x.Ordem;
        var lista = _grupos[g].Lista; int p = lista.Count; while (p > 0 && Vez(lista[p - 1]) > Vez(i)) p--;
        lista.Insert(p, i); i.Redesenhar();
    }
    void UsarModo(string modo)
    {
        _modo = modo; _modoTexto.Text = TextoDoModo[modo];
        foreach (var i in _itens.Where(i => i.Grupo is Grupo.Corrigir or Grupo.Fps or Grupo.Opcional).ToList()) { Colocar(i); i.Marcado = i.Grupo != Grupo.Opcional; }
        if (_trabalhando || _itens.Count == 0) return;
        AtualizarGrupos(); AtualizarBotao(); if (_etapa == Etapa.Analisar) AtualizarTitulo();
    }
    void AtualizarTitulo()
    {
        int f = Quantos(Grupo.Fps), n = Quantos(Grupo.Corrigir) + f;
        _titulo.Text = n > 0 ? $"{Texto.Conta(n, "ajuste", "ajustes")} para fazer{(f > 0 ? $", {f} de FPS" : "")}" : "Neste modo, já está tudo feito";
    }
    void AtualizarGrupos()
    {
        foreach (var (g, nome) in Grupos) { var x = _grupos[g]; x.Caixa.Visibility = x.Lista.Count > 0 ? Visibility.Visible : Visibility.Collapsed; x.Nome.Text = g == Grupo.Fazendo ? nome : $"{nome} ({x.Lista.Count})"; }
    }
    void AtualizarBotoes()
    {
        bool livre = !_trabalhando && !_turboLigado; AtualizarBotao();
        _analisar.IsEnabled = livre; _desfazer.IsEnabled = livre && Historico.Sessoes(true).Count > 0; _modos.IsEnabled = _relatorio.IsEnabled = !_trabalhando && _analisou;
    }
    void AtualizarBotao()
    {
        int n = _itens.Count(i => i.PodeMarcar && i.Marcado);
        _otimizar.IsEnabled = n > 0 && !_trabalhando && !_turboLigado; _otimizar.Content = n > 0 ? $"Otimizar tudo ({n})" : "Nada marcado";
    }
}
