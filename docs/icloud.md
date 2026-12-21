# Use a project's Vault password on two Macs

This optional backend uses iCloud Keychain. The default login Keychain stays
local. Use the same Apple Account with iCloud Passwords & Keychain enabled on
both Macs and the same Apple development team for signing. Install Xcode,
select it as the active developer directory and sign in to the team in Xcode.
The team needs permission to provision Mac apps with Keychain access.

## Set up each Mac

Replace TEAM_ID with your ten-character Apple development team ID.

```bash
startup config install-icloud --team TEAM_ID
```

This lets Xcode register the Mac and manage signing certificates, the app ID
and provisioning profiles for the team. The command builds the bundled Swift
source and installs the signed app in ~/Applications/StartupVault.app. It
leaves existing installations alone. If a development profile expires, move
the old app aside and rebuild with the same team. Keep an independent backup
of your Vault password.

## Transfer one project

In a trusted checkout on the Mac that already has the working password, run

```bash
startup secrets copy-password -r . --from keychain --to icloud
```

Approve only prompts you initiated for the expected project. A write replaces
any existing iCloud entry with the same normalized name. A read releases the
password to the requesting process. The CLI checks the source password against
the project vaults before writing and keeps the original. Success confirms a
local Keychain write. Sync may take time.

On the other Mac, in a checkout of the same revision, run

```bash
startup secrets copy-password -r . --from icloud --to keychain
```

Success verifies the synced password against that checkout and saves it to
the local login Keychain, replacing any existing project entry. Neither command
rotates the password. Local copies stay independent after this transfer.

To use iCloud directly for a single command, set `STARTUP_VAULT_BACKEND=icloud`
for that command. To select it for all projects on this Mac, run
`startup config set vault-backend icloud`. This does not migrate other entries.
Switch back with `startup config set vault-backend keychain`.

## Verification

The CLI integration test uses real Ansible and a stand-in for the signed app.
For a live check, transfer a disposable project between two provisioned Macs
as above. Cancel a read first and confirm the destination stays unchanged.
Then approve the read and check that the import succeeds. Never print the password.

[Apple TN3137](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains)
explains why a signed app with a provisioning profile is needed here.
