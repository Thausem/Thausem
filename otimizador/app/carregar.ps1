# Carrega tudo. Usado pelo app e pelo processo de trabalho da janela.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if (-not ('Otimizador.Linha' -as [type])) { Add-Type -TypeDefinition ([IO.File]::ReadAllText("$PSScriptRoot\nativo.cs")) }
. "$PSScriptRoot\nucleo.ps1"
. "$PSScriptRoot\itens.ps1"
. "$PSScriptRoot\itens-pro.ps1"
. "$PSScriptRoot\itens-extremo.ps1"
. "$PSScriptRoot\itens-tweaks.ps1"
. "$PSScriptRoot\medidas.ps1"
. "$PSScriptRoot\motor.ps1"
. "$PSScriptRoot\turbo-controle.ps1"
Initialize-PastaDados
