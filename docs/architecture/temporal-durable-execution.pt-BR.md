# CareEvidence AI — Temporal Durable Execution

> Source: requirements written by Jaian Menezes on 2026-12-28 19:28 BRT (verbatim, pt-BR). Authoritative input for the Temporal ADR.

## 1. Objetivo

Integrar Temporal como camada central de execução durável dos workflows de negócio e agentes de IA.

Demonstrar práticas enterprise de Distributed Systems, Durable Execution, Fault Tolerance, Human-in-the-Loop e AI Platform Engineering.

A implementação deve resolver problemas reais de confiabilidade, não apenas adicionar tecnologia à stack.

## 2. Decisão arquitetural — ADR

Criar um novo ADR utilizando a próxima numeração disponível.

- Temporal assume a orquestração durável dos workflows.
- LangGraph permanece responsável pela coordenação dos agentes.
- FastAPI permanece como Control Plane e autoridade das regras de negócio.
- PostgreSQL permanece como fonte oficial do estado de negócio.
- Temporal mantém seu próprio histórico de execução.
- Substituir Celery nos workflows migrados.
- Redis permanece para cache, rate limiting e demais responsabilidades existentes.
- Não manter dois mecanismos independentes de retry ou recuperação para a mesma operação.
- Não introduzir serviços pagos.

Antes da implementação, verificar o estado atual do repositório, dependências, ADRs e compatibilidade das versões.

## 3. Arquitetura

```mermaid
flowchart TD
    UI[CareEvidence Console] --> API[FastAPI Control Plane]
    API --> PG[(PostgreSQL)]
    API --> T[Temporal Server]
    T --> W[Temporal Workers]
    T --> TP[(Temporal Persistence)]
    W --> LG[LangGraph]
    W --> IN[Document Ingestion]
    W --> FHIR[FHIR Integration]
    LG --> AG[Specialized Agents]
    AG --> RAG[Retrieval Layer]
    AG --> GW[LiteLLM Gateway]
    RAG --> PG
    RAG --> MG[(MongoDB Optional)]
    W --> OBS[OpenTelemetry]
    AG --> LF[Langfuse]
    T --> TU[Temporal UI]
```

### Responsabilidades

| Componente | Responsabilidade |
|---|---|
| FastAPI | Autorização, políticas, orçamento e comandos |
| Temporal | Execução durável, retries, timers e recuperação |
| LangGraph | Coordenação dos agentes e decisões propostas |
| PostgreSQL | Estado oficial de negócio e auditoria |
| Langfuse | Qualidade, custo e observabilidade da IA |
| Temporal UI | Inspeção operacional das execuções |

O Temporal não substitui o Control Plane.

Nenhum agente ou workflow pode contornar regras de autorização, isolamento entre tenants, limites de orçamento ou revisão humana.

## 4. Stack adicional

- Temporal Server self-hosted.
- Temporal Python SDK (`temporalio`).
- Integração oficial `temporalio-langgraph`.
- Temporal Web UI.
- Temporal CLI.
- PostgreSQL para persistence e visibility.
- OpenTelemetry.
- Pytest e Temporal Testing SDK.
- Docker Compose.
- Kubernetes e Helm na fase de infraestrutura correspondente.

Fixar versões compatíveis e digests das imagens.

Não introduzir Elasticsearch exclusivamente para o Temporal quando PostgreSQL atender aos requisitos.

### Ambientes

Development:
- Temporal CLI development server.
- Temporal UI.
- Workers locais.

Integration:
- Temporal Server via Docker Compose.
- PostgreSQL persistente.
- Schemas e credenciais isolados da aplicação.

Production-like:
- Kubernetes.
- Workers escaláveis independentemente.
- Persistence durável.
- Network policies, autenticação e secrets.

Não apresentar o ambiente local de nó único como uma implantação de alta disponibilidade.

## 5. Integração oficial com LangGraph

Utilizar `LangGraphPlugin` da integração oficial.

Classificar explicitamente cada node:

- `execute_in: workflow`: operações determinísticas.
- `execute_in: activity`: operações externas ou não determinísticas.

Devem ser Activities:

- Chamadas LLM.
- Embeddings.
- Retrieval.
- Reranking.
- OCR.
- Consultas FHIR.
- Chamadas MCP.
- Operações em bancos e object storage.

Manter dentro do Workflow apenas lógica replay-safe.

A integração oficial deve assumir retries e timeouts dos nodes executados como Activities.

Não combinar retries do LangGraph com retries do Temporal de maneira descontrolada.

Quando utilizar `interrupt()`, avaliar o `InMemorySaver` conforme a documentação oficial, delegando a durabilidade ao Temporal.

Não remover o checkpointer existente antes de comprovar:

