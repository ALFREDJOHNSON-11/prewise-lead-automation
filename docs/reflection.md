# Project Reflection

Building this prototype showed me that an AI workflow is more than sending a prompt to a model. A useful system needs reliable input validation, a consistent data model, evidence-backed extraction, deterministic business rules, persistent state, and safe handling of failures.

One important lesson was to separate AI extraction from business decisions. Gemini is used to identify facts such as a prospect's need, budget, and timeline, while Python calculates the lead score. This makes the score more explainable and easier to test. Evidence validation also helps prevent unsupported information from being stored as fact.

The evaluation process exposed a routing-policy issue: extraction completeness had initially been treated as if it were purchase-intent confidence. That caused clearly non-commercial messages to be escalated unnecessarily. Separating these concepts and aligning the expected labels with the intended business policy improved the prompt v1 routing result on the synthetic test set.

The final comparison showed a trade-off. Prompt v1 achieved 100% routing correctness in the 30-case run, while prompt v2 was faster and had slightly higher field-extraction accuracy but one routing mismatch. The results are useful for selecting a prototype configuration, but they do not prove production performance because the dataset is small and synthetic. Latency also varied, and API cost was not measured.

If I continued this project, I would expand the dataset with independently reviewed examples, test more languages and ambiguous messages, add stronger observability and retry controls, and run controlled tests with real channel integrations in a privacy-safe environment. I would also measure actual token usage and cost before making operational estimates.

The most important takeaway is that AI should assist the workflow, while deterministic code, validation, audit logs, and human review remain responsible for important business and safety decisions.
## AI Assistance Disclosure

I used ChatGPT as a coding assistant to help plan the project, draft and debug parts of the implementation, prepare documentation and interpret evaluation results. I used Google's Gemini API within the application for structured lead qualification. I reviewed and tested the application, executed the automated tests and evaluation harness, and examined the resulting outputs. I take responsibility for the submitted implementation, its design decisions and its limitations.