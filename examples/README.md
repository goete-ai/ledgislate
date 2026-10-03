# Examples and their execution status

`GATES.md` and `ledgislate.toml` are proposed runtime inputs, not the root Queuetie
tracker. The policy expresses independent unit/integration input sets, shared
inputs, global materialization configuration, explicit documentation classification
and three evidence-retention stages. The production catalogue parser now reads
`GATES.md`; it is a fixture for the [lossless parsing checks](../doc/catalogue-parser.md).
Configuration resolution, policy activation and runtime ledger operations remain
planned work.

The following request producers **run now using only Python's standard library**.
They consume synthetic snapshot/report fixtures and print proposed request JSON.
They do not call a production ledger, execute tests, capture evidence or commit Git.
The example evidence files explicitly state that no tests were executed.

```sh
python3 examples/make_reset_batch.py --snapshot examples/snapshot.json \
  --gate test/integration --reason "Requalify after runner repair" \
  --request-id reset-example-1
python3 examples/make_reset_batch.py --snapshot examples/snapshot.json \
  --all --reason "Start fresh qualification epochs" --request-id reset-example-2
python3 examples/import_results.py --snapshot examples/snapshot.json \
  --report examples/report.json --request-id import-example-1
```

A caller in another language can emit the identical JSON request. The production
plan includes a second-language producer and installed execution against the final
API; this scaffold does not pretend that Python generation tests fulfill that item.
A static [reset request](reset-request.json) is included for language-neutral use.

The import producer deliberately requires original candidate and epoch equality.
It never relabels old evidence to current values and always uses imported-report
provenance. A future production engine may verify explicit input-equivalent reuse;
that decision belongs to its applicability engine, not this simple producer.

The starting schema is [batch-request.schema.json](../spec/batch-request.schema.json).
It covers only the provided reset/import examples. See [scripting](../doc/scripting.md),
[API](../doc/api.md) and [reset](../doc/reset.md) for the full planned contracts.
