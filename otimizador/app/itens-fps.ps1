# Boost fixo de FPS: ajustes dentro dos jogos e quanto cada item do catálogo pesa no FPS.

# alto = pode mudar muito; medio = alguns por cento; estavel = menos travadinhas, FPS médio quase igual.
$script:PesoFps = @{
    cs2video = 'alto'; lolvideo = 'alto'; gpujogos = 'alto'; cpumax = 'alto'; boot = 'alto'; plano = 'alto'; ram = 'alto'
    modo = 'medio'; planopro = 'medio'; memint = 'medio'; hags = 'medio'; gamemode = 'medio'; gravacao = 'medio'; janela = 'medio'; nvidia = 'medio'; driver = 'medio'; pesados = 'medio'
    throttling = 'estavel'; mmcss = 'estavel'; quantum = 'estavel'; msi = 'estavel'; limiterede = 'estavel'; defenderleve = 'estavel'; segundoplano = 'estavel'; edgefundo = 'estavel'; tarefas = 'estavel'; pagefile = 'estavel'
}
function Get-PesoFps([string]$Id) { if ($Id -like 'hz:*') { 'alto' } else { "$($script:PesoFps[$Id])" } }

function Test-JogoAberto([string]$Nome) { [bool]@(Get-Process -Name $Nome -ErrorAction SilentlyContinue).Count }

# Opção do arquivo de vídeo, valor que rende mais, nome no jogo. Só baixa o que está acima; nunca aumenta.
$script:OpcoesCs2 = @(
    @('setting.mat_vsync', 0, 'sincronização vertical'), @('setting.shaderquality', 0, 'detalhe dos sombreadores'),
    @('setting.videocfg_particle_detail', 0, 'detalhe das partículas'), @('setting.videocfg_ao_detail', 0, 'oclusão de ambiente'), @('setting.msaa_samples', 4, 'suavização acima de 4x')
)
function Get-ArquivosCs2 {
    $steam = Get-Reg 'HKLM\SOFTWARE\WOW6432Node\Valve\Steam' 'InstallPath'
    if ($steam) { Get-ChildItem -Path "$steam\userdata\*\730\local\cfg\cs2_video.txt" -File -ErrorAction SilentlyContinue | ForEach-Object FullName }
}
function Get-PendentesCs2 {
    foreach ($a in Get-ArquivosCs2) {
        $t = [IO.File]::ReadAllText($a)
        foreach ($o in $script:OpcoesCs2) {
            $v = Get-OpcaoTexto $t $o[0]; $n = 0
            if ([int]::TryParse($v, [ref]$n) -and $n -gt $o[1]) { [pscustomobject]@{ Arquivo = $a; Opcao = $o[0]; Valor = "$($o[1])"; Nome = $o[2] } }
        }
    }
}

function Get-CatalogoFps {
    if (@(Get-ArquivosCs2).Count) {
        New-ItemApp @{ Id = 'cs2video'; Categoria = 'Jogos e tela'; Nivel = 'pro'; Nome = 'Gráficos do CS2 para mais FPS'
            Porque = 'Baixa no próprio jogo o que pesa e não ajuda a ver o inimigo. Não mexe em resolução, texturas nem sombras, porque a sombra entrega posição. O jogo fica um pouco menos bonito.'
            Verificar = {
                $p = @(Get-PendentesCs2)
                if (-not $p.Count) { return Res 'ok' 'Já no mais leve' }
                $n = @($p | ForEach-Object Nome | Select-Object -Unique) -join ', '
                if (Test-JogoAberto 'cs2') { return Res 'aviso' "Dá para baixar: $n" 'Feche o CS2 e analise de novo: aberto, ele grava por cima.' }
                Res 'pendente' "Dá para baixar: $n"
            }
            Aplicar = {
                if (Test-JogoAberto 'cs2') { throw 'Feche o CS2 e tente de novo.' }
                foreach ($o in Get-PendentesCs2) { Set-OpcaoTexto $o.Arquivo $o.Opcao $o.Valor 'cs2' }
            }
        }
    }
    $lol = @(Get-JogosInstalados | Where-Object { $_ -like '*\Game\League of Legends.exe' })[0]
    if ($lol) {
        New-ItemApp @{ Id = 'lolvideo'; Categoria = 'Jogos e tela'; Nome = 'Gráficos do League of Legends'; Dados = @{ Arquivo = (Join-Path (Split-Path (Split-Path $lol)) 'Config\game.cfg') }
            Porque = 'A Riot guarda essas opções na sua conta e regrava o arquivo, então a troca precisa ser feita dentro do jogo.'
            Verificar = {
                param($i)
                if (-not (Test-Path -LiteralPath $i.Dados.Arquivo)) { return Res 'na' 'O jogo ainda não gravou as configurações' }
                $t = [IO.File]::ReadAllText($i.Dados.Arquivo)
                $f = @(foreach ($o in @('ShadowQuality', 0, 'Sombras em Desativado'), @('EffectsQuality', 1, 'Qualidade dos efeitos em Baixo'), @('EnvironmentQuality', 1, 'Qualidade do ambiente em Baixo'), @('WaitForVerticalSync', 0, 'Sincronização vertical desmarcada')) {
                        if ($t -match "(?m)^$($o[0])=(\d+)" -and [int]$Matches[1] -gt $o[1]) { $o[2] }
                    })
                if ($f.Count) { Res 'aviso' 'Há opções pesadas ligadas' "Numa partida de treino, aperte Esc, abra Vídeo e deixe: $($f -join '; ')." } else { Res 'ok' 'Já no mais leve' }
            }
        }
    }
}
