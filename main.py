"""
Escape Room Digital — Gestão em Saúde
Backoffice Docente + API REST para o Unity 6 (FastAPI + SQLite)

Arranque:  uvicorn main:app --port 8000   (ou iniciar_servidor.bat)
Jogo WebGL:  http://localhost:8000/          (pasta Build_WebGL/)
Backoffice:  http://localhost:8000/backoffice
Documentação interativa da API: http://localhost:8000/docs
"""

import base64
import csv
import io
import json
import os
import random
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from itertools import zip_longest
from typing import Any, Optional
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

import tipos
from database import BASE_DIR, FORMATO_DATA, TURMA_PADRAO, agora, db, init_db

# Pontos atribuídos por cada pergunta diferente acertada numa sessão.
PONTOS_POR_ACERTO = 100   # só usado pela API (retrocompatibilidade); o backoffice já não mostra pontuação
# Mecânica Tempo + Penalizações: cada resposta errada soma estes segundos ao tempo do aluno.
PENALIZACAO_ERRO_SEGUNDOS = 30
# Sessão sem `fim` e sem atividade (início ou última resposta) há mais deste tempo → "Não completada".
TIMEOUT_SESSAO_MINUTOS = int(os.environ.get("TIMEOUT_SESSAO_MINUTOS", "60"))
ESTADOS = {"concluida": "Concluída", "em_curso": "Em curso", "nao_completada": "Não completada"}
# Campo já não editável no backoffice; mantém-se na BD (e na API) com este valor por omissão.
DIFICULDADE_PADRAO = "Média"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Escape Room — Gestão em Saúde",
    description="Backoffice docente e API REST para o jogo em Unity 6.",
    version="1.1.0",
    lifespan=lifespan,
)

# Permite pedidos de builds WebGL do Unity (outra origem).
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