- Recuperação após falha.
- Compatibilidade dos subgraphs.
- Human-in-the-loop.
- Paralelismo.
- Streaming.
- Preservação dos resultados concluídos.

Se a integração nativa apresentar incompatibilidade com algum recurso necessário, registrar a limitação no ADR e utilizar uma fronteira explícita de Activities, sem improvisar dois sistemas concorrentes de recuperação.

## 6. Workflows de negócio

### CaseProcessingWorkflow

Workflow principal responsável pelo ciclo de processamento de um caso.

1. Validar admissibilidade do pedido.
2. Coletar documentação.
3. Recuperar evidências.
4. Executar agentes especializados.
5. Verificar citações e inconsistências.
6. Verificar requisitos administrativos.
7. Aguardar revisão humana.
8. Finalizar o dossiê administrativo.
9. Registrar resultado e auditoria.

### DocumentIngestionWorkflow

- Processamento documental.
- OCR e extração.
- Normalização.
- Chunking.
- Embeddings.
- Indexação.
- Validação de disponibilidade das evidências.

### EvidenceReassessmentWorkflow

- Receber documentos novos ou revisados.
- Identificar evidências afetadas.
- Invalidar resultados obsoletos.
- Reprocessar etapas necessárias.
- Exigir nova revisão quando aplicável.

Utilizar Child Workflows apenas quando houver necessidade real de isolamento, lifecycle independente ou recuperação individual.

Não transformar cada função ou agente em um Workflow separado.

## 7. Recursos obrigatórios do Temporal

| Recurso | Aplicação |
|---|---|
| Activities | Operações externas e inferência |
| Child Workflows | Processos com lifecycle independente |
| Signals | Chegada de documentos e eventos externos |
| Updates | Comandos operacionais autorizados |
| Queries | Consulta do progresso interno |
| Durable Timers | Prazos, expiração e lembretes |
| Retry Policies | Recuperação de falhas transitórias |
| Heartbeats | Atividades demoradas |
| Task Queues | Distribuição de workloads |
| Worker Versioning | Deploy seguro |
| Continue-As-New | Controle do tamanho do histórico |
| Workflow Replay | Compatibilidade e recuperação |
| Payload Codecs | Proteção do conteúdo persistido |

Avaliar Task Queue Priority and Fairness para isolamento operacional entre tenants, respeitando o suporte da versão self-hosted utilizada.

## 8. Backend Control Plane

O backend, e não o agente, controla:

- Início e cancelamento de workflows.
- Permissões de execução.
- Identidade e contexto do tenant.
- Seleção de ferramentas autorizadas.
- Consumo de tokens e orçamento.
- Limites de concorrência.
- Prazos de execução.
- Escalonamento de falhas.
- Revisão humana.
- Transições válidas do estado de negócio.

O frontend não deve acessar diretamente o Temporal Server para executar comandos.

Fluxo:

Frontend → FastAPI → autorização → comando Temporal.

Queries do Temporal não substituem o estado oficial de negócio persistido no PostgreSQL.

### Consistência entre PostgreSQL e Temporal

- Reutilizar o transactional outbox existente ou implementá-lo conforme os ADRs.
- Persistir a intenção de iniciar o Workflow antes do envio.
- Utilizar Workflow IDs determinísticos e idempotentes.
- Reconciliar falhas entre persistência e envio do comando.
- Impedir execuções concorrentes indevidas sobre a mesma revisão do caso.
- Validar transições e versões do estado no backend.

Não realizar dual writes desprotegidos entre PostgreSQL e Temporal.

## 9. Human-in-the-Loop durável

Temporal deve permitir que casos permaneçam aguardando revisão ou documentação durante horas ou dias, sem manter um worker ocupado.

Requisitos:

- Aprovação vinculada ao hash e à versão do dossiê.
- Validação da identidade e autorização do revisor.
- Rejeição de aprovações expiradas ou obsoletas.
- Proteção contra Signals e Updates duplicados.
- Retomada segura após reinicialização.
- Auditoria de todas as intervenções.
- Nova validação quando documentos ou políticas mudarem.

O agente prepara evidências e propostas administrativas.

O sistema não toma decisões clínicas nem envia autorizações automaticamente ao pagador.

## 10. Reliability Engineering

### Idempotência

Activities possuem semântica de execução at-least-once.

Implementar:

- Chaves de idempotência.
- Deduplicação de eventos.
- Constraints no PostgreSQL.
- Reutilização de resultados persistidos.
- Reconciliação de efeitos externos incertos.
- Proteção contra duplicidade de artefatos e auditorias.

Não afirmar garantia de exactly-once para efeitos externos.

Uma chamada LLM que terminou no provedor, mas não teve seu resultado registrado, pode precisar ser repetida. Contabilizar esse risco no orçamento e na observabilidade.

### Retry Policies

