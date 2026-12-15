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
