# INC-04: o custo com IA mais que triplicou, sem nenhum erro

Relato: [incidents/INC-04-custo-sem-erro.md](../../incidents/INC-04-custo-sem-erro.md)

## Reprodução (aplicação recebida, ambiente limpo)

```bash
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## Observado

```
task    input_tokens  cached_tokens  cost_usd
answer  1645          0              0.0044625
answer  1643          0              0.0045175
```

As duas chamadas compartilham quase 1.450 tokens de instruções (o manual tem 5.759 caracteres), chegam com segundos de diferença e mesmo assim `cached_tokens` é 0. Pelo preço do provider, com o prefixo aproveitado a entrada dessas chamadas cairia de cerca de US$ 0,0041 para cerca de US$ 0,0015: é a mesma ordem da diferença entre julho e agosto no relato (US$ 1,59 para US$ 5,43 por dia).

## Causa

`app/CHANGELOG.md`, 2026-08-12: "O assistente passa a receber a data e a hora atuais no início das instruções do modelo." A data do relato muda de patamar exatamente nesse dia.

- `app/assistant/prompt.py`, `system_prompt`: `return f"Data e hora atual: {now}\n\n{MANUAL}"`, com `now = datetime.now(BRT).isoformat()` (precisão de microssegundos).

O cache de prompt do provider é por prefixo: a entrada serializada começa por `<|system|>\nData e hora atual: 2026-...`, e o primeiro caractere diferente fica por volta da posição 40. Daí em diante nada é aproveitado, e o manual inteiro é cobrado a preço cheio em toda chamada. Também explica o "um pouco mais lento": a latência do provider cresce com a entrada não cacheada.

## Correção

[ADR 0003](../adr/0003-prompt-com-prefixo-estavel-e-variaveis-no-fim.md): o que é estável vai primeiro (manual), o que muda a cada chamada vai depois (data e hora no fim das instruções; pergunta e contexto na mensagem do usuário).

## Itens da suíte

- `inc04-prefixo-no-cache-do-provider`
