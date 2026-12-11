// =====================================================================
//  EscapeRoomApi.cs — cliente da API do Backoffice para o Unity 6
//  Copiar para Assets/Scripts/ e colocar num GameObject da cena inicial.
//  Usa apenas JsonUtility (sem pacotes extra). Requer
//  Project Settings > Player > Other Settings > Allow downloads over HTTP.
//
//  FLUXO
//      var api = EscapeRoomApi.Instance;
//      StartCoroutine(api.ObterTurmas(turmas => PreencherDropdown(turmas)));            // GET /api/turmas
//      StartCoroutine(api.ConsultarAluno("29123", a => { if (a.encontrado) Sugerir(a.nome_aluno, a.ano, a.turno); }));
//      StartCoroutine(api.IniciarSessao("Ana Silva", "29123", "1.º Ano", "Turno A", id => Debug.Log(id)));
//      StartCoroutine(api.PerguntaAleatoria(salaId, MostrarPergunta, msg => SalaConcluida()));
//      ...
//      StartCoroutine(api.Finalizar(r => Debug.Log($"{r.pontuacao_total} pts em {r.tempo_formatado}")));
//
//  MOSTRAR UMA PERGUNTA (consoante p.tipo)
//      void MostrarPergunta(PerguntaDTO p) {
//          switch (p.tipo) {
//              case TipoPergunta.EscolhaMultipla:
//              case TipoPergunta.VerdadeiroFalso:    // usar p.opcoes (id_opcao + texto)
//                  break;
//              case TipoPergunta.Correspondencia:    var c = p.Dados<DadosCorrespondencia>();   break;
//              case TipoPergunta.ClassificacaoVD:    var v = p.Dados<DadosClassificacaoVD>();   break;
//              case TipoPergunta.Cofre:              var k = p.Dados<DadosCofre>();             break;
//              case TipoPergunta.Ordenacao:          var o = p.Dados<DadosOrdenacao>();         break;
//          }
//      }
//
//  RESPONDER (uma chamada por tipo; o servidor valida e pontua)
//      api.ResponderOpcao(p.id_pergunta, idOpcao, segundos, cb)                        // escolha múltipla e V/F
//      api.ResponderCorrespondencia(p.id_pergunta, new[]{ new ParTexto{esquerda=..., direita=...} }, segundos, cb)
//      api.ResponderClassificacao(p.id_pergunta, new[]{ new ItemClassificado{texto=..., classificacao="V"} }, segundos, cb)
//      api.ResponderCofre(p.id_pergunta, "12345", segundos, cb)
//      api.ResponderOrdenacao(p.id_pergunta, new[]{ "Método Individual", "Enfermeiro de Referência", "Gestão de Casos" }, segundos, cb)
//
//  NOTAS
//   - Nos desafios (cofre, ordenação, correspondência, V/D) uma resposta só é "correta" se estiver totalmente certa;
//     itens_certos/itens_total dão feedback parcial (0/0 no cofre). Pode repetir-se a tentativa: todas ficam
//     registadas, mas cada pergunta só conta uma vez para a pontuação.
//   - A resposta traz sempre "explicacao": mostre-a só quando fizer sentido (p.ex. quando correta == true).
// =====================================================================
using System;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

// ------------------------------------------------------------------ tipos de pergunta
public static class TipoPergunta
{
    public const string EscolhaMultipla = "escolha_multipla";
    public const string VerdadeiroFalso = "vf";
    public const string Correspondencia = "correspondencia";
    public const string ClassificacaoVD = "classificacao_vd";
    public const string Cofre = "cofre";
    public const string Ordenacao = "ordenacao";
}

// ------------------------------------------------------------------ pergunta (GET pergunta-aleatoria)
[Serializable] public class OpcaoDTO { public int id_opcao; public string texto; }

[Serializable] public class PerguntaDTO
{
    public int id_pergunta;
    public int id_sala;
    public string tipo;            // ver TipoPergunta
    public string enunciado;
    public string tema;
    public string dificuldade;
    public OpcaoDTO[] opcoes;      // só em escolha_multipla e vf (vazio nos desafios)
    public string dados_json;      // só nos desafios: string JSON, ler com Dados<T>()
    public int restantes;

    public bool EhEstruturada =>
        tipo == TipoPergunta.Correspondencia || tipo == TipoPergunta.ClassificacaoVD ||
        tipo == TipoPergunta.Cofre || tipo == TipoPergunta.Ordenacao;

    /// <summary>Converte dados_json na classe do tipo (DadosCorrespondencia, DadosCofre, ...).</summary>
    public T Dados<T>() => JsonUtility.FromJson<T>(dados_json);
}

