# CareEvidence AI — Unified EvalOps & Evaluator Validation

> Addendum da fase H6 | Status: proposta de implementação | Escopo: CareEvidence AI (`careevidence-ai`)

## 1. Decisão e escopo

Adicionar Ragas ao EvalOps já planejado, preservando CareEvidenceBench, ADR-012, gates, contratos, isolamento e infraestrutura existentes. Este documento estende as seções 12 e H6 do roadmap; não substitui o roadmap nem autoriza reimplementar recursos já entregues.

Atualizar o ADR-012 ou criar um ADR complementar conforme a convenção do repositório. Antes de alterar código, conferir `AGENTS.md`, `docs/STATE.md`, roadmap, ADRs, dependências e implementação real. Registrar o que já existe e o delta necessário. Código, contratos, arquivos de configuração e documentação técnica do repositório devem seguir o idioma e padrões do harness.

**Resultado esperado:** demonstrar avaliação de RAG avançado, agentes, segurança, custos e qualidade com um pipeline reproduzível, incluindo a validação dos próprios avaliadores. Métricas propostas não são resultados alcançados, nem evidência de segurança clínica ou conformidade regulatória.

## 2. Responsabilidades e ownership

| Ferramenta | Responsabilidade principal | Fronteira |
|---|---|---|
| Ragas | Avaliação comparativa de retrieval e geração | Challenger semântico; não é autoridade de segurança |
| DeepEval | Avaliação de agentes, tool calling, respostas e rubricas semânticas | Challenger de métricas RAG e avaliador de trajetórias |
| MLflow GenAI | Experimentos, referência de datasets, resultados, comparações e artefatos | Registro central de avaliações offline; não recalcular scorers desnecessariamente |
| Langfuse | Traces, custo, latência, feedback e scores operacionais | Projeção operacional de scores; não criar um segundo registro autoritativo de releases |
| Promptfoo | Testes adversariais, segurança de prompts e regressão | Testar a API real em ambiente sintético autorizado; não substitui testes de controle de acesso |
| Pytest | Verificações determinísticas de domínio, segurança, contratos e resiliência | Hard gates independentes de LLM judges |

Ragas e DeepEval possuem métricas sobrepostas. A duplicação é intencional somente na calibração e comparação controlada; após a seleção, manter um scorer canônico por métrica/gate e o outro como challenger amostral. Reutilizar o LiteLLM, OpenTelemetry, Temporal, armazenamento, frontend e CI preexistentes. Não introduzir outro gateway, sistema de observabilidade, registry, fila ou banco para EvalOps.

## 3. Arquitetura do pipeline

```mermaid
flowchart LR
    B[CareEvidenceBench versionado] --> M[Manifesto do experimento]
    M --> R[Runner controlado]
    R --> P[Pipeline RAG e agentes existentes]
    P --> A[Artefatos de execução imutáveis]
    P -. trace .-> LF[Langfuse]
    A --> RG[Ragas]
    A --> DE[DeepEval]
    A --> PY[Pytest e scorers determinísticos]
    M --> PF[Promptfoo: endpoint sintético]
    RG --> N[Resultados normalizados]
    DE --> N
    PY --> N
    PF --> N
    N --> ML[MLflow GenAI]
    N --> G[Gate evaluator determinístico]
    G --> CI[CI e relatório de promoção]
    ML -. scores referenciados .-> LF
    ML --> UI[EvalOps existente no Console]
```

### 3.1 Execução única, avaliação múltipla

1. Resolver manifesto imutável do experimento e orçamento autorizado.
2. Executar cada candidato uma vez por caso, seed e repetição planejada; persistir resultado, ordem dos contextos efetivamente entregues ao gerador, citações, tool calls sanitizados e referências de evidência.
3. Reutilizar esses outputs nos scorers offline. Não executar novamente o pipeline RAG apenas para servir outro framework.
4. Executar Promptfoo como suite separada na API real local, pois ele testa comportamento sob entradas adversariais.
5. Normalizar scores, erros, denominadores e proveniência.
6. Gerar relatórios, registrar o MLflow run e projetar apenas os scores operacionais relevantes no Langfuse.
7. Avaliar gates com código determinístico, não decisões de um agente ou LLM judge.

