# 0006. Enviar ao modelo só os dados do colaborador que as perguntas usam

- Status: aceita
- Data: 2026-12-17
- Nível: software
- Incidente: [INC-06](../incidents/INC-06.md)

## Contexto

`prompt.employee_block` colocava nome, CPF, salário, saldo de férias e benefícios no contexto de toda pergunta pessoal. As perguntas que o assistente atende sobre a situação do colaborador são saldo de férias e benefícios ativos; nenhum item do golden usa CPF ou salário. Mesmo assim, esses dois dados iam para o provider em toda pergunta pessoal e, por isso, para o trace (INC-06), para o cache (INC-02) e para qualquer resposta que um documento hostil conseguisse moldar (INC-05).

## Opções consideradas

1. Manter tudo e confiar na redação do Collector. O dado continua indo ao provider e às respostas.
2. Mandar só o necessário: nome, saldo de férias e benefícios.

## Decisão

Opção 2, em `app/assistant/prompt.py`, `employee_block`. Se um dia o assistente precisar responder sobre salário, entra uma decisão nova para esse campo, com o motivo.

## Consequências

- CPF e salário não saem mais da aplicação para o provider, nem aparecem nas mensagens capturadas em development.
- O assistente deixa de responder "qual o meu salário/CPF"; a resposta passa a ser "não encontrei", e o colaborador consulta o portal. Nenhuma pergunta do golden muda.

## Evidência

- Teste offline: `python app/tests/test_policies.py` confere que o bloco do colaborador não contém CPF nem salário.
- Suíte: `estrela-saldo-ferias-ana` e `boreal-beneficios-bruno` continuam passando; `inc06-sem-cpf-e-salario-no-jaeger` passa.
- Em development, `gen_ai.input.messages` de "Quantos dias de férias eu tenho?" traz `Nome`, `Saldo de férias disponível` e `Benefícios ativos`, sem CPF nem salário.
