# Regression policy

[The capability inventory](policy.json) assigns permanent IDs to accepted behaviors and names the affected platforms, executable checks, and limitations. Keep IDs stable across implementations. The initial inventory references the existing v0.4.92 release, specifications and acceptance evidence. The baseline should be reviewed independently before enforcement.

An ordinary candidate cannot delete an existing verification reference, weaken an expected outcome, change platform applicability, or modify protected tests or their runner. New tests can accompany product changes. Adding a new required check to the policy is a separate policy review. An intentional change needs a reviewed specification diff and a replacement check that demonstrates the new behavior.

For normal pull requests, the policy job reads checks from the trusted base revision and evaluates candidate Git objects. Hosted behavior jobs use an unprivileged runner and the exact candidate integration tree. Maintainers inspect the exact check workflow and commit on GitHub. CODEOWNERS alone does not enforce review. Branch settings may vary, so check the active rules and retain independent integration and release authority when server enforcement is unavailable.

Reports distinguish PASS, FAIL and NOT_RUN. A PASS applies to the listed automated scope. Real endpoints, native hardware, and the actual package channel are separate evidence. See the [acceptance record](../spec/RUWAC_ACCEPTANCE_STATUS.md).
