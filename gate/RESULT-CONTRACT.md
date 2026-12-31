# Gate result contract

Every gate run writes `.lab/last/<repo>/results.json`: a list with one record per check, in the order they ran.

```json
{
  "check": "calm",
  "status": "fail",
  "summary": "prediction-reads-raw-points carries highest data and lacks control ac-3",
  "detail": ["one line per problem"],
  "log": "path to the tool's full output, or null"
}
```

| Field | Meaning |
| --- | --- |
| `check` | `data-dictionary`, `data-flows`, `contracts`, `calm`, `oscal`, `policy-owned`, `unit-tests`, `proof:<id>`, `trace:<id>`, and for the policy repo `policy-files` and `policy-change` |
| `status` | `pass`, `fail`, `error` (the check could not run), `not-selected` (a proof this change does not owe), `planned` (a proof not written yet) |
| `summary` | One line, shown in the push output |
| `detail` | Every problem found |
| `log` | Tool output, copied next to `results.json` |

The gate exits 0 only when no record is `fail` or `error`. `not-selected` and `planned` do not block.
The OSCAL assessment results the gate generated are saved next to `results.json` as `assessment-results.json`.
