# Starter skills for the bot template

The public bot template should carry only the short skills in `skills/`. Each skill tells the vault-keeper bot to fetch the matching doc from a pinned tag of this repository, check sha256 against `SHA256SUMS` at that same pin, and follow that doc. The full instructions stay here, so there is no pack-size limit.

A pin is release tag `v0.1.0`. Fetch from that tag and verify each file by sha256. At pack time, set every skill's pin to that tag and copy the digests from `SHA256SUMS`. If a download fails or a digest does not match, the bot must stop and must not invent the doc.

Scripts on the owner's computer do not update themselves.
