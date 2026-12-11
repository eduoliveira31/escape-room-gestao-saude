# Escape Room Digital — Gestão em Saúde · Backoffice + API

## Links de Acesso Online

- **Jogar Escape Room (Alunos):** https://escape-room-gestao-saude.onrender.com/
- **Painel Backoffice (Docente):** https://escape-room-gestao-saude.onrender.com/backoffice

---

Aplicação FastAPI + SQLite que serve, ao mesmo tempo, o **Jogo WebGL (Unity 6)**, o **Backoffice para o docente** e a **API REST**.

## Arranque rápido (Windows)

1. Ter o **Python 3.10+** instalado (com a opção *Add python.exe to PATH*).
2. Fazer duplo clique em **`iniciar_servidor.bat`**.
   - Na 1.ª vez cria o ambiente virtual `.venv` e instala as dependências (precisa de Internet).
   - Abre o browser em <http://localhost:8000/> (jogo) e <http://localhost:8000/backoffice> (painel).
3. Para parar: fechar a janela da consola (ou `Ctrl+C`).

A base de dados `escaperoom.db` é criada automaticamente na primeira execução, com as 3 salas e as **32 perguntas/desafios oficiais**
(28 questões da professora + 4 desafios MANAGE2ESCAPE). Para recomeçar do zero, basta apagar o `escaperoom.db` com o servidor parado.
Bases de dados de versões anteriores são atualizadas automaticamente (novas colunas `turma`, `tipo`, `dados_json`, `resposta_json`).

## Estrutura

```
Backoffice_EscapeRoom/
├── main.py                # rotas do backoffice + API REST
├── tipos.py               # tipos de pergunta: validação, avaliação e resumos
├── database.py            # esquema SQLite, migração, dados iniciais (32 perguntas)
├── escaperoom.db          # (gerado automaticamente)
├── schema_mysql.sql       # mesmo esquema para MySQL/MariaDB
├── templates/             # páginas HTML (Jinja2 + Bootstrap 5)
├── unity/EscapeRoomApi.cs # cliente C# pronto a usar no Unity 6
├── requirements.txt
└── iniciar_servidor.bat
```

## Conteúdo por sala

| Sala | Perguntas | Tipos |
|---|---|---|
| 1 — Receção/Gabinete | 9 | 8 escolha múltipla (teorias da administração) + 1 V/F |
| 2 — Enfermaria Central | 11 | 8 escolha múltipla + 2 V/F (métodos de organização) + **Desafio 1** (correspondência) |
| 3 — Sala de Reuniões/Direção | 12 | 2 escolha múltipla + 7 V/F + **Desafio 2** (classificação V/D) + **Desafio 3** (cofre) + **Desafio 4** (ordenação) |

## Tipos de pergunta

A coluna `perguntas.tipo` define como a pergunta é apresentada e validada. Os dois primeiros usam a tabela `opcoes`;
os restantes guardam a sua estrutura (incluindo a solução) em `perguntas.dados_json`.

| `tipo` | Opções / `dados_json` | Resposta do jogador |
|---|---|---|
| `escolha_multipla` | 3–4 opções, 1 correta | `id_opcao_escolhida` |
| `vf` | opções «Verdadeiro» / «Falso» | `id_opcao_escolhida` |
| `correspondencia` | `{"pares": [{"esquerda": "...", "direita": "..."}]}` | `{"pares": [{"esquerda": "...", "direita": "..."}]}` |
| `classificacao_vd` | `{"itens": [{"texto": "...", "correta": "V"}]}` | `{"itens": [{"texto": "...", "classificacao": "V"}]}` |
| `cofre` | `{"chave": [{"algarismo": 1, "teoria": "..."}], "ordem_metodos": [...], "codigo": "12345"}` | `{"codigo": "12345"}` |
| `ordenacao` | `{"cartoes": [...baralhados], "ordem_correta": [...]}` | `{"ordem": ["...", "..."]}` |

Os tipos estruturados aceitam também `titulo`, `interacao` e `instrucao` (textos do desafio, enviados ao jogo).
Um desafio só está **correto** se estiver completamente certo; `itens_certos`/`itens_total` dão feedback parcial
(no cofre não há feedback parcial, para não permitir adivinhar o código).

## Backoffice

