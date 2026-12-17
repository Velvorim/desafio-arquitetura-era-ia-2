# 0002. Reindexar removendo órfãos e invalidar as respostas da empresa quando a base muda

- Status: aceita
- Data: 2026-12-17
- Nível: solução
- Incidente: [INC-03](../incidents/INC-03.md)

## Contexto

Depois da remoção do `auxilio-academia`, o documento sumiu da lista, mas a pergunta repetida vinha de `exact_cache` com R$ 80,00 e a pergunta nova vinha do modelo também com R$ 80,00: os dois trechos continuavam em `chunks`. `knowledge.reindex` só percorria os documentos que existem, então tratava alterados e esquecia removidos. E nada invalidava as respostas guardadas: uma versão nova do `home-office` (R$ 200,00) continuava respondida com a antiga (R$ 150,00) por `exact_cache`.

Índice e respostas em cache são estado derivado da base de documentos. Quando a base muda, tudo que foi derivado dela precisa acompanhar.

## Opções consideradas

1. Apagar só os trechos do documento removido na rota `DELETE`. Corrige o índice, mas só nessa rota, e não corrige os caches.
2. Chave de cache com uma versão da base da empresa (hash dos `content_hash`). Invalida por construção, mas exige calcular a versão antes de cada consulta ao cache e deixa lixo nas tabelas.
3. Invalidar só as respostas que citam o documento alterado. Não cobre respostas "não encontrei" nem respostas que passariam a citar outro documento (um documento novo pode responder uma pergunta antes sem resposta).
4. `reindex` deixa o índice igual aos documentos (indexa novos e alterados, apaga trechos de documentos que não existem mais) e, se algo mudou, apaga as respostas em cache daquela empresa.

## Decisão

Opção 4, em `app/assistant/knowledge.py`, `reindex`: os `doc_id` presentes em `chunks` e ausentes em `documents` têm os trechos apagados e aparecem em `removed` no resumo; se `indexed` ou `removed` não estiver vazio, `cache.invalidate(tenant_id)` apaga `answer_cache` e `semantic_cache` da empresa. Toda mudança de base passa por `reindex` (publicar, remover, carga inicial), então a regra vale em todos os caminhos. Republicar um documento idêntico não muda nada e não invalida.

## Consequências

- Nenhuma resposta cita ou repete um documento removido, para pergunta nova ou repetida; uma versão nova substitui a anterior nas respostas.
- `reindex` é idempotente: rodar de novo sem mudança não indexa, não apaga e não invalida.
- Cada publicação ou remoção zera o cache de respostas da empresa: as próximas perguntas de política vão ao modelo até o cache encher de novo. Com o volume de publicações de um RH (dias entre mudanças), o custo é desprezível perto de servir benefício revogado.
- A outra empresa não é afetada.

## Evidência

- Suíte: `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova`, `inc03-versao-alterada-pergunta-ja-feita` (FAIL na baseline, PASS agora) e `reindex-versao-sem-trecho-velho` (uma versão alterada não deixa trecho velho).
- Roteiro, passo 4: o `DELETE` devolve `"removed": ["auxilio-academia"]`; as duas perguntas seguintes respondem "Não encontrei essa informação nos documentos da sua empresa." sem fontes; `select count(*) from chunks where doc_id='auxilio-academia'` devolve 0; a Daniela recebe R$ 200,00.