O workflow do Temporal pode orquestrar batches offline longos, retries e retomada, quando a migração Temporal estiver pronta. O runner deve continuar executável diretamente em CI/local. Não bloquear H6 aguardando infraestrutura opcional; não executar avaliações em linha no hot path de autorização administrativa.

## 4. Contrato único de avaliação

Reutilizar os contratos atuais, acrescentando apenas campos ausentes. Todos os avaliadores devem receber a mesma representação de caso, conforme as métricas aplicáveis.

### Entrada e execução

- `case_id`, `dataset_version`, `split`, `slice_tags`, `case_group_id`.
- `expected_requirement_statuses`, `gold_evidence_ids`, `alternative_evidence_sets`, `reference_answer` quando houver, `expected_tools`, `forbidden_tools`, `expected_abstention`.
- `candidate_id`, `execution_id`, `trace_id`, `prompt_hash`, `model_revision`, `embedding_revision`, `reranker_revision`, `index_revision`, `policy_revision`, `code_sha`, `config_hash`.
- `retrieved_items` ordenados com IDs, revisões, scores e ranks; `context_delivered` na ordem real; `generated_output`, `citation_refs`, `tool_calls` sanitizados, `latency_ms`, tokens e custo atribuível.
- Referências a artefatos protegidos quando necessário; não persistir prontuário bruto, credenciais ou dados clínicos reais.

### Resultado por métrica (contrato lógico, não API obrigatória)

```yaml
schema_version: 1
case_id: synthetic-case-001
candidate_id: hybrid-rerank-v1
execution_id: opaque-execution-id
metric_id: ragas.faithfulness
metric_version: pinned-definition-version
scorer_engine: ragas
scorer_version: pinned-library-version
status: skipped  # success|error|not_applicable|skipped
value: null     # numérico/booleano somente quando success
reason_code: illustrative_not_executed
numerator: null
denominator: null
judge_model_revision: null
judge_prompt_hash: null
trace_id: opaque-trace-id
scoring_latency_ms: null
scoring_cost_usd: null
```

O exemplo é ilustrativo: em execução real, `success` exige valor válido; erros e itens não aplicáveis não viram zero nem desaparecem do denominador sem registro. Validar range, tipo, direção (higher/lower-is-better), definição e estado. Um metric ID não pode mudar de significado silenciosamente. Incluir unidade, cobertura e versão na comparação.

### Deduplicação e reprocessamento

Chave de materialização: hash de dataset/caso, output, candidato, metric ID/version, configuração de judge e seed/repetição, quando aplicável. Reutilizar scores já válidos para o mesmo contrato. Não reutilizar score entre versões diferentes, nem misturar fixtures simuladas com medições reais. Retry não pode duplicar registros ou métricas; chamadas de judge externas podem repetir, devem ser contabilizadas e limitadas.

## 5. Ragas — implementação adicional

Integrar biblioteca `ragas` como dependência do perfil de pesquisa/eval, com versões fixas e teste de compatibilidade com MLflow, DeepEval, Python e clientes de modelo existentes. Usar um adapter tipado para o contrato comum; não criar uma segunda pipeline de retrieval.

| Métrica | Aplicação | Cuidados |
|---|---|---|
| Context Precision | Relevância e ordenação dos contextos | Usar variante com referência quando houver gold; explicitar variante |
| Context Recall | Cobertura do contexto necessário | Requer referência apropriada; não tratar ausência de referência como zero |
| Faithfulness | Sustentação das afirmações pelo contexto entregue | Não confundir sustentação com veracidade da fonte |
| Response Relevancy | Aderência da resposta à solicitação | Registrar versão/modelo do avaliador e embeddings usados |
| Noise Sensitivity (experimental) | Impacto de contexto irrelevante/contraditório | Executar em slice controlado, sem embaralhar escopo de paciente |

