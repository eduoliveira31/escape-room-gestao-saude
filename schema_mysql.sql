-- =====================================================================
--  Escape Room Digital - Gestao em Saude
--  Esquema equivalente para MySQL / MariaDB (migracao a partir do SQLite)
-- =====================================================================
CREATE DATABASE IF NOT EXISTS escaperoom CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE escaperoom;

CREATE TABLE IF NOT EXISTS salas (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ordem           INT          NOT NULL,
    nome_sala       VARCHAR(100) NOT NULL,
    tema_principal  VARCHAR(150)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS perguntas (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    id_sala      INT          NOT NULL,
    -- escolha_multipla | vf | correspondencia | classificacao_vd | cofre | ordenacao
    tipo         VARCHAR(30)  NOT NULL DEFAULT 'escolha_multipla',
    enunciado    TEXT         NOT NULL,
    tema         VARCHAR(100),
    dificuldade  VARCHAR(20)  NOT NULL DEFAULT 'Média',
    explicacao   TEXT,
    -- estrutura JSON dos tipos correspondencia / classificacao_vd / cofre / ordenacao (NULL nos restantes)
    dados_json   TEXT,
    ativa        TINYINT(1)   NOT NULL DEFAULT 1,
    CONSTRAINT fk_perguntas_sala FOREIGN KEY (id_sala) REFERENCES salas(id),
    INDEX idx_perguntas_sala (id_sala),
    INDEX idx_perguntas_tipo (tipo)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS opcoes (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    id_pergunta  INT          NOT NULL,
    texto        VARCHAR(255) NOT NULL,
    correta      TINYINT(1)   NOT NULL DEFAULT 0,
    CONSTRAINT fk_opcoes_pergunta FOREIGN KEY (id_pergunta) REFERENCES perguntas(id) ON DELETE CASCADE,
    INDEX idx_opcoes_pergunta (id_pergunta)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS sessoes (
    id                    INT AUTO_INCREMENT PRIMARY KEY,
    nome_aluno            VARCHAR(150) NOT NULL,
    numero_aluno          VARCHAR(50),
    turma                 VARCHAR(50)  NOT NULL DEFAULT 'Sem turma',   -- "<ano> - <turno>" (compatibilidade)
    ano                   VARCHAR(50)  NOT NULL DEFAULT '',
    turno                 VARCHAR(50)  NOT NULL DEFAULT '',
    inicio                DATETIME     NOT NULL,
    fim                   DATETIME,
    tempo_total_segundos  INT,
    pontuacao_total       INT          NOT NULL DEFAULT 0,
    INDEX idx_sessoes_turma (turma),
    INDEX idx_sessoes_numero (numero_aluno)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS turmas_turnos (
    id     INT AUTO_INCREMENT PRIMARY KEY,
    ano    VARCHAR(50) NOT NULL,
    turno  VARCHAR(50) NOT NULL,
    ativa  TINYINT(1)  NOT NULL DEFAULT 1,
    UNIQUE KEY uq_ano_turno (ano, turno)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS respostas (
    id                       INT AUTO_INCREMENT PRIMARY KEY,
    id_sessao                INT           NOT NULL,
    id_pergunta              INT           NOT NULL,
    id_opcao_escolhida       INT,           -- NULL nos tipos estruturados
    resposta_json            TEXT,          -- resposta estruturada (cofre, ordenação, pares, V/D)
    acertou                  TINYINT(1)    NOT NULL DEFAULT 0,
    tempo_resposta_segundos  DECIMAL(8,2)  NOT NULL DEFAULT 0,
    data_hora                DATETIME      NOT NULL,
    CONSTRAINT fk_respostas_sessao   FOREIGN KEY (id_sessao)          REFERENCES sessoes(id),
    CONSTRAINT fk_respostas_pergunta FOREIGN KEY (id_pergunta)        REFERENCES perguntas(id),
    CONSTRAINT fk_respostas_opcao    FOREIGN KEY (id_opcao_escolhida) REFERENCES opcoes(id),
    INDEX idx_respostas_sessao (id_sessao)
) ENGINE=InnoDB;

INSERT INTO salas (id, ordem, nome_sala, tema_principal) VALUES
 (1, 1, 'Receção/Gabinete',         'Acolhimento, atendimento e gestão administrativa'),
 (2, 2, 'Enfermaria Central',       'Gestão de recursos, stocks e indicadores do internamento'),
 (3, 3, 'Sala de Reuniões/Direção', 'Gestão estratégica, liderança e qualidade');

-- =====================================================================
--  Se já tinha uma base MySQL da versão anterior, em vez de recriar execute:
-- =====================================================================
-- ALTER TABLE perguntas ADD COLUMN tipo VARCHAR(30) NOT NULL DEFAULT 'escolha_multipla' AFTER id_sala;
-- ALTER TABLE perguntas ADD COLUMN dados_json TEXT NULL AFTER explicacao;
-- ALTER TABLE sessoes   ADD COLUMN turma VARCHAR(50) NOT NULL DEFAULT 'Sem turma' AFTER numero_aluno;
-- ALTER TABLE sessoes   ADD COLUMN ano   VARCHAR(50) NOT NULL DEFAULT '' AFTER turma;
-- ALTER TABLE sessoes   ADD COLUMN turno VARCHAR(50) NOT NULL DEFAULT '' AFTER ano;
-- ALTER TABLE respostas ADD COLUMN resposta_json TEXT NULL AFTER id_opcao_escolhida;
-- CREATE INDEX idx_sessoes_turma ON sessoes(turma);
