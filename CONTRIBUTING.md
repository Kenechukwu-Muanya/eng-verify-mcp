# Contributing

The most useful contribution is a real engineering failure case: a calculation an AI got wrong, with units, tolerances, bounds, the claimed answer, and your hand-checked correct answer. Use the "Submit an Engineering Failure Case" issue template.

For code changes:

1. Open an issue first for anything beyond a small fix.
2. Write a failing test that shows the wrong verdict before changing implementation.
3. Keep the diff minimal. Reuse existing helpers in `src/eng_verify/` before adding new ones.
4. Run `pytest` and `ruff check .` and paste the exact output in the pull request.
5. Never weaken or delete an existing test to make a run pass.

Deterministic behaviour is the product. Changes that make verdicts depend on a model, network call, or hidden state will not be merged.
