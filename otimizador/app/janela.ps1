# Janela do app. O trabalho pesado roda em outro runspace; a conversa é por uma fila.

function Show-Janela {
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
    $script:J = [Windows.Markup.XamlReader]::Parse([IO.File]::ReadAllText("$PSScriptRoot\janela.xaml"))
    $script:C = @{}
    foreach ($n in 'Titulo', 'Resumo', 'Parar', 'Otimizar', 'Reiniciar', 'Barra', 'Andamento', 'Rolagem', 'Grupos', 'Relatorio', 'Analisar', 'Desfazer', 'Modos', 'ModoTexto', 'ModoSeguro', 'ModoProfissional', 'ModoMaximo', 'ModoExtremo', 'Turbo', 'TurboTitulo', 'TurboTexto', 'TurboAuto', 'TurboCartao') { $script:C[$n] = $script:J.FindName($n) }

    # Em telas pequenas, cabe acima da barra de tarefas.
    $area = [Windows.SystemParameters]::WorkArea
    $script:J.Height = [math]::Min($script:J.Height, $area.Height); $script:J.Width = [math]::Min($script:J.Width, $area.Width)

    # ---------- Grupos, na ordem do que importa ----------
    $script:Listas = @{}; $script:Expansores = @{}
    $script:NomesGrupo = [ordered]@{
        fazendo = 'Fazendo agora'; falhou = 'Não deu certo'; feito = 'Feito agora'; fps = 'Boost fixo de FPS'; corrigir = 'O resto do Windows'; medidas = 'Medições do seu PC'
        voce = 'Depende de você'; opcional = 'Fora deste modo: leia antes de marcar'; certo = 'Já está certo'; na = 'Não se aplica a este PC'
    }
    foreach ($g in $script:NomesGrupo.Keys) {
        $lista = New-Object 'Collections.ObjectModel.ObservableCollection[Otimizador.Linha]'
        $ic = New-Object Windows.Controls.ItemsControl; $ic.ItemsSource = $lista; $ic.ItemTemplate = $script:J.FindResource('Linha'); $ic.Focusable = $false
        $ex = New-Object Windows.Controls.Expander; $ex.Content = $ic; $ex.IsExpanded = $g -notin 'certo', 'na'
        $ex.Foreground = $script:J.Foreground; $ex.FontSize = 14; $ex.Margin = '0,10,0,6'; $ex.Visibility = 'Collapsed'
        $t = New-Object Windows.Controls.TextBlock; $t.FontSize = 17; $t.FontWeight = 'SemiBold'; $t.Margin = '6,4,0,8'; $ex.Header = $t
        [void]$script:C.Grupos.Children.Add($ex); $script:Listas[$g] = $lista; $script:Expansores[$g] = $ex
    }
    $script:Linhas = [ordered]@{}; $script:Modo = 'extremo'
    foreach ($b in 'ModoSeguro', 'ModoProfissional', 'ModoMaximo', 'ModoExtremo') { $script:C[$b].Add_Checked({ Set-Modo $this.Tag }) }
    Set-Modo 'extremo'

    # ---------- Processo de trabalho ----------
    $script:Ponte = [hashtable]::Synchronized(@{ Fila = (New-Object 'Collections.Concurrent.ConcurrentQueue[object]'); Parar = $false; Tela = $null; Pasta = $PSScriptRoot })
    $script:Rs = [Management.Automation.Runspaces.RunspaceFactory]::CreateRunspace()
    $script:Rs.ApartmentState = 'STA'; $script:Rs.ThreadOptions = 'ReuseThread'; $script:Rs.Open()
    $script:Rs.SessionStateProxy.SetVariable('Ponte', $script:Ponte)
    $script:Tarefa = $null; $script:Fechando = $false; $script:Etapa = ''
    $script:TurboAlvo = $null; $script:TurboLigado = $false; $script:Analisou = $false
    $script:C.Turbo.Add_Click({ Request-Turbo (-not $script:TurboLigado) })
    $script:C.TurboAuto.Add_Click({
            try { Set-TurboAutomatico ([bool]$script:C.TurboAuto.IsChecked) } catch { Show-Erro $_.Exception.Message }
            Update-Turbo
        })

    $script:C.Otimizar.Add_Click({
            $ids = @($script:Linhas.Values | Where-Object { $_.PodeMarcar -and $_.Marcado } | ForEach-Object Id)
            if ($ids.Count) { Start-Trabalho 'otimizar' $ids }
        })
    $script:C.Analisar.Add_Click({ Start-Trabalho 'analisar' })
    $script:C.Parar.Add_Click({ $script:Ponte.Parar = $true; $script:C.Parar.IsEnabled = $false; $script:C.Parar.Content = 'Terminando esta etapa...' })
    $script:C.Desfazer.Add_Click({
            $s = @(Get-Sessoes -ParaDesfazer)
            if (-not $s.Count) { return }
            $q = "Voltar $(Format-Conta $s[0].Restam 'configuração mudada' 'configurações mudadas') em $(([datetime]($s[0].Dados.id -split '_')[0]).ToString('dd/MM/yyyy')) ao que eram antes?`n`nLimpezas, reparos e apps removidos não têm volta."
            if ([Windows.MessageBox]::Show($script:J, $q, 'Desfazer', 'YesNo', 'Question') -eq 'Yes') { Start-Trabalho 'desfazer' }
        })
    $script:C.Relatorio.Add_Click({ Start-Process explorer.exe "`"$($script:PastaDados)\relatorios\ultimo.html`"" })
    $script:C.Reiniciar.Add_Click({
            if ([Windows.MessageBox]::Show($script:J, 'Salve o que está aberto. Reiniciar o PC agora?', 'Reiniciar', 'YesNo', 'Question') -eq 'Yes') { & shutdown.exe /r /t 5 }
        })
    # Um só tratador para os botões "Abrir" das linhas. O link vem do nosso catálogo.
    $script:C.Grupos.AddHandler([Windows.Controls.Primitives.ButtonBase]::ClickEvent, [Windows.RoutedEventHandler] {
            param($o, $e)
            $l = $e.OriginalSource.Tag
            if ($e.OriginalSource -is [Windows.Controls.Button] -and $l -match '^(https|ms-settings|windowsdefender):') { Start-Process explorer.exe "`"$l`"" }
            elseif ($e.OriginalSource -is [Windows.Controls.CheckBox]) { Update-Botao }
        })
    $script:J.Add_Closing({
            param($o, $e)
            if ($script:Tarefa -and $script:Etapa -ne 'analisar') {
                $e.Cancel = $true
                if ([Windows.MessageBox]::Show($script:J, 'Ainda estou trabalhando. Parar assim que esta etapa terminar e fechar?', 'Fechar', 'YesNo', 'Question') -eq 'Yes') { $script:Ponte.Parar = $true; $script:Fechando = $true }
            }
        })

    $script:Relogio = New-Object Windows.Threading.DispatcherTimer
    $script:Relogio.Interval = [TimeSpan]::FromMilliseconds(100)
    $script:Relogio.Add_Tick({ try { Read-Fila } catch { $script:Relogio.Stop(); Show-Erro "$($_.Exception.Message)`n$($_.InvocationInfo.PositionMessage)"; $script:Tarefa = $null; $script:J.Close() } })
    $script:RelogioTurbo = New-Object Windows.Threading.DispatcherTimer
    $script:RelogioTurbo.Interval = [TimeSpan]::FromMilliseconds(700)
    $script:RelogioTurbo.Add_Tick({ try { Update-Turbo } catch { $script:TurboAlvo = $null; Show-Erro $_.Exception.Message } })
    $script:J.Add_Loaded({ $script:Relogio.Start(); Update-Turbo; $script:RelogioTurbo.Start(); if (-not $script:TurboLigado) { Start-Trabalho 'analisar' } })
    [void]$script:J.ShowDialog()
    $script:Relogio.Stop(); $script:RelogioTurbo.Stop()
    if (-not $script:Tarefa) { $script:Rs.Dispose() }
}