| Página | Função |
|---|---|
| `/` | Painel: nº de sessões, taxa de acerto, tempo médio, perguntas ativas por sala, perguntas com menor taxa de acerto |
| `/perguntas` | Filtrar por sala/tema/**tipo**/estado; badge do tipo em cada pergunta; adicionar, editar, ativar/desativar e eliminar. O formulário **adapta-se ao tipo** (opções, V/F, pares, itens V/D, chave + código do cofre, cartões) |
| `/resultados` | Sessões com aluno, número, **turma**, data, **Tempo Total** mm:ss (já com penalizações) e `N erros · +MM:SS`; filtros por aluno, **turma** e estado; **Ver Detalhes** e **Exportar CSV** (resumo ou detalhado, respeitam os filtros) |
| `/leaderboard` | Pódio e ranking das sessões concluídas (menor Tempo Total primeiro), filtro por turma |
| `/docs` | Documentação interativa da API (Swagger) — acessível por URL, já não consta da navegação |

- O tipo de uma pergunta não pode ser alterado depois de criada (crie uma nova).
- Uma pergunta que já tenha respostas de alunos não pode ser eliminada (perder-se-ia o histórico): desative-a.
- Nos desafios, escreva os cartões da ordenação **já pela ordem correta**; o jogo baralha-os.

## API para o Unity

| Método | Endpoint | Corpo / parâmetros | Resposta |
|---|---|---|---|
| GET | `/api/salas` | — | `{ "salas": [...] }` |
| GET | `/api/sala/{id_sala}/pergunta-aleatoria?excluir=1,2` | `excluir` (opcional), `id_sessao` (opcional — exclui as já respondidas) | `{ id_pergunta, id_sala, tipo, enunciado, tema, dificuldade, opcoes, dados_json, restantes }` · **404** se não houver mais |
| POST | `/api/sessao/iniciar` | `{ "nome_aluno": "Ana", "numero_aluno": "29123", "turma": "Turma A" }` (`turma` e `numero_aluno` opcionais; sem turma → `"Sem turma"`) | `{ id_sessao, inicio, turma }` |
| POST | `/api/sessao/{id}/responder` | `{ "id_pergunta": 1, "id_opcao_escolhida": 3, "tempo_resposta_segundos": 12.5 }` **ou** `{ "id_pergunta": 25, "resposta_json": "{\"codigo\":\"12345\"}", "tempo_resposta_segundos": 40 }` | `{ correta, acertou, explicacao, id_opcao_correta, itens_certos, itens_total, pontuacao_atual }` |
| POST | `/api/sessao/{id}/finalizar` | opcional: `{ "tempo_total_segundos": 431 }` | `{ id_sessao, pontuacao_total, tempo_total_segundos, tempo_formatado, total_respostas, total_certas }` |

- **Sem solução no cliente:** nas perguntas com opções, estas vêm baralhadas e sem indicar a correta; nos desafios,
  `dados_json` nunca inclui a solução (a coluna da direita da correspondência e os cartões vêm baralhados).
- **`dados_json` e `resposta_json` são strings JSON** (o `JsonUtility` do Unity não lê objetos de forma livre). Em `resposta_json`
  o servidor aceita também um objeto JSON normal, para outros clientes.
- **Formato do `dados_json` enviado ao Unity**
  - `correspondencia`: `{titulo, interacao, instrucao, esquerda: [...], direita: [...baralhadas]}`
  - `classificacao_vd`: `{titulo, interacao, instrucao, itens: [...], opcoes: ["V","D"], rotulos: ["Vantagem","Desvantagem"]}`
  - `cofre`: `{titulo, interacao, instrucao, chave: [{algarismo, teoria}], ordem_metodos: [...], num_algarismos}`
  - `ordenacao`: `{titulo, interacao, instrucao, cartoes: [...baralhados]}`
- **Erros:** `400` resposta mal formada (ou a pergunta exige `id_opcao_escolhida` / `resposta_json`), `404` sessão/pergunta/sala inexistente
  ou sala sem perguntas, `409` sessão já finalizada. Respostas inválidas não ficam gravadas.
- **Tempo + Penalizações (backoffice):** Tempo Total = (fim − início) + `PENALIZACAO_ERRO_SEGUNDOS` (30 s) × respostas erradas, calculado ao consultar. O backoffice já não mostra pontuação; a API continua a devolver `pontuacao_*` por compatibilidade.
- **Pontuação (legado, só API):** `100 × nº de perguntas diferentes acertadas` (`PONTOS_POR_ACERTO` em `main.py`). Todas as tentativas ficam registadas
  (`respostas.resposta_json` guarda a resposta estruturada), mas cada pergunta só conta uma vez.
- `explicacao` vem sempre na resposta (também quando se falha); se o jogo deixar repetir um desafio, mostre-a só quando `correta` for `true`,
  porque a explicação do cofre e dos outros desafios revela a solução.
