# Regression policy

[The capability inventory](policy.json) assigns permanent IDs to accepted behaviors and names the affected platforms, executable checks, and limitations. Keep IDs stable across implementations. The [feature register](FEATURES.md) is rendered from that inventory. Its evidence records include the releases and specs that establish the known scope of each contract.

The [owner-approved Linux desktop checklist](https://github.com/w3fans/RUWAC/issues/66) is a standing reference. Use its D01–D12 requirement IDs when reviewing changes to terminal selection, clipboard, images, remote keys or the Controls menu. The feature register links those requirements to the current checks and records remaining coverage gaps. Run the applicable mandatory native cases on every exact stamped candidate. Keep physical touchpad and signed-in provider evidence separate from compositor and generated receiver results.

An ordinary candidate cannot delete an existing verification reference, weaken an expected outcome, change platform applicability, or modify protected tests or their runner. New tests can accompany product changes. Adding a new required check to the policy is a separate policy review. An intentional change needs a reviewed specification diff and a replacement check that demonstrates the new behavior.

The [engineering policy workflow](../.github/workflows/engineering-policy.yml) checks out the reviewed base and reads the exact merge candidate as Git objects. It validates both merge parents before running the base verifier. Hosted behavior jobs use an unprivileged runner and the candidate integration tree. The maintainer verifies the candidate and trusted base in the policy receipt before merging. The first policy adoption requires separate maintainer review and an integrated check. Repository rules restrict integration to the designated maintainer.

Reports distinguish PASS, FAIL and NOT_RUN. A PASS applies to the listed automated scope. Real endpoints, native hardware, and the actual package channel are separate evidence. See the [acceptance record](../spec/RUWAC_ACCEPTANCE_STATUS.md).

Where a check declares required testcase IDs, its receipt must contain exactly one result per ID. The verifier compares observations against the trusted policy and rejects missing, duplicate, skipped or failed mandatory cases. A testcase may use NOT_APPLICABLE only for a scope explicitly authorized by its contract. The receipt records the executed command and hashes the case manifest and evidence so the maintainer can bind the result to the tested artifacts.