# --- Proteção opcional do backoffice (HTTP Basic) ---------------------------------
# Se BACKOFFICE_PASSWORD estiver definida (recomendado na cloud), o backoffice pede
# utilizador/palavra-passe. A API do Unity (/api/...) e o jogo WebGL (/) ficam sempre abertos.
_BO_USER = os.environ.get("BACKOFFICE_USER", "admin")
_BO_PASS = os.environ.get("BACKOFFICE_PASSWORD", "")
_PREFIXOS_BACKOFFICE = ("/backoffice", "/perguntas", "/resultados", "/turmas", "/leaderboard", "/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def proteger_backoffice(request: Request, call_next):
    caminho = request.url.path
    if _BO_PASS and caminho.startswith(_PREFIXOS_BACKOFFICE):
        ok = False
        cab = request.headers.get("authorization", "")
        if cab.lower().startswith("basic "):
            try:
                utilizador, _, pw = base64.b64decode(cab[6:]).decode("utf-8").partition(":")
                ok = (secrets.compare_digest(utilizador, _BO_USER) and secrets.compare_digest(pw, _BO_PASS))
            except Exception:
                ok = False
        if not ok:
            return Response("Autenticação necessária.", status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Escape Room Backoffice"'})
    return await call_next(request)


templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


def mmss(segundos) -> str:
    if segundos is None:
        return "—"
    s = int(round(float(segundos)))
    return f"{s // 60:02d}:{s % 60:02d}"


def data_pt(valor) -> str:
    if not valor:
        return "—"
    try:
        return datetime.strptime(valor, FORMATO_DATA).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return valor


templates.env.filters["mmss"] = mmss
templates.env.filters["data_pt"] = data_pt
templates.env.globals["TIPOS"] = tipos.TIPOS
templates.env.globals["TIPO_COR"] = {  # cor do badge de cada tipo
    "escolha_multipla": "text-bg-primary", "vf": "text-bg-info", "correspondencia": "text-bg-warning",
    "classificacao_vd": "text-bg-success", "cofre": "text-bg-danger", "ordenacao": "text-bg-secondary",
}


def redirecionar(url: str, msg: str = "", tipo: str = "success") -> RedirectResponse:
    if msg:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}{urlencode({'msg': msg, 'alerta': tipo})}"
    return RedirectResponse(url, status_code=303)


def url_voltar(valor: Optional[str], padrao: str) -> str:
    """Só aceita URLs internas do backoffice (evita redirecionamentos abertos)."""
    if valor and valor.startswith(padrao) and "//" not in valor:
        # remove mensagens antigas da query string
        base, _, query = valor.partition("?")
        partes = [p for p in query.split("&") if p and not p.startswith(("msg=", "alerta="))]
        return base + ("?" + "&".join(partes) if partes else "")
    return padrao


def calcular_pontuacao(c, id_sessao: int) -> int:
    acertadas = c.execute(
        "SELECT COUNT(DISTINCT id_pergunta) FROM respostas WHERE id_sessao = ? AND acertou = 1",
        (id_sessao,),
    ).fetchone()[0]
    return acertadas * PONTOS_POR_ACERTO


def rotulo_grupo(sessao) -> str:
    """'<ano> - <turno>' (ou só um deles); nas sessões antigas, sem ano/turno, usa a turma registada."""
    partes = [p for p in ((sessao["ano"] or "").strip(), (sessao["turno"] or "").strip()) if p]
    return " - ".join(partes) if partes else sessao["turma"]


def tempos(sessao) -> dict:
    """
    Tempo + Penalizações de uma linha de SQL_SESSOES (ou dict equivalente).
    `tempo_final` = tempo de jogo (fim − início) + erros × PENALIZACAO_ERRO_SEGUNDOS;
    é None enquanto a sessão não estiver concluída.
    """
    erros = int(sessao["n_respostas"] - sessao["n_certas"])
    penal = erros * PENALIZACAO_ERRO_SEGUNDOS
    base = sessao["tempo_total_segundos"]
    final = (float(base) + penal) if (sessao["fim"] and base is not None) else None
    return {"erros": erros, "penalizacao": penal, "tempo_final": final}


def estado_sessao(sessao, agora_dt: Optional[datetime] = None) -> str:
    """concluida (tem fim) | em_curso (atividade recente) | nao_completada (sem fim e inativa além do timeout)."""
    if sessao["fim"]:
        return "concluida"
    ultima = sessao["ultima_atividade"] or sessao["inicio"]
    try:
        ultima_dt = datetime.strptime(ultima, FORMATO_DATA)
    except (TypeError, ValueError):
        return "em_curso"
    minutos = ((agora_dt or datetime.now()) - ultima_dt).total_seconds() / 60
    return "nao_completada" if minutos > TIMEOUT_SESSAO_MINUTOS else "em_curso"


def sessao_com_tempos(sessao) -> dict:
    d = dict(sessao)
    d.update(tempos(d))
    d["estado"] = estado_sessao(d)
    d["estado_label"] = ESTADOS[d["estado"]]
    d["grupo"] = rotulo_grupo(d)
    return d


# =====================================================================
#  BACKOFFICE — PAINEL
# =====================================================================

@app.get("/backoffice/", include_in_schema=False)
def painel_barra():
    return RedirectResponse("/backoffice")


@app.get("/backoffice", response_class=HTMLResponse, include_in_schema=False)
def painel(request: Request):
    with db() as c:
        salas = c.execute(
            """SELECT s.*,
                      (SELECT COUNT(*) FROM perguntas p WHERE p.id_sala = s.id) AS total,
                      (SELECT COUNT(*) FROM perguntas p WHERE p.id_sala = s.id AND p.ativa = 1) AS ativas
               FROM salas s ORDER BY s.ordem"""
        ).fetchall()
        stats = c.execute(
            """SELECT (SELECT COUNT(*) FROM sessoes) AS sessoes,
                      (SELECT COUNT(*) FROM sessoes WHERE fim IS NOT NULL) AS concluidas,
                      (SELECT AVG(acertou) * 100 FROM respostas) AS taxa_acerto,
                      (SELECT COUNT(*) FROM respostas) AS respostas"""
        ).fetchone()
        dificeis = c.execute(
            """SELECT p.id, p.enunciado, s.nome_sala, COUNT(r.id) AS n,
                      AVG(r.acertou) * 100 AS taxa
               FROM respostas r JOIN perguntas p ON p.id = r.id_pergunta
               JOIN salas s ON s.id = p.id_sala
               GROUP BY p.id HAVING COUNT(r.id) > 0
               ORDER BY taxa ASC, n DESC LIMIT 5"""
        ).fetchall()
        todas = [sessao_com_tempos(r) for r in c.execute(SQL_SESSOES + " GROUP BY se.id").fetchall()]
    concluidas = [x for x in todas if x["estado"] == "concluida"]
    n = len(concluidas)
    stats = dict(stats)
    stats["em_curso"] = sum(1 for x in todas if x["estado"] == "em_curso")
    stats["nao_completadas"] = sum(1 for x in todas if x["estado"] == "nao_completada")
    stats["tempo_medio"] = sum(x["tempo_final"] for x in concluidas if x["tempo_final"] is not None) / n if n else None
    stats["erros_medios"] = sum(x["erros"] for x in concluidas) / n if n else None
    stats["penalizacao_media"] = (stats["erros_medios"] * PENALIZACAO_ERRO_SEGUNDOS) if n else None
    return templates.TemplateResponse(
        request, "index.html",
        {"ativo": "painel", "salas": salas, "stats": stats, "dificeis": dificeis,
         "pen_s": PENALIZACAO_ERRO_SEGUNDOS},
    )


# =====================================================================
#  BACKOFFICE — GESTÃO DE PERGUNTAS
# =====================================================================

@app.get("/perguntas", response_class=HTMLResponse, include_in_schema=False)
def perguntas_lista(request: Request, sala: str = "", tema: str = "", tipo: str = "", estado: str = "",
                    q: str = "", msg: str = "", alerta: str = "success"):
    sql = """SELECT p.*, s.nome_sala, s.ordem,
                    (SELECT COUNT(*) FROM opcoes o WHERE o.id_pergunta = p.id) AS n_opcoes,
                    (SELECT texto FROM opcoes o WHERE o.id_pergunta = p.id AND o.correta = 1 LIMIT 1) AS resposta_correta,
                    (SELECT COUNT(*) FROM respostas r WHERE r.id_pergunta = p.id) AS n_respostas,
                    (SELECT AVG(r.acertou) * 100 FROM respostas r WHERE r.id_pergunta = p.id) AS taxa
             FROM perguntas p JOIN salas s ON s.id = p.id_sala WHERE 1 = 1"""
    params: list = []
    if sala.isdigit():
        sql += " AND p.id_sala = ?"
        params.append(int(sala))
    if tema:
        sql += " AND p.tema = ?"
        params.append(tema)
    if tipo in tipos.TIPOS:
        sql += " AND p.tipo = ?"
        params.append(tipo)
    if estado == "ativas":
        sql += " AND p.ativa = 1"
    elif estado == "inativas":
        sql += " AND p.ativa = 0"
    if q.strip():
        sql += " AND p.enunciado LIKE ?"
        params.append(f"%{q.strip()}%")
    sql += " ORDER BY s.ordem, p.id"

    with db() as c:
        linhas = c.execute(sql, params).fetchall()
        salas = c.execute("SELECT * FROM salas ORDER BY ordem").fetchall()
        temas = [r[0] for r in c.execute(
            "SELECT DISTINCT tema FROM perguntas WHERE tema IS NOT NULL AND tema <> '' ORDER BY tema")]

    perguntas = []
    for r in linhas:
        d = dict(r)
        if d["tipo"] in tipos.TIPOS_ESTRUTURADOS:
            dados = tipos.carregar(d["dados_json"])
            d["resposta_correta"] = tipos.resumo_solucao(d["tipo"], dados, curto=True) if dados else None
            d["detalhe"] = tipos.descricao_curta(d["tipo"], dados)
        else:
            d["detalhe"] = f"{d['n_opcoes']} opções"
        perguntas.append(d)

    return templates.TemplateResponse(
        request, "perguntas.html",
        {"ativo": "perguntas", "perguntas": perguntas, "salas": salas, "temas": temas, "tipos": tipos.TIPOS,
         "filtro": {"sala": sala, "tema": tema, "tipo": tipo, "estado": estado, "q": q},
         "msg": msg, "tipo": alerta, "url_atual": str(request.url.path) +
         ("?" + request.url.query if request.url.query else "")},
    )


# ---------------------------------------------------------------------
#  Formulário de criação/edição (adapta-se ao tipo de pergunta)
# ---------------------------------------------------------------------

def _form_vazio(id_sala: str = "", tipo: str = "escolha_multipla") -> dict:
    return {
        "id": None, "tipo": tipo, "id_sala": id_sala, "enunciado": "", "tema": "",
        "explicacao": "", "ativa": 1, "voltar": "",
        # escolha múltipla / V-F
        "correta": "1", "vf_correta": "V",
        "opcoes": [{"slot": i, "id": None, "texto": ""} for i in range(1, 5)],
        # tipos estruturados
        "d_titulo": "", "d_interacao": "", "d_instrucao": "",
        "pares": [], "vd_itens": [], "chave": [], "ordem_metodos": [], "codigo": "", "ord_itens": [],
    }


def _preencher(p: dict) -> dict:
    """Garante linhas em branco suficientes para o formulário."""
    while len(p["pares"]) < 4:
        p["pares"].append({"esquerda": "", "direita": ""})
    while len(p["vd_itens"]) < 5:
        p["vd_itens"].append({"texto": "", "correta": "V"})
    while len(p["chave"]) < 5:
        p["chave"].append("")
    while len(p["ordem_metodos"]) < 5:
        p["ordem_metodos"].append("")
    while len(p["ord_itens"]) < 3:
        p["ord_itens"].append("")
    return p


def _aplicar_dados(p: dict, tipo: str, dados) -> None:
    """Preenche o formulário a partir do dados_json guardado."""
    if not isinstance(dados, dict):
        return
    p["d_titulo"] = dados.get("titulo", "")
    p["d_interacao"] = dados.get("interacao", "")
    p["d_instrucao"] = dados.get("instrucao", "")
    if tipo == "correspondencia":
        p["pares"] = [{"esquerda": x.get("esquerda", ""), "direita": x.get("direita", "")} for x in dados.get("pares", [])]
    elif tipo == "classificacao_vd":
        p["vd_itens"] = [{"texto": x.get("texto", ""), "correta": x.get("correta", "V")} for x in dados.get("itens", [])]
    elif tipo == "cofre":
        p["chave"] = [x.get("teoria", "") for x in dados.get("chave", [])]
        p["ordem_metodos"] = list(dados.get("ordem_metodos", []))
        p["codigo"] = dados.get("codigo", "")
    elif tipo == "ordenacao":
        p["ord_itens"] = list(dados.get("ordem_correta", []))


async def _ler_form(request: Request) -> dict:
    f = await request.form()
    d = {
        "tipo": (f.get("tipo") or "escolha_multipla").strip(),
        "id_sala": (f.get("id_sala") or "").strip(),
        "enunciado": (f.get("enunciado") or "").strip(),
        "tema": (f.get("tema") or "").strip(),
        "explicacao": (f.get("explicacao") or "").strip(),
        "ativa": 1 if f.get("ativa") else 0,
        "voltar": f.get("voltar") or "",
        "correta": (f.get("correta") or "").strip(),
        "vf_correta": (f.get("vf_correta") or "").strip(),
        "opcoes": [],
        "d_titulo": (f.get("d_titulo") or "").strip(),
        "d_interacao": (f.get("d_interacao") or "").strip(),
        "d_instrucao": (f.get("d_instrucao") or "").strip(),
        "codigo": (f.get("cofre_codigo") or "").strip(),
    }
    for i in range(1, 5):
        oid = (f.get(f"opcao_id_{i}") or "").strip()
        d["opcoes"].append({
            "slot": i,
            "id": int(oid) if oid.isdigit() else None,
            "texto": (f.get(f"opcao_texto_{i}") or "").strip(),
        })
    lim = lambda nome: [s.strip() for s in f.getlist(nome)]  # noqa: E731
    d["pares"] = [{"esquerda": a, "direita": b}
                  for a, b in zip_longest(lim("par_esq"), lim("par_dir"), fillvalue="")]
    d["vd_itens"] = [{"texto": t, "correta": c if c in ("V", "D") else "V"}
                     for t, c in zip_longest(lim("vd_texto"), lim("vd_class"), fillvalue="V")]
    d["chave"] = lim("chave_teoria")
    d["ordem_metodos"] = lim("ordem_metodo")
    d["ord_itens"] = lim("ord_item")
    return d


def _montar_dados(d: dict) -> Optional[dict]:
    """Constrói o dados_json (como dict) dos tipos estruturados a partir do formulário."""
    t = d["tipo"]
    base = {"titulo": d["d_titulo"], "interacao": d["d_interacao"], "instrucao": d["d_instrucao"]}
    if t == "correspondencia":
        return {**base, "pares": [p for p in d["pares"] if p["esquerda"] or p["direita"]]}
    if t == "classificacao_vd":
        return {**base, "itens": [i for i in d["vd_itens"] if i["texto"]]}
    if t == "cofre":
        teorias = [x for x in d["chave"] if x]
        return {**base,
                "chave": [{"algarismo": n, "teoria": s} for n, s in enumerate(teorias, 1)],
                "ordem_metodos": [x for x in d["ordem_metodos"] if x],
                "codigo": d["codigo"]}
    if t == "ordenacao":
        ordem = [x for x in d["ord_itens"] if x]
        cartoes = list(ordem)
        if len(cartoes) > 1:
            for _ in range(50):  # guardados baralhados (diferentes da ordem correta)
                random.shuffle(cartoes)
                if cartoes != ordem:
                    break
        return {**base, "cartoes": cartoes, "ordem_correta": ordem}
    return None


def _validar(c, dados: dict) -> list:
    erros = []
    if not dados["id_sala"].isdigit() or not c.execute(
            "SELECT 1 FROM salas WHERE id = ?", (int(dados["id_sala"]),)).fetchone():
        erros.append("Escolha uma sala válida.")
    if not dados["enunciado"]:
        erros.append("O enunciado é obrigatório.")
    t = dados["tipo"]
    if t not in tipos.TIPOS:
        erros.append("Tipo de pergunta inválido.")
    elif t == "escolha_multipla":
        preenchidas = [o for o in dados["opcoes"] if o["texto"]]
        if len(preenchidas) < 3:
            erros.append("Indique 3 ou 4 opções de resposta (a 4.ª é opcional).")
        if any(len(o["texto"]) > 255 for o in preenchidas):
            erros.append("Cada opção pode ter no máximo 255 caracteres.")
        if not dados["correta"].isdigit() or int(dados["correta"]) not in [o["slot"] for o in preenchidas]:
            erros.append("Marque qual é a opção correta (tem de ser uma opção preenchida).")
    elif t == "vf":
        if dados["vf_correta"] not in ("V", "F"):
            erros.append("Indique se a afirmação é Verdadeira ou Falsa.")
    else:
        if t == "correspondencia" and any(bool(p["esquerda"]) != bool(p["direita"]) for p in dados["pares"]):
            erros.append("Há pares incompletos: preencha os dois lados ou apague a linha.")
        erros += tipos.validar_dados(t, _montar_dados(dados))
    return erros


def _render_form(request: Request, p: dict, erros: list, salas, titulo: str):
    _preencher(p)
    with db() as c:
        temas = [r[0] for r in c.execute(
            "SELECT DISTINCT tema FROM perguntas WHERE tema IS NOT NULL AND tema <> '' ORDER BY tema")]
    return templates.TemplateResponse(
        request, "pergunta_form.html",
        {"ativo": "perguntas", "p": p, "erros": erros, "salas": salas, "temas": temas,
         "titulo": titulo, "tipos": tipos.TIPOS},
        status_code=400 if erros else 200,
    )


@app.get("/perguntas/nova", response_class=HTMLResponse, include_in_schema=False)
def pergunta_nova(request: Request, sala: str = "", voltar: str = "", tipo: str = ""):
    with db() as c:
        salas = c.execute("SELECT * FROM salas ORDER BY ordem").fetchall()
    p = _form_vazio(sala, tipo if tipo in tipos.TIPOS else "escolha_multipla")
    p["voltar"] = voltar
    return _render_form(request, p, [], salas, "Nova pergunta")


@app.post("/perguntas/nova", response_class=HTMLResponse, include_in_schema=False)
async def pergunta_criar(request: Request):
    dados = await _ler_form(request)
    with db() as c:
        salas = c.execute("SELECT * FROM salas ORDER BY ordem").fetchall()
        erros = _validar(c, dados)
        if erros:
            dados["id"] = None
            return _render_form(request, dados, erros, salas, "Nova pergunta")
        tipo = dados["tipo"]
        dj = json.dumps(_montar_dados(dados), ensure_ascii=False) if tipo in tipos.TIPOS_ESTRUTURADOS else None
        cur = c.execute(
            "INSERT INTO perguntas (id_sala, tipo, enunciado, tema, dificuldade, explicacao, dados_json, ativa) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (int(dados["id_sala"]), tipo, dados["enunciado"], dados["tema"] or None,
             DIFICULDADE_PADRAO, dados["explicacao"] or None, dj, dados["ativa"]),
        )
        pid = cur.lastrowid
        if tipo == "escolha_multipla":
            correta = int(dados["correta"])
            for o in dados["opcoes"]:
                if o["texto"]:
                    c.execute("INSERT INTO opcoes (id_pergunta, texto, correta) VALUES (?, ?, ?)",
                              (pid, o["texto"], 1 if o["slot"] == correta else 0))
        elif tipo == "vf":
            c.execute("INSERT INTO opcoes (id_pergunta, texto, correta) VALUES (?, 'Verdadeiro', ?)",
                      (pid, 1 if dados["vf_correta"] == "V" else 0))
            c.execute("INSERT INTO opcoes (id_pergunta, texto, correta) VALUES (?, 'Falso', ?)",
                      (pid, 1 if dados["vf_correta"] == "F" else 0))
    return redirecionar(url_voltar(dados["voltar"], "/perguntas"), f"Pergunta #{pid} criada com sucesso.")


