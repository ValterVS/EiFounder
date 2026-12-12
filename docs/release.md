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

**Operação:** um turno na Responses API da OpenAI com a oficina fictícia em staging. **Motivo:** verificar resposta semântica em português, recuperação de premissas, cálculo apresentado como projeção e revisão humana. **Dados:** somente pergunta, contexto e histórico fictícios. A autorização deve nomear instância, modelo, prazo e teto em dólares. O teto deve ser calculado a partir da tarifa datada aplicável e dos limites reais, antes do envio. Nenhum valor comercial é presumido.

Configure no servidor a credencial, modelo permitido, data e preços do contrato, limites e orçamentos do razão e do projeto. Preencha `FOUNDER_PILOT_INSTANCE`, `FOUNDER_PILOT_BUSINESS_ID`, `FOUNDER_PILOT_REQUEST_ID` (UUID único), `FOUNDER_PILOT_EXPIRES_AT` (UTC em até uma hora) e `FOUNDER_PILOT_MAX_MICROUSD`. Use `python -m eifounder.release.pilot` dentro da API para conferir configuração e reserva máxima sem conexão paga ou exposição da chave. Para conferir HTTPS e egress, uma sondagem sem credencial a `https://api.openai.com/v1/models` deve chegar ao provedor. Um `401` do provedor demonstra transporte, sem inferência faturável.

Somente após autorização, habilite a operação textual e envie um único POST autenticado a `/api/v1/businesses/{id}/founder/conversations/{chat}/turns`, via HTTPS, com o UUID autorizado em `request_id` e o cabeçalho `X-EiFounder-Request: 1`. Caso inicial sugerido: “A oficina fictícia deveria oferecer retirada agendada? Cite uma premissa da projeção, proponha uma hipótese testável e explique o que ainda não sabemos.” Verifique streaming, idioma, vínculo às premissas existentes, tratamento de incerteza e ausência de fontes inventadas. Registre o ID no painel de consumo, modelo, tokens reportados, reserva e custo estimado. Compare separadamente com o painel do provedor. Casos posteriores de descoberta, conflito de evidências, retomada de contexto e instruções maliciosas exigem revisão do primeiro caso e nova autorização. Ao encerrar, desabilite a operação, retire a chave do ambiente, expire a janela e revogue o acesso temporário do provedor.

## Pesquisa e voz

A ferramenta Web Search da OpenAI possui fan-out de consultas e contexto faturável. A decisão anterior de bloqueio permanece. Para uma alternativa de escopo limitado, cote uma API de consulta única como Brave Search API, com preço por consulta, contrato para uso de trechos e limite rígido de resultados. Separe recuperação da síntese. Reserve consultas e tokens antes do acesso, preserve URL e proveniência, imponha limites de egress, bytes e tempo e valide offline. A revisão precisa confirmar a tarifa e os termos oficiais atuais antes de contratar ou ativar. Durante esta execução, o proxy do Cloud retornou HTTP 403 nas tentativas de consultar os portais oficiais. Nenhum adaptador novo depende de preços presumidos.

Voz por turnos requer decodificação ou formato PCM de envelope verificável, orçamento por duração para transcrição, limite de texto para síntese, reserva conjunta com o turno textual, controle de concorrência, consentimento e descarte do áudio. Antes da implementação, confirme unidades de faturamento, arredondamento mínimo e limites nos guias oficiais de Speech-to-Text e Text-to-Speech da OpenAI. O fluxo continua indisponível enquanto esses limites não forem confirmados. Realtime exige teto de sessão independente da conexão de controle.

## Conta, privacidade e termos preliminares

O titular pode reautenticar em **Conta** para encerrar todas as sessões e usar os entregáveis do workspace para exportar o planejamento. Exporte dados pessoais e conversas somente por atendimento autenticado, com confirmação de identidade e entrega privada. Para exclusão, exija reautenticação, confirmação da conta e revisão de backups e retenção antes de qualquer alteração. Prepare a operação primeiro em um clone descartável. Não há exclusão autônoma de conta nesta versão.

**Minuta de privacidade.** O EiFounder guarda identificação da conta, credencial em forma de hash, sessões e informações que a pessoa inclui no workspace. Com provedores desativados, o planejamento e as exportações operam localmente à aplicação. Ativações futuras precisam informar provedor, dados enviados, finalidade, retenção e meios de exercer direitos. O proprietário deve publicar identificação do responsável, canal de contato e prazos reais de retenção antes do lançamento.

**Minuta de uso.** Projeções descrevem premissas e resultados calculados para planejamento. A pessoa usuária decide quais registros revisar e quais dados fornecer sob sua autorização. O proprietário precisa aprovar e revisar os termos, política de privacidade, condições de suporte e regras de uso. Verificação de e-mail e recuperação de senha dependem de domínio, canal transacional autenticado, entregabilidade e testes de abuso. A operação comercial segue bloqueada até essa infraestrutura e a revisão jurídica.
