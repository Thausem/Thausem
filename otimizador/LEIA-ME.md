# Thausem Otimizador

Analisa o Windows 11, corrige o que está errado, aplica os ajustes de um técnico e **mede antes e depois**.
O que depende de você (BIOS, cabo, driver, peça gasta) ele aponta e explica.

## Como usar

1. Se baixou em ZIP: clique com o botão direito no arquivo, **Propriedades**, marque **Desbloquear** e dê OK. Depois, **Extrair tudo**.
2. Abra a pasta `otimizador` e dê dois cliques em **`Otimizar-Windows.bat`**. Clique em **Sim** quando o Windows pedir permissão.
3. Quando a análise terminar, escolha o modo, passe o olho na lista e clique em **Otimizar tudo**.
4. Clique em **Reiniciar agora**. Uns 5 minutos depois de ligar, abra o app de novo para ver as medições de antes e depois.

Os reparos (DISM, SFC, disco) podem demorar bastante. Para pular, desmarque os itens com "(demora)".

## Os três modos

| Modo | O que inclui | Custo |
|---|---|---|
| **Seguro** | só o que está errado ou desligado sem motivo | nenhum |
| **Profissional** (padrão) | tudo do Seguro, mais plano de energia próprio, serviços e tarefas de telemetria, agendador, rede, apps de fábrica | pequeno: um pouco mais de energia, alguns apps da Microsoft a menos |
| **Máximo** | tudo do Profissional, mais busca indexada, animações, avisos de apps fechados e impressão (se não houver impressora) | você perde esses recursos |

Nenhum modo marca itens **opcionais**: são gosto pessoal ou um risco que só você pode aceitar, como a integridade de memória.

## O que ele analisa

- **Processador e núcleo:** plano e modo de energia, velocidade mínima e máxima, núcleos dormindo, turbo, limitação por programa, prioridade de jogos, divisão entre programas, limites no boot, integridade de memória.
- **Memória e disco:** memória virtual, compressão, agrupamento de serviços, TRIM, datas de acesso, hibernação, otimização semanal.
- **Serviços e tarefas:** serviços essenciais desligados, serviços dispensáveis, serviços de outros programas, telemetria, Recall, peso do antivírus, impressão, indexação.
- **Jogos e tela:** Hz do monitor (com confirmação de 20 s), Modo de Jogo, jogos em janela, HAGS, interrupções da placa, GPU certa para cada jogo, Resizable BAR, slot, driver, MPO, gravação, mouse.
- **Inicialização:** cada programa que abre com o Windows, inicialização rápida, reinício pendente.
- **Rede:** economia da placa, limite durante áudio, ajuste automático, Nagle, cabo, estabilidade até o roteador, DNS.
- **Limpeza, apps de fábrica e reparos:** temporários, instaladores antigos, apps que vêm com o Windows, DISM, SFC, erros no disco.
- **Saúde e segurança:** discos, memória sem XMP, um pente só, programas pesados, dispositivos com erro, telas azuis, bateria, versão, atualizações, antivírus, firewall, Secure Boot e TPM.

## As medições

Processos, serviços, memória em uso, programas na inicialização, tempo para ligar, resposta do processador depois de parado,
tempo que o Windows rouba dos programas e leitura aleatória do disco. Diferenças abaixo de 5% aparecem como "sem diferença",
e o app mostra também quando algo **piorou**. Ele não mede FPS: para isso, use o CapFrameX ou o contador do próprio jogo.

## Segurança

- Antes de mudar uma configuração, o valor antigo é gravado em `C:\ProgramData\ThausemOtimizador\historico`. **Desfazer última otimização** devolve tudo, menos o que você mudou depois.
- Também tenta criar um ponto de restauração do Windows.
- Limpezas, reparos e apps removidos não voltam pelo Desfazer. Os apps podem ser instalados de novo pela Microsoft Store.
- A limpeza ignora arquivo recente ou em uso e nunca mexe em Downloads, documentos ou jogos.
- Nada sobre você é enviado. O app usa a internet para baixar reparos e definições da Microsoft e para cronometrar o DNS (consulta sites conhecidos em 1.1.1.1, 8.8.8.8 e 9.9.9.9).

## O que ele não faz, de propósito

- **Não desliga** Defender, firewall, Windows Update, UAC nem as correções do processador (Spectre/Meltdown).
- **Não desliga o SysMain** nem "limpa a RAM": memória livre não acelera nada, e o Windows a usa para abrir programas mais rápido.
- **Não força temporizadores** (`useplatformclock`, `disabledynamictick`): em processadores atuais costumam piorar. Se achar, desfaz.
- **Não limpa o registro** nem o cache de shaders (isso causa travadinhas nos jogos).
- **Não faz overclock** nem mexe na BIOS. O XMP/EXPO, que costuma render mais que qualquer ajuste do Windows, só pode ser ligado lá; o app avisa se estiver desligado.

## Pelo terminal (como administrador)

```powershell
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Analisar                    # só o diagnóstico
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Automatico -Modo maximo     # seguro, profissional (padrão) ou maximo
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Desfazer                    # volta a última otimização
```

`-SemReparos` pula as etapas demoradas.

## Para quem for mexer no código

`app/itens.ps1` e `app/itens-pro.ps1` são o catálogo (um bloco por item), `nucleo.ps1` faz as mudanças reversíveis, `medidas.ps1` mede,
`motor.ps1` coordena e `janela.ps1`/`janela.xaml` são a interface. Os `.ps1` precisam ser UTF-8 **com BOM**: sem ele o PowerShell 5.1 estraga os acentos.
Os testes em `testes/` estragam o Windows de propósito e só rodam no CI.
