# Abre o app pelo .bat, clica nos botões como uma pessoa e fotografa. SÓ no CI.
param([string]$Fotos = "$env:RUNNER_TEMP\fotos")
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'Este teste otimiza o Windows de verdade. Use apenas no CI.' }
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
Add-Type -Namespace Win -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);'
New-Item -ItemType Directory $Fotos -Force | Out-Null
$A = [Windows.Automation.AutomationElement]; $E = [Windows.Automation.TreeScope]

# Caminho com espaço, acento e parênteses, como numa Área de Trabalho de verdade.
$pasta = Join-Path $env:RUNNER_TEMP 'Área de Trabalho (1)'
Copy-Item "$PSScriptRoot\.." $pasta -Recurse
# Reparos demorados têm teste próprio: aqui já constam como feitos.
. "$PSScriptRoot\..\app\carregar.ps1"
foreach ($m in 'integridade', 'chkdsk', 'componentes', 'retrim') { Set-Marca $m 'ok' 'Verificados' }
& reg.exe add 'HKCU\Software\Microsoft\Windows\CurrentVersion\Run' /v Steam /d 'C:\Steam\steam.exe' /f | Out-Null

function Foto([string]$Nome) {
    $t = [Windows.Forms.Screen]::PrimaryScreen.Bounds
    $b = New-Object Drawing.Bitmap $t.Width, $t.Height; $g = [Drawing.Graphics]::FromImage($b)
    $g.CopyFromScreen(0, 0, 0, 0, $b.Size); $b.Save("$Fotos\$Nome.png"); $g.Dispose(); $b.Dispose()
}
function Achar($Raiz, [string]$Prop, [string]$Valor) { $Raiz.FindFirst($E::Descendants, (New-Object Windows.Automation.PropertyCondition ($A::$Prop), $Valor)) }
function Esperar([scriptblock]$Cond, [int]$Seg, [string]$Que) {
    $fim = (Get-Date).AddSeconds($Seg)
    while ((Get-Date) -lt $fim) { $r = & $Cond; if ($r) { return $r }; Start-Sleep -Milliseconds 300 }
    Foto 'erro'; throw "Demorou demais: $Que"
}
function Clicar($El) { $El.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }
function Titulo { (Achar $janela 'AutomationIdProperty' 'Titulo').Current.Name }

& cmd.exe /c "`"$pasta\Turbo-Boost.bat`""
if ($LASTEXITCODE -ne 0) { throw "O .bat falhou: $LASTEXITCODE" }
$janela = Esperar { $A::RootElement.FindFirst($E::Children, (New-Object Windows.Automation.PropertyCondition ($A::NameProperty), 'Thausem Turbo Boost')) } 60 'a janela abrir'
Start-Sleep 1; Foto '1-analisando'
$bt = Esperar { $x = Achar $janela 'AutomationIdProperty' 'Otimizar'; if ($x -and $x.Current.IsEnabled) { $x } } 180 'a análise terminar'
Write-Host "Depois da análise: $(Titulo) | $($bt.Current.Name)"; Foto '2-analisado'
if ((Titulo) -notmatch 'para fazer') { throw 'Deveria haver ajustes para fazer' }
function Modo([string]$Id) { (Achar $janela 'AutomationIdProperty' $Id).GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select(); Start-Sleep 1; [int]([regex]::Match((Titulo), '\d+').Value) }
$s = Modo 'ModoSeguro'; $m = Modo 'ModoMaximo'; Foto '2b-maximo'; $p = Modo 'ModoProfissional'; $x = Modo 'ModoExtremo'; Foto '2c-extremo'
Write-Host "Seguro $s, profissional $p, máximo $m, extremo $x"
if (-not ($s -lt $p -and $p -lt $m -and $m -lt $x)) { throw 'Os modos deveriam crescer' }
Clicar $bt; Start-Sleep 2; Foto '3-otimizando'
Esperar { (Titulo) -match 'correç(ão|ões) feita' } 400 'a otimização terminar' | Out-Null
$t = Titulo; Write-Host "Depois de otimizar: $t"; Foto '4-pronto'
if ($t -notmatch '^Pronto') { [regex]::Matches([IO.File]::ReadAllText("$($script:PastaDados)\relatorios\ultimo.html"), '(?s)<tr><td class="falhou.*?</tr>') | ForEach-Object { Write-Host $_.Value }; throw "Esperava 'Pronto', veio: $t" }

# Invoke num botão que abre caixa de mensagem só volta quando ela fecha: clica por outro processo.
$j = Start-Job { param($h) Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    $w = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]$h)
    $b = $w.FindFirst('Descendants', (New-Object Windows.Automation.PropertyCondition ([Windows.Automation.AutomationElement]::AutomationIdProperty), 'Desfazer'))
    $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() } -ArgumentList $janela.Current.NativeWindowHandle
$sim = Esperar { $x = Achar $janela 'ClassNameProperty' '#32770'; if ($x) { Achar $x 'AutomationIdProperty' '6' } } 60 'a pergunta do desfazer'   # 6 = IDYES
Foto '5-pergunta'; [void][Win.U]::PostMessage([IntPtr]$sim.Current.NativeWindowHandle, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero)   # BM_CLICK
Esperar { (Titulo) -match '^Desfeito' -and (Achar $janela 'AutomationIdProperty' 'Analisar').Current.IsEnabled } 180 'desfazer' | Out-Null
Write-Host "Depois de desfazer: $(Titulo)"; Foto '6-desfeito'
Remove-Job $j -Force
$tb = Achar $janela 'AutomationIdProperty' 'Turbo'; Clicar $tb
Esperar { (Achar $janela 'AutomationIdProperty' 'TurboTitulo').Current.Name -match '^Turbo ligado' } 60 'o Turbo ligar' | Out-Null
Start-Sleep 2; Foto '7-turbo'; Write-Host (Achar $janela 'AutomationIdProperty' 'TurboTexto').Current.Name
Clicar $tb; Esperar { (Achar $janela 'AutomationIdProperty' 'TurboTitulo').Current.Name -eq 'Turbo desligado' } 40 'o Turbo desligar' | Out-Null
$janela.GetCurrentPattern([Windows.Automation.WindowPattern]::Pattern).Close()
Esperar { -not @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object CommandLine -like '*Otimizador.ps1*').Count } 30 'o app fechar' | Out-Null
Write-Host 'Janela: tudo certo'
