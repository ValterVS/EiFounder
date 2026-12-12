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

Os domínios futuros de pesquisa, planejamento financeiro, documentos e exportação mantêm estados informativos. No ambiente cloud, a entrega usa uma instância local. Se o proxy da máquina exigir uma CA para builds, forneça o bundle confiável como segredo BuildKit `build_ca` nos serviços `migrate` e `web`.

## Founder Intelligence

Abra **Conversação** em um negócio e crie uma conversa. O PostgreSQL guarda títulos, mensagens, estados e propostas. Cada conversa tem seu próprio histórico. O conhecimento aprovado é compartilhado apenas pelas conversas do mesmo negócio. A interface permite editar e decidir sobre propostas. Mudanças posteriores em uma decisão registram uma nova versão e sinalizam registros dependentes.

Cada interação textual usa uma chamada principal à Responses API pelo SDK oficial da OpenAI. A aplicação recebe apenas texto visível e candidatos de atualização tipados. O envio usa streaming NDJSON na mesma origem. O backend aplica autorização, idempotência, tamanho de entrada, prazo da geração e limites de resposta. A recuperação de uma geração interrompida preserva a mensagem e o último trecho salvo. O histórico recente e os registros aprovados selecionados compõem um contexto com orçamento fixo. A requisição usa `store: false`; as políticas de processamento e retenção aplicáveis dependem da conta OpenAI.

### Provedores e orçamento

O padrão é `disabled`. Copie `.env.founder.example` para `.env.founder` para configurar a API no Compose. Para um ambiente isolado de teste, defina `FOUNDER_TEXT_PROVIDER=test` e `FOUNDER_ALLOW_TEST_PROVIDER=true`. A interface identifica esse modo como simulado. Para incluir os cenários de conversação do Playwright, configure também `PLAYWRIGHT_FOUNDER_TEST_MODE=1` no ambiente do teste.

O modo real exige `FOUNDER_TEXT_PROVIDER=openai`, `FOUNDER_ALLOW_EXTERNAL_TEXT=true`, uma credencial de projeto autorizada no servidor, um modelo permitido e preços e orçamentos positivos. O modelo candidato inicial é `gpt-6.1-terra`. Escolha apenas modelos disponíveis na conta com Responses streaming e função com esquema estrito. Registre o modelo e a data dos preços em `FOUNDER_PRICE_MODEL` e `FOUNDER_PRICE_DATE`. Use a tabela do contrato OpenAI da conta para preencher os valores, em microdólares por milhão de tokens. Configure `OPENAI_API_KEY` como segredo do servidor.

Os limites de requisições e concorrência abrangem conta e negócio, com limite global de execuções simultâneas. O backend reserva orçamento atomicamente antes do envio por negócio, conta e instância. A janela diária usa UTC. A reserva usa um limite conservador baseado no conteúdo serializado, inclui margem de enquadramento e cobra a entrada à tarifa cheia para fins de estimativa. Se o provedor devolver utilização, o registro separa tokens reportados e custo estimado. Se o consumo for desconhecido, a reserva é mantida. Essas estimativas não representam a fatura. Use também os controles do projeto OpenAI antes de liberar chamadas.

### Voz

O endpoint valida sessão, propriedade, conversa e arquivamento. O bloqueio no servidor impede emissão de credenciais e abertura de sessões Realtime, mesmo se `FOUNDER_ALLOW_EXTERNAL_VOICE` for solicitado. A interface informa essa indisponibilidade e não acessa o microfone. O contrato de mensagens reserva a origem `voice`, mas transcrições e controles de áudio ainda dependem de um transporte que permita duração e orçamento efetivos. A expiração da credencial de um peer WebRTC não encerra uma conexão aberta. Um encerramento remoto precisa ter reconciliação e tratamento de perda do processo ou da rede. Uma futura habilitação também deve exigir HTTPS, consentimento antes da captura e eventos verificáveis para persistir transcrições.

### Prévia privada no Codespaces

Quando o Codex Cloud oferecer um portal HTTP autenticado, habilite a porta web em **Edit Environment → HTTP Previews**. Defina `WEB_BIND_ADDRESS=0.0.0.0` somente na instância com portal privado. O backend e o banco permanecem internos. Como alternativa, o devcontainer deste repositório fornece Docker para execução em Codespaces. Consulte a franquia aplicável antes de criar a máquina. No terminal do Codespaces, execute `cp -n .env.example .env` e `COOKIE_SECURE=true docker compose up --build --wait`. Na aba **Ports**, confirme **Private** para a porta **3000** e use o endereço HTTPS indicado. Confira `/api/v1/health` nessa mesma origem antes de homologar cadastro, sessão e conversação. A configuração padrão mantém as chamadas externas desativadas.

