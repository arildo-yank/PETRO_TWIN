# PETRO_TWIN — Início rápido

O PETRO_TWIN simula operações de um packer de poço e mostra a telemetria em tempo real. A demonstração funciona em **modo offline**, sem chave de API.

## Instalação local

Instale **Python 3.11** e **Node.js 22 com npm**. Baixe ou clone o projeto e abra dois terminais na pasta raiz. Mantenha ambos abertos durante o uso.

No primeiro terminal, inicie o backend no macOS ou Linux:

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 8000
```

Se usar **Windows**, siga os [comandos para PowerShell no README em inglês](README.md#1-start-the-backend).

No segundo terminal, inicie a interface:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

Abra a [sala de controle](http://127.0.0.1:5174/operations), espere aparecer **Live telemetry** e clique em **Demo**. Para conferir o backend separadamente, abra a [página de saúde da API](http://127.0.0.1:8000/api/health).

## Copilot com sua chave

Clique em **Copilot ⚙**, escolha o provedor, informe o **Model ID** e a sua chave e clique em **Use model**. Para Ollama, a chave pode ficar em branco. Para outro endpoint compatível com OpenAI, o administrador define `COPILOT_COMPATIBLE_BASE_URL` no servidor.

A chave fica na memória da aba até recarregar a página ou selecionar **Offline**. Nas consultas em modo online, o provedor recebe a pergunta e o contexto relevante da simulação.

Para mais detalhes, veja o [manual de uso](USER_MANUAL.md) e a [documentação de implantação](deploy/README.md).
