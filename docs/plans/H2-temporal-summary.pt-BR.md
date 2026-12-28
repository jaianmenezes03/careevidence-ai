# Resumo do plano da H2 com Temporal

> Resumo em português para revisão do Jaian. O plano que vale é `docs/plans/H2-plan.md`, aprovado pelo orquestrador em 2026-12-28 (PR 11). A decisão está no ADR-027.

## Já prontas
T1, T2, T3, T4, T5 e T9.

## Tarefas novas
- **T17** Temporal local com PostgreSQL próprio, bancos e senhas separados da aplicação, só em localhost. Mede memória e tempo. Se não couber no PC, para e leva os números.
- **T18** Workflow mínimo. Mata o worker, reinicia o servidor e prova que ele continua sem repetir o que já terminou.
- **T19** Outbox que inicia o workflow e reconcilia falhas entre os dois bancos. O workflow ID é determinístico, vem de tenant, versão do documento e event ID, e não leva dado de paciente.
- **T20** `DocumentIngestionWorkflow` com o parser e o object store como activities.

## Tarefas que mudam
- **T10** vira os passos da ingestão em funções comuns, que a T20 chama.
- **T13** usa o mesmo leitor de outbox da T19.

## Ordem
T17, T18, T6, T7, T8, T19, T10, T20, T11, T12, T13, T14, T15, T16.

## Fases seguintes
- **H5** `CaseProcessingWorkflow`, `EvidenceReassessmentWorkflow`, LangGraph pelo plugin oficial, revisão humana e payload criptografado.
- **H6** injeção de falhas, replay no CI e custo dos retries.
- **H8** escala dos workers, Fairness, versionamento e traces no Langfuse.
- **H9** eventos reais e comandos na tela.

## Pontos para o Jaian confirmar
- **Servidor 1.32.4**, e não a 1.33.0, que saiu em 17 de dezembro.
- **Rolling deployment** não combina com Worker Versioning, segundo a documentação. Na H8 a versão velha e a nova rodam lado a lado.
- **Reavaliação de evidências** fica na H5, porque depende de resultados que a H2 ainda não gera.
- **A H2 cresce em quatro tarefas** e termina mais tarde.
