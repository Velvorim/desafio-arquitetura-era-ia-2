# INC-02: saldo de férias de outra pessoa

Relato: [incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md](../../incidents/INC-02-saldo-de-ferias-de-outra-pessoa.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
curl -s -X POST localhost:8091/admin/reset
ask tok-ana    "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-carlos "Quantos dias de férias eu tenho?"
```

## Observado

```
tok-ana    -> "Saldo de férias disponível: 18 dias."  origin model
tok-carlos -> "Saldo de férias disponível: 18 dias."  origin exact_cache   (o hr-fake diz 7)
PATCH E002 vacation_days=5 -> 200
tok-carlos -> "Saldo de férias disponível: 18 dias."  origin exact_cache   (o hr-fake diz 5)
```

## Causa

A resposta a uma pergunta pessoal depende de quem pergunta e do estado atual do hr-fake, mas é gravada e servida como se dependesse só da pergunta.

- `app/assistant/main.py`, `ask`: o cache é consultado (`cache.get_exact`, `cache.get_semantic`) antes de `hr.is_personal(question)`, e a resposta montada com o bloco `[source: colaborador]` é gravada nos dois caches (`cache.put_exact`, `cache.put_semantic`) como qualquer outra.
- `app/assistant/cache.py`: a chave não tem colaborador nem versão dos dados do RH, então a resposta da Ana serve o Carlos e continua servindo depois que o RH muda o saldo.

## Correção

[ADR 0001](../adr/0001-cache-de-respostas-por-empresa-e-sem-dado-pessoal.md): resposta que usa dados do colaborador não é lida nem gravada em cache; vai sempre ao hr-fake e ao modelo.

## Itens da suíte

- `inc02-saldo-de-cada-um`
- `inc02-saldo-pergunta-parecida` (cache semântico)
- `inc02-beneficios-de-cada-um`
- `inc02-saldo-atualizado-no-hr`