- Exponential backoff.
- Limites explícitos de tentativas.
- Timeouts por Activity.
- Deadline global por operação.
- Classificação de erros recuperáveis e não recuperáveis.
- Respeito aos limites do provedor.
- Prevenção de retry storms.
- Estado de falha operacional após esgotamento das tentativas.

### Cancelamento

- Cancelamento cooperativo.
- Interrupção das Activities quando suportado.
- Liberação de recursos.
- Preservação de auditoria.
- Validação de efeitos externos já executados.

## 11. Segurança e governança

- Não persistir prontuários completos no Event History.
- Não persistir PDFs, prompts sensíveis ou segredos no Workflow History.
- Utilizar referências opacas aos artefatos protegidos.
- Verificar tenant e permissões em cada Activity.
- Aplicar Payload Codecs quando necessário.
- Definir retenção e política de exclusão.
- Proteger Temporal UI e endpoints administrativos.
- Não expor Temporal Server à internet pública.
- Não incluir informações sensíveis em Search Attributes.
- Utilizar exclusivamente dados sintéticos no portfólio.

Task Queues e Namespaces não substituem o isolamento de autorização da aplicação.

## 12. Escalabilidade

Separar Task Queues conforme características dos workloads:

- `case-orchestration`
- `document-processing`
- `retrieval`
- `llm-inference`
- `background-evaluation`

Evitar filas adicionais sem necessidade operacional comprovada.

Demonstrar:

- Escalabilidade horizontal dos workers.
- Backpressure.
- Limites de concorrência.
- Rate limiting.
- Isolamento operacional entre tenants.
- Proteção contra noisy neighbors.
- Graceful shutdown.
- Worker Versioning e rollback seguro.

Dimensionar workers com base em benchmarks, não em configurações arbitrárias.

Não introduzir Kafka, Celery ou outra fila para duplicar o mecanismo de execução do Temporal.

## 13. Observabilidade e AI FinOps

Integrar à infraestrutura existente utilizando:

- `tenant_id` autorizado ou identificador pseudonimizado.
- `case_id`.
- `workflow_id`.
- `run_id`.
- `activity_id`.
- `trace_id`.
- `agent_id`.
- `model_version`.
- `activity_attempt`.

Métricas:

- Workflows iniciados, concluídos e com falha.
- Activity retries.
- Activity timeouts.
- Task Queue backlog.
- Schedule-to-start latency.
- Workflow execution latency.
- Tempo aguardando revisão humana.
- Recovery time.
- Custo de inferência por workflow.
- Custo adicional causado por retries.
- Operações duplicadas evitadas.
- Tempo e custo de reprocessamento evitados.
- Taxa de recuperação após falha.

Correlacionar Temporal, OpenTelemetry e Langfuse sem criar sistemas duplicados de observabilidade.

Evitar identificadores de alta cardinalidade como labels de métricas Prometheus; utilizar traces e logs estruturados para esses campos.

## 14. Integração com o frontend existente

Não criar um novo dashboard genérico.

Aproveitar os componentes já definidos:

- Agent Lanes: Activities e agentes ativos.
- Execution Timeline: eventos reais de execução.
- Agent Steering: comandos autorizados de pausa, cancelamento e revisão.
- Human Review: casos aguardando intervenção.
- Evidence Trail: evolução das evidências.
- Operations: falhas, retries e recuperação.

Publicar eventos sanitizados através da API existente.

Deduplicar eventos de streaming, pois Activities repetidas podem republicar eventos.

Distinguir o estado informado pelo streaming do estado oficial persistido.

Temporal UI permanece como console técnico complementar.

## 15. Roadmap de implementação

### H1 — Foundation

- Criar ADR.
- Validar dependências.
- Configurar Temporal local.
- Configurar persistence e visibility.
- Implementar Workflow mínimo.
- Validar reinicialização com persistência.

### H2 — Document Workflows

- Migrar ingestão documental.
- Implementar Activities.
- Implementar idempotência.
- Configurar timeouts e retries.
- Validar processamento parcial e retomada.

### H5 — Durable Agent Orchestration

- Integrar LangGraph oficialmente.
- Migrar CaseProcessingWorkflow.
- Integrar agentes especializados.
- Implementar Human-in-the-Loop.
- Integrar Control Plane.
- Remover Celery dos workflows migrados.
- Validar compatibilidade e replay.

### H6 — Reliability & EvalOps

- Failure injection.
- Testes de recuperação.
- Testes de efeitos duplicados.
- Avaliação de custo de retries.
- Comparação entre execução normal e execução com falha.
- Testes de replay no CI.

### H8 — Infrastructure & Scale

- Kubernetes.
- Escalabilidade de workers.
- Task Queue isolation.
- Priority and Fairness, quando suportado.
- Worker Versioning.
- Rolling deployment.
- Graceful shutdown.
- Benchmark de capacidade.

