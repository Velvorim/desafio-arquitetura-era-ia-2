# 0003. Montar o prompt com o que é estável primeiro e o que muda no fim

- Status: aceita
- Data: 2026-12-17
- Nível: software
- Incidente: [INC-04](../incidents/INC-04.md)

## Contexto

Em 12/08 a data e a hora passaram a ser a primeira linha do system prompt (`f"Data e hora atual: {now}\n\n{MANUAL}"`, com microssegundos). O cache de prompt do provider é por prefixo: a partir de 1.024 tokens em comum com uma chamada dos últimos 5 minutos, a entrada repetida custa 10% do preço. Com a data na frente, o primeiro caractere diferente fica por volta da posição 40, e o manual inteiro (5.759 caracteres, cerca de 1.440 tokens) é cobrado cheio em toda chamada. Medido na aplicação recebida: chamadas `answer` com cerca de 1.645 tokens de entrada, `cached_tokens` 0 e US$ 0,0045 cada. A feature de 12/08 precisa continuar: o modelo recebe a data e a hora em toda chamada.

## Opções consideradas

1. Tirar a data do prompt. Resolve o custo e quebra a feature de 12/08.
2. Arredondar a data para o dia. O prefixo se repete durante o dia, mas o modelo perde a hora, e qualquer outro dado variável que entrar na frente quebra tudo de novo.
3. Ordenar o prompt por estabilidade: manual primeiro, data e hora no fim do system prompt, pergunta e contexto na mensagem do usuário.

## Decisão

Opção 3, em `app/assistant/prompt.py`, `system_prompt`: `f"{MANUAL}\nData e hora atual: {now}\n"`, com `isoformat(timespec="seconds")`. A regra para quem mexer no prompt: o que é igual em toda chamada vem primeiro; o que muda por chamada (data, empresa, pergunta, contexto, dados do colaborador) vem depois. O prefixo comum é `<|system|>\n` + manual, 5.770 caracteres = 1.442 tokens, que viram 1.408 tokens cacheados (blocos de 128).

## Consequências

- Chamadas seguidas reaproveitam 1.408 tokens: a entrada repetida cai de US$ 0,0041 para cerca de US$ 0,0013 por chamada, e a latência do provider cai junto (ela cresce com a entrada não cacheada).
- O modelo continua recebendo data e hora em toda chamada.
- O manual precisa continuar acima de 1.024 tokens para o cache existir; encurtá-lo muito, ou colocar qualquer coisa variável antes dele, zera o aproveitamento em silêncio. O item da suíte e o atributo `gen_ai.usage.cache_read.input_tokens` no trace denunciam isso.

## Evidência

- Suíte: `inc04-prefixo-no-cache-do-provider` (segunda chamada `answer` com `cached_tokens >= 1024`; FAIL na baseline, PASS agora). Teste offline `app/tests/test_policies.py` confere que o system prompt começa pelo manual e contém a data.
- Roteiro, passo 5: a chamada `answer` mais recente em `/admin/calls` tem `input_tokens` 1.641, `cached_tokens` 1.408 e custo US$ 0,0013445 (a anterior, sem cache, US$ 0,0044575).
- Em development, o span `chat gpt-fake-large` traz `gen_ai.input.messages` com `Data e hora atual: 2026-12-17T15:30:00-03:00` no fim da mensagem de sistema.