## Pesquisa e validação

Abra **Pesquisa de mercado** para revisar o escopo e iniciar uma investigação manual. A pergunta pode vir de uma mensagem, hipótese, oportunidade ou questão registrada. Adicione fontes e vincule-as a afirmações. Informe campos observados e use as notas de revisão para discutir relevância, atualidade, independência e método. Uma fonte manual e uma URL listada pelo provedor têm proveniências distintas. Revisão aqui significa aceitação humana para o workspace, com o contexto e as limitações registrados. Uma investigação encerrada mantém seu escopo e seus resultados. **Repetir com novo registro** cria um histórico independente.

**Concorrentes** permite registrar, comparar, revisar e arquivar alternativas. Preços observados exigem fonte e data. **Validação** reúne hipóteses, experimentos e riscos. O estado validado exige critério, resultado observado, confirmação humana e evidência de apoio revisada ou experimento concluído no mesmo escopo. Uma mudança relevante no experimento reabre a conclusão. Hipóteses e riscos podem aproveitar registros propostos na conversação. A IA recebe uma seleção limitada de registros do próprio negócio, com distinção entre evidência, inferência, hipótese e estimativa. Evidência simulada fica fora desse contexto.

O adaptador oficial usa Responses com `web_search`, `max_tool_calls`, `search_context_size=low` e a inclusão de fontes dos eventos do provedor. O contrato offline testa rejeição de URLs que aparecem apenas no texto gerado. O limite de chamadas não estabelece um teto confirmado para consultas internas, contexto adicional e cobranças da ferramenta. Por isso, o endpoint recusa busca real inclusive com `RESEARCH_ALLOW_EXTERNAL=true`. A aplicação não usa um coletor próprio de URLs. O razão de orçamento em PostgreSQL compartilha a mesma reserva transacional entre texto e pesquisa. Valores reportados, reservas e estimativas são campos distintos.

Para testar a simulação em uma instância isolada, defina `RESEARCH_ALLOW_TEST_PROVIDER=true` e mantenha `RESEARCH_ALLOW_EXTERNAL=false` em `.env.founder`. Para o Playwright, defina também `PLAYWRIGHT_RESEARCH_TEST_MODE=1`, `PLAYWRIGHT_FOUNDER_TEST_MODE=1` e habilite o provedor textual de teste. As telas identificam as respostas simuladas. Use um banco descartável para testar o downgrade da migração `0003`. Dados de pesquisa e classificações dessa revisão exigem backup para retornar à versão anterior.

### Homologação autorizada

Para uma prévia no Codex Cloud, o proprietário pode adicionar somente a porta web em **Edit Environment → HTTP Previews** e escolher **Apply to this chat**. Reinicie a pilha dessa instância com `WEB_BIND_ADDRESS=0.0.0.0` e `COOKIE_SECURE=true`, confira **HTTPS** e valide `/api/v1/health` pela mesma origem. O devcontainer e o encaminhamento privado do Codespaces continuam como alternativa. A abertura de uma nova máquina depende da franquia e da autorização do proprietário.

Após autorização para uma chamada textual real, confirme em uma instância isolada a saída para `api.openai.com`, a presença da credencial no servidor sem imprimir seu valor, o modelo permitido, os preços datados, o orçamento do projeto e os tetos da aplicação. No workspace de um negócio fictício, confira se o indicador de texto usa o provedor real e envie uma pergunta como “Que hipótese é mais importante testar para reduzir a espera?”. A resposta deve distinguir sugestão de fato e suas propostas devem aguardar aprovação. Compare o estado final, os tokens reportados e a reserva no painel de consumo com o painel do projeto OpenAI. Encerre a sessão, desabilite a chamada externa e retire a credencial da instância de teste. A busca real permanece bloqueada.

A Realtime oferece encerramento remoto, mas a perda da conexão de controle ainda exige uma garantia verificável de duração e cobrança. Voz por turnos pode permitir reservas por transcrição, texto e síntese, com clipes curtos e consentimento antes da captura. A avaliação fica registrada para o MVP. Ambos os fluxos de voz permanecem bloqueados nesta entrega.

## Business Builder

No workspace, **Modelo de negócio** e **Identidade e posicionamento** têm seções editáveis e histórico. **Público-alvo** reúne segmentos e personas. Em **Produto e MVP**, organize funcionalidades, requisitos, critérios de aceitação e roadmap. **Estratégia de lançamento** reúne proposta comercial, métricas, etapas e atividades. Uma atividade pode ter dependências, prioridade, ordem e prazo. O servidor rejeita referências de outro negócio e ciclos.

