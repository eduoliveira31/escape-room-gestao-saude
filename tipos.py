"""
Tipos de perguntas/desafios do Escape Room: validação da configuração (dados_json),
avaliação das respostas estruturadas (resposta_json) e resumos legíveis para o backoffice.

Tipos:
  escolha_multipla  opções na tabela `opcoes` (3 ou 4, uma correta)
  vf                opções "Verdadeiro"/"Falso" na tabela `opcoes`
  correspondencia   dados_json: {"pares": [{"esquerda": ..., "direita": ...}, ...]}
  classificacao_vd  dados_json: {"itens": [{"texto": ..., "correta": "V"|"D"}, ...]}
  cofre             dados_json: {"chave": [{"algarismo": 1, "teoria": ...}], "ordem_metodos": [...], "codigo": "12345"}
  ordenacao         dados_json: {"cartoes": [...baralhados...], "ordem_correta": [...]}

Os tipos estruturados aceitam ainda "titulo", "interacao" e "instrucao" (textos de apoio para o jogo).
"""

import json
import random

TIPOS = {
    "escolha_multipla": "Escolha múltipla",
    "vf": "Verdadeiro/Falso",
    "correspondencia": "Correspondência",
    "classificacao_vd": "Classificação V/D",
    "cofre": "Cofre (código)",
    "ordenacao": "Ordenação",
}
TIPOS_COM_OPCOES = ("escolha_multipla", "vf")
TIPOS_ESTRUTURADOS = ("correspondencia", "classificacao_vd", "cofre", "ordenacao")


class RespostaInvalida(ValueError):
    """A resposta enviada pelo cliente não tem o formato esperado para o tipo."""


