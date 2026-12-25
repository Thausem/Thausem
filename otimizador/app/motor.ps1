# Motor: analisa, otimiza, confere o resultado e escreve o relatório.
$script:Catalogo = @()
$script:Resultados = @()
$script:ConfirmarTela = $null   # scriptblock que pergunta "a imagem está boa?" e devolve $true/$false
$script:Publicar = $null        # scriptblock que recebe cada resultado
$script:Parar = $null           # scriptblock que diz se o usuário pediu para parar

function New-Resultado($Item, $R) {
    [pscustomobject]@{
        Id = $Item.Id; Categoria = $Item.Categoria; Nome = $Item.Nome; Porque = $Item.Porque; Estado = $R.Estado; Atual = $R.Atual; Dica = $R.Dica
        Nivel = $(if ($R.Nivel) { $R.Nivel } else { $Item.Nivel }); Link = $(if ($R.Link) { $R.Link } else { '' })
        Demorado = $Item.Demorado; Definitivo = $Item.Definitivo; Fps = (Get-PesoFps $Item.Id); Fase = ''; Nota = ''
    }
}
function Test-ItemApp($Item) {
    try {
        $r = @(& $Item.Verificar $Item | Where-Object { $_ -and $_.PSObject.Properties['Estado'] })[-1]
        if (-not $r) { throw 'a verificação não respondeu' }
    } catch { $r = Res 'erro' "Não consegui verificar: $($_.Exception.Message)" }
    New-Resultado $Item $r
}

function Invoke-Analise {
    Write-Andamento 'Conhecendo o seu PC...'
    Initialize-Contexto
    $script:Medidas = Get-Medidas
    $script:Comparacao = @(Get-ComparacaoMedidas)
    if ($script:Publicar) { foreach ($m in $script:Comparacao) { & $script:Publicar ([pscustomobject]@{ Id = $m.Id; Categoria = 'Medições'; Nome = $m.Nome; Porque = ''; Estado = 'medida'; Atual = $m.Texto; Dica = ''; Nivel = $m.Resultado; Link = ''; Demorado = $false; Definitivo = $false; Fps = ''; Fase = ''; Nota = '' }) } }
    Write-Andamento 'Montando a lista do que verificar no seu PC...'
    $script:Catalogo = @(Get-Catalogo)
    $n = 0
    $script:Resultados = @(foreach ($i in $script:Catalogo) {
            $n++; Write-Andamento "Verificando $n de $($script:Catalogo.Count): $($i.Nome)"
            $r = Test-ItemApp $i
            if ($script:Publicar) { & $script:Publicar $r }
            $r
        })
    Save-Relatorio
}

$script:TextoFps = @{ alto = 'FPS: ganho alto'; medio = 'FPS: ganho médio'; estavel = 'FPS mais estável' }
$script:Modos = @{ seguro = @('auto'); profissional = @('auto', 'pro'); maximo = @('auto', 'pro', 'maximo'); extremo = @('auto', 'pro', 'maximo', 'extremo') }
function Get-IdsAutomaticos([string]$Modo = 'extremo', [switch]$SemDemorados) {
    @($script:Resultados | Where-Object { $_.Estado -eq 'pendente' -and $_.Nivel -in $script:Modos[$Modo] -and -not ($SemDemorados -and $_.Demorado) } | ForEach-Object Id)
}

function Invoke-Otimizacao([string[]]$Ids) {
    Start-Sessao $script:Medidas
    $resumo = [pscustomobject]@{ Feitos = 0; Falhas = 0; Pulados = 0; Reiniciar = $false; Parado = $false; PontoRestauracao = '' }
    try {
        Write-Andamento 'Criando um ponto de restauração do Windows...'
        try { New-PontoRestauracao; $resumo.PontoRestauracao = 'criado' }
        catch { $resumo.PontoRestauracao = "não foi possível criar ($($_.Exception.Message))"; Write-Andamento 'Sem ponto de restauração; sigo com o histórico do app, que também desfaz.' }
        $n = 0
        foreach ($i in $script:Catalogo) {
            if ($i.Id -notin $Ids -or -not $i.Aplicar) { continue }
            $n++
            $pos = [array]::IndexOf(@($script:Resultados | ForEach-Object Id), $i.Id)
            $antes = $script:Resultados[$pos]
            if ($antes.Estado -ne 'pendente') { continue }
            if ($script:Parar -and (& $script:Parar)) { $resumo.Parado = $true; break }
            Write-Andamento "$n de $($Ids.Count): $($i.Nome)"
            $antes.Fase = 'fazendo'; if ($script:Publicar) { & $script:Publicar $antes }
            $tela = $i.Id -like 'hz:*'
            if ($tela -and -not $script:ConfirmarTela) {
                $antes.Fase = 'pulado'; $antes.Nota = 'Precisa de alguém olhando a tela. Faça pela janela do app.'; $resumo.Pulados++
                if ($script:Publicar) { & $script:Publicar $antes }
                continue
            }
            $script:ItemAtual = $i.Id; $nota = ''; $fase = 'feito'
            try {
                $nota = [string](@(& $i.Aplicar $i | Where-Object { $_ -is [string] })[-1])
                if ($tela -and -not (& $script:ConfirmarTela)) {
                    Undo-ItemAtual $i.Id; $fase = 'pulado'; $nota = 'Você não confirmou a imagem, então voltei à taxa anterior.'
                }
            } catch { $fase = 'falhou'; $nota = $_.Exception.Message }
            $r = Test-ItemApp $i
            # Só digo "feito" se a verificação nova confirmar.
            if ($fase -eq 'feito' -and $r.Estado -in 'pendente', 'erro') {
                if ($i.Categoria -eq 'Limpeza') { $nota = "$nota. O resto está em uso.".TrimStart('. ') }
                else { $fase = 'falhou'; $nota = 'O Windows não aceitou a mudança.' }
            }
            $r.Fase = $fase; $r.Nota = $nota
            if ($fase -eq 'feito') { $resumo.Feitos++; if ($i.Reinicia) { $resumo.Reiniciar = $true; $r.Nota = "$nota Vale depois de reiniciar.".Trim() } }
            elseif ($fase -eq 'falhou') { $resumo.Falhas++ } else { $resumo.Pulados++ }
            $script:Resultados[$pos] = $r
            if ($script:Publicar) { & $script:Publicar $r }
        }
        Save-Json $script:Sessao.dados $script:Sessao.arquivo
    } finally { Stop-Sessao }
    Save-Relatorio $resumo
    $resumo
}

