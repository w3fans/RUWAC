# Platform and portable contract

Fedora 45 is the primary Linux desktop qualification environment. The CLI and engine also ship as a separately tested amd64 package on declared Debian and Ubuntu versions. Actual Proxmox host and human desktop acceptance require separate evidence. Read [supported installs](../README.md) and [acceptance status](../spec/RUWAC_ACCEPTANCE_STATUS.md).

Use [protocol v0](../architecture/02-PROTOCOL-V0.md), [the API contract](../spec/RUWAC_API_CONTRACT.md) and [wire vectors](fixtures/protocol-v0.json) for interoperability. Wire vectors carry complete byte frames, correlated IDs and a required subset of each response. A client tolerates optional response fields and discovers optional operations through `capabilities` and `schema`. A platform's client-side features, server ownership and native display/clipboard integration are independent. The vectors establish framing and basic request semantics. They do not qualify GTK, a macOS daemon, NSClipboard, or a remote desktop.

The separately maintained macOS project can consume the exact Git commit containing these contracts, vectors and `engineering/protocol.py` as a reference runner. Its maintainer owns native acceptance, adoption and release numbering.