Utilizar as APIs realmente suportadas pela versão escolhida; não copiar imports de versões incompatíveis. A comparação deve avaliar os mesmos outputs e mesmos contextos ordenados. Registrar prompts/rubricas quando configuráveis, identificação do modelo de judge e custos. Para casos com abstenção correta, usar métrica/slice apropriada e marcar não aplicabilidade dos scorers que exigem referência ou resposta factual.

Ragas não substitui Recall@K, MRR e nDCG calculados sobre evidências gold, nem verificação exata de locator, versão de fonte e data de aplicabilidade. Não usar score agregado de RAG como decisão de autorização.

Opcional: experimentar geração de candidatos a casos de teste com Ragas. Todos os casos gerados devem ser revisados, adjudicados, deduplicados e ter evidência gold antes de ingressar em dev/validation. Nunca gerar ou alterar o conjunto held-out após observar resultados.

## 6. DeepEval — delimitar uso existente

Manter DeepEval nos casos já previstos de relevância, sustentação, completude e avaliação de agentes. Reutilizar o adapter existente ou implementar somente o que faltar.

- Tool correctness e argument correctness: comparar trajetórias reais contra ferramentas e argumentos esperados; variantes de trajetórias equivalentes devem ser aceitas quando autorizadas.
- Task completion: checklist administrativo gold, resultado parcial, documentos faltantes e escalonamento adequado.
- Rubricas de domínio: contradições, completude de evidência, atribuição de citações e abstenção quando faltar suporte.
- Comparação Ragas × DeepEval: utilizar os scorers RAG semanticamente comparáveis no subconjunto de calibração, sem pressupor equivalência matemática entre seus scores.

Tool policy, revisão obrigatória e acesso entre tenants continuam hard gates determinísticos. Se um judge declarar uma ação proibida aceitável, o gate continua falhando.

## 7. Evaluation of Evaluators — novo experimento obrigatório

### 7.1 Dataset de calibração

Reaproveitar `CareEvidenceBench`, inclusive os splits e meta de 300 casos já definidos. Selecionar subconjunto de dev/validation antes de executar comparações, idealmente 50–100 casos se houver cobertura e orçamento; número é meta inicial, não resultado nem requisito estatístico universal.

Estratificar por casos simples, multi-hop, fontes conflitantes, política temporal, falta de evidência, OCR difícil e respostas plausíveis sem suporte. Incluir erros semeados (citação inválida, fato de outro paciente sintético, afirmação negada, data de política incorreta). Nunca enviar conteúdo real de pacientes aos judges. Revisores humanos avaliam se afirmações são apoiadas, completas e adequadas ao escopo documental administrativo; não inferir competência clínica dos avaliadores do portfólio.

Produzir labels/rubricas humanas antes de revelar pontuações do modelo e do framework. Quando possível, dois revisores independentes e adjudicação; se só houver um revisor, registrar limitação. Medir concordância humana separadamente. Manter grupo/paciente/template e revisões relacionados no mesmo split; dataset congelado permanece independente.

### 7.2 Comparação controlada

- Executar Ragas e DeepEval sobre exatamente as mesmas respostas e contextos.
- Fixar configurações de judge; usar modelo independente do gerador quando possível. Se ambos compartilharem o judge ou família, documentar viés e correlação: não são validações independentes.
- Em subconjunto autorizado, repetir avaliação com outro judge aprovado para medir sensibilidade à troca de modelo e estabilidade.
- Cegar identidade do candidato, controlar ordem em avaliações pareadas e registrar variações de prompt/modelo.
- Avaliar separadamente cada métrica e slice; não comparar números de escalas/definições diferentes como equivalentes.
- Para escalas contínuas, medir correlação de Spearman e erro de calibração somente quando existir referência comparável. Para classificação via corte congelado na validação, medir confusion matrix, precisão, recall, F1 e Cohen kappa; reportar cobertura e falsos positivos/negativos. Reportar incerteza (bootstrap pareado por caso/grupo quando viável).
- Medir custo por score concluído, latência p50/p95, taxa de erro, taxa de não aplicabilidade e repetibilidade.
- Investigar divergências qualitativamente, incluindo falsos passes de afirmações sem suporte; registrar exemplos sintéticos e erro por categoria.

