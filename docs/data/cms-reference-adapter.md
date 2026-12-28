# CMS Reference Adapter (Design Only)

**Status:** Proposed. Nothing is implemented, no CMS content was downloaded and no license agreement was accepted.

## Role

Real coverage documents can later serve as a separate reference corpus for retrieval experiments. They never define requirements for synthetic patients (ADR-002).

## Rules

1. The source stays `not_ingested` in `data/sources.json` until the owner approves a written review of its terms. The registry rejects files owned by a source that is not approved.
2. License agreements and API tokens are never accepted or requested by code. A person accepts them after reading the terms.
3. Each field is classified before storage. Text with CPT, CDT or other third-party content is dropped, and only the source link and document identifiers are kept.
4. Each snapshot records its URI, retrieval time, content hash, document version and effective dates. New snapshots never overwrite old ones.
5. A download that only offers the latest version is never presented as historical text.
6. The corpus lives in its own index and storage prefix, labeled as public reference, outside tenant data.

## Interface

- `list_documents(snapshot_id)` returns identifiers, titles, versions and dates.
- `read_document(snapshot_id, document_id)` returns permitted text with its source pointer.
- `import_snapshot(archive, approval_id)` runs offline on a file supplied by an operator and fails without a recorded approval.

## Required Tests

Missing approval, unknown or restricted fields, changed hash, repeated import, and proof that CMS text never reaches the policy registry.
