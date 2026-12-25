# Abre o app, clica nos botões como uma pessoa e fotografa.
. "$PSScriptRoot\comum.ps1"
$Fotos = "$env:RUNNER_TEMP\fotos"; New-Item -ItemType Directory $Fotos -Force | Out-Null
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
Add-Type -Namespace Win -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);'
$A = [Windows.Automation.AutomationElement]; $E = [Windows.Automation.TreeScope]

# Caminho com espaço, acento e parênteses, como numa Área de Trabalho de verdade.
$pasta = Join-Path $env:RUNNER_TEMP 'Área de Trabalho (1)'; New-Item -ItemType Directory $pasta -Force | Out-Null; Copy-Item $exe $pasta
# Reparos demorados têm teste próprio: aqui já constam como feitos.
New-Item -ItemType Directory $dados -Force | Out-Null
$feito = @{ data = (Get-Date -Format s); resultado = 'ok'; texto = 'Verificados' }; [IO.File]::WriteAllText("$dados\marcas.json", (@{ integridade = $feito; chkdsk = $feito; componentes = $feito; retrim = $feito } | ConvertTo-Json))
Escrever 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' 'Steam' 'C:\Steam\steam.exe' 'String'

function Foto([string]$Nome) {
    $t = [Windows.Forms.Screen]::PrimaryScreen.Bounds; $b = New-Object Drawing.Bitmap $t.Width, $t.Height; $g = [Drawing.Graphics]::FromImage($b)
    $g.CopyFromScreen(0, 0, 0, 0, $b.Size); $b.Save("$Fotos\$Nome.png"); $g.Dispose(); $b.Dispose()
}
function Achar($Raiz, [string]$Prop, [string]$Valor) { $Raiz.FindFirst($E::Descendants, (New-Object Windows.Automation.PropertyCondition ($A::$Prop), $Valor)) }
function Ate([scriptblock]$Cond, [int]$Seg, [string]$Que) {
    $fim = (Get-Date).AddSeconds($Seg); while ((Get-Date) -lt $fim) { $r = & $Cond; if ($r) { return $r }; Start-Sleep -Milliseconds 200 }
    Foto 'erro'; if (Test-Path "$dados\relatorios\erro.txt") { Write-Host ([IO.File]::ReadAllText("$dados\relatorios\erro.txt")) }; throw "Demorou demais: $Que"
}
function Clicar($El) { $El.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }
function Nome([string]$Id) { (Achar $janela 'AutomationIdProperty' $Id).Current.Name }

$rel = [Diagnostics.Stopwatch]::StartNew(); $proc = Start-Process "$pasta\Turbo-Boost.exe" -PassThru
$janela = Ate { $A::RootElement.FindFirst($E::Children, (New-Object Windows.Automation.PropertyCondition ($A::NameProperty), 'Thausem Turbo Boost')) } 60 'a janela abrir'
Write-Host "Janela aberta em $([math]::Round($rel.Elapsed.TotalSeconds, 1)) s"; Start-Sleep 1; Foto '1-analisando'
$bt = Ate { $x = Achar $janela 'AutomationIdProperty' 'Otimizar'; if ($x -and $x.Current.IsEnabled) { $x } } 180 'a análise terminar'
$proc.Refresh(); Write-Host "Análise na tela em $([math]::Round($rel.Elapsed.TotalSeconds, 1)) s: $(Nome 'Titulo') | $($bt.Current.Name) | $(Nome 'Andamento') | $([math]::Round($proc.PrivateMemorySize64 / 1MB)) MB"; Foto '2-analisado'
if ((Nome 'Titulo') -notmatch 'para fazer') { throw 'Deveria haver ajustes para fazer' }
# Uma segunda abertura só traz a primeira para a frente.
$dois = Start-Process "$pasta\Turbo-Boost.exe" -PassThru; [void]$dois.Handle; if (-not $dois.WaitForExit(15000) -or $dois.ExitCode) { throw 'A segunda abertura deveria sair sozinha' }
function Modo([string]$Id) { (Achar $janela 'AutomationIdProperty' $Id).GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select(); Start-Sleep 1; [int]([regex]::Match((Nome 'Titulo'), '\d+').Value) }
$s = Modo 'ModoSeguro'; $m = Modo 'ModoMaximo'; Foto '2b-maximo'; $p = Modo 'ModoProfissional'; $x = Modo 'ModoExtremo'; Foto '2c-extremo'
Write-Host "Seguro $s, profissional $p, máximo $m, extremo $x"; if (-not ($s -lt $p -and $p -lt $m -and $m -lt $x)) { throw 'Os modos deveriam crescer' }
Clicar $bt; Start-Sleep 2; Foto '3-otimizando'
Ate { (Nome 'Titulo') -match 'correç(ão|ões) feita' } 400 'a otimização terminar' | Out-Null
$t = Nome 'Titulo'; Write-Host "Depois de otimizar: $t. $(Nome 'Andamento')"; Foto '4-pronto'
if ($t -notmatch '^Pronto') { [regex]::Matches([IO.File]::ReadAllText("$dados\relatorios\ultimo.html"), '(?s)<tr><td class="falhou.*?</tr>') | ForEach-Object { Write-Host $_.Value }; throw "Esperava 'Pronto', veio: $t" }