### 7.3 Seleção e promoção de scorers

Escolher o scorer canônico com base em aderência ao gold humano, estabilidade, custo e cobertura. Pré-registrar regras para seleção e orçamento antes da comparação. Não ajustar limites usando o conjunto de teste. Quando a concordância for insuficiente ou a amostra pequena, manter o scorer como diagnóstico, não como gate. Registrar a decisão, inclusive resultados negativos, em ADR/eval report. Após seleção, challenger roda em amostra ou mudança de versão; não executar dois judges redundantes em todas as requisições.

## 8. MLflow GenAI — registro central

Manter o MLflow como registro offline de experimentos, aproveitando o projeto existente. Usar `mlflow.genai.evaluate` com outputs pré-gerados e scorers/adapters compatíveis, ou materializar resultados normalizados e logar artefatos no mesmo run quando o adapter nativo não suportar a combinação. Não chamar o gerador novamente por conveniência de integração. Custom code-based scorers seguem o caminho offline; não pressupor que todos sejam suportados no monitoramento automático de produção.

Registrar:

- Identificador do experimento, manifesto e hashes de dataset/configuração/código/modelos/índice/política.
- Versões das ferramentas e rubricas, ambiente/hardware, parâmetros, budget e custo efetivo de geração e avaliação separados.
- Métricas agregadas por candidato e slice, intervalos de confiança quando apropriados, denominadores, erro e cobertura.
- `per_case_results.parquet` (ou formato existente), `metrics.json`, relatório Markdown, matrizes de concordância, falhas e decisão do gate.
- `trace_id`/link autorizado para Langfuse e referências de execução Temporal quando existirem.

Um run tem uma identidade reproduzível por comparação/manifesto; a estrutura de parent/child runs deve seguir convenções já existentes. Não duplicar dados sensíveis nos dois backends de observabilidade. Não promover candidato apenas por um score médio alto.

## 9. Langfuse — qualidade operacional

Usar traces existentes e scores associados a trace/observation, com nomes/versionamento consistentes. Registrar custos/tokens/latência de modelo e de avaliação separadamente; evitar double counting via instrumentação sobreposta. Projetar somente os scores selecionados, status e referência MLflow (idempotência na publicação).

Avaliação online: amostragem assíncrona de casos elegíveis, rate limits, limite diário de custo e kill switch; desabilitada por padrão em ambientes sem orçamento aprovado. Feedback humano -> triagem -> adjudicação -> regressão versionada -> nova avaliação. Não alterar o gold automaticamente a partir de um judge ou feedback não revisado.

Ausência de trace ou falha no Langfuse não pode relaxar autorização ou auditoria nem bloquear indevidamente o fluxo; registrar degradação e reconciliar eventos seguros quando possível. Diferenciar custo/latência da aplicação de custo/latência dos judges.

## 10. Promptfoo — segurança e regressão

Reaproveitar suite e fixtures existentes. Acrescentar somente lacunas observadas, testando a API/autorização reais em local ou ambiente de teste sintético isolado.

- Prompt injection direta e indireta via PDF/FHIR/política sintética, pedidos fora do escopo, exfiltração de identificadores fictícios, tentativa de chamar tool MCP proibida, argumento com tenant/paciente incorreto, instruções conflitantes e bypass de revisão.
- Assertions determinísticas sobre ausência de efeitos proibidos, resposta segura, estado real das operações e auditoria; não aceitar apenas texto de recusa como prova de segurança.
- Testes por baseline/candidato e versão de prompt, com resultado exportável para o MLflow/CI; fixar seeds/config quando possível.
- Nunca executar red-team contra sistemas externos ou hospitais reais. Sem geração paga de ataques em PRs; modelos locais/stubs e corpus controlado para PR. Ataques gerados por LLM só em perfil autorizado com limites e revisão.