@app.get("/perguntas/{pid}/editar", response_class=HTMLResponse, include_in_schema=False)
def pergunta_editar(request: Request, pid: int, voltar: str = ""):
    with db() as c:
        row = c.execute("SELECT * FROM perguntas WHERE id = ?", (pid,)).fetchone()
        if not row:
            return redirecionar("/perguntas", f"A pergunta #{pid} não existe.", "danger")
        opcoes = c.execute("SELECT * FROM opcoes WHERE id_pergunta = ? ORDER BY id", (pid,)).fetchall()
        salas = c.execute("SELECT * FROM salas ORDER BY ordem").fetchall()
    p = _form_vazio(str(row["id_sala"]), row["tipo"])
    p.update({"id": pid, "enunciado": row["enunciado"], "tema": row["tema"] or "",
              "explicacao": row["explicacao"] or "",
              "ativa": row["ativa"], "voltar": voltar})
    if row["tipo"] == "escolha_multipla":
        p["correta"] = ""
        for i in range(1, 5):
            if i <= len(opcoes):
                o = opcoes[i - 1]
                p["opcoes"][i - 1] = {"slot": i, "id": o["id"], "texto": o["texto"]}
                if o["correta"]:
                    p["correta"] = str(i)
    elif row["tipo"] == "vf":
        p["vf_correta"] = "V" if any(o["correta"] and o["texto"] == "Verdadeiro" for o in opcoes) else "F"
    else:
        _aplicar_dados(p, row["tipo"], tipos.carregar(row["dados_json"]))
    return _render_form(request, p, [], salas, f"Editar pergunta #{pid}")