// ------------------------------------------------------------------ dados_json de cada desafio
[Serializable] public class DadosCorrespondencia
{
    public string titulo, interacao, instrucao;
    public string[] esquerda;      // descrições, por ordem
    public string[] direita;       // métodos, já baralhados
}

[Serializable] public class DadosClassificacaoVD
{
    public string titulo, interacao, instrucao;
    public string[] itens;         // características a classificar
    public string[] opcoes;        // "V", "D"
    public string[] rotulos;       // "Vantagem", "Desvantagem"
}

[Serializable] public class ChaveTeoria { public int algarismo; public string teoria; }

[Serializable] public class DadosCofre
{
    public string titulo, interacao, instrucao;
    public ChaveTeoria[] chave;    // algarismo → teoria
    public string[] ordem_metodos; // um método por posição do código
    public int num_algarismos;
}

[Serializable] public class DadosOrdenacao
{
    public string titulo, interacao, instrucao;
    public string[] cartoes;       // baralhados
}

// ------------------------------------------------------------------ respostas estruturadas (resposta_json)
[Serializable] public class ParTexto { public string esquerda; public string direita; }
[Serializable] public class RespostaCorrespondencia { public ParTexto[] pares; }

[Serializable] public class ItemClassificado { public string texto; public string classificacao; } // "V" ou "D"
[Serializable] public class RespostaClassificacao { public ItemClassificado[] itens; }

[Serializable] public class RespostaCofre { public string codigo; }
[Serializable] public class RespostaOrdenacao { public string[] ordem; }

// ------------------------------------------------------------------ pedidos / respostas da API
[Serializable] public class IniciarSessaoReq { public string nome_aluno; public string numero_aluno; public string ano; public string turno; public string turma; }
[Serializable] public class IniciarSessaoResp { public int id_sessao; public string inicio; public string turma; public string ano; public string turno; }

// GET /api/turmas  →  {"turmas":[{"id":1,"ano":"1.º Ano","turno":"Turno A"}, ...]}
[Serializable] public class TurmaDTO { public int id; public string ano; public string turno; }
[Serializable] public class TurmasResp { public TurmaDTO[] turmas; }

// GET /api/aluno/{numero}  →  {"encontrado":true,"numero_aluno":"..","nome_aluno":"..","ano":"..","turno":".."}  ou  {"encontrado":false}
[Serializable] public class AlunoResp { public bool encontrado; public string numero_aluno; public string nome_aluno; public string ano; public string turno; }

[Serializable] public class ResponderOpcaoReq { public int id_pergunta; public int id_opcao_escolhida; public float tempo_resposta_segundos; }
[Serializable] public class ResponderEstruturadaReq { public int id_pergunta; public string resposta_json; public float tempo_resposta_segundos; }

[Serializable] public class ResponderResp
{
    public bool correta;
    public bool acertou;           // igual a "correta" (nome da versão anterior)
    public string explicacao;
    public int id_opcao_correta;   // 0 nos desafios
    public int itens_certos;       // feedback parcial nos desafios (0/0 no cofre)
    public int itens_total;
    public int pontuacao_atual;
}

[Serializable] public class FinalizarReq { public float tempo_total_segundos; }
[Serializable] public class FinalizarResp
{
    public int id_sessao;
    public int pontuacao_total;
    public int tempo_total_segundos;
    public string tempo_formatado;
    public int total_respostas;
    public int total_certas;
}

// ------------------------------------------------------------------ cliente
public class EscapeRoomApi : MonoBehaviour
{
    public static EscapeRoomApi Instance { get; private set; }

    [Tooltip("Endereço do servidor FastAPI (sem barra final). Num build WebGL servido pelo próprio servidor " +
             "(jogo em '/'), deixar vazio ou 'http://localhost:8000': usa-se automaticamente a origem da página.")]
    public string baseUrl = "http://localhost:8000";

    /// <summary>URL base efetivamente usado. No WebGL (fora do Editor) usa a origem da página.</summary>
    private string UrlBase()
    {
#if UNITY_WEBGL && !UNITY_EDITOR
        if (string.IsNullOrEmpty(baseUrl) || baseUrl.Contains("localhost") || baseUrl.Contains("127.0.0.1"))
            return new Uri(Application.absoluteURL).GetLeftPart(UriPartial.Authority);
#endif
        return (baseUrl ?? "").TrimEnd('/');
    }