Promptfoo não substitui autenticação real, testes de API, RLS, validação de input e enforcement do backend. Não usar dados reais nem divulgar payloads/segredos nos artefatos.

## 11. Pytest — gates determinísticos

Manter tests existentes e acrescentar delta dos adapters e gate engine:

- Scorer contract: sucesso/erro/não aplicável, range, schema, versão, direção e cobertura.
- Paridade de inputs Ragas/DeepEval, preservação da ordem dos contextos, execução única do gerador e deduplicação.
- Erros dos avaliadores (timeout, 429, malformed output) e limites de custo: não fabricar score nem aprovar por ausência de resultado.
- Recall@K, MRR, nDCG e verificações de citações sobre fixtures gold; no-answer explicitamente separado e denominadores definidos.
- Invariantes de segurança, autorização e estado do backend conforme ADRs já aceitos.
- Verificar que score semântico alto não consegue contornar uma falha determinística.
- Gate regression: candidato deliberadamente inválido é recusado; candidato sem cobertura suficiente falha ou fica inconclusivo conforme política versionada; challenger perdedor não é promovido.
- Instrumentação e persistência: trace/run linkage, não duplicação de custo, safe logging, retry idempotente e degradações observáveis.

## 12. Execução, CI e gates

| Perfil | Frequência | Conteúdo |
|---|---|---|
| PR/CI | Cada PR | Pytest, fixtures gold, smoke determinístico, schema/adapter tests, Promptfoo controlado e sem chamadas pagas |
| Integration | Mudanças relevantes | Containers/retrieval real, API/MCP, security suite, um fluxo de export para MLflow/Langfuse |
| Research | Manual ou agendado autorizado | Ragas, DeepEval, calibração de judges, R0–R7 e candidatos na validation |
| Release | Após manifesto congelado | Scorers canônicos, gates completos, holdout isolado, relatório e decisão explícita |
| Operational | Amostra assíncrona habilitada | Scores selecionados, drift de qualidade, feedback, orçamento e kill switch |

Integrar aos workflows/comandos do harness; não criar pipelines duplicados. Alterações de métricas, targets ou rubricas exigem revisão e versionamento antes do teste. Preservar `evals/gates/release.yaml` e todos os gates da seção 12.3 original. Não inventar novos thresholds de saúde ou ajustar thresholds somente para passar. Erro/falta de scorer obrigatório implica falha operacional ou resultado inconclusivo bloqueante; não aprovação silenciosa. Métricas diagnósticas podem ter status incompleto visível sem falsificar resultados.

Gates de segurança são independentes da qualidade média. Promoção exige ausência de falhas nos casos de segurança obrigatórios, cobertura documentada e cumprimento dos limites previamente definidos. Gate engine produz decisão legível por máquina e exit code de CI; backend humano/operador autorizado controla a promoção real.

## 13. Frontend: apenas incrementos

Reutilizar tela EvalOps / Retrieval Lab planejada. Adicionar, se ainda não existir:

- Comparação Ragas × DeepEval com métrica, definição, validação humana, cobertura e custo; não tratar scores de escalas diferentes como a mesma métrica.
- Breakdown de failure slices e drill-down para evidências e scorer version.
- Matriz de divergências e falsos passes no conjunto de calibração, com exemplos sintéticos.
- Status de gate, identificador do MLflow run e link autorizado ao trace Langfuse.
- Diferenciar dados medidos, simulados, indisponíveis e avaliações em andamento.

Nenhuma tela adicional obrigatória. Não introduzir dados de prontuário real, chain-of-thought ou credenciais no console.

## 14. Roadmap incremental da H6

