# Support Copilot evaluation

Synthetic tickets (seed 42), template mode (keyword classifier, no LLM).

> Caveat: the synthetic tickets are generated from a small set of phrasings and the keyword rules were written for the same label set, so this accuracy is optimistic. Real tickets are messier; LLM mode (`support_graph` with a fixed label set) and a labelled sample of real tickets would be needed for a meaningful estimate.

- Tickets evaluated: **300**
- Classification accuracy: **100.0%**
- Suspicious tickets flagged (no draft): **3** (TK00002, TK00003, TK00004)
- Grounding pass rate of drafted replies: **100.0%** (297 replies)

## Per label

| Label | Precision | Recall | Support |
| --- | --- | --- | --- |
| payout_status | 1.00 | 1.00 | 49 |
| fund_addition | 1.00 | 1.00 | 24 |
| contract_note | 1.00 | 1.00 | 32 |
| kyc_change | 1.00 | 1.00 | 21 |
| charges_query | 1.00 | 1.00 | 27 |
| pledge_unpledge | 1.00 | 1.00 | 15 |
| ipo_status | 1.00 | 1.00 | 31 |
| sip_query | 1.00 | 1.00 | 28 |
| technical_login | 1.00 | 1.00 | 36 |
| complaint | 1.00 | 1.00 | 11 |
| other | 1.00 | 1.00 | 26 |

## Confusion matrix (rows = true, columns = predicted)

| true \ predicted | payout | fund addit | contract n | kyc change | charges | pledge unp | ipo | sip | technical  | complaint | other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| payout_status | 49 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| fund_addition | 0 | 24 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| contract_note | 0 | 0 | 32 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| kyc_change | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| charges_query | 0 | 0 | 0 | 0 | 27 | 0 | 0 | 0 | 0 | 0 | 0 |
| pledge_unpledge | 0 | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 0 | 0 |
| ipo_status | 0 | 0 | 0 | 0 | 0 | 0 | 31 | 0 | 0 | 0 | 0 |
| sip_query | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 28 | 0 | 0 | 0 |
| technical_login | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 36 | 0 | 0 |
| complaint | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 11 | 0 |
| other | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 |

Regenerate with `python -m opspilot.modules.support --eval`.
