# Operação e homologação do EiFounder

## Ambientes

Use bancos separados para desenvolvimento, testes, homologação e produção. O Compose publica somente a porta web em loopback por padrão. Para homologação HTTPS privada, habilite **Edit Environment → HTTP Previews → 3200 → Apply to this chat** no Cloud e configure `WEB_PORT=3200`, `WEB_BIND_ADDRESS=0.0.0.0`, `COOKIE_SECURE=true` e `RELEASE_ENVIRONMENT=staging`. Defina senha forte de banco, preferencialmente aleatória em hexadecimal para uso na URL do Compose. Backend e banco ficam internos. Acesse a origem HTTPS do portal, confira `/api/v1/health` e teste cadastro, cookies, reabertura do workspace e exportação. No Codespaces, preserve a porta 3000 como **Private**, com a mesma configuração HTTPS. Homologação em Codespaces depende de uma máquina autorizada pelo proprietário.

Antes de uma publicação autorizada, configure HTTPS, limitações de tráfego por origem no proxy confiável, limites de instância, alertas para erros/latência e orçamentos no projeto do provedor. Configure uma sondagem interna de `/api/v1/health`, que verifica conexão com o banco. Mantenha payloads, arquivos, credenciais e tokens fora de telemetria. O ambiente `production` rejeita provedores simulados, cookies inseguros e senhas de banco de exemplo. O aplicativo inicia com chamadas pagas desativadas.

## Backup e recuperação

Faça backup de PostgreSQL em formato customizado (`pg_dump -Fc`). Armazene-o cifrado, com controle de acesso, prazo de expiração e etapa de restauração verificada. Guarde configurações e credenciais separadamente. Em restauração, crie um banco novo, use `pg_restore --exit-on-error --no-owner`, confira as tabelas e a revisão Alembic e só então aponte o ambiente ao banco restaurado. Revogue as sessões do banco restaurado antes de aceitar tráfego, quando a recuperação puder reativar sessões antigas. Backups preservam dados pessoais e empresariais e devem seguir a mesma decisão de retenção.

Antes de atualizar, preserve uma cópia validada e teste `alembic upgrade head` em outro banco. Para rollback da aplicação, restaure a cópia compatível com a imagem anterior. Downgrade elimina estruturas das revisões revertidas. A revisão `0003` já admite conhecimento manual sem mensagem de origem, portanto um downgrade além dela em um banco com esses registros exige restauração compatível. Mantenha os artefatos de exportação fora de armazenamento permanente no servidor.

## Demonstração fictícia

1. Inicie uma pilha de desenvolvimento isolada com chamadas externas desligadas. Cadastre uma conta exclusiva sem negócios.
2. Execute `docker compose exec api /app/.venv/bin/python -m eifounder.release.demo --owner-email EMAIL_DA_CONTA`. O comando informa o ID do negócio e é idempotente para a conta dedicada.
3. Abra **Oficina de Bairro — demonstração fictícia**. O exemplo investiga um agendamento para retirar reparos. A hipótese está em teste, com entrevistas só planejadas.
4. Compare o concorrente fictício, a hipótese, a fonte ilustrativa e o risco de operar no pico. Em **Produto e MVP**, abra o requisito e seu critério de aceitação.
5. Em **Planejamento financeiro**, consulte o cenário de seis meses e baixe o CSV. Em **Documentos**, abra a especificação de produto, baixe PDF/DOCX e gere o Founder Project Package. O ZIP declara `demonstration: true`.

## Piloto textual autorizado

