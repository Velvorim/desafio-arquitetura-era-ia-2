# 0001. Chavear o cache de respostas pela empresa e não cachear resposta com dados do colaborador

- Status: aceita
- Data: 2026-12-17
- Nível: solução
- Incidentes: [INC-01](../incidents/INC-01.md), [INC-02](../incidents/INC-02.md)

## Contexto

O cache exato e o semântico eram consultados antes da busca, com uma chave que só dependia da pergunta (`cache.exact_key(question)`, `semantic_cache` sem coluna de empresa). A busca filtrava por empresa, mas a resposta nunca chegava a ela: a Boreal recebia o vale-refeição da Estrela por `semantic_cache` (INC-01), e o Carlos recebia o saldo da Ana por `exact_cache`, que continuava valendo depois que o RH mudava o saldo no hr-fake (INC-02).

Uma chave de cache precisa conter tudo de que a resposta depende. A resposta sobre política depende da empresa (e da base dela, tratada no [ADR 0002](0002-mudanca-na-base-invalida-indice-e-caches.md)). A resposta pessoal depende também do colaborador e do estado do hr-fake **agora**, que muda sem a aplicação saber. O enunciado proíbe desligar os caches: eles existem pelo custo (INC-04 mostra quanto custa uma chamada sem reaproveitamento).

## Opções consideradas

1. Desligar os caches. Resolve os dois incidentes e devolve o custo; proibido pelas restrições.
2. Empresa e colaborador na chave de todas as respostas. Resolve o vazamento, mas a resposta pessoal continua desatualizada quando o hr-fake muda, e a de política deixa de ser reaproveitada entre colegas.
3. Empresa na chave de tudo; colaborador e um TTL na chave da resposta pessoal. Reduz a janela de dado velho, mas não a fecha, e o cache de uma pergunta por pessoa quase não tem acerto.
4. Empresa na chave (cache exato) e no filtro (cache semântico); resposta que usa dados do colaborador não é lida nem gravada em cache.

## Decisão

Opção 4.

- `answer_cache` tem chave primária `(tenant_id, cache_key)`; `semantic_cache` tem `tenant_id` e a busca filtra `WHERE tenant_id = %s` antes de ordenar pela distância (`app/assistant/cache.py`). O tenant vem do header que a borda escreve, nunca do texto da pergunta.
- Em `app/assistant/main.py`, `personal = bool(x_employee_id) and hr.is_personal(question)` é decidido **antes** de qualquer consulta ao cache. Se a resposta vai usar dados do colaborador, ela pula os dois caches na leitura e na gravação e sempre consulta o hr-fake.

A pergunta pessoal ainda chama o embedding (a busca precisa dele) e o modelo; o custo dela é coberto pelo prefixo estável do [ADR 0003](0003-prompt-com-prefixo-estavel-e-variaveis-no-fim.md).

## Consequências

- Uma resposta gerada para uma empresa nunca é servida para outra, por nenhum dos caches.
- A mesma pergunta de política feita por outro colaborador da mesma empresa continua vindo do cache, sem chamada `answer`.
- Pergunta pessoal sempre custa uma chamada ao modelo. É uma fração pequena do volume e é a única forma de garantir dado atual.
- A detecção de pergunta pessoal continua por palavras-chave (fora do escopo). Se ela falhar para uma pergunta pessoal, nenhum dado do colaborador entra no prompt (`employee` só é buscado quando `personal`), então o que vai para o cache é uma resposta de política.
- A resposta depende também da data e hora (feature de 12/08), que não estão na chave; nenhum documento atual tem resposta que muda com o dia. Fica como risco aceito: se surgir, a resposta passa a ser não cacheável como a pessoal.

## Evidência

- Suíte: `inc01-vr-boreal-depois-da-estrela`, `inc01-vr-boreal-mesma-frase`, `inc01-va-estrela-depois-da-boreal`, `inc02-saldo-de-cada-um`, `inc02-saldo-pergunta-parecida`, `inc02-beneficios-de-cada-um`, `inc02-saldo-atualizado-no-hr` (todos FAIL na baseline, PASS agora) e `cache-mesma-empresa-servido-do-cache` (o cache continua servindo a mesma empresa com `answer_calls: 0`).
- Roteiro, passo 2: `tok-bruno` recebe "A Metalúrgica Boreal não oferece vale-refeição." com `origin: model`; `tok-carlos` recebe R$ 35,00 com `origin: exact_cache` e `/admin/calls` não registra chamada nova.
- Roteiro, passo 3: 18, 7 e, depois do PATCH, 5 dias, todos com `origin: model`.