# ---------- Turbo ----------
function Request-Turbo([bool]$Ligar) {
    if ($script:TurboAlvo) { return }
    try {
        if ($Ligar -and -not (Test-TurboRodando)) { Install-Turbo; Start-Process powershell.exe -WindowStyle Hidden -ArgumentList (Get-ArgumentosTurbo) }
        $script:TurboAlvo = @{ Ligar = $Ligar; Enviado = $false; Fim = (Get-Date).AddSeconds(40) }
    } catch { Show-Erro $_.Exception.Message }
    Update-Turbo
}
function Update-Turbo {
    $e = Get-EstadoTurbo; $a = $script:TurboAlvo
    if ($a) {
        if (-not $a.Enviado) {
            $h = $null
            if ([Threading.EventWaitHandle]::TryOpenExisting("Global\ThausemTurbo.$(if ($a.Ligar) { 'Ligar' } else { 'Desligar' })", [ref]$h)) { [void]$h.Set(); $h.Dispose(); $a.Enviado = $true }
        }
        if ($e.Ligado -eq $a.Ligar) { $script:TurboAlvo = $a = $null }
        elseif ((Get-Date) -gt $a.Fim) { $script:TurboAlvo = $null; throw 'O Turbo não respondeu. Tente de novo; se repetir, reinicie o PC.' }
    }
    $mudou = $script:TurboLigado -ne $e.Ligado; $script:TurboLigado = $e.Ligado
    $laranja = (New-Object Windows.Media.BrushConverter).ConvertFrom($(if ($e.Ligado) { '#FF8A3D' } else { '#2A3040' }))
    $script:C.TurboCartao.BorderBrush = $laranja
    $script:C.Turbo.IsEnabled = -not $a
    $script:C.Turbo.Content = if ($a) { if ($a.Ligar) { 'Ligando...' } else { 'Desligando...' } } elseif ($e.Ligado) { 'Desligar Turbo' } else { 'Ligar Turbo' }
    $script:C.TurboAuto.IsChecked = $e.Automatico
    $script:C.TurboTitulo.Text = if ($e.Ligado) { "Turbo ligado$(if ($e.Nome) { ": $($e.Nome)" })" } else { 'Turbo desligado' }
    $script:C.TurboTexto.Text = if ($e.Ligado) {
        $p = @(); if ($e.Plano) { $p += 'processador em força total' }
        $p += Format-Conta $e.Processos 'programa fora do caminho' 'programas fora do caminho'
        $p += Format-Conta $e.Servicos 'serviço do Windows pausado' 'serviços do Windows pausados'
        $t = $p -join ', '; $t.Substring(0, 1).ToUpper() + $t.Substring(1) + '. Tudo volta ao normal quando desligar.'
    } else { 'Põe o PC em força total durante o jogo: processador no máximo, navegador e launchers fora do caminho, Windows quieto. Não fecha nada.' }
    if ($mudou -and -not $script:Tarefa) {
        if ($e.Ligado) { foreach ($b in 'Otimizar', 'Analisar', 'Desfazer') { $script:C[$b].IsEnabled = $false } }
        elseif ($script:Analisou) { Update-Botao; $script:C.Analisar.IsEnabled = $true; $script:C.Desfazer.IsEnabled = @(Get-Sessoes -ParaDesfazer).Count -gt 0 }
        else { Start-Trabalho 'analisar' }
    }
    if ($e.Ligado -and -not $script:Tarefa -and -not $script:Analisou) {
        $script:C.Titulo.Text = 'Otimização do Windows'; $script:C.Barra.IsIndeterminate = $false; $script:C.Andamento.Text = 'Desligue o Turbo para analisar e otimizar o Windows.'
    }
}

