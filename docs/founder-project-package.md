# Founder Project Package 1.0.0

O ZIP contém `founder-project-package/manifest.json` e arquivos JSON UTF-8 por domínio. `profile.json` é obrigatório. `planning.json`, `research.json`, `knowledge.json` e `finance.json` são selecionáveis. O manifesto contém data, UUID do negócio e do pacote, versão do contrato e do contêiner, moeda, idioma, domínios, campos desconhecidos, limitações e avisos. O checksum SHA-256 acompanha cada arquivo de dados. Checksum verifica integridade dos bytes, sem autenticar o autor.

Cada registro tem tipo, ID estável e versão, quando disponível. Cada referência indica tipo, relação e estado. `included` aponta para o ID no pacote. `historical` aponta para um registro incluído, com versão anterior explicitamente identificada e aviso. A revisão histórica completa permanece no EiFounder. `omitted_by_selection` indica ausência por escolha de privacidade e omite o ID. `unavailable` indica referência que requer revisão. Um domínio presente mas vazio aparece nos campos desconhecidos.

O snapshot em `REPEATABLE READ` usa dados de um único negócio. Para evitar vazamento de segredos em links copiados, as URLs de fontes são emitidas sem query string e fragmento. O pacote exclui identificadores de conta, sessões, credenciais, mensagens, logs e nomes de responsáveis. Campos livres refletem o texto fornecido no workspace e devem ser revisados por quem compartilha. A normalização de links não constitui verificação externa. São excluídas origens simuladas conhecidas, e um workspace demonstrativo mantém marcação explícita no manifesto.

Premissas financeiras usam decimais em texto. `null` mantém dado desconhecido. O consumidor deve usar o motor versionado e conservar o registro se a versão estiver indisponível. A projeção ganha `null` quando o motor não existe no emissor. O validador reproduz os cálculos de motores suportados. O ponto de equilíbrio em receita, quando calculado com combinação de receitas, pressupõe a manutenção da composição e das relações de custo do período.

Validação offline a partir de `backend/`, com as dependências Python bloqueadas instaladas:

```sh
uv run --locked python -m eifounder.release.package --schema
uv run --locked python -m eifounder.release.package arquivo.zip
```

O campo `demonstration` identifica negócios fictícios. Para integração futura, o EiForge deve usar o par ID/versão como referência, preservar as classificações, tratar domínios omitidos como privados e importar somente após confirmação humana em sua interface. Este contrato entrega geração e validação, sem importação pelo EiFounder.