    /// <summary>Sessão atual (0 = nenhuma).</summary>
    public int IdSessao { get; private set; }

    /// <summary>Turma registada na sessão atual ("&lt;ano&gt; - &lt;turno&gt;").</summary>
    public string Turma { get; private set; }
    public string Ano { get; private set; }
    public string Turno { get; private set; }

    /// <summary>IDs das perguntas já mostradas nesta sessão (para não repetir).</summary>
    public readonly List<int> PerguntasVistas = new List<int>();

    private float inicioSessao;

    private void Awake()
    {
        if (Instance != null && Instance != this) { Destroy(gameObject); return; }
        Instance = this;
        DontDestroyOnLoad(gameObject);
    }

    // ---------------------------------------------------------------- sessão
    /// <summary>Anos e turnos ativos (geridos no backoffice) para o aluno escolher.</summary>
    public IEnumerator ObterTurmas(Action<TurmaDTO[]> ok, Action<string> erro = null)
        => Enviar("GET", "/api/turmas", null,
            json => ok?.Invoke(JsonUtility.FromJson<TurmasResp>(json).turmas ?? new TurmaDTO[0]), erro);

    /// <summary>Procura o aluno pelo número (sessão mais recente). Se !encontrado, o jogo pede nome/ano/turno.</summary>
    public IEnumerator ConsultarAluno(string numeroAluno, Action<AlunoResp> ok, Action<string> erro = null)
        => Enviar("GET", "/api/aluno/" + UnityWebRequest.EscapeURL((numeroAluno ?? "").Trim()), null,
            json => ok?.Invoke(JsonUtility.FromJson<AlunoResp>(json)), erro);

    /// <summary>Inicia a sessão com ano e turno (recomendado). O servidor regista a turma como "ano - turno".</summary>
    public IEnumerator IniciarSessao(string nome, string numero, string ano, string turno, Action<int> ok, Action<string> erro = null)
        => IniciarSessaoInterno(nome, numero, ano, turno, "", ok, erro);

    /// <summary>Inicia a sessão só com a turma (legado; "" → o servidor regista "Sem turma").</summary>
    public IEnumerator IniciarSessao(string nome, string numero, string turma, Action<int> ok, Action<string> erro = null)
        => IniciarSessaoInterno(nome, numero, "", "", turma, ok, erro);

    private IEnumerator IniciarSessaoInterno(string nome, string numero, string ano, string turno, string turma,
                                             Action<int> ok, Action<string> erro)
    {
        var body = JsonUtility.ToJson(new IniciarSessaoReq
        {
            nome_aluno = nome, numero_aluno = numero ?? "", ano = ano ?? "", turno = turno ?? "", turma = turma ?? ""
        });
        yield return Enviar("POST", "/api/sessao/iniciar", body, json =>
        {
            var r = JsonUtility.FromJson<IniciarSessaoResp>(json);
            IdSessao = r.id_sessao;
            Turma = r.turma; Ano = r.ano; Turno = r.turno;
            PerguntasVistas.Clear();
            inicioSessao = Time.realtimeSinceStartup;
            ok?.Invoke(r.id_sessao);
        }, erro);
    }

    /// <summary>Versão sem turma (compatível com a versão anterior do cliente).</summary>
    public IEnumerator IniciarSessao(string nome, string numero, Action<int> ok, Action<string> erro = null)
        => IniciarSessao(nome, numero, "", ok, erro);

    public IEnumerator Finalizar(Action<FinalizarResp> ok, Action<string> erro = null)
    {
        float total = Time.realtimeSinceStartup - inicioSessao;
        var body = JsonUtility.ToJson(new FinalizarReq { tempo_total_segundos = total });
        yield return Enviar("POST", $"/api/sessao/{IdSessao}/finalizar", body,
            json => ok?.Invoke(JsonUtility.FromJson<FinalizarResp>(json)), erro);
    }

