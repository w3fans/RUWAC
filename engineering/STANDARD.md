# Engineering standard

This policy applies identically to human and AI contributions. Begin with [AGENTS.md](../AGENTS.md) and [CONTRIBUTING.md](../CONTRIBUTING.md).

Independent verification evaluates the exact candidate with the trusted base's
protected tests and verification code. The single maintainer can integrate a
routine change after those checks pass. Protected policy and intentional changes
to accepted behavior still require their own maintainer decision and evidence.

1. Preserve accepted behavior, data, configuration, session ownership, and user workflows. An intentional change begins with a separately reviewed product contract.
2. Keep the diff relevant. Reuse existing implementations, commands and services. Follow the [architecture](ARCHITECTURE.md) and obtain separate review for dependencies or policy changes.
3. Add a meaningful failing-before and passing-after check for substantive fixes. Preserve existing tests and expectations. Never bypass or relax a gate to obtain a pass.
4. Verify the affected behavior and its integration contracts using the [test procedures](TESTING.md). Record only checks that ran. Report the exact revision, result, failure, environment, and scope.
5. Execute failing and destructive cases only in disposable fixtures. If a bounded retry still fails, retain the evidence and escalate the specific gate.
6. Keep all private credentials, operational material, owner data and internal instructions out of source and history. Artifact paths and reports must use generated data.
7. Use the [existing build and release interfaces](RELEASE.md). The release controller assigns versions. Retain published history and record unsupported or untested behavior honestly.

[Regression evidence](REGRESSION.md), [platform responsibilities](PLATFORMS.md) and [performance policy](PERFORMANCE.md) form part of this standard.