@app.post("/perguntas/{pid}/editar", response_class=HTMLResponse, include_in_schema=False)
async def pergunta_atualizar(request: Request, pid: int):
    dados = await _ler_form(request)
    dados["id"] = pid
    with db() as c:
        row = c.execute("SELECT * FROM perguntas WHERE id = ?", (pid,)).fetchone()
        if not row:
            return redirecionar("/perguntas", f"A pergunta #{pid} não existe.", "danger")
        tipo = dados["tipo"] = row["tipo"]  # o tipo não pode ser alterado depois de criada
        salas = c.execute("SELECT * FROM salas ORDER BY ordem").fetchall()

        existentes: set = set()
        if tipo == "escolha_multipla":
            existentes = {r["id"] for r in c.execute("SELECT id FROM opcoes WHERE id_pergunta = ?", (pid,))}
            for o in dados["opcoes"]:  # ids que não pertencem a esta pergunta contam como opções novas
                if o["id"] not in existentes:
                    o["id"] = None

        erros = _validar(c, dados)
        a_remover: set = set()
        if tipo == "escolha_multipla":
            enviadas = {o["id"] for o in dados["opcoes"] if o["id"] and o["texto"]}
            a_remover = existentes - enviadas
            for oid in a_remover:
                if c.execute("SELECT 1 FROM respostas WHERE id_opcao_escolhida = ? LIMIT 1", (oid,)).fetchone():
                    erros.append("Não é possível remover uma opção que já foi escolhida por alunos "
                                 "(altere o texto em vez de a apagar, ou desative a pergunta e crie uma nova).")
                    break
        if erros:
            return _render_form(request, dados, erros, salas, f"Editar pergunta #{pid}")

        dj = json.dumps(_montar_dados(dados), ensure_ascii=False) if tipo in tipos.TIPOS_ESTRUTURADOS else row["dados_json"]
        c.execute(
            "UPDATE perguntas SET id_sala = ?, enunciado = ?, tema = ?, "
            "explicacao = ?, dados_json = ?, ativa = ? WHERE id = ?",
            (int(dados["id_sala"]), dados["enunciado"], dados["tema"] or None,
             dados["explicacao"] or None, dj, dados["ativa"], pid),
        )
        if tipo == "escolha_multipla":
            correta = int(dados["correta"])
            for oid in a_remover:
                c.execute("DELETE FROM opcoes WHERE id = ?", (oid,))
            for o in dados["opcoes"]:
                if not o["texto"]:
                    continue
                flag = 1 if o["slot"] == correta else 0
                if o["id"]:
                    c.execute("UPDATE opcoes SET texto = ?, correta = ? WHERE id = ?", (o["texto"], flag, o["id"]))
                else:
                    c.execute("INSERT INTO opcoes (id_pergunta, texto, correta) VALUES (?, ?, ?)",
                              (pid, o["texto"], flag))
        elif tipo == "vf":
            certo = "Verdadeiro" if dados["vf_correta"] == "V" else "Falso"
            c.execute("UPDATE opcoes SET correta = CASE WHEN texto = ? THEN 1 ELSE 0 END WHERE id_pergunta = ?",
                      (certo, pid))
    return redirecionar(url_voltar(dados["voltar"], "/perguntas"), f"Pergunta #{pid} atualizada.")


@app.post("/perguntas/{pid}/alternar", include_in_schema=False)
async def pergunta_alternar(request: Request, pid: int):
    f = await request.form()
    voltar = url_voltar(f.get("voltar"), "/perguntas")
    with db() as c:
        row = c.execute("SELECT ativa FROM perguntas WHERE id = ?", (pid,)).fetchone()
        if not row:
            return redirecionar(voltar, f"A pergunta #{pid} não existe.", "danger")
        nova = 0 if row["ativa"] else 1
        c.execute("UPDATE perguntas SET ativa = ? WHERE id = ?", (nova, pid))
    return redirecionar(voltar, f"Pergunta #{pid} {'ativada' if nova else 'desativada'}.")


@app.post("/perguntas/{pid}/eliminar", include_in_schema=False)
async def pergunta_eliminar(request: Request, pid: int):
    f = await request.form()
    voltar = url_voltar(f.get("voltar"), "/perguntas")
    with db() as c:
        if not c.execute("SELECT 1 FROM perguntas WHERE id = ?", (pid,)).fetchone():
            return redirecionar(voltar, f"A pergunta #{pid} não existe.", "danger")
        n = c.execute("SELECT COUNT(*) FROM respostas WHERE id_pergunta = ?", (pid,)).fetchone()[0]
        if n:
            return redirecionar(
                voltar,
                f"A pergunta #{pid} já tem {n} resposta(s) de alunos e não pode ser eliminada sem "
                f"perder esse histórico. Desative-a em vez disso.", "warning")
        c.execute("DELETE FROM opcoes WHERE id_pergunta = ?", (pid,))
        c.execute("DELETE FROM perguntas WHERE id = ?", (pid,))
    return redirecionar(voltar, f"Pergunta #{pid} eliminada.")



# =====================================================================
#  BACKOFFICE — RESULTADOS E ESTATÍSTICAS
# =====================================================================

SQL_SESSOES = """
    SELECT se.*, COUNT(r.id) AS n_respostas, COALESCE(SUM(r.acertou), 0) AS n_certas,
           MAX(r.data_hora) AS ultima_atividade
    FROM sessoes se LEFT JOIN respostas r ON r.id_sessao = se.id
"""


ORDENACOES = ("data", "numero", "nome", "turma", "tempo", "erros")


def _chave_ordenacao(chave: str):
    """Função de ordenação para cada coluna. Devolve None quando a sessão não tem valor (vai sempre para o fim)."""
    if chave == "numero":
        def f(x):
            n = (x["numero_aluno"] or "").strip()
            return None if not n else ((0, int(n), "") if n.isdigit() else (1, 0, n.lower()))
        return f
    if chave == "nome":
        return lambda x: (x["nome_aluno"] or "").strip().lower() or None
    if chave == "turma":
        return lambda x: ((x["ano"] or "").lower(), (x["turno"] or "").lower(), x["turma"].lower())
    if chave == "tempo":
        return lambda x: x["tempo_final"]
    if chave == "erros":
        return lambda x: x["erros"]
    return lambda x: x["inicio"]


def listar_sessoes(q: str = "", estado: str = "", ano: str = "", turno: str = "",
                   ordenar: str = "data", ordem: str = "desc") -> list:
    """Sessões filtradas e ordenadas (com erros, penalização e tempo final já calculados)."""
    sql, params = SQL_SESSOES + " WHERE 1 = 1", []
    if q.strip():
        sql += " AND (se.nome_aluno LIKE ? OR se.numero_aluno LIKE ?)"
        params += [f"%{q.strip()}%"] * 2
    if ano:
        sql += " AND se.ano = ?"
        params.append(ano)
    if turno:
        sql += " AND se.turno = ?"
        params.append(turno)
    sql += " GROUP BY se.id"
    with db() as c:
        linhas = [sessao_com_tempos(r) for r in c.execute(sql, params).fetchall()]
    alvo = {"concluidas": "concluida", "em_curso": "em_curso", "nao_completadas": "nao_completada"}.get(estado)
    if alvo:   # o estado depende da hora atual, por isso filtra-se aqui e não em SQL
        linhas = [x for x in linhas if x["estado"] == alvo]
    if ordenar not in ORDENACOES:
        ordenar = "data"
    descendente = ordem != "asc"
    linhas.sort(key=lambda x: x["id"], reverse=True)          # desempate estável: mais recentes primeiro
    chave = _chave_ordenacao(ordenar)
    com_valor = [x for x in linhas if chave(x) is not None]
    sem_valor = [x for x in linhas if chave(x) is None]
    com_valor.sort(key=chave, reverse=descendente)
    return com_valor + sem_valor


