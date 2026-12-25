# Medições: a prova do que mudou. Cada uma tem nome, unidade e se menor é melhor.
$script:TabelaMedidas = @(
    @('processos', 'Processos abertos', '', 0), @('servicos', 'Serviços rodando', '', 0), @('ramUsadaGB', 'Memória em uso', ' GB', 1),
    @('inicializacao', 'Programas que abrem com o Windows', '', 0), @('boot', 'Tempo para ligar', ' s', 0), @('livreGB', 'Espaço livre no disco do Windows', ' GB', 1),
    @('cpu', 'Resposta do processador depois de parado', ' µs', 0), @('interferencia', 'Tempo que o Windows rouba dos programas', '‰', 1), @('disco', 'Leitura aleatória do disco', ' µs', 0)
)
$script:Medidas = $null

function Get-Medidas {
    Write-Andamento 'Medindo o seu PC (uns 10 segundos)...'
    $m = [ordered]@{ data = (Get-Date).ToString('s') }
    $b = Get-TempoDeBoot; $m.boot = $(if ($b) { $b.Segundos }); $m.dataBoot = $(if ($b) { $b.Data.ToString('s') })
    $so = Get-CimInstance Win32_OperatingSystem
    $m.processos = @(Get-Process).Count
    $m.servicos = @(Get-Service -ErrorAction SilentlyContinue | Where-Object Status -eq 'Running').Count
    $m.ramUsadaGB = [math]::Round(($so.TotalVisibleMemorySize - $so.FreePhysicalMemory) / 1MB, 1)
    $m.inicializacao = @(Get-Inicializacao | Where-Object { Test-InicializacaoLigada $_ }).Count
    $m.livreGB = [math]::Round((New-Object IO.DriveInfo $env:SystemDrive).AvailableFreeSpace / 1GB, 1)
    try { $m.cpu = [math]::Round([Otimizador.Medidor]::RespostaCpu()) } catch { $m.cpu = $null }
    # Melhor de 3: uma tarefa passageira não deve decidir o número.
    try { $m.interferencia = [math]::Round((@(1..3 | ForEach-Object { [Otimizador.Medidor]::Interferencia(800) }) | Measure-Object -Minimum).Minimum, 1) } catch { $m.interferencia = $null }
    try { $m.disco = [math]::Round([Otimizador.Medidor]::Disco4K((Join-Path $script:PastaDados 'teste.tmp'))) } catch { $m.disco = $null }
    $m
}

function Get-MedidasIniciais {
    # Como o PC era antes da otimização mais antiga que ainda está valendo.
    $s = @(Get-Sessoes -ParaDesfazer)
    if ($s.Count) { $s[-1].Dados.medidas }
}

function Get-ComparacaoMedidas {
    $antes = Get-MedidasIniciais
    foreach ($t in $script:TabelaMedidas) {
        $a = $script:Medidas[$t[0]]
        if ($null -eq $a) { continue }
        $f = "N$($t[3])"; $texto = "$($a.ToString($f))$($t[2])"
        $v = if ($antes) { $antes.($t[0]) }
        # O tempo de ligar só compara depois de um reinício novo.
        if ($t[0] -eq 'boot' -and $antes -and $antes.dataBoot -eq $script:Medidas.dataBoot) { $v = $null }
        $r = 'neutro'
        if ($null -ne $v -and [double]$v -gt 0) {
            $texto = "Antes $(([double]$v).ToString($f))$($t[2]), agora $texto"
            $ganho = ([double]$v - [double]$a) / [double]$v; if ($t[0] -eq 'livreGB') { $ganho = -$ganho }
            # Diferença pequena é variação normal, não resultado.
            if ($ganho -ge 0.05) { $r = 'melhor' } elseif ($ganho -le -0.05) { $r = 'pior' }
            $texto += switch ($r) { 'melhor' { " ($([math]::Round(100 * [math]::Abs($ganho)))% melhor)" } 'pior' { " ($([math]::Round(100 * [math]::Abs($ganho)))% pior)" } default { ' (sem diferença)' } }
        }
        [pscustomobject]@{ Id = "medida:$($t[0])"; Nome = $t[1]; Texto = $texto; Resultado = $r }
    }
}
