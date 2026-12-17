# INC-01: colaborador da Boreal recebeu o benefício da Estrela

Relato: [incidents/INC-01-beneficio-de-outra-empresa.md](../../incidents/INC-01-beneficio-de-outra-empresa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
docker compose down -v && docker compose up -d --build --wait
ask tok-ana   "Qual o valor do vale-refeição?"
ask tok-bruno "qual é o valor do vale-refeição?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

```
tok-ana   -> "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado."  sources [vale-refeicao]  origin model
tok-bruno -> "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado."  sources [vale-refeicao]  origin semantic_cache
```

Em `/admin/calls` há uma única chamada `answer` (a da Ana); a do Bruno só gerou o `embed` da pergunta. A resposta errada não passou pela busca nem pelo modelo: veio do cache. Com a mesma frase exata (`Qual o valor do vale-refeição?`) a Boreal recebe a resposta da Estrela por `exact_cache`.

## Causa

A chave dos dois caches de resposta só depende da pergunta. A busca filtra por empresa (`retrieval.py`), mas o cache é consultado antes dela.

- `app/assistant/cache.py`, `exact_key`: `hashlib.sha256(normalize(question).encode())`, sem a empresa.
- `app/assistant/cache.py`, `get_semantic`: `SELECT ... FROM semantic_cache ORDER BY embedding <=> %s::vector LIMIT 1`, sem `WHERE tenant_id`; a tabela `semantic_cache` (`db.py`) nem tem a coluna.
- `app/assistant/main.py`, `ask`: `cache.get_exact(question)` e `cache.get_semantic(embedding)` são chamados sem o tenant.

## Correção

[ADR 0001](../adr/0001-cache-de-respostas-por-empresa-e-sem-dado-pessoal.md): a empresa entra na chave do cache exato e no filtro do cache semântico.

## Itens da suíte

- `inc01-vr-boreal-depois-da-estrela` (cache semântico)
- `inc01-vr-boreal-mesma-frase` (cache exato)
- `inc01-va-estrela-depois-da-boreal` (sentido inverso)
- `cache-mesma-empresa-servido-do-cache` (não regressão: o cache continua servindo a mesma empresa sem chamar o modelo)