def opcoes_filtro() -> tuple:
    """(anos, turnos) disponíveis para os filtros: os configurados em /turmas + os já usados em sessões."""
    with db() as c:
        anos = [r[0] for r in c.execute(
            """SELECT ano FROM (SELECT ano FROM turmas_turnos UNION SELECT ano FROM sessoes)
               WHERE ano <> '' ORDER BY ano""")]
        turnos = [r[0] for r in c.execute(
            """SELECT turno FROM (SELECT turno FROM turmas_turnos UNION SELECT turno FROM sessoes)
               WHERE turno <> '' ORDER BY turno""")]
    return anos, turnos


def _texto_resposta(d: dict) -> tuple:
    """(resposta do aluno, resposta correta) em texto legível, para qualquer tipo de pergunta."""
    if d["tipo"] in tipos.TIPOS_ESTRUTURADOS:
        dados = tipos.carregar(d["dados_json"])
        resp = tipos.carregar(d["resposta_json"])
        dada = tipos.resumo_resposta(d["tipo"], dados, resp) if resp is not None else "—"
        return dada, (tipos.resumo_solucao(d["tipo"], dados) if dados else "—")
    return d["escolhida"] or "—", d["correta"] or "—"


@app.get("/resultados", response_class=HTMLResponse, include_in_schema=False)
def resultados(request: Request, q: str = "", estado: str = "", ano: str = "", turno: str = "",
               ordenar: str = "data", ordem: str = "desc", msg: str = "", alerta: str = "success"):
    if ordenar not in ORDENACOES:
        ordenar = "data"
    ordem = "asc" if ordem == "asc" else "desc"
    sessoes = listar_sessoes(q, estado, ano, turno, ordenar, ordem)
    anos, turnos = opcoes_filtro()
    filtros = {"q": q, "estado": estado, "ano": ano, "turno": turno}
    base = {k: v for k, v in filtros.items() if v}
    # cabeçalhos clicáveis: 1.º clique ascendente, 2.º descendente
    cab = {}
    for chave in ORDENACOES:
        nova = "desc" if (ordenar == chave and ordem == "asc") else "asc"
        cab[chave] = {"url": "/resultados?" + urlencode({**base, "ordenar": chave, "ordem": nova}),
                      "seta": ("▲" if ordem == "asc" else "▼") if ordenar == chave else ""}
    query_csv = urlencode({**base, "ordenar": ordenar, "ordem": ordem})
    return templates.TemplateResponse(
        request, "resultados.html",
        {"ativo": "resultados", "sessoes": sessoes, "anos": anos, "turnos": turnos, "pen_s": PENALIZACAO_ERRO_SEGUNDOS,
         "filtro": filtros, "timeout_min": TIMEOUT_SESSAO_MINUTOS, "ordenar": ordenar, "ordem": ordem, "cab": cab,
         "msg": msg, "tipo": alerta, "query": query_csv},
    )


def _csv_response(linhas: list, nome: str) -> Response:
    buf = io.StringIO()
    buf.write("﻿")  # BOM para o Excel abrir corretamente os acentos
    w = csv.writer(buf, delimiter=";")
    w.writerows(linhas)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    return Response(
        buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}_{stamp}.csv"'},
    )


@app.get("/resultados/exportar.csv", include_in_schema=False)
def exportar_resumo(q: str = "", estado: str = "", ano: str = "", turno: str = "",
                    ordenar: str = "data", ordem: str = "desc"):
    linhas = [["ID Sessão", "Nome do aluno", "Número", "Ano", "Turno", "Turma", "Início", "Fim",
               "Tempo de jogo (s)", "Penalização (s)", "Tempo Total (mm:ss)", "Tempo Total (s)",
               "Respostas / Tentativas", "Certas", "Erros", "Estado"]]
    for s in listar_sessoes(q, estado, ano, turno, ordenar, ordem):
        fim = bool(s["fim"])
        linhas.append([
            s["id"], s["nome_aluno"], s["numero_aluno"] or "", s["ano"], s["turno"], s["turma"],
            s["inicio"], s["fim"] or "",
            s["tempo_total_segundos"] if fim and s["tempo_total_segundos"] is not None else "",
            s["penalizacao"], mmss(s["tempo_final"]) if fim else "",
            round(s["tempo_final"]) if s["tempo_final"] is not None else "",
            s["n_respostas"], s["n_certas"], s["erros"], s["estado_label"],
        ])
    return _csv_response(linhas, "resultados_resumo")


@app.get("/resultados/exportar-detalhado.csv", include_in_schema=False)
def exportar_detalhado(q: str = "", estado: str = "", ano: str = "", turno: str = "",
                       ordenar: str = "data", ordem: str = "desc"):
    resumo = {x["id"]: x for x in listar_sessoes(q, estado, ano, turno, ordenar, ordem)}
    posicao = {sid: i for i, sid in enumerate(resumo)}      # respeita a ordenação escolhida
    linhas = [["ID Sessão", "Nome do aluno", "Número", "Ano", "Turno", "Turma", "Sala", "ID Pergunta", "Tipo",
               "Pergunta", "Tema", "Tentativa nesta pergunta", "Resposta do aluno", "Resposta correta", "Acertou",
               "Tempo resposta (s)", "Data/hora", "Erros da sessão", "Tempo Total da sessão (mm:ss)"]]
    if resumo:
        marcas = ",".join("?" * len(resumo))
        with db() as c:
            rows = c.execute(
                f"""SELECT r.id_sessao, s.nome_sala, p.id AS id_pergunta, p.enunciado, p.tema, p.tipo, p.dados_json,
                           o.texto AS escolhida,
                           (SELECT texto FROM opcoes oc WHERE oc.id_pergunta = p.id AND oc.correta = 1 LIMIT 1) AS correta,
                           r.acertou, r.resposta_json, r.tempo_resposta_segundos, r.data_hora, r.id AS id_resposta
                    FROM respostas r
                    JOIN perguntas p ON p.id = r.id_pergunta
                    JOIN salas s ON s.id = p.id_sala
                    LEFT JOIN opcoes o ON o.id = r.id_opcao_escolhida
                    WHERE r.id_sessao IN ({marcas})""", list(resumo)).fetchall()
        rows = sorted(rows, key=lambda r: (posicao[r["id_sessao"]], r["data_hora"], r["id_resposta"]))
        contador: dict = {}
        for r in rows:
            dada, certa = _texto_resposta(dict(r))
            chave = (r["id_sessao"], r["id_pergunta"])
            contador[chave] = contador.get(chave, 0) + 1
            se = resumo[r["id_sessao"]]
            linhas.append([
                se["id"], se["nome_aluno"], se["numero_aluno"] or "", se["ano"], se["turno"], se["turma"],
                r["nome_sala"], r["id_pergunta"], tipos.TIPOS.get(r["tipo"], r["tipo"]),
                r["enunciado"].replace("\n", " "), r["tema"] or "", contador[chave], dada, certa,
                "Sim" if r["acertou"] else "Não",
                str(round(float(r["tempo_resposta_segundos"] or 0), 2)).replace(".", ","), r["data_hora"],
                se["erros"], mmss(se["tempo_final"]) if se["tempo_final"] is not None else "",
            ])
    return _csv_response(linhas, "resultados_detalhado")


