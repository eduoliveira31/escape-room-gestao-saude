"""
Camada de base de dados (SQLite) do Backoffice / API do Escape Room.

A estrutura das tabelas segue o modelo da AC2 e usa apenas tipos e
construções SQL que existem também em MySQL/MariaDB, para facilitar a
migração (ver schema_mysql.sql).

O ficheiro escaperoom.db é criado automaticamente na primeira execução.
Bases de dados criadas por versões anteriores são atualizadas automaticamente
(colunas turma, tipo, dados_json e resposta_json).
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Caminho da base de dados SQLite. Na cloud, apontar DB_PATH para o disco persistente
# (ex.: DB_PATH=/data/escaperoom.db). Por omissão usa o ficheiro local ao lado do código.
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE_DIR, "escaperoom.db")

FORMATO_DATA = "%Y-%m-%d %H:%M:%S"  # compatível com DATETIME do MySQL
TURMA_PADRAO = "Sem turma"          # valor usado quando o Unity não envia a turma

SCHEMA = """
CREATE TABLE IF NOT EXISTS salas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ordem           INTEGER      NOT NULL,
    nome_sala       VARCHAR(100) NOT NULL,
    tema_principal  VARCHAR(150)
);

CREATE TABLE IF NOT EXISTS perguntas (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    id_sala      INTEGER      NOT NULL,
    tipo         VARCHAR(30)  NOT NULL DEFAULT 'escolha_multipla',
    enunciado    TEXT         NOT NULL,
    tema         VARCHAR(100),
    dificuldade  VARCHAR(20)  NOT NULL DEFAULT 'Média',
    explicacao   TEXT,
    dados_json   TEXT,
    ativa        TINYINT(1)   NOT NULL DEFAULT 1,
    FOREIGN KEY (id_sala) REFERENCES salas(id)
);

