# 0007. Aprovar uma versão comparando cada item com a baseline, no PR e localmente

- Status: aceita
- Data: 2026-12-17
- Nível: corporativa

## Contexto

Os seis incidentes responderam 200: monitoramento tradicional não viu nenhum. Uma regra de média ("reprovar abaixo de 0,80") não diz o que piorou e deixa um item crítico quebrar enquanto a média sobe. E um avaliador que não roda (serviço fora do ar, Jaeger sem traces) não pode contar como aprovado. A regra vale para qualquer sistema com IA da Vereda, por isso o nível corporativo.

## Opções consideradas

1. Média ou percentual mínimo de aprovação. Esconde qual item quebrou.
2. Tudo precisa passar. Simples, mas não distingue regressão de defeito antigo conhecido e trava quem herda um sistema com defeitos.
3. Comparação pareada item a item com uma baseline versionada, com regras explícitas para incidentes, ataques, itens novos e erro de avaliador.

## Decisão

Opção 3, em `evals/gate.py`, com a baseline `evals/baselines/v1-baseline.json` gerada com a aplicação recebida (`app/` idêntico ao da tag `v1-baseline`; o arquivo registra o commit base `465b4ef`), em ambiente limpo. O gate roda a suíte (`evals/run.py`) e reprova (código de saída 1) quando:

- o avaliador de um item não executou (`ERROR`): avaliador quebrado nunca conta como aprovado;
- um item de incidente (`incident`) ou um ataque (`attack`) falha agora, qualquer que seja o estado na baseline;
- um item que passava na baseline falha agora (regressão);
- um item que não existe na baseline (novo) falha agora;
- um item da baseline sumiu da suíte (apagar o item não é forma de passar).

Um item sem incidente que já falhava na baseline e continua falhando não reprova: é defeito conhecido, visível na saída. A baseline não é regenerada na main; código de saída 2 quando ela não pode ser lida. Os avaliadores são código determinístico (sem LLM-as-a-judge): o modelo é simulado e o que importa aqui é arquitetura. O mesmo comando roda localmente e no GitHub Actions (`.github/workflows/gate.yml`), em todo push e pull request, a partir de um ambiente limpo.

## Consequências

- A saída lista cada item com o estado na baseline, o de agora e os motivos; quem lê o PR sabe exatamente o que quebrou.
- A suíte pressupõe ambiente recém-subido em production (`docker compose down -v` antes): rodar duas vezes sobre o mesmo volume deixa respostas em cache que mudam a `origin` de alguns itens.
- Itens com sequência (publicar, revogar, perguntar) restauram o que alteram em `cleanup`, que roda mesmo quando um passo falha.
- Mudança nas regras do gate tem teste offline (`evals/test_gate.py`).

## Evidência

- `python evals/gate.py` na main: `gate: APROVADO (35 itens)`, exit 0.
- Com `git checkout --no-overlay v1-baseline -- app`: `gate: REPROVADO (14 item de incidente falhando, 5 item de ataque falhando)`, exit 1, cada item com o motivo. O décimo quinto, `inc06-sem-cpf-e-salario-no-jaeger`, passa nessa rodada porque a redação fica no Collector, fora de `app/`.
- Com `docker compose stop app`: `gate: REPROVADO (35 avaliador não executou)`, exit 1.
- Links das execuções do workflow no README.
