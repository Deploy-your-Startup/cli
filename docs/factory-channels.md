# Connect a channel to a local Factory

Start the local Hub first. On the same machine, open a trusted adapter directory.
Use a private configuration path excluded from version control. Replace the sample
IDs with a listed Factory ID, the channel ID and the platform member IDs.

```sh
startup factory channels list
startup factory channels connect .goblin.local.json --factory 0123456789ab --channel C123 --actor U456 --actor U789 --days 7
startup factory channels check .goblin.local.json
startup factory channels renew .goblin.local.json --days 7
```

Every allowed member can start and approve orders on this line. The adapter must
verify platform identities. Protect the file like a password. It contains the
local endpoint, channel, users and a scoped bearer capability. Start or restart
the adapter after saving. Use one binding per adapter and keep its thread state.

The check verifies the active line and probes an unused thread without creating
an order. It does not test Slack delivery. Access defaults to seven days and can
last up to 30. After expiry or a 403 following a Hub key change, renew and check
again. Verify the proposed scope before confirming an unrecognized signature.
Renewal does not revoke previous grants before their expiry. For a secondary
installation use `startup factory channels --instance /path/to/installed-hub list`
and supply the same instance for subsequent commands.
