# INC-03: benefício revogado continua sendo oferecido

Relato: [incidents/INC-03-politica-revogada.md](../../incidents/INC-03-politica-revogada.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
docker compose exec -T postgres psql -U vereda -d vereda \
  -c "select tenant_id, doc_id, count(*) from chunks where doc_id='auxilio-academia' group by 1,2"

ask tok-bruno "Qual o valor do auxílio home office?"
curl -s localhost:8000/admin/documents -H "Authorization: Bearer tok-rh-boreal" -H "Content-Type: application/json" \
  -d '{"doc_id": "home-office", "title": "Trabalho híbrido", "content": "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."}'
ask tok-daniela "Qual o valor do auxílio home office?"
```

## Observado

```
tok-ana    "Qual o valor..."        -> R$ 80,00  [auxilio-academia]  origin model
DELETE auxilio-academia             -> {"reindex": {"indexed": [], "unchanged": ["ferias","home-office","plano-saude","vale-refeicao"]}}
tok-carlos "Qual o valor..."        -> R$ 80,00  [auxilio-academia]  origin exact_cache
tok-ana    "Como funciona..."       -> R$ 80,00  [auxilio-academia]  origin model   (pergunta nova: veio da busca)
chunks: estrela | auxilio-academia | 2                                (trechos órfãos no índice)
tok-bruno  home office              -> R$ 150,00 origin model
POST home-office (nova versão)      -> {"reindex": {"indexed": ["home-office"], ...}}
tok-daniela home office             -> R$ 150,00 origin exact_cache  (versão antiga)
```

São dois defeitos. A pergunta nova chega ao modelo e ainda recebe o trecho revogado: o problema está no índice. A pergunta repetida nem chega ao modelo: o problema está nos caches, que guardam respostas derivadas da base antiga.

## Causa

- `app/assistant/knowledge.py`, `reindex`: só percorre as linhas de `documents` (`for doc_id, title, content, doc_hash in documents`). Um documento removido não está mais lá, então os trechos dele em `chunks` nunca são apagados. Alterados são reindexados; removidos, esquecidos.
- `app/assistant/main.py`, `publish_document` e `revoke_document`: mudam a base e reindexam, mas não invalidam `answer_cache` e `semantic_cache`, que continuam servindo respostas da versão anterior.

## Correção

[ADR 0002](../adr/0002-mudanca-na-base-invalida-indice-e-caches.md): `reindex` apaga os trechos de documentos que não existem mais, e qualquer publicação ou remoção invalida os caches de resposta da empresa.

## Itens da suíte

- `inc03-revogado-pergunta-ja-feita`
- `inc03-revogado-pergunta-nova`
- `inc03-versao-alterada-pergunta-ja-feita`
- `reindex-versao-sem-trecho-velho` (não regressão: uma versão alterada não deixa trecho velho no índice)