function Start-Trabalho([string]$Etapa, [string[]]$Ids = @()) {
    if ($script:Tarefa -or $script:TurboLigado) { return }
    $script:Etapa = $Etapa; $script:Ponte.Parar = $false
    if ($Etapa -ne 'otimizar') { foreach ($l in $script:Listas.Values) { $l.Clear() }; $script:Linhas.Clear(); Update-Grupos }
    foreach ($b in 'Otimizar', 'Analisar', 'Desfazer', 'Relatorio') { $script:C[$b].IsEnabled = $false }
    $script:C.Modos.IsEnabled = $false
    $script:C.Reiniciar.Visibility = 'Collapsed'; $script:C.Otimizar.Visibility = 'Visible'; $script:C.Barra.IsIndeterminate = $true
    $script:C.Titulo.Text = @{ analisar = 'Analisando o seu PC'; otimizar = 'Otimizando o seu PC'; desfazer = 'Desfazendo' }[$Etapa]
    if ($Etapa -eq 'otimizar') {
        $script:C.Otimizar.Visibility = 'Collapsed'; $script:C.Parar.Visibility = 'Visible'; $script:C.Parar.IsEnabled = $true; $script:C.Parar.Content = 'Parar'
        foreach ($l in $script:Linhas.Values) { $l.PodeMarcar = $false }
    }
    $ps = [PowerShell]::Create(); $ps.Runspace = $script:Rs
    [void]$ps.AddScript({
            param($Etapa, $Ids)
            $env_ = { param($t, $v) $Ponte.Fila.Enqueue([pscustomobject]@{ Tipo = $t; Valor = $v }) }
            try {
                if (-not (Get-Command Invoke-Analise -ErrorAction SilentlyContinue)) { . "$($Ponte.Pasta)\carregar.ps1" }
                $script:Avisar = { param($t) $Ponte.Fila.Enqueue([pscustomobject]@{ Tipo = 'texto'; Valor = $t }) }
                $script:Publicar = { param($r) $Ponte.Fila.Enqueue([pscustomobject]@{ Tipo = 'item'; Valor = $r.PSObject.Copy() }) }
                $script:Parar = { $Ponte.Parar }
                # Sem resposta em 20 s, volta sozinho: a tela pode ter ficado preta.
                $script:ConfirmarTela = {
                    $Ponte.Tela = $null; $Ponte.Fila.Enqueue([pscustomobject]@{ Tipo = 'tela'; Valor = $null })
                    $fim = (Get-Date).AddSeconds(20)
                    while ($null -eq $Ponte.Tela -and (Get-Date) -lt $fim) { Start-Sleep -Milliseconds 100 }
                    $ok = $Ponte.Tela -eq $true
                    $Ponte.Fila.Enqueue([pscustomobject]@{ Tipo = 'telafim'; Valor = $null }); $ok
                }
                $saida = $null
                if ($Etapa -eq 'desfazer') {
                    $script:Sid = Get-UsuarioDaTela
                    $saida = Undo-Sessao @(Get-Sessoes -ParaDesfazer)[0]
                }
                if ($Etapa -eq 'otimizar') { $saida = Invoke-Otimizacao $Ids } else { Invoke-Analise }
                & $env_ 'fim' ([pscustomobject]@{ Saida = $saida; Windows = $script:PC.Windows; Pc = (Get-ResumoPC) })
            } catch { & $env_ 'erro' "$($_.Exception.Message)`n`n$($_.InvocationInfo.PositionMessage)" }
        }).AddArgument($Etapa).AddArgument($Ids)
    $script:Tarefa = @{ PS = $ps; Espera = $ps.BeginInvoke() }
}