def _s(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def _n(v) -> str:
    return _s(v).casefold()


def carregar(texto):
    """Converte texto JSON em objeto Python (None se vazio ou inválido)."""
    if texto is None or texto == "":
        return None
    if isinstance(texto, (dict, list)):
        return texto
    try:
        return json.loads(texto)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
#  Validação da configuração (dados_json)
# ---------------------------------------------------------------------------

def validar_dados(tipo: str, d) -> list:
    """Devolve a lista de erros (vazia se a configuração é válida)."""
    if tipo not in TIPOS_ESTRUTURADOS:
        return []
    if not isinstance(d, dict):
        return ["Os dados do desafio estão em falta ou são inválidos."]
    erros = []

    if tipo == "correspondencia":
        pares = d.get("pares")
        if not isinstance(pares, list) or not 2 <= len(pares) <= 8:
            return ["A correspondência precisa de 2 a 8 pares."]
        if not all(isinstance(p, dict) and _s(p.get("esquerda")) and _s(p.get("direita")) for p in pares):
            return ["Todos os pares precisam de texto à esquerda e à direita."]
        esq = [_n(p["esquerda"]) for p in pares]
        dire = [_n(p["direita"]) for p in pares]
        if len(set(esq)) != len(esq) or len(set(dire)) != len(dire):
            erros.append("Os itens da esquerda não podem repetir-se, nem os da direita.")

    elif tipo == "classificacao_vd":
        itens = d.get("itens")
        if not isinstance(itens, list) or not 1 <= len(itens) <= 10:
            return ["A classificação precisa de 1 a 10 itens."]
        if not all(isinstance(i, dict) and _s(i.get("texto")) and i.get("correta") in ("V", "D") for i in itens):
            return ["Cada item precisa de texto e de uma classificação correta (V ou D)."]
        textos = [_n(i["texto"]) for i in itens]
        if len(set(textos)) != len(textos):
            erros.append("Os itens não podem ter textos repetidos.")

    elif tipo == "cofre":
        chave, ordem, codigo = d.get("chave"), d.get("ordem_metodos"), _s(d.get("codigo"))
        if (not isinstance(chave, list) or not 2 <= len(chave) <= 9
                or not all(isinstance(c, dict) and _s(c.get("teoria")) and isinstance(c.get("algarismo"), int) for c in chave)):
            return ["A chave precisa de 2 a 9 teorias, cada uma com o seu algarismo."]
        algs = [c["algarismo"] for c in chave]
        if sorted(algs) != list(range(1, len(chave) + 1)):
            erros.append("Os algarismos da chave têm de ser 1, 2, 3… sem repetições.")
        if not isinstance(ordem, list) or not ordem or not all(_s(x) for x in ordem):
            erros.append("Indique a ordem dos métodos (um por algarismo do código).")
        if not codigo.isdigit():
            erros.append("O código deve ter apenas algarismos.")
        elif isinstance(ordem, list) and len(codigo) != len(ordem):
            erros.append("O código deve ter tantos algarismos como métodos na ordem.")
        elif any(int(ch) not in algs for ch in codigo):
            erros.append("O código só pode usar algarismos que existam na chave.")

    elif tipo == "ordenacao":
        ordem, cartoes = d.get("ordem_correta"), d.get("cartoes")
        if not isinstance(ordem, list) or not 2 <= len(ordem) <= 8 or not all(_s(x) for x in ordem):
            return ["A ordenação precisa de 2 a 8 cartões com texto."]
        if len({_n(x) for x in ordem}) != len(ordem):
            erros.append("Os cartões não podem ter textos repetidos.")
        if not isinstance(cartoes, list) or sorted(_n(x) for x in cartoes) != sorted(_n(x) for x in ordem):
            erros.append("Os cartões têm de ser os mesmos itens da ordem correta.")

    return erros


# ---------------------------------------------------------------------------
#  Versão enviada ao cliente (Unity) — nunca inclui a solução
# ---------------------------------------------------------------------------

def _base(d: dict) -> dict:
    return {"titulo": _s(d.get("titulo")), "interacao": _s(d.get("interacao")), "instrucao": _s(d.get("instrucao"))}


def _baralhar_diferente(itens, referencia) -> list:
    """Baralha `itens`, evitando (quando possível) que fiquem na ordem de `referencia`."""
    itens = list(itens)
    if len(itens) < 2:
        return itens
    ref = [_n(x) for x in referencia]
    for _ in range(50):
        random.shuffle(itens)
        if [_n(x) for x in itens] != ref:
            break
    return itens


def dados_para_cliente(tipo: str, d: dict) -> dict:
    out = _base(d)
    if tipo == "correspondencia":
        pares = d["pares"]
        out["esquerda"] = [_s(p["esquerda"]) for p in pares]
        out["direita"] = _baralhar_diferente([_s(p["direita"]) for p in pares], [p["direita"] for p in pares])
    elif tipo == "classificacao_vd":
        out["itens"] = [_s(i["texto"]) for i in d["itens"]]
        out["opcoes"] = ["V", "D"]
        out["rotulos"] = ["Vantagem", "Desvantagem"]
    elif tipo == "cofre":
        out["chave"] = [{"algarismo": c["algarismo"], "teoria": _s(c["teoria"])} for c in d["chave"]]
        out["ordem_metodos"] = [_s(x) for x in d["ordem_metodos"]]
        out["num_algarismos"] = len(_s(d["codigo"]))
    elif tipo == "ordenacao":
        out["cartoes"] = _baralhar_diferente([_s(x) for x in d["cartoes"]], d["ordem_correta"])
    return out


# ---------------------------------------------------------------------------
#  Avaliação de respostas estruturadas
# ---------------------------------------------------------------------------

def avaliar(tipo: str, d: dict, resposta) -> tuple:
    """
    Devolve (correta, itens_certos, itens_total).
    No cofre não há feedback parcial (certos = total = 0) para não permitir adivinhar o código.
    Lança RespostaInvalida se o formato de `resposta` não corresponder ao tipo.
    """
    if not isinstance(resposta, dict):
        raise RespostaInvalida("resposta_json tem de ser um objeto JSON.")

    if tipo == "correspondencia":
        lista = resposta.get("pares")
        if not isinstance(lista, list) or not lista:
            raise RespostaInvalida('Formato esperado: {"pares": [{"esquerda": "...", "direita": "..."}]}.')
        esperado = {_n(p["esquerda"]): _n(p["direita"]) for p in d["pares"]}
        direitas = set(esperado.values())
        ligadas = {}
        for p in lista:
            if not isinstance(p, dict):
                raise RespostaInvalida("Cada par tem de ser um objeto com 'esquerda' e 'direita'.")
            esq, dire = _n(p.get("esquerda")), _n(p.get("direita"))
            if esq not in esperado:
                raise RespostaInvalida(f"Item da esquerda desconhecido: {_s(p.get('esquerda'))!r}.")
            if dire not in direitas:
                raise RespostaInvalida(f"Opção da direita desconhecida: {_s(p.get('direita'))!r}.")
            ligadas[esq] = dire  # se repetido, prevalece a última ligação
        certos = sum(1 for k, v in ligadas.items() if esperado[k] == v)
        return certos == len(esperado), certos, len(esperado)

    if tipo == "classificacao_vd":
        lista = resposta.get("itens")
        if not isinstance(lista, list) or not lista:
            raise RespostaInvalida('Formato esperado: {"itens": [{"texto": "...", "classificacao": "V"}]}.')
        esperado = {_n(i["texto"]): i["correta"] for i in d["itens"]}
        dadas = {}
        for i in lista:
            if not isinstance(i, dict):
                raise RespostaInvalida("Cada item tem de ser um objeto com 'texto' e 'classificacao'.")
            texto, cls = _n(i.get("texto")), _s(i.get("classificacao")).upper()[:1]
            if texto not in esperado:
                raise RespostaInvalida(f"Item desconhecido: {_s(i.get('texto'))!r}.")
            if cls not in ("V", "D"):
                raise RespostaInvalida("A classificação tem de ser 'V' (vantagem) ou 'D' (desvantagem).")
            dadas[texto] = cls
        certos = sum(1 for k, v in dadas.items() if esperado[k] == v)
        return certos == len(esperado), certos, len(esperado)

    if tipo == "cofre":
        codigo = _s(resposta.get("codigo")).replace(" ", "")
        if not codigo.isdigit():
            raise RespostaInvalida('Formato esperado: {"codigo": "12345"} (apenas algarismos).')
        return codigo == _s(d["codigo"]), 0, 0

    if tipo == "ordenacao":
        ordem = resposta.get("ordem")
        if not isinstance(ordem, list) or not ordem:
            raise RespostaInvalida('Formato esperado: {"ordem": ["cartão 1", "cartão 2", ...]}.')
        cartoes = {_n(x) for x in d["cartoes"]}
        dada = [_n(x) for x in ordem]
        if any(x not in cartoes for x in dada):
            raise RespostaInvalida("A ordem contém cartões que não pertencem a esta pergunta.")
        correta = [_n(x) for x in d["ordem_correta"]]
        certos = sum(1 for a, b in zip(dada, correta) if a == b)
        return dada == correta, certos, len(correta)

    raise RespostaInvalida(f"Tipo sem avaliação estruturada: {tipo}.")


# ---------------------------------------------------------------------------
#  Resumos legíveis (backoffice / CSV)
# ---------------------------------------------------------------------------

def descricao_curta(tipo: str, d) -> str:
    if not isinstance(d, dict):
        return "dados inválidos"
    n = {"correspondencia": ("pares", "pares"), "classificacao_vd": ("itens", "itens"),
         "cofre": ("ordem_metodos", "algarismos"), "ordenacao": ("ordem_correta", "cartões")}.get(tipo)
    if not n or not isinstance(d.get(n[0]), list):
        return ""
    return f"{len(d[n[0]])} {n[1]}"


def resumo_solucao(tipo: str, d, curto: bool = False) -> str:
    if not isinstance(d, dict):
        return "—"
    try:
        if tipo == "correspondencia":
            if curto:
                return " · ".join(_s(p["direita"]) for p in d["pares"])
            return " | ".join(f"{_s(p['esquerda'])} → {_s(p['direita'])}" for p in d["pares"])
        if tipo == "classificacao_vd":
            if curto:
                return " · ".join(i["correta"] for i in d["itens"])
            return " | ".join(f"{_s(i['texto'])}: {i['correta']}" for i in d["itens"])
        if tipo == "cofre":
            return f"Código {_s(d['codigo'])}"
        if tipo == "ordenacao":
            return " → ".join(_s(x) for x in d["ordem_correta"])
    except (KeyError, TypeError):
        pass
    return "—"


def resumo_resposta(tipo: str, d, resposta) -> str:
    """Texto legível da resposta dada por um aluno (tolerante a dados inesperados)."""
    try:
        if tipo == "correspondencia":
            return " | ".join(f"{_s(p['esquerda'])} → {_s(p['direita'])}" for p in resposta["pares"])
        if tipo == "classificacao_vd":
            return " | ".join(f"{_s(i['texto'])}: {_s(i['classificacao']).upper()[:1]}" for i in resposta["itens"])
        if tipo == "cofre":
            return f"Código {_s(resposta['codigo'])}"
        if tipo == "ordenacao":
            return " → ".join(_s(x) for x in resposta["ordem"])
    except (KeyError, TypeError):
        pass
    return json.dumps(resposta, ensure_ascii=False) if resposta is not None else "—"