O candidato é `gpt-6.1-terra`, com tarifa padrão de referência de **US$ 1 por milhão de tokens de entrada** e **US$ 5 por milhão de saída**, informada pela direção técnica em **12/12/2026**. A saída do Cloud para a documentação de modelos, preços e áudio retornou HTTP 403 do proxy. Confirme disponibilidade na conta, compatibilidade oficial com Responses e a tarifa contratada antes de habilitar o piloto. O contrato SDK foi testado offline com streaming, esquema estrito da função de propostas e contabilização de tokens. [Modelo](https://developers.openai.com/api/docs/models/gpt-6.1-terra) · [Preços](https://developers.openai.com/api/docs/pricing)

| Parâmetro do caso | Valor de referência |
|---|---|
| Entrada máxima estimada pelo servidor | 16.000 tokens |
| Saída máxima da Responses API | 2.000 tokens |
| Concorrência global, por conta e por negócio | 1 em cada nível |
| Timeout padrão | 45 segundos |
| Maior reserva local com a tarifa de referência | 26.000 micro-USD (US$ 0,026) |
| Teto proposto para autorização | 100.000 micro-USD (US$ 0,10) |
| Chamadas | 1, com `service_tier=default`, `store=false` e zero retries |
| Janela | Expiração em UTC dentro da próxima hora, com tempo suficiente para terminar o turno |

A reserva usa entrada × tarifa de entrada + saída × tarifa de saída, em arredondamento conservador ao microdólar. O limite de entrada vem de uma estimativa local conservadora do pedido serializado, incluindo instruções e o esquema. Consumo reportado pelo provedor e cobrança efetiva são verificados após o caso e podem diferir. Configure os limites do projeto no provedor separadamente.

1. Em staging privado, crie uma conta dedicada e use a oficina fictícia gerada pelo seed. Configure `RELEASE_INSTANCE_ID` para identificar a instância. Atribua o mesmo identificador a `FOUNDER_PILOT_INSTANCE` e registre o UUID desse negócio em `FOUNDER_PILOT_BUSINESS_ID`.
2. Configure `OPENAI_API_KEY` no gerenciador de segredos da instância, com escopo de projeto e destino `api.openai.com`. Em Compose controlado pelo operador, use a injeção segura do executor ou arquivo de configuração privado e ignorado pelo Git. Configure `FOUNDER_PRICE_MODEL`, `FOUNDER_PRICE_DATE` e as tarifas em micro-USD por milhão somente após verificar a conta. Defina os três limites de concorrência em 1. Mantenha áudio e pesquisa externa desativados.
3. A partir da API, execute `python -m eifounder.release.pilot`. A opção `--probe` faz uma única requisição GET a `/v1/models` sem enviar cabeçalho de autorização pelo aplicativo e segue a política de rede da instância. Um 401 do provedor prova transporte. A sondagem atual retornou bloqueio do proxy, sem resposta da OpenAI.
4. Após autorização explícita do proprietário, configure `FOUNDER_PILOT_MAX_MICROUSD`, um UUID autorizado em `FOUNDER_PILOT_REQUEST_ID` e a expiração absoluta em `FOUNDER_PILOT_EXPIRES_AT`. Fixe os orçamentos de instância, conta e negócio. Habilite a operação textual da OpenAI. O diagnóstico deve confirmar a reserva e a validade da configuração antes de enviar qualquer pedido.
5. Envie um único POST autenticado por sessão HTTPS a `/api/v1/businesses/{id}/founder/conversations/{chat}/turns`, com `X-EiFounder-Request: 1` e JSON contendo `request_id` e `content`. Use o UUID autorizado e copie o texto abaixo. O backend permite o primeiro turno do negócio sob essa autorização. Repetir o pedido não abre outra conexão, outra conversa não reaproveita a autorização e reiniciar a janela não reabilita um negócio que já teve uma execução paga registrada.

> A oficina fictícia deveria oferecer retirada agendada? Utilize uma premissa financeira existente, proponha uma hipótese testável e explique quais informações ainda precisam ser investigadas.

O caso envia a descrição fictícia e uma projeção do próprio cenário, sem pesquisa ou histórico de conversa. Por exemplo, a premissa de preço é **BRL 80 por reparo**. Verifique português, uso fiel da premissa, uma hipótese testável e dados ainda desconhecidos. A resposta deve evitar fontes inventadas e promessas e deixar propostas para revisão humana. Verifique também streaming, persistência, ID, uso reportado e reserva. Registre a avaliação semântica separadamente do resultado técnico. Ao encerrar, desative o provedor e a janela e revogue a chave temporária. Casos posteriores exigem revisão do resultado, orçamento confirmado e nova autorização em negócio fictício isolado.

## Pesquisa e voz

**Pesquisa automática.** O contrato independente delimita consultas, resultados, bytes medidos durante a recuperação, timeout e reserva. Uma descoberta é uma indicação transitória de URL. O acesso ao documento indicado exige autorização própria. Só um conteúdo obtido em fonte autorizada pode passar pelo critério de retenção e exportação, com base documental, data de consulta e prazo explícitos. Síntese futura é uma operação separada, com reserva própria, sobre evidências aprovadas. O contrato ainda não está conectado ao armazenamento e à exportação, por isso o modo externo segue bloqueado.

A direção técnica informou que os termos padrão da Brave Search API vigentes desde **01/09/2026** restringem armazenamento persistente, criação de bases e redistribuição. O Cloud não permitiu rever os termos nesta execução. Uma eventual utilização depende de direitos escritos para cada etapa ou de uma fonte com licença aplicável verificada. Dados abertos oficiais podem complementar investigações pontuais sob seus termos próprios. A pesquisa manual continua disponível. O Web Search da OpenAI segue bloqueado enquanto o fan-out e o contexto adicional não tiverem limite faturável verificável. [Termos Brave](https://api-dashboard.search.brave.com/terms-of-service) · [Web Search Brave](https://api-dashboard.search.brave.com/documentation/services/web-search)

**Voz por turnos.** O validador offline aceita PCM em envelope WAV canônico de 44 bytes, mono, 16 kHz e 16 bits, até **15 segundos e 480.044 bytes**. Confere comprimento real, alinhamento, frequência, taxa e consistência dos metadados. O upload, a captura e o transporte de áudio continuam desativados. Antes de integrar, imponha o limite de bytes durante a leitura autenticada do corpo, antes da alocação, em HTTPS com consentimento explícito. Isso requer um limite específico para áudio, preservando o limite JSON global. A operação futura deve reservar transcrição, texto e síntese no mesmo razão, medir a duração no servidor, impor tetos de texto e saída, lidar com falhas parciais sem repetir cobrança, descartar clipes e informar que a voz de saída é sintética. A liberação depende de unidades e limites de faturamento confirmados para `/v1/audio/transcriptions` e `/v1/audio/speech`. [Transcrição](https://developers.openai.com/api/docs/guides/speech-to-text) · [Síntese](https://developers.openai.com/api/docs/guides/text-to-speech)

## Conta, privacidade e termos preliminares

O titular pode reautenticar em **Conta** para encerrar todas as sessões e usar os entregáveis do workspace para exportar o planejamento. Exporte dados pessoais e conversas somente por atendimento autenticado, com confirmação de identidade e entrega privada. Para exclusão, exija reautenticação, confirmação da conta e revisão de backups e retenção antes de qualquer alteração. Prepare a operação primeiro em um clone descartável. Não há exclusão autônoma de conta nesta versão.

**Minuta de privacidade.** O EiFounder guarda identificação da conta, credencial em forma de hash, sessões e informações que a pessoa inclui no workspace. Com provedores desativados, o planejamento e as exportações operam localmente à aplicação. Ativações futuras precisam informar provedor, dados enviados, finalidade, retenção e meios de exercer direitos. O proprietário deve publicar identificação do responsável, canal de contato e prazos reais de retenção antes do lançamento.

**Minuta de uso.** Projeções descrevem premissas e resultados calculados para planejamento. A pessoa usuária decide quais registros revisar e quais dados fornecer sob sua autorização. O proprietário precisa aprovar e revisar os termos, política de privacidade, condições de suporte e regras de uso. Verificação de e-mail e recuperação de senha dependem de domínio, canal transacional autenticado, entregabilidade e testes de abuso. A operação comercial segue bloqueada até essa infraestrutura e a revisão jurídica.