@app.get("/resultados/{id_sessao}", response_class=HTMLResponse, include_in_schema=False)
def sessao_detalhe(request: Request, id_sessao: int):
    with db() as c:
        sessao = c.execute(SQL_SESSOES + " WHERE se.id = ? GROUP BY se.id", (id_sessao,)).fetchone()
        if not sessao:
            return redirecionar("/resultados", f"A sessão #{id_sessao} não existe.", "danger")
        linhas = c.execute(
            """SELECT r.*, p.enunciado, p.tema, p.tipo, p.dados_json, s.nome_sala, s.ordem,
                      o.texto AS escolhida,
                      (SELECT texto FROM opcoes oc WHERE oc.id_pergunta = r.id_pergunta AND oc.correta = 1 LIMIT 1) AS correta
               FROM respostas r
               JOIN perguntas p ON p.id = r.id_pergunta
               JOIN salas s ON s.id = p.id_sala
               LEFT JOIN opcoes o ON o.id = r.id_opcao_escolhida
               WHERE r.id_sessao = ? ORDER BY r.data_hora, r.id""", (id_sessao,)).fetchall()
        por_sala = c.execute(
            """SELECT s.ordem, s.nome_sala, COUNT(r.id) AS n, COALESCE(SUM(r.acertou), 0) AS certas,
                      COALESCE(SUM(r.tempo_resposta_segundos), 0) AS tempo
               FROM salas s LEFT JOIN perguntas p ON p.id_sala = s.id
               LEFT JOIN respostas r ON r.id_pergunta = p.id AND r.id_sessao = ?
               GROUP BY s.id ORDER BY s.ordem""", (id_sessao,)).fetchall()
    # Uma linha por pergunta: nº de tentativas, se acabou por acertar e a resposta final dada
    grupos: dict = {}
    for r in linhas:
        d = dict(r)
        d["dada_txt"], d["correta_txt"] = _texto_resposta(d)
        g = grupos.setdefault(d["id_pergunta"], {**d, "n_tentativas": 0, "acertou_final": False})
        g["n_tentativas"] += 1
        g["dada_txt"] = d["dada_txt"]           # última resposta dada
        if d["acertou"]:
            g["acertou_final"] = True
    respostas = list(grupos.values())
    return templates.TemplateResponse(
        request, "sessao_detalhe.html",
        {"ativo": "resultados", "s": sessao_com_tempos(sessao), "respostas": respostas, "por_sala": por_sala,
         "tipos": tipos.TIPOS, "pen_s": PENALIZACAO_ERRO_SEGUNDOS},
    )


# =====================================================================
#  BACKOFFICE — LEADERBOARD (menor Tempo Total primeiro)
# =====================================================================

@app.get("/leaderboard", response_class=HTMLResponse, include_in_schema=False)
def leaderboard(request: Request, ano: str = "", turno: str = ""):
    sessoes = [x for x in listar_sessoes("", "concluidas", ano, turno) if x["tempo_final"] is not None]
    sessoes.sort(key=lambda x: (x["tempo_final"], x["erros"], x["fim"], x["id"]))
    for i, x in enumerate(sessoes, 1):
        x["posicao"] = i
    anos, turnos = opcoes_filtro()
    return templates.TemplateResponse(
        request, "leaderboard.html",
        {"ativo": "leaderboard", "ranking": sessoes, "podio": sessoes[:3], "anos": anos, "turnos": turnos,
         "filtro": {"ano": ano, "turno": turno}, "pen_s": PENALIZACAO_ERRO_SEGUNDOS},
    )


# =====================================================================
#  BACKOFFICE — ANOS E TURNOS (/turmas)
# =====================================================================

def _limpar(txt: Optional[str]) -> str:
    return " ".join((txt or "").split())


@app.get("/turmas", response_class=HTMLResponse, include_in_schema=False)
def turmas_lista(request: Request, msg: str = "", alerta: str = "success"):
    with db() as c:
        linhas = c.execute(
            """SELECT t.*, (SELECT COUNT(*) FROM sessoes se WHERE se.ano = t.ano AND se.turno = t.turno) AS n_sessoes
               FROM turmas_turnos t ORDER BY t.ano, t.turno""").fetchall()
    return templates.TemplateResponse(
        request, "turmas.html", {"ativo": "turmas", "turmas": linhas, "msg": msg, "tipo": alerta})


@app.post("/turmas/criar", include_in_schema=False)
async def turmas_criar(request: Request):
    f = await request.form()
    ano = _limpar(f.get("ano"))
    # aceita vários turnos de uma vez, separados por vírgula ou ponto e vírgula
    turnos = [t for t in (_limpar(x) for x in (f.get("turno") or "").replace(";", ",").split(",")) if t]
    if not ano or not turnos:
        return redirecionar("/turmas", "Indique o ano e pelo menos um turno.", "danger")
    if len(ano) > 50 or any(len(t) > 50 for t in turnos):
        return redirecionar("/turmas", "Ano e turno podem ter no máximo 50 caracteres.", "danger")
    novos, repetidos = 0, 0
    with db() as c:
        for t in dict.fromkeys(turnos):
            if c.execute("SELECT 1 FROM turmas_turnos WHERE ano = ? AND turno = ?", (ano, t)).fetchone():
                repetidos += 1
            else:
                c.execute("INSERT INTO turmas_turnos (ano, turno, ativa) VALUES (?, ?, 1)", (ano, t))
                novos += 1
    if not novos:
        return redirecionar("/turmas", "Essa combinação de ano e turno já existe.", "warning")
    extra = f" ({repetidos} já existia)" if repetidos else ""
    return redirecionar("/turmas", f"{novos} combinação(ões) criada(s){extra}.")


@app.post("/turmas/{id_turma}/alternar", include_in_schema=False)
def turmas_alternar(id_turma: int):
    with db() as c:
        n = c.execute("UPDATE turmas_turnos SET ativa = 1 - ativa WHERE id = ?", (id_turma,)).rowcount
    if not n:
        return redirecionar("/turmas", "Combinação não encontrada.", "danger")
    return redirecionar("/turmas", "Estado atualizado.")


@app.post("/turmas/{id_turma}/eliminar", include_in_schema=False)
def turmas_eliminar(id_turma: int):
    # as sessões já registadas guardam o ano/turno em texto, por isso não são afetadas
    with db() as c:
        n = c.execute("DELETE FROM turmas_turnos WHERE id = ?", (id_turma,)).rowcount
    if not n:
        return redirecionar("/turmas", "Combinação não encontrada.", "danger")
    return redirecionar("/turmas", "Combinação eliminada (as sessões já registadas não são alteradas).")


@app.post("/resultados/{id_sessao}/eliminar", include_in_schema=False)
def sessao_eliminar(id_sessao: int):
    with db() as c:
        c.execute("DELETE FROM respostas WHERE id_sessao = ?", (id_sessao,))
        n = c.execute("DELETE FROM sessoes WHERE id = ?", (id_sessao,)).rowcount
    if not n:
        return redirecionar("/resultados", f"A sessão #{id_sessao} não existe.", "danger")
    return redirecionar("/resultados", f"Sessão #{id_sessao} eliminada.")


# =====================================================================
#  API REST (JSON) PARA O UNITY 6
# =====================================================================

class IniciarSessaoIn(BaseModel):
    nome_aluno: str = Field(..., min_length=1, max_length=150, examples=["Ana Silva"])
    numero_aluno: Optional[str] = Field("", max_length=50, examples=["29123"])
    ano: Optional[str] = Field("", max_length=50, examples=["1.º Ano"], description="Opcional. Ver GET /api/turmas.")
    turno: Optional[str] = Field("", max_length=50, examples=["Turno A"], description="Opcional. Ver GET /api/turmas.")
    turma: Optional[str] = Field("", max_length=50, examples=["Turma A"],
                                 description="Opcional (legado). Só usada se não forem enviados ano/turno; "
                                             "se ambos vazios fica 'Sem turma'.")