function Read-Fila {
    $m = $null; $mexeu = $false
    while ($script:Ponte.Fila.TryDequeue([ref]$m)) {
        switch ($m.Tipo) {
            'texto' { $script:C.Andamento.Text = $m.Valor }
            'item' { Set-Linha $m.Valor; $mexeu = $true }
            'tela' { Show-PerguntaTela }
            'telafim' { if ($script:Pergunta) { $script:Pergunta.Close(); $script:Pergunta = $null } }
            'fim' { Stop-Trabalho; Show-Fim $m.Valor }
            'erro' {
                Stop-Trabalho; $script:C.Titulo.Text = 'Algo deu errado'; $script:C.Andamento.Text = 'O que já foi feito está no histórico e pode ser desfeito.'
                $script:C.Analisar.IsEnabled = $true; $script:C.Modos.IsEnabled = $true; $script:C.Desfazer.IsEnabled = @(Get-Sessoes -ParaDesfazer).Count -gt 0
                Show-Erro $m.Valor
            }
        }
    }
    if ($mexeu) { Update-Grupos }
}

function Stop-Trabalho {
    if ($script:Tarefa) { try { [void]$script:Tarefa.PS.EndInvoke($script:Tarefa.Espera) } finally { $script:Tarefa.PS.Dispose(); $script:Tarefa = $null } }
    $script:C.Barra.IsIndeterminate = $false; $script:C.Barra.Value = 0; $script:C.Parar.Visibility = 'Collapsed'
    if ($script:Fechando) { $script:J.Close() }
}