Vincule seções ao conhecimento aprovado, evidências revisadas, segmentos, cenários, concorrentes e experimentos. O texto do planejamento registra a interpretação. O registro de origem e sua versão ficam separados e mudanças relevantes pedem revisão. Personas sustentadas exigem evidência revisada. Itens incluídos no MVP precisam de critérios. O Founder Engine pode discutir as premissas e sugerir alterações pelo fluxo de revisão existente. A edição do plano e das projeções funciona com as integrações desativadas.

**Documentos** compõe versões internas a partir do workspace. É possível editar, consultar versões anteriores e recompor explicitamente. O documento registra as fontes utilizadas e os dados ausentes. Se as fontes mudarem, a versão antiga sinaliza a necessidade de revisão. Os IDs dos segmentos, requisitos, cenários e versões são estáveis para uso futuro. A etapa mantém o documento dentro do aplicativo.

### Regras das projeções

- Escolha BRL, USD, EUR ou GBP antes de salvar o primeiro cenário ou uma métrica monetária. Essa moeda vale para todas as linhas. Valores de outra moeda exigem premissas já expressas na moeda base.
- Cada cenário tem até 36 meses e 32 linhas. Gravações geram versões imutáveis com premissas tipadas, Decimals serializados como texto e versão do motor. Métricas usam `NUMERIC`. O backend recalcula a projeção a partir daquela versão.
- O volume cresce mensalmente a partir da quantidade inicial. Para assinaturas, aplique também a permanência após cancelamentos. A cobrança respeita o mês inicial e a periodicidade. Arredonde quantidades projetadas a seis casas e valores monetários por linha a duas casas decimais com `ROUND_HALF_UP`.
- Receita bruta é preço × unidades faturadas. Receita líquida subtrai deduções parametrizadas. A contribuição subtrai os custos variáveis, e o resultado operacional simplificado subtrai ainda os custos fixos. A margem operacional divide o resultado pela receita líquida quando positiva.
- Custos percentuais incidem sobre receita bruta. Custos por cliente usam a base ativa da assinatura. Custos por transação usam a relação unidades por transação informada. Tributos são premissas do usuário.
- Com contribuição positiva, o equilíbrio em receita bruta é custo fixo ÷ (contribuição ÷ receita bruta). O equilíbrio em unidades usa contribuição unitária e arredonda para cima. Com múltiplas linhas de receita, a interface deixa o número único de unidades indisponível.
- O fluxo inicia com o desembolso de investimentos e despesas iniciais. Cada mês soma o resultado operacional e desconta as despesas extraordinárias previstas. O saldo de caixa acrescenta o caixa inicial informado. O capital necessário combina o maior déficit acumulado com o piso de reserva. O payback é o primeiro mês em que o fluxo acumulado recupera o desembolso inicial.
- Campo vazio permanece desconhecido. A opção sobre categorias vazias permite declarar a ausência de linhas como zero. As projeções são simplificadas, usam fluxos no próprio mês e não incorporam cálculo contábil, inadimplência, impostos automáticos ou garantias de retorno.

Para explorar as áreas com o Playwright, rode `npm run e2e -- builder.spec.ts` em `frontend/` com a pilha iniciada. O fluxo usa registros de teste e funciona com texto, busca e voz desativados.

### Pendências de integração

Para busca externa, a alternativa mais previsível é separar recuperação de síntese. Uma API de busca com preço contratado por consulta permitiria reservar um número explícito de consultas no mesmo razão. A recuperação precisaria limitar caracteres por documento e registrar URL, data e proveniência. A síntese teria sua própria reserva de tokens e aceitaria somente as referências recuperadas. A seleção e habilitação de fornecedor dependem de cotação, controles de egress e autorização.

Voz por turnos continua como candidata ao MVP. A liberação requer medição de duração no servidor após decodificação, limite de bytes e de turnos, preços e teto de transcrição e síntese, e reserva consolidada antes de enviar áudio. Os testes também precisam verificar consentimento, HTTPS e descarte dos clipes. A voz por turnos e a Realtime permanecem bloqueadas nesta etapa.

## Entregáveis e lançamento

Em **Documentos**, visualize e exporte as versões persistidas em PDF A4 ou DOCX editável. Versões históricas ou desatualizadas exigem confirmação e levam o aviso ao arquivo. Baixe projeções em **Planejamento financeiro**. O CSV usa UTF‑8 com BOM, vírgulas, decimais com ponto e células vazias para valores desconhecidos. As linhas `scenario`, `summary` e `assumption` descrevem os dados de origem e `month` contém as projeções. O ponto de equilíbrio por receita mantém a combinação de receitas e as relações de custo consideradas no mês.

O **Founder Project Package** está disponível em Documentos com seleção de domínios e validação independente. Consulte o [contrato de integração](docs/founder-project-package.md) e o [guia de demonstração, homologação e operação](docs/release.md).