class ResponderIn(BaseModel):
    id_pergunta: int
    id_opcao_escolhida: Optional[int] = Field(
        None, description="Perguntas de escolha_multipla e vf (0 é tratado como 'não enviado').")
    resposta_json: Optional[Any] = Field(
        None, description="Perguntas correspondencia, classificacao_vd, cofre e ordenacao. "
                          "Pode ser um objeto JSON ou uma string com JSON (mais fácil no Unity).",
        examples=['{"codigo": "12345"}'])
    tempo_resposta_segundos: float = Field(0, ge=0, examples=[12.5])


class FinalizarIn(BaseModel):
    tempo_total_segundos: Optional[float] = Field(
        None, ge=0, description="Opcional. Se omitido, é calculado pelo servidor (fim − início).")


def _parse_ids(texto: str) -> list:
    return [int(x) for x in texto.replace(";", ",").split(",") if x.strip().isdigit()]


@app.get("/api/salas", tags=["Unity"])
def api_salas():
    """Lista as salas (por ordem) com o número de perguntas ativas."""
    with db() as c:
        rows = c.execute(
            """SELECT s.id, s.ordem, s.nome_sala, s.tema_principal,
                      (SELECT COUNT(*) FROM perguntas p WHERE p.id_sala = s.id AND p.ativa = 1) AS perguntas_ativas
               FROM salas s ORDER BY s.ordem""").fetchall()
    return {"salas": [dict(r) for r in rows]}


def _pergunta_valida(p) -> bool:
    """Só são servidas perguntas bem configuradas."""
    if p["tipo"] in tipos.TIPOS_COM_OPCOES:
        return p["n_opcoes"] >= 2 and p["n_corretas"] == 1
    if p["tipo"] in tipos.TIPOS_ESTRUTURADOS:
        dados = tipos.carregar(p["dados_json"])
        return dados is not None and not tipos.validar_dados(p["tipo"], dados)
    return False


@app.get("/api/sala/{id_sala}/pergunta-aleatoria", tags=["Unity"])
def api_pergunta_aleatoria(id_sala: int, excluir: str = "", id_sessao: Optional[int] = None):
    """
    Devolve uma pergunta **ativa** aleatória da sala, **sem a solução**.

    Campos: `id_pergunta`, `id_sala`, `tipo`, `enunciado`, `tema`, `dificuldade`, `opcoes`, `dados_json`, `restantes`.

    - `tipo` = `escolha_multipla` ou `vf` → usar `opcoes` (`[{id_opcao, texto}]`, baralhadas); `dados_json` vem vazio.
    - `tipo` = `correspondencia`, `classificacao_vd`, `cofre` ou `ordenacao` → `opcoes` vem vazio e
      `dados_json` é uma **string JSON** com os dados a apresentar (ver README).

    Parâmetros: `excluir=1,2,3` (IDs a excluir) e `id_sessao` (opcional; exclui as já respondidas nessa sessão).
    Devolve **404** se a sala não existir ou se já não houver perguntas disponíveis.
    """
    ids_excluir = set(_parse_ids(excluir))
    with db() as c:
        if not c.execute("SELECT 1 FROM salas WHERE id = ?", (id_sala,)).fetchone():
            raise HTTPException(404, "Sala não encontrada.")
        if id_sessao is not None:
            ids_excluir |= {r[0] for r in c.execute(
                "SELECT DISTINCT id_pergunta FROM respostas WHERE id_sessao = ?", (id_sessao,))}
        candidatas = [r for r in c.execute(
            """SELECT p.*,
                      (SELECT COUNT(*) FROM opcoes o WHERE o.id_pergunta = p.id) AS n_opcoes,
                      (SELECT COUNT(*) FROM opcoes o WHERE o.id_pergunta = p.id AND o.correta = 1) AS n_corretas
               FROM perguntas p WHERE p.id_sala = ? AND p.ativa = 1""",
            (id_sala,)).fetchall() if r["id"] not in ids_excluir and _pergunta_valida(r)]
        if not candidatas:
            raise HTTPException(404, "Não há mais perguntas disponíveis nesta sala.")
        p = random.choice(candidatas)
        opcoes = []
        if p["tipo"] in tipos.TIPOS_COM_OPCOES:
            opcoes = [{"id_opcao": o["id"], "texto": o["texto"]} for o in c.execute(
                "SELECT id, texto FROM opcoes WHERE id_pergunta = ?", (p["id"],))]
            if p["tipo"] == "escolha_multipla":
                random.shuffle(opcoes)  # no V/F mantém-se Verdadeiro, Falso
    dados_json = ""
    if p["tipo"] in tipos.TIPOS_ESTRUTURADOS:
        dados_json = json.dumps(
            tipos.dados_para_cliente(p["tipo"], tipos.carregar(p["dados_json"])), ensure_ascii=False)
    return {
        "id_pergunta": p["id"],
        "id_sala": p["id_sala"],
        "tipo": p["tipo"],
        "enunciado": p["enunciado"],
        "tema": p["tema"] or "",
        "dificuldade": p["dificuldade"],
        "opcoes": opcoes,
        "dados_json": dados_json,
        "restantes": len(candidatas) - 1,
    }


@app.get("/api/turmas", tags=["Unity"])
def api_turmas():
    """Anos e turnos **ativos** (geridos em /turmas no backoffice), para o jogo apresentar ao aluno."""
    with db() as c:
        rows = c.execute("SELECT id, ano, turno FROM turmas_turnos WHERE ativa = 1 ORDER BY ano, turno").fetchall()
    return {"turmas": [dict(r) for r in rows]}


@app.get("/api/aluno/{numero_aluno}", tags=["Unity"])
def api_aluno(numero_aluno: str):
    """Procura o aluno pelo número na sessão mais recente: `{encontrado, numero_aluno, nome_aluno, ano, turno}`."""
    numero = numero_aluno.strip()
    with db() as c:
        s = c.execute(
            "SELECT numero_aluno, nome_aluno, ano, turno FROM sessoes WHERE numero_aluno = ? "
            "ORDER BY inicio DESC, id DESC LIMIT 1", (numero,)).fetchone() if numero else None
    if not s:
        return {"encontrado": False}
    return {"encontrado": True, "numero_aluno": s["numero_aluno"], "nome_aluno": s["nome_aluno"],
            "ano": s["ano"] or "", "turno": s["turno"] or ""}


