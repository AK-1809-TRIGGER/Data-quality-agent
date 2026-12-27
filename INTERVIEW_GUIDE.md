# Interview walkthrough

This is an AI-assisted learning build. Explain the design and demonstrate it yourself before claiming familiarity.

## Three-minute demo

1. Run the synthetic fixture with `python -m dq_agent fixtures/orders.csv --schema fixtures/orders.schema.json`.
2. Explain how explicit contracts differ from inferred types. The invalid date, negative quantity and missing segment are checks, not predictions.
3. Explain exact duplicate detection and why order IDs or business keys would be needed to decide whether duplicate events should be removed.
4. Walk through the tool trace. Planner chooses only four predefined function names; the controller validates arguments and supplies missing coverage.
5. Show the robust outlier result: median/MAD-based score plus IQR fallback, with a minimum sample size.
6. Demonstrate `--fail-on-issues` if suitable, and explain why the project does not auto-repair rows.
7. Run the regression tests and discuss their coverage; do not claim external evaluation or deployment.

## Questions worth practicing

- Why is standard deviation sensitive to outliers? What does MAD measure?
- Why are outlier labels not proof of invalid data?
- How does a Python dictionary detect exact duplicate rows in a single pass?
- When can a duplicated order record be legitimate?
- Why distinguish schema violation from type inference on a messy CSV?
- Why is it useful to separate an LLM planner from deterministic calculations?
- How is tool input validated, and what happens if a model requests an unknown tool?
- What exactly leaves the machine in optional model-planner mode, and why is the default local?
- What is missing before production deployment? Authentication, independent validation, cost/rate limits, monitoring, durable audit controls and privacy review.
- How would you implement a human-approved remediation workflow without overwriting the source?

## Honest portfolio wording (only after you can explain and run it)

Developed and reviewed an AI-assisted, read-only Python CSV quality analyst with four deterministic profiling and validation tools, a bounded optional function-tool planner, structured evidence reports and a local FastAPI interface. Verified behavior against synthetic fixtures and regression tests.

Do not describe this as client work, claim paid API testing, assign yourself unverified authorship, or present fixture metrics as business impact.