function Get-GrupoPendente([string]$Nivel, [string]$Fps) { if ($Nivel -notin $script:NiveisDoModo[$script:Modo]) { 'opcional' } elseif ($Fps) { 'fps' } else { 'corrigir' } }
function Add-NaLista($l) {
    # No boost de FPS, o que rende mais vem primeiro.
    $lista = $script:Listas[$l.Grupo]
    if ($l.Grupo -ne 'fps') { $lista.Add($l); return }
    $ordem = @{ alto = 0; medio = 1; estavel = 2 }; $p = 0
    while ($p -lt $lista.Count -and $ordem[$lista[$p].Fps] -le $ordem[$l.Fps]) { $p++ }
    $lista.Insert($p, $l)
}
function Set-Linha($r) {
    $grupo = if ($r.Fase -eq 'fazendo') { 'fazendo' } elseif ($r.Fase -eq 'feito') { 'feito' } elseif ($r.Fase -in 'falhou', 'pulado') { 'falhou' }
    else { switch ($r.Estado) { 'medida' { 'medidas' } 'pendente' { Get-GrupoPendente $r.Nivel $r.Fps } 'aviso' { 'voce' } 'ok' { 'certo' } 'erro' { 'voce' } default { 'na' } } }
    $l = $script:Linhas[$r.Id]
    if ($l) { [void]$script:Listas[$l.Grupo].Remove($l) }
    else { $l = New-Object Otimizador.Linha; $l.Id = $r.Id; $l.Nome = $r.Nome; $l.Categoria = $r.Categoria; $l.Porque = $r.Porque; $l.Fps = $r.Fps; $l.Marcado = ($grupo -in 'corrigir', 'fps'); $l.Demorado = $r.Demorado; $script:Linhas[$r.Id] = $l }
    $l.Link = $r.Link; $l.Grupo = $grupo; $l.Nivel = $r.Nivel
    $l.Detalhe = (@($r.Atual, $r.Nota) | Where-Object { $_ }) -join '. ' -replace '\.\. ', '. '
    $l.Dica = $r.Dica
    $l.PodeMarcar = $grupo -in 'corrigir', 'fps', 'opcional' -and $script:Etapa -ne 'otimizar'
    if ($grupo -eq 'medidas') { $e = @{ melhor = @('Melhorou', '#5FD39A'); pior = @('Piorou', '#FF8E8E'); neutro = @('', '#A3ABBD') }[$r.Nivel]; $l.Situacao = $e[0]; $l.Cor = $e[1]; $script:Listas[$grupo].Add($l); return }
    $estilo = @{ fazendo = @('Fazendo...', '#7FB2FF'); feito = @('Feito', '#5FD39A'); falhou = @('Não feito', '#FF8E8E'); corrigir = @('Corrigir', '#7FB2FF'); fps = @('Corrigir', '#7FB2FF')
        voce = @('Atenção', '#F2C46D'); opcional = @('Opcional', '#A3ABBD'); certo = @('Certo', '#5FD39A'); na = @('', '#A3ABBD') }[$grupo]
    $l.Situacao = $estilo[0]; $l.Cor = $estilo[1]
    if ($r.Estado -eq 'erro') { $l.Situacao = 'Não verifiquei' }
    if ($r.Estado -eq 'pendente' -and $grupo -in 'corrigir', 'fps', 'opcional') { Set-Rotulo $l }
    Add-NaLista $l
}