@app.post("/api/sessao/iniciar", tags=["Unity"])
def api_iniciar_sessao(dados: IniciarSessaoIn):
    """
    Cria uma nova sessão de jogo. Resposta: `{id_sessao, inicio, turma, ano, turno}`.
    `turma` é preenchida com `"<ano> - <turno>"` (ou com a `turma` legada enviada; senão "Sem turma").
    """
    inicio = agora()
    ano, turno = _limpar(dados.ano), _limpar(dados.turno)
    turma = " - ".join(p for p in (ano, turno) if p) or _limpar(dados.turma) or TURMA_PADRAO
    with db() as c:
        cur = c.execute(
            "INSERT INTO sessoes (nome_aluno, numero_aluno, turma, ano, turno, inicio, pontuacao_total) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (dados.nome_aluno.strip(), (dados.numero_aluno or "").strip() or None, turma[:50], ano, turno, inicio))
    return {"id_sessao": cur.lastrowid, "inicio": inicio, "turma": turma[:50], "ano": ano, "turno": turno}


@app.post("/api/sessao/{id_sessao}/responder", tags=["Unity"])
def api_responder(id_sessao: int, dados: ResponderIn):
    """
    Regista a resposta, valida-a no servidor e devolve se está correta.

    - `escolha_multipla` / `vf`: enviar `id_opcao_escolhida`.
    - `correspondencia`: `resposta_json` = `{"pares": [{"esquerda": "...", "direita": "..."}]}`
    - `classificacao_vd`: `resposta_json` = `{"itens": [{"texto": "...", "classificacao": "V"}]}`
    - `cofre`: `resposta_json` = `{"codigo": "12345"}`
    - `ordenacao`: `resposta_json` = `{"ordem": ["cartão 1", "cartão 2", "cartão 3"]}`

    As respostas estruturadas só estão corretas se estiverem **completamente** certas;
    `itens_certos`/`itens_total` dão feedback parcial (0/0 no cofre). Todas as tentativas ficam registadas,
    mas cada pergunta só conta uma vez para a pontuação (100 pontos).
    """
    id_opcao = dados.id_opcao_escolhida or None  # o JsonUtility envia 0 quando não preenchido
    resposta = dados.resposta_json
    if isinstance(resposta, str):
        resposta = resposta.strip() or None

    with db() as c:
        sessao = c.execute("SELECT * FROM sessoes WHERE id = ?", (id_sessao,)).fetchone()
        if not sessao:
            raise HTTPException(404, "Sessão não encontrada.")
        if sessao["fim"]:
            raise HTTPException(409, "Esta sessão já foi finalizada.")
        pergunta = c.execute("SELECT * FROM perguntas WHERE id = ?", (dados.id_pergunta,)).fetchone()
        if not pergunta:
            raise HTTPException(404, "Pergunta não encontrada.")

        tipo = pergunta["tipo"]
        resposta_txt = None
        certos = total = 0
        id_correta = 0

        if tipo in tipos.TIPOS_COM_OPCOES:
            if id_opcao is None:
                raise HTTPException(400, "Esta pergunta requer id_opcao_escolhida.")
            opcao = c.execute("SELECT * FROM opcoes WHERE id = ? AND id_pergunta = ?",
                              (id_opcao, dados.id_pergunta)).fetchone()
            if not opcao:
                raise HTTPException(400, "A opção escolhida não pertence a esta pergunta.")
            correta = c.execute("SELECT id FROM opcoes WHERE id_pergunta = ? AND correta = 1 LIMIT 1",
                                (dados.id_pergunta,)).fetchone()
            acertou = 1 if opcao["correta"] else 0
            id_correta = correta["id"] if correta else 0
        elif tipo in tipos.TIPOS_ESTRUTURADOS:
            if resposta is None:
                raise HTTPException(400, "Esta pergunta requer resposta_json.")
            if isinstance(resposta, str):
                try:
                    resposta = json.loads(resposta)
                except ValueError:
                    raise HTTPException(400, "resposta_json não é JSON válido.")
            cfg = tipos.carregar(pergunta["dados_json"])
            if cfg is None or tipos.validar_dados(tipo, cfg):
                raise HTTPException(409, "Esta pergunta está mal configurada no backoffice.")
            try:
                ok, certos, total = tipos.avaliar(tipo, cfg, resposta)
            except tipos.RespostaInvalida as e:
                raise HTTPException(400, str(e))
            acertou = 1 if ok else 0
            resposta_txt = json.dumps(resposta, ensure_ascii=False)
            id_opcao = None
        else:
            raise HTTPException(409, f"Tipo de pergunta desconhecido: {tipo}.")

        c.execute(
            "INSERT INTO respostas (id_sessao, id_pergunta, id_opcao_escolhida, resposta_json, acertou, "
            "tempo_resposta_segundos, data_hora) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (id_sessao, dados.id_pergunta, id_opcao, resposta_txt, acertou,
             round(dados.tempo_resposta_segundos, 2), agora()))
        pontuacao = calcular_pontuacao(c, id_sessao)
        c.execute("UPDATE sessoes SET pontuacao_total = ? WHERE id = ?", (pontuacao, id_sessao))
    return {
        "correta": bool(acertou),
        "acertou": bool(acertou),  # nome usado na versão anterior da API
        "explicacao": pergunta["explicacao"] or "",
        "id_opcao_correta": id_correta,
        "itens_certos": certos,
        "itens_total": total,
        "pontuacao_atual": pontuacao,
    }


@app.post("/api/sessao/{id_sessao}/finalizar", tags=["Unity"])
def api_finalizar(id_sessao: int, dados: Optional[FinalizarIn] = None):
    """
    Fecha a sessão e grava o tempo total e a pontuação final
    (`PONTOS_POR_ACERTO` × nº de perguntas diferentes acertadas).
    O corpo é opcional; chamadas repetidas devolvem o resultado já gravado.
    """
    with db() as c:
        s = c.execute("SELECT * FROM sessoes WHERE id = ?", (id_sessao,)).fetchone()
        if not s:
            raise HTTPException(404, "Sessão não encontrada.")
        if not s["fim"]:
            fim = agora()
            if dados and dados.tempo_total_segundos is not None:
                total = int(round(dados.tempo_total_segundos))
            else:
                delta = datetime.strptime(fim, FORMATO_DATA) - datetime.strptime(s["inicio"], FORMATO_DATA)
                total = max(0, int(delta.total_seconds()))
            pontuacao = calcular_pontuacao(c, id_sessao)
            c.execute("UPDATE sessoes SET fim = ?, tempo_total_segundos = ?, pontuacao_total = ? WHERE id = ?",
                      (fim, total, pontuacao, id_sessao))
        s = c.execute(SQL_SESSOES + " WHERE se.id = ? GROUP BY se.id", (id_sessao,)).fetchone()
    return {
        "id_sessao": s["id"],
        "pontuacao_total": s["pontuacao_total"],
        "tempo_total_segundos": s["tempo_total_segundos"],
        "tempo_formatado": mmss(s["tempo_total_segundos"]),
        "total_respostas": s["n_respostas"],
        "total_certas": s["n_certas"],
    }


# =====================================================================
#  JOGO UNITY WEBGL (rota raiz "/") — tem de ficar no FIM do ficheiro:
#  o mount em "/" só recebe o que nenhuma rota acima (backoffice, /api, /docs) tratou.
# =====================================================================

WEBGL_DIR = os.environ.get("WEBGL_DIR") or os.path.join(BASE_DIR, "Build_WebGL")


class UnityStaticFiles(StaticFiles):
    """
    StaticFiles que serve os ficheiros comprimidos do Unity com os cabeçalhos certos:
    `.unityweb` / `.gz` → Content-Encoding: gzip, `.br` → Content-Encoding: br, e o
    Content-Type do ficheiro descomprimido (wasm, js, json ou binário).
    Assim o navegador descomprime sozinho e o jogo carrega mais depressa.
    """

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        nome = path.lower()
        for ext, codificacao in ((".unityweb", None), (".gz", "gzip"), (".br", "br")):
            if nome.endswith(ext):
                base = nome[: -len(ext)]
                if codificacao is None:   # .unityweb: gzip ou brotli, detetado pelo formato (ver abaixo)
                    codificacao = self._detetar_codificacao(path)
                if codificacao:
                    resp.headers["Content-Encoding"] = codificacao
                resp.headers["Content-Type"] = (
                    "application/wasm" if base.endswith(".wasm") else
                    "application/javascript" if base.endswith(".js") else
                    "application/json" if base.endswith(".json") else
                    "application/octet-stream")
                resp.headers["Cache-Control"] = "public, max-age=86400"
                break
        return resp

    def _detetar_codificacao(self, path: str):
        """Lê os 2 primeiros bytes: 1f 8b = gzip. Sem essa assinatura, o ficheiro não está comprimido
        (ou é brotli, que não tem assinatura — nesse caso o Unity usa a extensão .br)."""
        try:
            with open(os.path.join(self.directory, path), "rb") as f:
                return "gzip" if f.read(2) == b"\x1f\x8b" else None
        except OSError:
            return None


if os.path.isdir(WEBGL_DIR):
    app.mount("/", UnityStaticFiles(directory=WEBGL_DIR, html=True), name="jogo")
else:
    @app.get("/", include_in_schema=False)
    def raiz_sem_jogo():
        return RedirectResponse("/backoffice")
