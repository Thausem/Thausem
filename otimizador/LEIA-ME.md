# Thausem Turbo Boost

Duas coisas num app só: o **Turbo**, que põe o PC em força total enquanto você joga, e a **otimização do Windows 11**, que analisa o sistema, corrige o que está errado, aplica os ajustes de um técnico e **mede antes e depois**.
O que depende de você (BIOS, cabo, driver, peça gasta) ele aponta e explica.

## Como usar

1. Se baixou em ZIP: clique com o botão direito no arquivo, **Propriedades**, marque **Desbloquear** e dê OK. Depois, **Extrair tudo**.
2. Abra a pasta `otimizador` e dê dois cliques em **`Turbo-Boost.bat`**. Clique em **Sim** quando o Windows pedir permissão.
3. Na primeira vez, otimize o Windows: quando a análise terminar, escolha o modo, passe o olho na lista e clique em **Otimizar tudo**.
4. Clique em **Reiniciar agora**. Uns 5 minutos depois de ligar, abra o app de novo para ver as medições de antes e depois.

5. No dia a dia, clique em **Ligar Turbo** antes de jogar, ou marque **Ligar sozinho quando eu abrir um jogo** e esqueça.

Os reparos (DISM, SFC, disco) podem demorar bastante. Para pular, desmarque os itens com "(demora)".

## O Turbo

Enquanto está ligado:

- o processador trabalha em força total (só na tomada; em Ryzen X3D de dois blocos o plano não muda, porque pioraria);
- navegador, launchers, nuvem e parecidos passam para a prioridade baixa e o modo econômico, então o jogo passa na frente. O processo do jogo não é tocado;
- busca, telemetria e downloads do Windows ficam pausados;
- o relógio do Windows trabalha a 0,5 ms, para quadros mais regulares.

Nada é fechado. Discord, OBS, Spotify, som, periféricos, antivírus e anticheat não são tocados. Quando o jogo fecha, ou você desliga,
tudo volta ao que era. Se faltar luz no meio, o app devolve na próxima vez que abrir.

O automático reconhece jogos da Steam, Epic, Xbox, GOG, EA, Ubisoft e Riot, e fica num ícone de raio perto do relógio.
Ele se instala em `C:\Program Files\Thausem Otimizador` e cria a tarefa agendada "Thausem Turbo"; desmarcar a opção remove a tarefa.

O ganho aparece quando algo disputa o processador com o jogo (navegador aberto, download, launcher). Com o PC já ocioso, a diferença é pequena.

## O boost fixo de FPS

Fica valendo sempre, mesmo sem o Turbo. Na lista, vem primeiro, com o quanto cada ajuste pesa: **ganho alto**, **ganho médio** ou **mais estável**
(menos travadinhas, com o FPS médio quase igual). Entram aqui a taxa do monitor, limites do processador, plano de energia, virtualização de segurança e serviços.
O app não abre nem muda nenhum arquivo ou configuração dos jogos.

## Os quatro modos da otimização

| Modo | O que inclui | Custo |
|---|---|---|
| **Seguro** | só o que está errado ou desligado sem motivo | nenhum |
| **Profissional** | tudo do Seguro, mais plano de energia próprio, serviços e tarefas de telemetria, agendador, rede, apps de fábrica | pequeno: um pouco mais de energia, alguns apps da Microsoft a menos |
| **Máximo** | tudo do Profissional, mais busca indexada, animações, avisos de apps fechados e impressão (se não houver impressora) | você perde esses recursos |
| **Extremo** (padrão) | tudo do Máximo, mais virtualização de segurança e plataforma de máquina virtual desligadas, cerca de 30 serviços a menos, jogos fora do antivírus, Copilot e mais apps removidos, nenhum programa abrindo com o Windows | menos proteção e menos recursos; cada item diz o que você perde |

Nenhum modo marca itens **opcionais**: são gosto pessoal ou não compensam, como desligar as proteções Spectre/Meltdown, que em Ryzen recente quase não mudam os jogos.