function Set-Rotulo($l) {
    $l.Cor = if ($l.Grupo -in 'corrigir', 'fps') { '#7FB2FF' } else { '#A3ABBD' }
    $l.Situacao = @{ auto = 'Corrigir'; pro = 'Profissional'; maximo = 'Máximo'; extremo = 'Extremo'; opcional = 'Opcional' }[$l.Nivel]
    if ($l.Demorado) { $l.Situacao += ' (demora)' }
}

$script:NiveisDoModo = @{ seguro = @('auto'); profissional = @('auto', 'pro'); maximo = @('auto', 'pro', 'maximo'); extremo = @('auto', 'pro', 'maximo', 'extremo') }
function Set-Modo([string]$Modo) {
    $script:Modo = $Modo
    $script:C.ModoTexto.Text = @{
        seguro = 'Só o que está errado ou desligado sem motivo. Serve para qualquer PC.'
        profissional = 'O que um técnico faria: plano de energia próprio, serviços e tarefas de telemetria, placa de rede, apps de fábrica. Tem custos pequenos, descritos em cada item.'
        maximo = 'Abre mão de recursos do Windows (busca rápida, animações, avisos de apps fechados) para deixar tudo o mais leve possível. Leia a lista antes.'
        extremo = 'O Windows no osso, só para jogar. Além do Máximo, tira a virtualização de segurança, serviços, apps e programas de início. O PC fica mais rápido e menos protegido; cada item diz o que você perde.'
    }[$Modo]
    # Repassa a lista na ordem original e remarca conforme o modo.
    foreach ($g in 'fps', 'corrigir', 'opcional') { $script:Listas[$g].Clear() }
    foreach ($l in @($script:Linhas.Values | Where-Object { $_.Grupo -in 'corrigir', 'fps', 'opcional' })) {
        $l.Grupo = Get-GrupoPendente $l.Nivel $l.Fps
        $l.Marcado = $l.Grupo -ne 'opcional'; Set-Rotulo $l; Add-NaLista $l
    }
    if (-not $script:Tarefa) { Update-Grupos; if ($script:Linhas.Count) { Update-Botao; Update-Titulo } }
}
function Update-Titulo {
    if ($script:Etapa -ne 'analisar') { return }
    $f = $script:Listas.fps.Count; $n = $script:Listas.corrigir.Count + $f
    $script:C.Titulo.Text = if ($n) { "$(Format-Conta $n 'ajuste' 'ajustes') para fazer$(if ($f) { ", $f de FPS" })" } else { 'Neste modo, já está tudo feito' }
}

function Update-Grupos {
    foreach ($g in $script:NomesGrupo.Keys) {
        $n = $script:Listas[$g].Count
        $script:Expansores[$g].Visibility = if ($n) { 'Visible' } else { 'Collapsed' }
        $script:Expansores[$g].Header.Text = if ($g -eq 'fazendo') { $script:NomesGrupo[$g] } else { "$($script:NomesGrupo[$g]) ($n)" }
    }
}
function Update-Botao {
    $n = @($script:Linhas.Values | Where-Object { $_.PodeMarcar -and $_.Marcado }).Count
    $script:C.Otimizar.IsEnabled = $n -gt 0 -and -not $script:Tarefa -and -not $script:TurboLigado
    $script:C.Otimizar.Content = if ($n) { "Otimizar tudo ($n)" } else { 'Nada marcado' }
}