### H9 — Frontend Integration

- Integrar eventos reais.
- Exibir workflow lifecycle.
- Exibir retries e recuperação.
- Implementar comandos autorizados.
- Validar reconexão e deduplicação.

## 16. Estratégia de testes

### Unit Tests

- Regras determinísticas.
- Transições de estado.
- Idempotência.
- Classificação de erros.
- Controle de orçamento.
- Autorização de comandos.

### Integration Tests

- Temporal Server real.
- PostgreSQL real.
- Workers reais.
- LangGraph com integração oficial.
- Signals e Updates.
- Outbox e reconciliação.
- Expiração de revisões.
- Cancelamento.

### Workflow Replay Tests

- Exportar históricos sintéticos representativos.
- Executar replay no CI.
- Detectar mudanças não determinísticas.
- Validar compatibilidade entre versões.
- Bloquear deploy em caso de incompatibilidade.

### Time-Skipping Tests

- Simular revisão após 72 horas.
- Simular expiração de prazo.
- Simular timers e retries demorados.

### Chaos & Failure Injection

- Encerrar worker durante retrieval.
- Encerrar worker após persistência e antes da confirmação.
- Reiniciar Temporal Server.
- Indisponibilizar provedor de LLM.
- Simular falha do MongoDB.
- Duplicar eventos.
- Simular timeout de FHIR.
- Atualizar workers durante workflows ativos.
- Simular falha de rede.

### Performance Tests

- Concorrência entre tenants.
- Saturação das Task Queues.
- Escalabilidade de workers.
- Latência de processamento.
- Throughput.
- Consumo de recursos.
- Overhead do Temporal.
- Custo de recuperação comparado ao reprocessamento integral.

## 17. Critérios de aceite

- [ ] Temporal executado localmente sem serviço pago.
- [ ] LangGraph integrado e compatibilidade comprovada.
- [ ] Backend mantém autoridade sobre todos os comandos.
- [ ] Workflow recuperado após interrupção do worker.
- [ ] Workflow recuperado após reinicialização do servidor.
- [ ] Nenhuma duplicação indevida de efeitos de negócio.
- [ ] Nenhum vazamento entre tenants.
- [ ] Revisão humana durável validada.
- [ ] Aprovação obsoleta rejeitada.
- [ ] Eventos duplicados tratados.
- [ ] Históricos representativos passam no replay test.
- [ ] Versionamento de workers demonstrado.
- [ ] Traces correlacionados com Langfuse e OpenTelemetry.
- [ ] Benchmarks reproduzíveis publicados.
- [ ] Frontend apresenta estados reais de execução.
- [ ] Celery removido dos workflows migrados.
- [ ] Nenhum dado clínico real utilizado.
- [ ] ADR, arquitetura, roadmap e documentação atualizados.

Não declarar a implementação concluída apenas porque o Temporal Server está rodando.

A definição de pronto exige demonstração verificável de recuperação, segurança, idempotência e compatibilidade.

## 18. Demonstração principal do portfólio

Criar uma demonstração reproduzível:

1. Iniciar um caso sintético.
2. Acompanhar agentes e Activities pelo frontend.
3. Interromper um worker durante o processamento.
4. Reiniciar o worker.
5. Comprovar retomada sem reprocessamento das etapas concluídas.
6. Aguardar revisão humana.
7. Reiniciar a infraestrutura.
8. Enviar decisão administrativa autorizada.
9. Finalizar o dossiê.
10. Inspecionar histórico, auditoria, custos e traces.

Publicar os resultados efetivamente medidos no README.

## 19. Referências oficiais

- https://temporal.io/
- https://docs.temporal.io/develop/python
- https://docs.temporal.io/develop/python/integrations/langgraph
- https://docs.temporal.io/develop/python/workflows/versioning
- https://docs.temporal.io/develop/python/best-practices/testing-suite
- https://docs.temporal.io/self-hosted-guide
- https://docs.temporal.io/self-hosted-guide/production-checklist
- https://docs.temporal.io/develop/task-queue-priority-fairness
- https://github.com/temporalio/sdk-python

## 20. Instrução final ao agente

Respeitar integralmente o harness existente.

Antes de implementar:

1. Ler AGENTS.md, STATE.md, ROADMAP.md e ADRs.
2. Identificar responsabilidades sobrepostas.
3. Elaborar o plano de migração.
4. Validar a integração oficial com um teste de compatibilidade.
5. Implementar incrementalmente.
6. Executar os gates de qualidade existentes.
7. Apresentar evidências reais dos testes.
8. Atualizar a memória do projeto.

Não adicionar frameworks, microserviços ou infraestrutura redundante apenas para aumentar a stack.

Priorizar confiabilidade comprovada, simplicidade operacional e decisões arquiteturais defensáveis em entrevistas de Senior e Principal AI Engineer.
