# Can an agent resume a coding experiment without overwriting a better patch?

Two workers propose different implementations of the same shipping rule. A fee drops to zero at 5,000 cents. Both patches improve the baseline. Only one can advance the same revision.

## Clone and run

Use Git and Python 3.10 or later. This example runs trusted toy functions with the standard library and a temporary SQLite journal. It makes no API calls.

```sh
git clone https://github.com/getfloo/sandbox-agent-examples.git
cd sandbox-agent-examples
python3 benchmarks/selection-journal/select_patch.py
python3 -m unittest discover -s benchmarks/selection-journal -v
```

Expect `PASS: revision 1, B accepted once, A stale` and five passing tests.

1. A and B both start at revision zero. The driver stops A after updating the winner inside a transaction but before saving the decision. The transaction rolls back.
2. B commits the winner and the decision together. Its process exits before returning the result.
3. A new process reads B's decision by trial ID. It sees revision one and marks A stale. To evaluate A against the new winner, submit a new trial.

The [tests](test_selection.py) also release two writers together on separate database connections. Either candidate can win that race. The decision must advance the revision exactly once. A changed grader blocks selection. A patch that memorizes a training case fails validation, and a tie cannot replace the winner.

## Apply the decision rule

Keep the base revision, grading policy and results outside the candidate's writable workspace. On [Floo](https://getfloo.com/docs/guides/test-a-coding-eval-with-known-answers), use a fresh sandbox to test each patch and keep the journal in the app's database. A remote model can propose candidates. The trusted grader owns the validation answers.

The local fixture evaluates only four fixed functions and rolls back on an explicit interruption. It does not run untrusted code or simulate a host failure. For longer evaluations, score outside the database transaction. Check the base revision and grader again when committing the decision. Use separate unseen tests for final evaluation.

## Agent prompt

> Run the local replay. Explain why retrying B leaves the revision at one. Submit the stale candidate as a new trial and check that a tie loses. Make no hosted calls.
