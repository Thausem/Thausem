// Um item do catálogo: como verifica, como corrige e o que a tela mostra dele.
using System;
using System.Collections.Generic;
using System.ComponentModel;

namespace Thausem;

enum Estado { Ok, Pendente, Aviso, Na, Erro, Medida }
//   Auto      já vem marcado: seguro para qualquer PC e reversível
//   Pro       ajuste de profissional, reversível, com um custo pequeno: marcado no modo Profissional
//   Maximo    troca um recurso ou conforto por leveza: marcado só no modo Máximo
//   Extremo   tira recursos e proteções que custam desempenho: marcado só no modo Extremo
//   Opcional  gosto pessoal ou risco que só a pessoa pode aceitar: nenhum modo marca
//   Aviso     o app não consegue (ou não deve) resolver sozinho: diz o que fazer
enum Nivel { Auto, Pro, Maximo, Extremo, Opcional, Aviso }
enum Fase { Nada, Fazendo, Feito, Falhou, Pulado }
enum Fps { Nada, Alto, Medio, Estavel }
enum Tendencia { Igual, Melhor, Pior }
// Quando o ajuste é feito. O Windows recusa reparos depois que um recurso dele é desligado, por isso existe o Depois.
//   AoLado    demora e não muda configuração: roda junto com os outros
enum Vez { Normal, AoLado, Depois, Fim }
enum Grupo { Fazendo, Falhou, Feito, Fps, Corrigir, Medidas, Voce, Opcional, Certo, Na }

sealed class Resposta
{
    public readonly Estado Estado; public readonly string Atual, Dica, Link;
    public Resposta(Estado estado, string atual, string dica = "", string link = "") { Estado = estado; Atual = atual; Dica = dica; Link = link; }
}

// Um valor de registro que precisa ser X, e o que vale quando ele não existe.
struct Valor
{
    public string Chave, Nome; public object Certo, SemNada;
    public Valor(string chave, string nome, object certo, object semNada) { Chave = chave; Nome = nome; Certo = certo; SemNada = semNada; }
    public bool Ok => Reg.Igual(Reg.Ler(Chave, Nome) ?? SemNada, Certo);
}

sealed class Item : INotifyPropertyChanged
{
    public string Id, Nota = "";
    public string Categoria { get; set; }
    public string Nome { get; set; }
    public string Porque { get; set; }
    public Nivel Nivel = Nivel.Aviso;
    public Fps Fps;
    public Vez Vez;
    public bool Reinicia, Demorado, Definitivo;   // Definitivo = o Desfazer não traz de volta
    public Valor[] Valores = new Valor[0];
    public Func<Resposta> Verificar;
    public Action<Item> Aplicar;

    // Resultado
    public Estado Estado = Estado.Na; public Fase Fase; public Tendencia Tendencia;
    public string Atual = "";
    public string Dica { get; set; } = "";
    public string Link { get; set; } = "";
    public void Receber(Resposta r) { Estado = r.Estado; Atual = r.Atual; Dica = r.Dica; Link = r.Link; }

    // Tela
    public event PropertyChangedEventHandler PropertyChanged;
    public int Ordem; public Grupo Grupo; public long Ms, MsAplicar;
    bool _marcado, _podeMarcar;
    public bool Marcado { get => _marcado; set { _marcado = value; PropertyChanged?.Invoke(this, new(nameof(Marcado))); } }
    public bool PodeMarcar { get => _podeMarcar; set { _podeMarcar = value; PropertyChanged?.Invoke(this, new(nameof(PodeMarcar))); } }
    public void Redesenhar() => PropertyChanged?.Invoke(this, new(""));

    public string Detalhe => Nota == "" ? Atual : Atual == "" ? Nota : $"{Atual.TrimEnd('.')}. {Nota}";
    public string TextoFps => Fps switch { Fps.Alto => "FPS: ganho alto", Fps.Medio => "FPS: ganho médio", Fps.Estavel => "FPS mais estável", _ => "" };
    public string NomeNivel => Nivel switch { Nivel.Auto => "Corrigir", Nivel.Pro => "Profissional", Nivel.Maximo => "Máximo", Nivel.Extremo => "Extremo", _ => "Opcional" };
    public string Situacao => Grupo switch
    {
        Grupo.Fazendo => "Fazendo...", Grupo.Feito => "Feito", Grupo.Falhou => "Não feito", Grupo.Certo => "Certo", Grupo.Na => "",
        Grupo.Voce => Estado == Estado.Erro ? "Não verifiquei" : "Atenção",
        Grupo.Medidas => Tendencia switch { Tendencia.Melhor => "Melhorou", Tendencia.Pior => "Piorou", _ => "" },
        _ => NomeNivel + (Demorado ? " (demora)" : "")
    };
    public string Cor => Grupo switch
    {
        Grupo.Fazendo or Grupo.Fps or Grupo.Corrigir => "#7FB2FF", Grupo.Feito or Grupo.Certo => "#5FD39A", Grupo.Falhou => "#FF8E8E", Grupo.Voce => "#F2C46D",
        Grupo.Medidas when Tendencia == Tendencia.Melhor => "#5FD39A", Grupo.Medidas when Tendencia == Tendencia.Pior => "#FF8E8E", _ => "#A3ABBD"
    };
}
