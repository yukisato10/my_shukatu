# 1.0.8 Hive compatibility fixtures

These files contain only synthetic data. `fixture-user` and
`fixture-password-not-real` are dummy values, not credentials for any service.
No device, account, or Firestore data was copied.

`companies.hive` and `profilebox.hive` were created using Hive 2.2.3 and the
unmodified `company.dart` and `company.g.dart` retrieved from recovery commit
`c766eda` (version `1.0.8+32`). The historical model Git blob IDs are:

- `company.dart`: `731b677098fcdd64836f94e14e4808f20f0c6307`
- `company.g.dart`: `c4403b29718a75e782ad10c43c597001850e7e54`

The fixtures cover nonconsecutive integer keys, every enum value, optional null
fields, all schedule types, four ES categories, all seven profile text fields,
custom profile JSON, and an additional unknown profile key.

Tests copy these immutable files to a fresh temporary directory, use the app's
current adapters, update records, and reopen the boxes. Only the temporary
copies are modified or deleted. Hive normalizes the `profileBox` box name to
the lowercase `profilebox.hive` filename.

SHA-256:

- `companies.hive`: `B111B05D32DAFF844198BFC66DB4EDD254E2AE305A22F8EE9A94580DF18FDDC3`
- `profilebox.hive`: `07781A21657BEA8FFE08293A6CDA0A17B87B87E54C1615E7B1260BA95F3A7056`

Do not regenerate the golden files with current adapters when changing the
schema: doing so would hide compatibility regressions. Any regeneration must
use the historical sources above and synthetic values.