- Se `tempo_total_segundos` não for enviado ao finalizar, o servidor calcula-o (fim − início). CORS está aberto (builds WebGL).

### Unity 6

1. Copiar `unity/EscapeRoomApi.cs` para `Assets/Scripts/` e adicioná-lo a um GameObject da cena inicial.
2. Em **Edit › Project Settings › Player › Other Settings › Allow downloads over HTTP**, escolher *Always allowed* (ou *Allowed in Development Builds*).
3. O topo do ficheiro tem exemplos para iniciar sessão (com turma), apresentar cada tipo (`p.Dados<DadosCofre>()`, …) e responder
   (`ResponderOpcao`, `ResponderCorrespondencia`, `ResponderClassificacao`, `ResponderCofre`, `ResponderOrdenacao`).
   `Responder(...)` e `IniciarSessao(nome, numero, cb)` continuam a funcionar como antes.

## Migrar para MySQL/MariaDB

O esquema SQLite usa os mesmos nomes de tabelas, colunas e tipos (`VARCHAR`, `TINYINT(1)`, `DECIMAL(8,2)`, `DATETIME`, `TEXT`).
Executar `schema_mysql.sql` cria a base de dados equivalente (o ficheiro inclui também os `ALTER TABLE` para uma base MySQL da versão anterior).
As datas são gravadas como `YYYY-MM-DD HH:MM:SS`, compatível com `DATETIME`; `dados_json` e `resposta_json` são `TEXT` com JSON.


## Produção na cloud (Render / Railway) e jogo WebGL

- **Jogo:** a pasta `Build_WebGL/` é servida em `/` (abre o `index.html`). Os ficheiros `.unityweb`/`.gz`/`.br` saem com `Content-Encoding` e `Content-Type` corretos.
- **Backoffice:** passou para `http://localhost:8000/backoffice` (as páginas `/perguntas`, `/resultados`, `/leaderboard` e a API `/api/...` mantêm-se).
- **Arranque:** `Procfile` → `uvicorn main:app --host 0.0.0.0 --port $PORT`.
- **Variáveis de ambiente:**
  | Variável | Efeito |
  |---|---|
  | `DB_PATH` | Caminho da base SQLite (ex.: `/data/escaperoom.db` num disco persistente). Por omissão: `escaperoom.db` junto ao código. |
  | `BACKOFFICE_PASSWORD` | Se definida, o backoffice pede login (HTTP Basic; utilizador `BACKOFFICE_USER`, por omissão `admin`). A API e o jogo ficam abertos. **Defina-a na cloud.** |
  | `WEBGL_DIR` | Pasta do build WebGL (por omissão `Build_WebGL/`). |
- **Disco persistente:** sem disco, o SQLite da cloud perde-se a cada deploy. Monte um disco (ex.: em `/data`) e defina `DB_PATH=/data/escaperoom.db`; na 1.ª execução a BD é criada com as 32 perguntas oficiais.


## Anos e turnos, consulta de aluno

- **`/turmas`** (backoffice): criar (vários turnos de uma vez, separados por vírgula), ativar/desativar e eliminar combinações Ano + Turno. Tabela `turmas_turnos`; `sessoes` ganhou `ano` e `turno` (a coluna `turma` mantém-se e é preenchida com `"<ano> - <turno>"`). A migração é automática e não altera sessões antigas.
- **`GET /api/turmas`** → `{"turmas": [{"id": 1, "ano": "1.º Ano", "turno": "Turno A"}]}` (só as ativas).
- **`GET /api/aluno/{numero_aluno}`** → `{"encontrado": true, "numero_aluno": "29123", "nome_aluno": "Ana Silva", "ano": "1.º Ano", "turno": "Turno A"}` ou `{"encontrado": false}` (sessão mais recente desse número).
- **`POST /api/sessao/iniciar`** aceita também `ano` e `turno` (opcionais); resposta: `{id_sessao, inicio, turma, ano, turno}`.
- **Resultados:** filtros por Ano e Turno; clicar nos cabeçalhos ordena (Aluno, Número, Ano/Turno, Data, Tempo Total, Erros; 1.º clique ascendente, 2.º descendente). O CSV respeita filtros e ordenação.

## Estados das sessões

`Concluída` (tem `fim`), `Em curso` (sem `fim`, atividade há menos de `TIMEOUT_SESSAO_MINUTOS`, 60 por omissão; configurável em `main.py` ou pela variável de ambiente com o mesmo nome) e `Não completada` (sem `fim` e inativa há mais tempo; a atividade é a última resposta ou, se não houver, o início). O estado é calculado ao consultar. Filtro em `/resultados`: Todos / Concluída / Em curso / Não completada.
