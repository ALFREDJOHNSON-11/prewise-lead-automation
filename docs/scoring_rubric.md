# Lead Scoring Rubric

The AI extracts facts; Python assigns the score. The model must not directly choose Hot, Warm, or Cold.

| Criterion | Points | Rule |
|---|---:|---|
| Business need | 25 | A service or solution need is explicitly identified |
| Budget | 20 | A budget is explicitly stated |
| Timeline | 20 | Urgency based on an explicitly stated timeframe |
| Decision authority | 15 | Explicit purchasing/approval authority |
| Contact | 10 | Email or phone is available |
| Company | 5 | Company name explicitly identified |
| Location | 5 | Location explicitly identified |
| **Total** | **100** | |

## Timeline scoring

- Immediate, ASAP, urgent, right away, this week: 20
- Within 14 days: 20
- Within 30 days: 16
- Within 90 days: 10
- Longer or unclear stated timeframe: 5
- Not stated: 0

## Classification

- **Hot:** at least 70 points and all mandatory Hot gates satisfied: need, budget, timeline, confirmed decision authority, sufficient extraction confidence, and not low-intent.
- **Warm:** at least 40 points, or a raw score above the Hot threshold when a mandatory Hot gate fails (capped at 69).
- **Cold:** below 40 points.
- Explicit low-intent messages are capped at 20 points.

## Human review and routing

Prompt injection, sensitive enquiries, and genuinely unclear intent require human review. Extraction completeness is not the same as purchase intent: missing budget or timeline alone should not turn an explicitly non-commercial message into a human-review case.

## Explainability

The scoring function returns the score, reason text, signal flags, confidence, and recommended action. These fields support audit and debugging.