CREATE TABLE IF NOT EXISTS opcoes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    id_pergunta  INTEGER      NOT NULL,
    texto        VARCHAR(255) NOT NULL,
    correta      TINYINT(1)   NOT NULL DEFAULT 0,
    FOREIGN KEY (id_pergunta) REFERENCES perguntas(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sessoes (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    nome_aluno            VARCHAR(150) NOT NULL,
    numero_aluno          VARCHAR(50),
    turma                 VARCHAR(50)  NOT NULL DEFAULT 'Sem turma',   -- "<ano> - <turno>" (legado/compatibilidade)
    ano                   VARCHAR(50)  NOT NULL DEFAULT '',
    turno                 VARCHAR(50)  NOT NULL DEFAULT '',
    inicio                DATETIME     NOT NULL,
    fim                   DATETIME,
    tempo_total_segundos  INTEGER,
    pontuacao_total       INTEGER      NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS respostas (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    id_sessao                INTEGER       NOT NULL,
    id_pergunta              INTEGER       NOT NULL,
    id_opcao_escolhida       INTEGER,
    resposta_json            TEXT,
    acertou                  TINYINT(1)    NOT NULL DEFAULT 0,
    tempo_resposta_segundos  DECIMAL(8,2)  NOT NULL DEFAULT 0,
    data_hora                DATETIME      NOT NULL,
    FOREIGN KEY (id_sessao)          REFERENCES sessoes(id),
    FOREIGN KEY (id_pergunta)        REFERENCES perguntas(id),
    FOREIGN KEY (id_opcao_escolhida) REFERENCES opcoes(id)
);

CREATE TABLE IF NOT EXISTS turmas_turnos (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ano    VARCHAR(50) NOT NULL,
    turno  VARCHAR(50) NOT NULL,
    ativa  INTEGER     NOT NULL DEFAULT 1,
    UNIQUE (ano, turno)
);

CREATE INDEX IF NOT EXISTS idx_perguntas_sala   ON perguntas(id_sala);
CREATE INDEX IF NOT EXISTS idx_opcoes_pergunta  ON opcoes(id_pergunta);
CREATE INDEX IF NOT EXISTS idx_respostas_sessao ON respostas(id_sessao);
"""

# Colunas acrescentadas depois da 1.ª versão (aplicadas a bases de dados antigas).
COLUNAS_NOVAS = {
    "perguntas": [("tipo", "VARCHAR(30) NOT NULL DEFAULT 'escolha_multipla'"), ("dados_json", "TEXT")],
    "sessoes": [("turma", f"VARCHAR(50) NOT NULL DEFAULT '{TURMA_PADRAO}'"),
                ("ano", "VARCHAR(50) NOT NULL DEFAULT ''"),
                ("turno", "VARCHAR(50) NOT NULL DEFAULT ''")],
    "respostas": [("resposta_json", "TEXT")],
}

SALAS_INICIAIS = [
    (1, "Receção/Gabinete", "Acolhimento, atendimento e gestão administrativa"),
    (2, "Enfermaria Central", "Gestão de recursos, stocks e indicadores do internamento"),
    (3, "Sala de Reuniões/Direção", "Gestão estratégica, liderança e qualidade"),
]

# (ordem_sala, tipo, enunciado, tema, dificuldade, explicacao, [(texto, correta), ...], dados_json_como_dict)
# Conteúdo oficial: questões da professora (questões_2.docx) + desafios MANAGE2ESCAPE (PDF).
# Tipos com opções (escolha_multipla, vf) usam a tabela `opcoes`; os restantes guardam a estrutura em dados_json.
PERGUNTAS_INICIAIS = [
    # ===== Sala 1 — Receção/Gabinete (9) =====
    (1, "escolha_multipla",
     "Uma equipa de enfermagem organiza o trabalho através da divisão e padronização das tarefas, procurando aumentar a eficiência. Esta abordagem está associada a que teoria?",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria da Administração Científica.",
     [("Teoria das Relações Humanas", 0),
      ("Teoria da Administração Científica", 1),
      ("Teoria da Contingência", 0),
      ("Teoria dos Sistemas", 0)],
     None),
    (1, "escolha_multipla",
     "Num hospital, a organização do trabalho assenta em normas escritas, hierarquias definidas e procedimentos formais. Qual é a teoria associada a esta abordagem?",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria da Burocracia.",
     [("Teoria Comportamental", 0),
      ("Teoria dos Sistemas", 0),
      ("Teoria da Burocracia", 1),
      ("Teoria das Relações Humanas", 0)],
     None),
    (1, "escolha_multipla",
     "Um enfermeiro gestor promove reuniões para ouvir os profissionais, melhorar a comunicação e aumentar a motivação da equipa. Esta abordagem está relacionada com:",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria das Relações Humanas.",
     [("Teoria Clássica", 0),
      ("Administração Científica", 0),
      ("Teoria da Burocracia", 0),
      ("Teoria das Relações Humanas", 1)],
     None),
    (1, "escolha_multipla",
     "Uma organização hospitalar reconhece que o seu funcionamento depende tanto da estrutura hierárquica como das relações informais entre os profissionais. Esta perspetiva corresponde à:",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria Estruturalista.",
     [("Teoria Estruturalista", 1),
      ("Teoria da Administração Científica", 0),
      ("Teoria da Contingência", 0),
      ("Teoria da Burocracia", 0)],
     None),
    (1, "escolha_multipla",
     "Um hospital implementa um novo sistema informático e promove formação para que os profissionais adaptem os seus processos de trabalho. Esta abordagem corresponde à:",
     "Teorias da Administração", "Média",
     "Resposta correta: Abordagem Sociotécnica.",
     [("Teoria Clássica", 0),
      ("Abordagem Sociotécnica", 1),
      ("Teoria da Burocracia", 0),
      ("Administração Científica", 0)],
     None),
    (1, "escolha_multipla",
     "Um enfermeiro gestor valoriza a autonomia, a participação nas decisões e a capacidade dos profissionais para assumir responsabilidades. Esta abordagem está associada a que teoria da administração?",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria Comportamental.",
     [("Teoria da Administração Científica", 0),
      ("Teoria da Burocracia", 0),
      ("Teoria Clássica", 0),
      ("Teoria Comportamental", 1)],
     None),
    (1, "escolha_multipla",
     "Num hospital, um problema na farmácia interfere com o funcionamento da enfermaria. Qual é a teoria que melhor explica esta interdependência entre serviços?",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria dos Sistemas.",
     [("Teoria da Burocracia", 0),
      ("Teoria dos Sistemas", 1),
      ("Teoria Clássica", 0),
      ("Teoria das Relações Humanas", 0)],
     None),
    (1, "escolha_multipla",
     "Um enfermeiro gestor adapta a organização dos cuidados às características dos doentes, aos recursos disponíveis e ao contexto do serviço. Esta abordagem reflete a:",
     "Teorias da Administração", "Média",
     "Resposta correta: Teoria da Contingência.",
     [("Teoria da Contingência", 1),
      ("Teoria da Burocracia", 0),
      ("Teoria Clássica", 0),
      ("Administração Científica", 0)],
     None),
    (1, "vf",
     "A Administração Científica procura aumentar a eficiência através da divisão e padronização das tarefas.",
     "Teorias da Administração", "Fácil",
     "Verdadeiro. A Administração Científica procura aumentar a eficiência através da divisão e padronização das tarefas.",
     [("Verdadeiro", 1),
      ("Falso", 0)],
     None),
    # ===== Sala 2 — Enfermaria Central (10 + Desafio 1) =====
    (2, "escolha_multipla",
     "Qual das seguintes características está associada ao Método Funcional de organização dos cuidados de enfermagem?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Os cuidados são distribuídos por tarefas específicas.",
     [("Um enfermeiro acompanha o doente durante todo o internamento", 0),
      ("Um enfermeiro coordena o percurso assistencial entre instituições", 0),
      ("Os cuidados são distribuídos por tarefas específicas", 1),
      ("Cada enfermeiro assume os cuidados integrais de um grupo de doentes durante o turno", 0)],
     None),
    (2, "escolha_multipla",
     "Qual é uma das principais desvantagens do Método Funcional?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Fragmentação dos cuidados de enfermagem.",
     [("Maior continuidade dos cuidados", 0),
      ("Maior proximidade entre enfermeiro e doente", 0),
      ("Maior individualização dos cuidados", 0),
      ("Fragmentação dos cuidados de enfermagem", 1)],
     None),
    (2, "escolha_multipla",
     "No Método Individual de organização dos cuidados, o enfermeiro:",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Planeia, executa e avalia os cuidados dos doentes que lhe são atribuídos durante o turno.",
     [("Planeia, executa e avalia os cuidados dos doentes que lhe são atribuídos durante o turno", 1),
      ("Executa apenas uma tarefa específica para todos os doentes", 0),
      ("Coordena exclusivamente os recursos administrativos", 0),
      ("Acompanha obrigatoriamente o doente em diferentes instituições", 0)],
     None),
    (2, "escolha_multipla",
     "Na distribuição dos doentes segundo o Método Individual, qual dos seguintes aspetos deve ser considerado?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: O grau de dependência dos doentes e as competências dos enfermeiros.",
     [("Apenas o número de camas disponíveis", 0),
      ("O grau de dependência dos doentes e as competências dos enfermeiros", 1),
      ("Exclusivamente a ordem de admissão dos doentes", 0),
      ("Apenas a preferência dos profissionais", 0)],
     None),
    (2, "escolha_multipla",
     "No Método de Trabalho em Equipa, a organização dos cuidados depende principalmente de:",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Comunicação, colaboração e coordenação dos profissionais.",
     [("Trabalho isolado de cada enfermeiro", 0),
      ("Distribuição exclusiva de tarefas técnicas", 0),
      ("Comunicação, colaboração e coordenação dos profissionais", 1),
      ("Ausência de liderança na equipa", 0)],
     None),
    (2, "escolha_multipla",
     "No Método de Enfermeiro de Referência, qual é a principal responsabilidade do enfermeiro designado?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Coordenar o plano de cuidados desde a admissão até à alta.",
     [("Executar exclusivamente procedimentos técnicos", 0),
      ("Organizar apenas os cuidados de higiene", 0),
      ("Distribuir tarefas administrativas pelos profissionais", 0),
      ("Coordenar o plano de cuidados desde a admissão até à alta", 1)],
     None),
    (2, "escolha_multipla",
     "Qual é uma das principais vantagens do Método de Enfermeiro de Referência?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Maior continuidade e responsabilização pelos cuidados.",
     [("Maior continuidade e responsabilização pelos cuidados", 1),
      ("Redução da comunicação entre enfermeiros", 0),
      ("Distribuição exclusiva dos cuidados por tarefas", 0),
      ("Ausência de planeamento individualizado", 0)],
     None),
    (2, "escolha_multipla",
     "Um enfermeiro acompanha uma pessoa com doença crónica, articulando o internamento, as consultas e os recursos comunitários. Qual é o método de organização dos cuidados que melhor corresponde a esta situação?",
     "Métodos de Organização dos Cuidados", "Média",
     "Resposta correta: Método de Gestão de Casos.",
     [("Método Funcional", 0),
      ("Método de Gestão de Casos", 1),
      ("Método Individual", 0),
      ("Método de Trabalho em Equipa", 0)],
     None),
    (2, "vf",
     "No Método Funcional, cada enfermeiro assume a responsabilidade integral pelo plano de cuidados durante todo o internamento.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Falso. No Método Funcional os cuidados são distribuídos por tarefas; a responsabilidade pelo plano de cuidados desde a admissão até à alta é do Enfermeiro de Referência.",
     [("Verdadeiro", 0),
      ("Falso", 1)],
     None),
    (2, "vf",
     "No Método Individual, o enfermeiro é responsável pelo planeamento, execução e avaliação dos cuidados dos doentes que lhe são atribuídos durante o turno.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Verdadeiro. No Método Individual o enfermeiro planeia, executa e avalia os cuidados dos doentes que lhe são atribuídos durante o turno.",
     [("Verdadeiro", 1),
      ("Falso", 0)],
     None),
    (2, "correspondencia",
     "Quem cuida de quem? Liga cada descrição ao método de trabalho correspondente (cada método é utilizado uma vez).",
     "Métodos de Organização dos Cuidados", "Média",
     "1 → Método Individual; 2 → Enfermeiro de Referência; 3 → Método de Trabalho em Equipa; 4 → Gestão de Casos.",
     [],
     {
       "titulo": "Quem cuida de quem?",
       "interacao": "Quadro de distribuição de doentes",
       "instrucao": "Liga cada descrição da coluna esquerda ao método de trabalho correspondente da coluna direita. Cada método é utilizado uma vez.",
       "pares": [
         {
           "esquerda": "O enfermeiro planeia, executa e avalia os cuidados dos doentes atribuídos durante o turno.",
           "direita": "Método Individual"
         },
         {
           "esquerda": "Um enfermeiro assume a coordenação do plano de cuidados desde a admissão até à alta.",
           "direita": "Enfermeiro de Referência"
         },
         {
           "esquerda": "Um enfermeiro coordena uma pequena equipa de profissionais.",
           "direita": "Método de Trabalho em Equipa"
         },
         {
           "esquerda": "Um enfermeiro articula cuidados entre o hospital e os recursos comunitários.",
           "direita": "Gestão de Casos"
         }
       ]
     }),
    # ===== Sala 3 — Sala de Reuniões/Direção (9 + Desafios 2, 3 e 4) =====
    (3, "escolha_multipla",
     "Qual das seguintes associações entre teorias da administração e métodos de trabalho corresponde ao enquadramento apresentado na aula?",
     "Teorias e Métodos", "Média",
     "Resposta correta: Método Funcional e Administração Científica.",
     [("Método Funcional e Teoria das Relações Humanas", 0),
      ("Método Individual e Teoria da Contingência", 0),
      ("Método Funcional e Administração Científica", 1),
      ("Método de Equipa e Teoria da Burocracia", 0)],
     None),
    (3, "escolha_multipla",
     "O Método de Trabalho em Equipa aproxima-se dos princípios de que teoria da administração, ao valorizar a colaboração e a comunicação entre profissionais?",
     "Teorias e Métodos", "Média",
     "Resposta correta: Teoria das Relações Humanas.",
     [("Teoria da Burocracia", 0),
      ("Teoria da Contingência", 0),
      ("Administração Científica", 0),
      ("Teoria das Relações Humanas", 1)],
     None),
    (3, "vf",
     "A Teoria Clássica considera que o planeamento e a organização não são necessários para o funcionamento dos serviços de enfermagem.",
     "Teorias da Administração", "Fácil",
     "Falso. A Teoria Clássica atribui ao planeamento e à organização um papel central no funcionamento dos serviços.",
     [("Verdadeiro", 0),
      ("Falso", 1)],
     None),
    (3, "vf",
     "A Teoria das Relações Humanas valoriza a motivação, a comunicação e as relações interpessoais no ambiente de trabalho.",
     "Teorias da Administração", "Fácil",
     "Verdadeiro. A Teoria das Relações Humanas valoriza a motivação, a comunicação e as relações interpessoais no trabalho.",
     [("Verdadeiro", 1),
      ("Falso", 0)],
     None),
    (3, "vf",
     "A abordagem sociotécnica defende que a introdução de tecnologia deve ocorrer sem considerar as necessidades dos profissionais.",
     "Teorias da Administração", "Fácil",
     "Falso. A abordagem sociotécnica exige que a introdução de tecnologia tenha em conta as necessidades dos profissionais.",
     [("Verdadeiro", 0),
      ("Falso", 1)],
     None),
    (3, "vf",
     "A Teoria da Contingência considera que diferentes serviços de saúde podem necessitar de diferentes formas de organização e gestão.",
     "Teorias da Administração", "Fácil",
     "Verdadeiro. Para a Teoria da Contingência, diferentes serviços de saúde podem necessitar de diferentes formas de organização e gestão.",
     [("Verdadeiro", 1),
      ("Falso", 0)],
     None),
    (3, "vf",
     "No Método de Trabalho em Equipa, a comunicação entre profissionais não é necessária para a organização dos cuidados.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Falso. O Método de Trabalho em Equipa depende da comunicação, colaboração e coordenação dos profissionais.",
     [("Verdadeiro", 0),
      ("Falso", 1)],
     None),
    (3, "vf",
     "No Método de Enfermeiro de Referência, a continuidade dos cuidados e a responsabilização pelo plano de cuidados são princípios fundamentais.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Verdadeiro. No Enfermeiro de Referência, a continuidade dos cuidados e a responsabilização pelo plano de cuidados são princípios fundamentais.",
     [("Verdadeiro", 1),
      ("Falso", 0)],
     None),
    (3, "vf",
     "O Método de Gestão de Casos limita-se à organização dos cuidados durante um único turno de enfermagem.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Falso. A Gestão de Casos articula os cuidados entre diferentes contextos (por exemplo, hospital e recursos comunitários), indo além de um único turno.",
     [("Verdadeiro", 0),
      ("Falso", 1)],
     None),
    (3, "classificacao_vd",
     "Vantagem ou desvantagem? Classifica cada característica do Método de Trabalho em Equipa.",
     "Métodos de Organização dos Cuidados", "Fácil",
     "Vantagens: satisfação no trabalho e qualidade dos cuidados. Desvantagens: responsabilidade diluída, pouco tempo para planeamento e risco de fragmentação dos cuidados.",
     [],
     {
       "titulo": "Vantagem ou desvantagem?",
       "interacao": "Cartões de organização dos cuidados",
       "instrucao": "Classifica cada característica do Método de Trabalho em Equipa como vantagem (V) ou desvantagem (D).",
       "itens": [
         {
           "texto": "Satisfação no trabalho",
           "correta": "V"
         },
         {
           "texto": "Responsabilidade diluída",
           "correta": "D"
         },
         {
           "texto": "Qualidade dos cuidados",
           "correta": "V"
         },
         {
           "texto": "Pouco tempo para planeamento",
           "correta": "D"
         },
         {
           "texto": "Risco de fragmentação dos cuidados",
           "correta": "D"
         }
       ]
     }),
    (3, "cofre",
     "O código das teorias: descobre o código de cinco algarismos que abre o cofre.",
     "Teorias e Métodos", "Difícil",
     "Funcional = 1; Individual = 2; Trabalho em Equipa = 3; Enfermeiro de Referência = 4; Gestão de Casos = 5. Código: 12345. (Correspondências conceptuais utilizadas na Aula 1, sem equivalência teórica exclusiva.)",
     [],
     {
       "titulo": "O código das teorias",
       "interacao": "Cofre digital",
       "instrucao": "O cofre está protegido por um código de cinco algarismos. Relaciona cada método de trabalho com a teoria da administração indicada na chave, de acordo com o enquadramento apresentado na aula.",
       "chave": [
         {
           "algarismo": 1,
           "teoria": "Administração Científica"
         },
         {
           "algarismo": 2,
           "teoria": "Teoria Clássica"
         },
         {
           "algarismo": 3,
           "teoria": "Teoria das Relações Humanas"
         },
         {
           "algarismo": 4,
           "teoria": "Teoria dos Sistemas"
         },
         {
           "algarismo": 5,
           "teoria": "Teoria da Contingência"
         }
       ],
       "ordem_metodos": [
         "Método Funcional",
         "Método Individual",
         "Método de Trabalho em Equipa",
         "Enfermeiro de Referência",
         "Gestão de Casos"
       ],
       "codigo": "12345"
     }),
    (3, "ordenacao",
     "A chave da continuidade: ordena os três métodos pelo âmbito de responsabilidade.",
     "Métodos de Organização dos Cuidados", "Média",
     "A sequência representa o âmbito temporal e contextual da responsabilidade, não uma classificação universal da qualidade dos métodos.",
     [],
     {
       "titulo": "A chave da continuidade",
       "interacao": "Fechadura final",
       "instrucao": "Ordena os três métodos de acordo com o âmbito de responsabilidade descrito na aula: desde os cuidados integrais durante um turno, passando pela continuidade do plano durante o internamento, até à coordenação entre diferentes contextos assistenciais.",
       "cartoes": [
         "Gestão de Casos",
         "Método Individual",
         "Enfermeiro de Referência"
       ],
       "ordem_correta": [
         "Método Individual",
         "Enfermeiro de Referência",
         "Gestão de Casos"
       ]
     }),
]


def agora() -> str:
    return datetime.now().strftime(FORMATO_DATA)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db():
    """Abre uma ligação, faz commit no fim (ou rollback em caso de erro) e fecha-a."""
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrar(c: sqlite3.Connection) -> None:
    """Acrescenta as colunas novas a uma base de dados criada por uma versão anterior."""
    for tabela, colunas in COLUNAS_NOVAS.items():
        existentes = {r[1] for r in c.execute(f"PRAGMA table_info({tabela})")}
        for nome, definicao in colunas:
            if nome not in existentes:
                c.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {definicao}")
                if (tabela, nome) == ("perguntas", "tipo"):
                    # perguntas antigas só com "Verdadeiro"/"Falso" passam a tipo vf
                    c.execute(
                        """UPDATE perguntas SET tipo = 'vf' WHERE id IN (
                               SELECT id_pergunta FROM opcoes GROUP BY id_pergunta
                               HAVING COUNT(*) = 2 AND SUM(texto IN ('Verdadeiro', 'Falso')) = 2)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sessoes_turma ON sessoes(turma)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sessoes_numero ON sessoes(numero_aluno)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_perguntas_tipo ON perguntas(tipo)")


def init_db() -> None:
    """Cria as tabelas (se não existirem), atualiza o esquema e insere os dados iniciais."""
    pasta = os.path.dirname(DB_PATH)
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)
        _migrar(c)

        if c.execute("SELECT COUNT(*) FROM salas").fetchone()[0] == 0:
            c.executemany(
                "INSERT INTO salas (id, ordem, nome_sala, tema_principal) VALUES (?, ?, ?, ?)",
                [(ordem, ordem, nome, tema) for ordem, nome, tema in SALAS_INICIAIS],
            )

        if c.execute("SELECT COUNT(*) FROM perguntas").fetchone()[0] == 0:
            for ordem, tipo, enunciado, tema, dif, expl, opcoes, dados in PERGUNTAS_INICIAIS:
                id_sala = c.execute("SELECT id FROM salas WHERE ordem = ?", (ordem,)).fetchone()[0]
                cur = c.execute(
                    "INSERT INTO perguntas (id_sala, tipo, enunciado, tema, dificuldade, explicacao, dados_json, ativa) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                    (id_sala, tipo, enunciado, tema, dif, expl,
                     json.dumps(dados, ensure_ascii=False) if dados else None),
                )
                id_pergunta = cur.lastrowid
                c.executemany(
                    "INSERT INTO opcoes (id_pergunta, texto, correta) VALUES (?, ?, ?)",
                    [(id_pergunta, texto, correta) for texto, correta in opcoes],
                )


if __name__ == "__main__":
    init_db()
    print(f"Base de dados pronta em: {DB_PATH}")