# Invoke num botão que abre caixa de mensagem só volta quando ela fecha: clica por outro processo.
$j = Start-Job { param($h) Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    $w = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]$h)
    $b = $w.FindFirst('Descendants', (New-Object Windows.Automation.PropertyCondition ([Windows.Automation.AutomationElement]::AutomationIdProperty), 'Desfazer'))
    $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() } -ArgumentList $janela.Current.NativeWindowHandle
$sim = Ate { $x = Achar $janela 'ClassNameProperty' '#32770'; if ($x) { Achar $x 'AutomationIdProperty' '6' } } 60 'a pergunta do desfazer'   # 6 = IDYES
Foto '5-pergunta'; [void][Win.U]::PostMessage([IntPtr]$sim.Current.NativeWindowHandle, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero)   # BM_CLICK
Ate { (Nome 'Titulo') -match '^Desfeito' -and (Achar $janela 'AutomationIdProperty' 'Analisar').Current.IsEnabled } 180 'desfazer' | Out-Null
Write-Host "Depois de desfazer: $(Nome 'Titulo'). $(Nome 'Andamento')"; Foto '6-desfeito'; Remove-Job $j -Force
if ((Nome 'Titulo') -notmatch 'Desfeito: [1-9]') { throw 'Nada foi desfeito' }

$tb = Achar $janela 'AutomationIdProperty' 'Turbo'; $rel.Restart(); Clicar $tb
Ate { (Nome 'TurboTitulo') -match '^Turbo ligado' } 60 'o Turbo ligar' | Out-Null; Write-Host "Turbo ligado em $([math]::Round($rel.Elapsed.TotalSeconds, 1)) s (instalação incluída): $(Nome 'TurboTexto')"; Start-Sleep 1; Foto '7-turbo'
if ((Achar $janela 'AutomationIdProperty' 'Analisar').Current.IsEnabled) { throw 'Com o Turbo ligado não se analisa' }
Clicar $tb; Ate { (Nome 'TurboTitulo') -eq 'Turbo desligado' } 40 'o Turbo desligar' | Out-Null
if (-not (Achar $janela 'AutomationIdProperty' 'Analisar').Current.IsEnabled) { Start-Sleep 1; if (-not (Achar $janela 'AutomationIdProperty' 'Analisar').Current.IsEnabled) { throw 'O botão Analisar deveria voltar' } }
$janela.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern).Close(); if (-not $proc.WaitForExit(30000)) { throw 'O app não fechou' }
if (Test-Path "$dados\relatorios\erro.txt") { throw ([IO.File]::ReadAllText("$dados\relatorios\erro.txt")) }
Write-Host 'Janela: tudo certo'