O Extremo respeita o que o seu PC usa: Bluetooth, leitor de digital, impressora e pastas compartilhadas só são desligados se não existirem aqui.
Se você tem o **FACEIT**, a virtualização de segurança não vem marcada, porque ele a exige de parte dos jogadores.

## O que ele analisa

- **Processador e núcleo:** plano e modo de energia, velocidade mínima e máxima, núcleos dormindo, turbo, limitação por programa, prioridade de jogos, divisão entre programas, limites no boot, integridade de memória.
- **Memória e disco:** memória virtual, compressão, agrupamento de serviços, TRIM, datas de acesso, hibernação, otimização semanal.
- **Serviços e tarefas:** serviços essenciais desligados, serviços dispensáveis, serviços de outros programas, telemetria, Recall, peso do antivírus, impressão, indexação.
- **Jogos e tela:** Hz do monitor (com confirmação de 20 s), Modo de Jogo, jogos em janela, HAGS, interrupções da placa, Resizable BAR e Smart Access Memory, slot, driver, MPO, gravação, mouse.
- **Inicialização:** cada programa que abre com o Windows, inicialização rápida, reinício pendente.
- **Rede:** economia da placa, limite durante áudio, ajuste automático, Nagle, cabo, estabilidade até o roteador, DNS.
- **Tweaks avançados:** temporizador preciso, Fault Tolerant Heap, troca do driver AMD pelo Windows Update, captura da Game Bar, USB que dorme, moderação de interrupções da rede, gravadores de diagnóstico, nomes 8.3, tempo para desligar, destaques da busca, Chrome em segundo plano.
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

- **Não desliga** Defender, firewall, Windows Update nem UAC, e não mexe em Secure Boot nem TPM (Vanguard e FACEIT exigem).
- **Não muda nada nos jogos.**
- **Não desliga o SysMain** nem "limpa a RAM": memória livre não acelera nada, e o Windows a usa para abrir programas mais rápido.
- **Não força temporizadores** (`useplatformclock`, `disabledynamictick`): em processadores atuais costumam piorar. Se achar, desfaz.
- **Não força o driver NVMe nativo**: a Microsoft bloqueou o truque, e ele pode impedir o PC de iniciar no modo de segurança.
- **Não aplica mitos:** `DisablePagingExecutive`, `LargeSystemCache`, `IRQ8Priority`, prioridade de tempo real, desligar o IPv6, "liberar 20% da internet" (QoS), núcleos no msconfig, prioridade fixa por jogo. Não mudam nada no Windows 11 ou pioram.
- **Não limpa o registro** nem o cache de shaders (isso causa travadinhas nos jogos).
- **Não faz overclock** nem mexe na BIOS. O XMP/EXPO, que costuma render mais que qualquer ajuste do Windows, só pode ser ligado lá; o app avisa se estiver desligado.

## Pelo terminal (como administrador)

```powershell
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Analisar                    # só o diagnóstico
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Automatico -Modo extremo    # seguro, profissional, maximo ou extremo (padrão)
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Desfazer                    # volta a última otimização
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Turbo ligar                 # ligar, desligar, automatico ou manual
```

`-SemReparos` pula as etapas demoradas.

## Para quem for mexer no código

`app/itens.ps1`, `app/itens-pro.ps1`, `app/itens-extremo.ps1` e `app/itens-tweaks.ps1` são o catálogo (um bloco por item), `nucleo.ps1` faz as mudanças reversíveis, `medidas.ps1` mede,
`motor.ps1` coordena, `turbo.cs` é o Turbo (processo separado) e `janela.ps1`/`janela.xaml` são a interface. Os `.ps1` precisam ser UTF-8 **com BOM**: sem ele o PowerShell 5.1 estraga os acentos.
Os testes em `testes/` estragam o Windows de propósito e só rodam no CI.
