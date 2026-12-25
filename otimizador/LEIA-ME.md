# Thausem Otimizador

Analisa o Windows 11 e corrige com um clique o que dá para corrigir com segurança.
O que depende de você (BIOS, cabo, driver, peça gasta) ele aponta e explica.

## Como usar

1. Se baixou em ZIP: clique com o botão direito no arquivo, **Propriedades**, marque **Desbloquear** e dê OK. Depois, **Extrair tudo**.
2. Abra a pasta `otimizador` e dê dois cliques em **`Otimizar-Windows.bat`**. Clique em **Sim** quando o Windows pedir permissão.
3. A análise começa sozinha. Clique em **Otimizar tudo**.
4. No fim, clique em **Reiniciar agora**.

Os reparos (DISM, SFC, disco) podem demorar bastante. Para pular, desmarque os itens com "(demora)".

## O que ele faz

| Área | Corrige sozinho | Só avisa |
|---|---|---|
| Desempenho | plano e modo de energia, limite do processador, núcleos/memória limitados no boot, serviços essenciais desligados, memória virtual desligada, TRIM, otimização semanal dos discos | |
| Jogos e tela | taxa de atualização do monitor (com confirmação de 20 s), Modo de Jogo, otimizações para jogos em janela | driver antigo, Resizable BAR, placa no slot errado |
| Inicialização | launchers e navegadores que abrem sem precisar | tempo para ligar, reinício pendente |
| Propaganda e rede | apps patrocinados, anúncios, envio de atualizações para a internet, ajuste automático da rede | cabo limitando a 100 Mb |
| Limpeza | temporários, relatórios de erro e instaladores antigos | disco cheio, Windows.old |
| Reparos | arquivos do Windows, erros no disco, componentes antigos, TRIM | |
| Saúde e segurança | definições do Defender | discos, memória sem XMP, um pente só, programas pesados, dispositivos com erro, telas azuis, bateria, versão sem suporte, antivírus, firewall, Secure Boot e TPM |

Itens **opcionais** vêm desmarcados porque têm um lado ruim ou são gosto pessoal: aceleração do mouse,
gravação em segundo plano, inicialização rápida, widgets, pesquisa do Bing, Lixeira, outros programas da inicialização.

## Segurança

- Antes de mudar uma configuração, o valor antigo é gravado em `C:\ProgramData\ThausemOtimizador\historico`. **Desfazer última otimização** devolve tudo, menos o que você mudou depois.
- Também tenta criar um ponto de restauração do Windows.
- Limpezas e reparos não têm volta. A limpeza ignora arquivo recente ou em uso e nunca mexe em Downloads, documentos ou jogos.
- Nada é enviado para a internet. O app só baixa da Microsoft, quando o DISM ou o Defender precisam.

## O que ele não faz, de propósito

- Não desliga Defender, firewall, Windows Update, UAC nem a integridade de memória. O ganho é pequeno ou nenhum, e alguns anticheats exigem essas proteções.
- Não aplica "tweaks" sem efeito comprovado (limpar RAM, `NetworkThrottlingIndex`, limpar o registro, desligar o SysMain).
- Não apaga o cache de shaders: isso causa travadinhas nos jogos.
- Não faz overclock nem mexe na BIOS.

## Pelo terminal (como administrador)

```powershell
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Analisar      # só o diagnóstico
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Automatico    # corrige sem perguntar (-SemReparos pula os demorados)
powershell -ExecutionPolicy Bypass -File app\Otimizador.ps1 -Desfazer      # volta a última otimização
```

## Para quem for mexer no código

`app/itens.ps1` é o catálogo (um bloco por item), `nucleo.ps1` faz as mudanças reversíveis, `motor.ps1` coordena e
`janela.ps1`/`janela.xaml` são a interface. Os `.ps1` precisam ser UTF-8 **com BOM**: sem ele o PowerShell 5.1 estraga os acentos.
Os testes em `testes/` estragam o Windows de propósito e só rodam no CI.
