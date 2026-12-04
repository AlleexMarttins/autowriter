# PdfWatcher — document workflow automation

**Portfolio case study · Python desktop automation · Windows**

## The problem

An invoice workflow can produce several files at different times: a PDF, structured XML, and, when applicable, a payment slip. Sorting and matching them manually creates rework and makes it easy to miss a document.

## The workflow

1. Watch designated folders for incoming documents.
2. Classify and organize files by document type and date.
3. Match related files using the document reference, not just the arrival order.
4. Keep incomplete groups pending. When the required set is complete, prepare a draft for human review instead of sending an email automatically.

## Design decisions

- **Human review is explicit.** Preparing a draft and sending it are separate actions.
- **Arrival order does not determine the result.** A payment slip can arrive before the invoice.
- **Pending groups stay visible.** The workflow does not silently turn incomplete data into an outbound message.
- **Repeat processing is considered.** Before drafting, the documented workflow checks whether the corresponding email was already sent.

## Illustrative examples

These identifiers are synthetic. This table illustrates the workflow; it is not a benchmark or a report from production.

| Input | Expected decision |
| --- | --- |
| PDF and XML for `DEMO-001`; required payment slip missing | Keep pending; do not draft |
| Payment slip for `DEMO-001` arrives later | Complete the group; prepare a draft for review |
| A document for `DEMO-002` arrives next | Keep it separate from `DEMO-001` |
| Matching email was already sent | Do not prepare another draft |

## Scope

This case study contains no operational records, client identifiers, configuration, credentials, or local source files. It describes the workflow already documented in the public project; it does not publish the current internal implementation or its installer.