function Show-Fim($v) {
    $script:Analisou = $true
    $script:C.Resumo.Text = "$($v.Windows). $($v.Pc)"
    foreach ($l in $script:Linhas.Values) { $l.PodeMarcar = $l.Grupo -in 'corrigir', 'fps', 'opcional' }
    foreach ($b in 'Analisar', 'Relatorio', 'Modos') { $script:C[$b].IsEnabled = $true }
    $script:C.Desfazer.IsEnabled = @(Get-Sessoes -ParaDesfazer).Count -gt 0
    Update-Grupos; Update-Botao
    $voce = $script:Listas.voce.Count
    $resto = if ($voce) { "$(Format-Conta $voce 'ponto depende' 'pontos dependem') de você; veja a lista." } else { '' }
    if ($script:Etapa -eq 'otimizar') {
        $s = $v.Saida; $feitas = Format-Conta $s.Feitos 'correção feita' 'correções feitas'
        $script:C.Titulo.Text = if ($s.Parado) { "Parado: $feitas" } elseif ($s.Falhas) { "$feitas, $(Format-Conta $s.Falhas 'não deu certo' 'não deram certo')" } else { "Pronto: $feitas" }
        $script:C.Andamento.Text = (@($(if ($s.Reiniciar) { 'Reinicie para concluir. Depois abra o app de novo para ver as medições de antes e depois.' }), $resto, $(if ($s.PontoRestauracao -ne 'criado') { 'O Windows não criou o ponto de restauração, mas o botão Desfazer funciona.' })) | Where-Object { $_ }) -join ' '
        if ($s.Feitos) { $script:C.Reiniciar.Visibility = 'Visible'; if (-not $script:C.Otimizar.IsEnabled) { $script:C.Otimizar.Visibility = 'Collapsed' } }
    } else {
        Update-Titulo
        $script:C.Andamento.Text = "$($script:Linhas.Count - $script:Listas.medidas.Count) pontos verificados. $resto"
        if ($script:Etapa -eq 'desfazer') {
            $s = $v.Saida; $script:C.Titulo.Text = "Desfeito: $(Format-Conta $s.Desfeitos 'configuração voltou ao que era' 'configurações voltaram ao que eram')"
            $script:C.Andamento.Text = (@($s.Falhas) + @($s.Mantidos) | Where-Object { $_ }) -join ' | '
        }
    }
    $script:C.Rolagem.ScrollToTop()
}

function Show-PerguntaTela {
    $w = New-Object Windows.Window; $w.Title = 'A imagem está boa?'; $w.Topmost = $true; $w.SizeToContent = 'WidthAndHeight'; $w.ResizeMode = 'NoResize'
    $w.WindowStartupLocation = 'CenterScreen'; $w.Background = $script:J.Background; $w.Foreground = $script:J.Foreground; $w.FontFamily = $script:J.FontFamily; $w.FontSize = 15
    $p = New-Object Windows.Controls.StackPanel; $p.Margin = 24; $p.MaxWidth = 420
    $t = New-Object Windows.Controls.TextBlock; $t.TextWrapping = 'Wrap'; $t.Margin = '0,0,0,18'
    $t.Text = "Aumentei a taxa de atualização do monitor. A imagem está boa?`n`nSem resposta em 20 segundos, volto ao que era."
    $b = New-Object Windows.Controls.StackPanel; $b.Orientation = 'Horizontal'; $b.HorizontalAlignment = 'Right'
    foreach ($o in @(@('Voltar', 'Botao', $false), @('Está boa', 'Principal', $true))) {
        $x = New-Object Windows.Controls.Button; $x.Content = $o[0]; $x.Style = $script:J.FindResource($o[1]); $x.Tag = $o[2]
        $x.Add_Click({ $script:Ponte.Tela = [bool]$this.Tag }); [void]$b.Children.Add($x)
    }
    [void]$p.Children.Add($t); [void]$p.Children.Add($b); $w.Content = $p; $script:Pergunta = $w; $w.Show(); [void]$w.Activate()
}
