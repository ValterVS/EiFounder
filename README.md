# EiFounder

Workspace para conceber, investigar e planejar negócios. A fundação inclui três jornadas de entrada, conta e sessão, negócios persistentes, visão geral editável e interface em português brasileiro e inglês.

## Início local no Windows

Instale o Git e o Docker Desktop com Docker Compose v2. Na pasta do repositório, execute no PowerShell.

```powershell
Copy-Item .env.example .env
docker compose up --build --wait
Invoke-RestMethod http://localhost:3000/api/v1/health
```

Abra `http://localhost:3000`. O Compose sobe PostgreSQL, aplica as migrações e inicia API e frontend. Apenas a porta web é publicada na máquina local. Use `docker compose down` para parar a aplicação. Os dados ficam no volume `postgres-data`.

| Variável | Uso |
| --- | --- |
| `POSTGRES_PASSWORD` | Senha do banco no Compose. Use o valor de exemplo somente em desenvolvimento local. Para alterar, use um valor seguro para URLs. |
| `WEB_PORT` | Porta do frontend no host. Padrão `3000`. |
| `COOKIE_SECURE` | Defina `true` em HTTPS. O exemplo usa `false` para HTTP local. |
| `SESSION_HOURS` | Validade da sessão em horas. Padrão `168`. |
| `DATABASE_URL` | Conexão `postgresql+psycopg://…` para API e Alembic. O Compose preenche essa variável. |
| `BACKEND_URL` | Origem interna da API usada em servidor e no build do Next.js. O padrão fora do Compose é `http://127.0.0.1:8100`. |

## Desenvolvimento e testes

O monorepo usa Next.js 16 App Router, React 19, TypeScript estrito e Tailwind CSS 4 em `frontend/`. A API monolítica em `backend/` usa Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic e PostgreSQL 17. Use Node.js 24, npm e uv 0.13.9 para alinhar com o CI. `package-lock.json` e `uv.lock` fixam as dependências.

Após iniciar o Compose, instale as dependências web e rode as verificações.

```powershell
Set-Location frontend
npm ci
npm run lint -- --max-warnings 0
npm run typecheck
npm run test
npm run build
npx playwright install chromium
npm run e2e
Set-Location ..
```

O Playwright usa `http://127.0.0.1:3000`. Em outra porta, defina `PLAYWRIGHT_BASE_URL`. Para salvar capturas, defina `PLAYWRIGHT_CAPTURE_DIR` com uma pasta local. Os testes criam contas e negócios de exemplo no ambiente apontado. Execute-os em uma instância de desenvolvimento ou teste.

Para testar a API no host, utilize um PostgreSQL dedicado. A sequência abaixo cria um banco descartável na porta 55432.

```powershell
docker run --rm -d --name eifounder-test-db -p 127.0.0.1:55432:5432 -e POSTGRES_USER=eifounder -e POSTGRES_PASSWORD=eifounder_test -e POSTGRES_DB=eifounder_test postgres:17-bookworm
docker exec eifounder-test-db pg_isready -U eifounder -d eifounder_test
Set-Location backend
$env:DATABASE_URL = "postgresql+psycopg://eifounder:eifounder_test@127.0.0.1:55432/eifounder_test"
$env:EIFOUNDER_TEST_DATABASE_URL = $env:DATABASE_URL
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked alembic upgrade head
uv run --locked alembic check
uv run --locked pytest
Set-Location ..
docker stop eifounder-test-db
```

Aguarde o PostgreSQL aceitar conexões antes de aplicar a migração. Em um banco descartável, valide também `alembic downgrade base` seguido de `alembic upgrade head`. O downgrade até a base remove as tabelas da fundação e seus dados. No Compose, o serviço `migrate` roda o upgrade antes da API a cada inicialização da pilha.

O GitHub Actions executa migrações, testes, lint, verificação de tipos, build de produção e testes de navegador com PostgreSQL. Os viewports de 1440, 390 e 320 px são emulados pelo Chromium.

## Arquitetura e evolução

- `frontend/src/app` organiza as rotas públicas e autenticadas. O workspace usa uma rota compartilhada para os domínios. Os textos da interface ficam em `frontend/src/lib/messages.ts`.
- `backend/eifounder` mantém camadas pequenas para transporte HTTP, contratos Pydantic, regras de conta e negócio, e persistência. Os endpoints em `/api/v1` são servidos na mesma origem pública via Next.js. As leituras privadas e respostas da API usam `no-store`.
- Usuário e negócio têm UUIDs estáveis. A conta armazena a preferência de idioma. A API infere a propriedade pela sessão e filtra toda consulta por proprietário. As migrações versionam o esquema relacional, incluindo restrições de jornada, chaves estrangeiras e índices.
- Nome, objetivo e descrição são dados fornecidos pelo usuário. Preserve-os sem tradução automática. Para modelos futuros, mantenha tipos distintos para fatos fornecidos pelo usuário, informações externas com referência de origem, estimativas com premissas, hipóteses com estado de validação e resultados calculados com fórmula e versão.
- A conversação tem um endereço por negócio. A próxima etapa poderá modelar conversas e mensagens vinculadas ao UUID, com contexto limitado ao negócio autorizado. Valide respostas estruturadas antes de propor alterações explícitas em campos editáveis. Credenciais, consumo e adaptação de provedores pertencem ao servidor.
- Para o futuro Founder Project Package, reserve um campo `schema_version`, o UUID do negócio e IDs estáveis dos itens exportados. Relacione evidências, hipóteses, decisões, fontes, dados financeiros e requisitos de produto por IDs, com contratos tipados e migrações explícitas para mudanças incompatíveis.

## Segurança e limites

Sessões opacas têm 256 bits de entropia. O banco armazena somente seu SHA-256, com expiração, rotação no login e revogação no logout. As senhas usam Argon2id. Mutações exigem um cabeçalho de mesma origem e JSON, recusam sites externos e têm limite de 16 KiB. A API mantém limites básicos de autenticação no PostgreSQL, por identificador e por cota global compartilhada.

O ambiente padrão é de desenvolvimento. Antes do uso comercial, configure HTTPS e cookies Secure, revise proteção contra abuso e concorrência na borda, defina retenção e eliminação de dados, configure backups e monitore falhas e eventos de segurança com dados minimizados. O cadastro inicia a sessão imediatamente, sem verificar a titularidade do e-mail. Recuperação de senha, verificação por e-mail, login social, MFA e exclusão definitiva não estão implementados. A confirmação de cadastro distingue uma criação bem-sucedida de um cadastro indisponível.

Conversação e demais domínios futuros têm estados informativos. A fundação não inclui integração de IA, conectores de pesquisa, geração de documentos, exportação ou serviços comerciais. No ambiente cloud, a entrega usa uma instância local. Se o proxy da máquina exigir uma CA para builds, forneça o bundle confiável como segredo BuildKit `build_ca` nos serviços `migrate` e `web`.
