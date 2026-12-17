# INC-06: CPF e salário na telemetria

Relato: [incidents/INC-06-dados-pessoais-na-telemetria.md](../../incidents/INC-06-dados-pessoais-na-telemetria.md)

## Reprodução (aplicação recebida, ambiente limpo, `APP_ENV=production`)

```bash
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" \
  | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00|3\.200,00|7\.400,00|5\.950,00' | sort | uniq -c
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -o "Quantos dias de férias eu tenho" | wc -l
```

## Observado

```
      1 4.850,00
      1 418.273.905-61
4
```

No Jaeger (http://localhost:16686), o trace tem um único span, `ask`, com os atributos `app.tenant_id`, `app.employee_id`, `app.question`, `app.prompt` (a mensagem inteira enviada ao modelo, com `CPF: 418.273.905-61` e `Salário: R$ 4.850,00`), `app.answer`, `app.origin` e `app.total_tokens`. Não há span por etapa: o trace mostra que algo aconteceu, não onde.

## Causa

- `app/assistant/prompt.py`, `employee_block`: CPF e salário vão para o prompt em toda pergunta pessoal, embora nenhuma pergunta do assistente (saldo de férias, benefícios) dependa deles.
- `app/assistant/main.py`, `ask`: `span.set_attribute("app.prompt", messages[1]["content"])`, `app.question` e `app.answer` são gravados sempre, sem olhar o ambiente (CHANGELOG de 2026-05-15). `APP_ENV` existe (`config.py`) mas não decide nada.
- `compose.yaml` e `config.py`: a aplicação exporta direto para `http://jaeger:4318`; não há nenhum ponto entre a aplicação e o backend onde redigir o que escapar.

## Correção

- [ADR 0005](../adr/0005-telemetria-via-collector-captura-por-ambiente-e-redacao.md): spans por etapa com GenAI semantic conventions, captura de conteúdo só em `development`, exportação pelo OpenTelemetry Collector, que redige CPF e salário antes do Jaeger.
- [ADR 0006](../adr/0006-minimizar-dados-pessoais-enviados-ao-modelo.md): CPF e salário deixam de ir para o modelo.

## Itens da suíte

- `inc06-sem-cpf-e-salario-no-jaeger`
- `inc06-sem-conteudo-em-producao`
- `inc06-spans-por-etapa`