    // ---------------------------------------------------------------- perguntas
    /// <summary>Pede uma pergunta aleatória da sala. Chama <paramref name="semPerguntas"/> quando a sala já não tem mais (404).</summary>
    public IEnumerator PerguntaAleatoria(int idSala, Action<PerguntaDTO> ok, Action<string> semPerguntas = null)
    {
        string url = $"/api/sala/{idSala}/pergunta-aleatoria?excluir={string.Join(",", PerguntasVistas)}";
        yield return Enviar("GET", url, null, json =>
        {
            var p = JsonUtility.FromJson<PerguntaDTO>(json);
            PerguntasVistas.Add(p.id_pergunta);
            ok?.Invoke(p);
        }, semPerguntas);
    }

    // ---------------------------------------------------------------- respostas
    /// <summary>Escolha múltipla e Verdadeiro/Falso.</summary>
    public IEnumerator ResponderOpcao(int idPergunta, int idOpcao, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
    {
        var body = JsonUtility.ToJson(new ResponderOpcaoReq
        {
            id_pergunta = idPergunta, id_opcao_escolhida = idOpcao, tempo_resposta_segundos = tempoSegundos
        });
        yield return EnviarResposta(body, ok, erro);
    }

    /// <summary>Nome usado na versão anterior; equivale a <see cref="ResponderOpcao"/>.</summary>
    public IEnumerator Responder(int idPergunta, int idOpcao, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
        => ResponderOpcao(idPergunta, idOpcao, tempoSegundos, ok, erro);

    /// <summary>Desafio de correspondência: todos os pares ligados pelo jogador.</summary>
    public IEnumerator ResponderCorrespondencia(int idPergunta, ParTexto[] pares, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
        => ResponderEstruturada(idPergunta, JsonUtility.ToJson(new RespostaCorrespondencia { pares = pares }), tempoSegundos, ok, erro);

    /// <summary>Desafio Vantagem/Desvantagem: classificacao = "V" ou "D" para cada item.</summary>
    public IEnumerator ResponderClassificacao(int idPergunta, ItemClassificado[] itens, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
        => ResponderEstruturada(idPergunta, JsonUtility.ToJson(new RespostaClassificacao { itens = itens }), tempoSegundos, ok, erro);

    /// <summary>Cofre: código como texto (ex.: "12345"; os zeros à esquerda contam).</summary>
    public IEnumerator ResponderCofre(int idPergunta, string codigo, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
        => ResponderEstruturada(idPergunta, JsonUtility.ToJson(new RespostaCofre { codigo = codigo }), tempoSegundos, ok, erro);

    /// <summary>Ordenação: textos dos cartões pela ordem escolhida pelo jogador.</summary>
    public IEnumerator ResponderOrdenacao(int idPergunta, string[] ordem, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
        => ResponderEstruturada(idPergunta, JsonUtility.ToJson(new RespostaOrdenacao { ordem = ordem }), tempoSegundos, ok, erro);

    /// <summary>Resposta estruturada já serializada (resposta_json é enviado como string JSON).</summary>
    public IEnumerator ResponderEstruturada(int idPergunta, string respostaJson, float tempoSegundos, Action<ResponderResp> ok, Action<string> erro = null)
    {
        var body = JsonUtility.ToJson(new ResponderEstruturadaReq
        {
            id_pergunta = idPergunta, resposta_json = respostaJson, tempo_resposta_segundos = tempoSegundos
        });
        yield return EnviarResposta(body, ok, erro);
    }

    // ---------------------------------------------------------------- HTTP
    private IEnumerator EnviarResposta(string body, Action<ResponderResp> ok, Action<string> erro)
        => Enviar("POST", $"/api/sessao/{IdSessao}/responder", body,
            json => ok?.Invoke(JsonUtility.FromJson<ResponderResp>(json)), erro);

    private IEnumerator Enviar(string metodo, string caminho, string jsonBody, Action<string> ok, Action<string> erro)
    {
        using var req = new UnityWebRequest(UrlBase() + caminho, metodo);
        if (jsonBody != null)
        {
            req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(jsonBody));
            req.SetRequestHeader("Content-Type", "application/json");
        }
        req.downloadHandler = new DownloadHandlerBuffer();
        req.timeout = 10;

        yield return req.SendWebRequest();

        if (req.result == UnityWebRequest.Result.Success)
            ok?.Invoke(req.downloadHandler.text);
        else
        {
            string msg = $"{req.responseCode} {req.error}: {req.downloadHandler?.text}";
            Debug.LogWarning($"[EscapeRoomApi] {metodo} {caminho} -> {msg}");
            erro?.Invoke(msg);
        }
    }
}
