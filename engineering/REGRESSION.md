# Regression policy

[The capability inventory](policy.json) assigns permanent IDs to accepted behaviors and names the affected platforms, executable checks, and limitations. Keep IDs stable across implementations. The [feature register](FEATURES.md) is rendered from that inventory. Its evidence records include the releases and specs that establish the known scope of each contract.

An ordinary candidate cannot delete an existing verification reference, weaken an expected outcome, change platform applicability, or modify protected tests or their runner. New tests can accompany product changes. Adding a new required check to the policy is a separate policy review. An intentional change needs a reviewed specification diff and a replacement check that demonstrates the new behavior.

The [engineering policy workflow](../.github/workflows/engineering-policy.yml) checks out the reviewed base and reads the exact merge candidate as Git objects. It validates both merge parents before running the base verifier. Hosted behavior jobs use an unprivileged runner and the candidate integration tree. The maintainer verifies the candidate and trusted base in the policy receipt before merging. The first policy adoption requires separate maintainer review and an integrated check. Repository rules restrict integration to the designated maintainer.

Reports distinguish PASS, FAIL and NOT_RUN. A PASS applies to the listed automated scope. Real endpoints, native hardware, and the actual package channel are separate evidence. See the [acceptance record](../spec/RUWAC_ACCEPTANCE_STATUS.md).

Where a check declares required testcase IDs, its receipt must contain exactly one result per ID. The verifier compares observations against the trusted policy and rejects missing, duplicate, skipped or failed mandatory cases. A testcase may use NOT_APPLICABLE only for a scope explicitly authorized by its contract. The receipt records the executed command and hashes the case manifest and evidence so the maintainer can bind the result to the tested artifacts.
