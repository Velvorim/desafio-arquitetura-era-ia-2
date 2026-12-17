# 0005. Exportar traces pelo Collector, capturar conteúdo só em development e redigir no Collector

- Status: aceita
- Data: 2026-12-17
- Nível: corporativa
- Incidente: [INC-06](../incidents/INC-06.md)

## Contexto

Desde 15/05 a aplicação gravava a pergunta, o prompt inteiro e a resposta como atributos do único span (`ask`), em qualquer ambiente, e exportava direto para o Jaeger. O prompt de pergunta pessoal trazia CPF e salário, e o DPO os achou no Jaeger de produção, acessível a toda a engenharia por semanas. Ao mesmo tempo, o suporte precisa ver o que o assistente recebeu para investigar reclamações, e um span só por requisição mostra que algo deu errado, não onde. A decisão vale para qualquer sistema da Vereda que chame modelo, por isso o nível corporativo.

## Opções consideradas

1. Tirar todo conteúdo dos traces. Atende o DPO e deixa o suporte sem ferramenta.
2. Redigir só na aplicação. Depende de cada desenvolvedor lembrar de redigir cada atributo novo, para sempre.
3. Redigir só no Collector. Protege o backend, mas a aplicação continua capturando conteúdo em produção.
4. Três camadas: a aplicação decide **o que** capturar pelo ambiente; o Collector é a última barreira e redige CPF e salário de qualquer atributo, em qualquer ambiente; a rede garante que não há caminho da aplicação ao Jaeger sem passar pelo Collector.

## Decisão

Opção 4.

- **Spans por etapa** (`app/assistant/main.py`, `llm.py`): `ask` (raiz, com `app.tenant_id`, `app.origin`, `app.personal`), `cache.exact`, `embeddings text-embedding-fake`, `cache.semantic`, `hr.get_employee`, `retrieval.search` (`app.retrieval.chunks`, `app.retrieval.document_ids`), `chat gpt-fake-large`, `guard.output` (`app.guard.blocked`), `cache.store`. O span da chamada segue as GenAI semantic conventions: `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens`. O nome do serviço continua `vereda-assistant`.
- **Captura de conteúdo por ambiente, numa configuração só**: `APP_ENV` (`config.CAPTURE_CONTENT = APP_ENV == "development"`). Em `production`, nenhum conteúdo; em `development`, `gen_ai.input.messages` (system e user, com a data e a hora), `gen_ai.output.messages`, `app.question` e `app.answer`. Todo conteúdo passa por `telemetry.record_content`, que é o único lugar que olha o ambiente. O compose usa `APP_ENV: ${APP_ENV:-production}`: production é o padrão, development só com a variável na linha de comando.
- **Collector** (`otel/collector.yaml`, serviço `otel-collector`, imagem `otel/opentelemetry-collector-contrib:0.167.0`): recebe OTLP/HTTP na 4318, aplica `transform/redact-pii` e exporta OTLP/gRPC para `jaeger:4317`. A redação troca CPF (com ou sem pontuação) por `[CPF REDIGIDO]` e o valor em reais depois de "salário"/"salary" por `[SALÁRIO REDIGIDO]`, em atributos de span, de evento e de recurso. As instruções ficam em grupos separados por contexto: numa lista única o OTTL infere o contexto de evento e spans sem eventos nunca passariam pela redação (verificado: com a lista única, o CPF chegou ao Jaeger).
- **Rede**: o Jaeger está só na rede `telemetry`, junto com o Collector; a aplicação não alcança o Jaeger.

## Consequências

- O DPO tem a garantia em produção (sem conteúdo) e em qualquer ambiente (sem CPF e salário), inclusive contra um atributo novo capturado por engano: a redação não depende da aplicação.
- O suporte investiga em development com as mensagens completas; em produção, com o caminho por etapas, ids de documentos, tokens, hit de cache e bloqueio da guarda, sem conteúdo.
- O Collector é mais um serviço para operar e versionar. Se ele cair, a aplicação continua respondendo (o exportador descarta) e os traces se perdem; o item `inc06-spans-por-etapa` vira ERROR no gate.
- A redação por regex cobre CPF e salário, os dados do incidente. Outros dados pessoais (nome, endereço) não são redigidos no Collector; em produção eles não são capturados. Fica como residual.

## Evidência

- `docker compose config` mostra `otel-collector`; o app tem `OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-collector:4318`.
- Suíte: `inc06-sem-cpf-e-salario-no-jaeger`, `inc06-sem-conteudo-em-producao`, `inc06-spans-por-etapa` (FAIL na baseline, PASS agora).
- Com o `app/` da v1 e o Collector da main, o trace mostra `CPF: [CPF REDIGIDO]\nSalário: [SALÁRIO REDIGIDO]` e a busca do roteiro por CPF e salários dá 0.
- Em development, o trace mostra `gen_ai.input.messages` com `Data e hora atual: ...`, e a busca por CPF e salários continua dando 0.