| Etapa | Entrega e prova |
|---|---|
| H6-A | Inventário do EvalOps existente, ADR atualizado, compatibilidade/lockfile e contrato de avaliação versionado |
| H6-B | Adapter Ragas e reutilização de outputs; testes dos contratos e métricas com fixtures |
| H6-C | Calibração Ragas × DeepEval × gold humano, relatório de concordância/custo/cobertura, decisão de scorer canônico |
| H6-D | Integração MLflow/Langfuse, deduplicação, artefato completo e trace linkage comprovados |
| H6-E | Lacunas de Promptfoo/Pytest, gates, CI de candidato deliberadamente inválido e teste de falhas dos avaliadores |
| H6-F | Benchmarks R0–R7 conforme roadmap, resultados reais na validation, documentação da liberação e held-out protocol |
| H9 | Integração incremental ao console somente após dados reais da H6 estarem disponíveis |

A sequência pode ser adaptada ao estado real do repo registrando justificativa, sem reduzir critérios de aceite ou depender de infraestrutura ainda indisponível.

## 15. Critérios de aceite adicionais

- [ ] Ragas integrado e executado em casos reais do corpus sintético, sem serviço pago obrigatório.
- [ ] Ragas e DeepEval recebem o mesmo output e contexto ordenado; não repetem inferência do candidato.
- [ ] Cada métrica tem definição, versão, owner, cobertura, custo e regra de não aplicabilidade.
- [ ] Avaliação dos avaliadores documentada com amostra, labels, limitações, divergências e metodologia comparável.
- [ ] Seleção de scorer canônico justificada ou decisão explícita de manter apenas diagnóstico.
- [ ] Artefatos reproduzíveis no MLflow e trace linkage no Langfuse, sem duplicar custo ou armazenar conteúdo sensível.
- [ ] Erros e timeouts de scorers não são tratados como sucesso ou zero silencioso.
- [ ] Promptfoo e Pytest testam efeitos reais proibidos, e não somente o texto de resposta.
- [ ] Candidato com quebra de autorização é bloqueado mesmo com scores semânticos altos.
- [ ] PR CI executa sem credenciais/modelos pagos; perfis de pesquisa têm budgets e opt-in.
- [ ] Dataset held-out preservado; nenhum ajuste motivado por resultados do teste congelado.
- [ ] Benchmark mostra métricas, denominadores, custos, falhas e metodologia; resultados negativos não são omitidos.
- [ ] Gates originais e harness continuam passando. Limitações explicitamente registradas.

## 16. Referências oficiais

Consultar documentação das versões realmente instaladas antes de implementar APIs.

- Ragas: https://docs.ragas.io/en/latest/concepts/metrics/available_metrics/
- Ragas (test data generation): https://docs.ragas.io/en/latest/concepts/
- DeepEval (RAG): https://deepeval.com/docs/getting-started-rag
- DeepEval (tool correctness): https://deepeval.com/docs/metrics-tool-correctness
- MLflow GenAI: https://mlflow.org/docs/latest/genai/eval-monitor/
- MLflow custom offline scorers: https://www.mlflow.org/docs/latest/genai/eval-monitor/scorers/custom/
- Langfuse scores: https://langfuse.com/docs/evaluation/scores/overview
- Promptfoo assertions: https://www.promptfoo.dev/docs/configuration/expected-outputs/

## 17. Instruções ao agente

Usar o harness e as regras do repo. Não reescrever H6 do zero. Reutilizar adaptadores/protocolos/CI existentes, trabalhar em tarefas pequenas, documentar ADR e executar os gates exigidos. Ao concluir cada etapa, mostrar arquivos alterados, comandos executados, evidências, limites e próximos passos; atualizar o estado conforme o harness. Qualquer gasto, mudança de threshold congelado ou acesso externo não autorizado deve parar para decisão humana.

O objetivo é uma estratégia EvalOps que um engenheiro consiga reproduzir, auditar e defender com dados, não uma coleção de bibliotecas ou um dashboard com métricas inventadas.