function Undo-ItemAtual([string]$Id) {
    $arq = $script:Sessao.arquivo
    $s = [pscustomobject]@{ Arquivo = $arq; Dados = (Read-Json $arq); Restam = 1 }
    $u = Undo-Sessao $s $Id
    $script:Sessao.dados.registros = @($s.Dados.registros)
    if ($u.Falhas.Count) { throw ($u.Falhas -join ' ') }
}

function Save-Relatorio($Resumo) {
    $h = { param($t) [Net.WebUtility]::HtmlEncode([string]$t) }
    $sb = New-Object Text.StringBuilder
    $nome = @{ ok = 'Certo'; pendente = 'Para corrigir'; aviso = 'Depende de você'; na = 'Não se aplica'; erro = 'Não verificado' }
    $fase = @{ feito = 'Feito agora'; falhou = 'Falhou'; pulado = 'Pulado' }
    [void]$sb.Append(@"
<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Relatório do Thausem Turbo Boost</title><style>
:root{color-scheme:light dark}body{font:15px/1.5 'Segoe UI',sans-serif;max-width:980px;margin:32px auto;padding:0 16px}h1{margin-bottom:4px}h2{margin:28px 0 8px}
table{width:100%;border-collapse:collapse}td{padding:8px 10px 8px 0;border-top:1px solid #8884;vertical-align:top}td:first-child{width:120px;font-weight:600}
small{opacity:.75;display:block}.ok,.feito{color:#1a8f55}.aviso,.pendente,.pulado{color:#b86e00}.falhou,.erro{color:#d03b3b}.na{opacity:.6}</style></head><body>
<h1>Relatório do Thausem Turbo Boost</h1><p>$(& $h $script:PC.Nome), $(Get-Date -Format 'dd/MM/yyyy HH:mm')<br>$(& $h "$($script:PC.Modelo) | $($script:PC.Windows)")<br>$(& $h (Get-ResumoPC))</p>
"@)
    if ($Resumo) { [void]$sb.Append("<p><b>$($Resumo.Feitos) correções feitas, $($Resumo.Falhas) falhas.</b> Ponto de restauração: $(& $h $Resumo.PontoRestauracao).</p>") }
    [void]$sb.Append('<h2>Medições</h2><table>')
    foreach ($m in $script:Comparacao) { [void]$sb.Append("<tr><td>$(& $h @{ melhor = 'Melhorou'; pior = 'Piorou'; neutro = '' }[$m.Resultado])</td><td><b>$(& $h $m.Nome)</b><br>$(& $h $m.Texto)</td></tr>") }
    [void]$sb.Append('</table><p><small>Medido no começo desta análise. Compare depois de reiniciar e esperar uns 5 minutos; pequenas variações são normais.</small></p>')
    foreach ($g in $script:Resultados | Group-Object Categoria) {
        [void]$sb.Append("<h2>$(& $h $g.Name)</h2><table>")
        foreach ($r in $g.Group) {
            $c = if ($fase[$r.Fase]) { $r.Fase } else { $r.Estado }
            $rot = if ($fase[$r.Fase]) { $fase[$r.Fase] } elseif ($r.Estado -eq 'pendente' -and $r.Nivel -ne 'auto') { @{ pro = 'Profissional'; maximo = 'Máximo'; extremo = 'Extremo'; opcional = 'Opcional' }[$r.Nivel] } else { $nome[$r.Estado] }
            $extra = (@($r.Nota, $r.Dica) | Where-Object { $_ }) -join ' '
            [void]$sb.Append("<tr><td class=`"$c`">$(& $h $rot)</td><td><b>$(& $h $r.Nome)</b>$(if ($r.Fps) { " ($(& $h $script:TextoFps[$r.Fps]))" })<br>$(& $h $r.Atual)$(if ($extra) { "<br>$(& $h $extra)" })<small>$(& $h $r.Porque)</small></td></tr>")
        }
        [void]$sb.Append('</table>')
    }
    [void]$sb.Append('</body></html>')
    [IO.File]::WriteAllText((Join-Path $script:PastaDados 'relatorios\ultimo.html'), $sb.ToString(), (New-Object Text.UTF8Encoding $false))
}
function Get-ResumoPC {
    $gpu = (@($script:PC.Placas | ForEach-Object Name) -join ' + '); if (-not $gpu) { $gpu = 'vídeo não identificado' }
    "$($script:PC.Cpu) ($($script:PC.Nucleos) núcleos), $($script:PC.Ram) GB de memória, $gpu"
}
