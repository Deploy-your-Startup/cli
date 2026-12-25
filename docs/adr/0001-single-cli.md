# One public command for Deploy Your Startup

Accepted 2026-12-16

People and local agents should discover, install and update one tool. A separate
launcher for project skills made local setup depend on a Hub checkout and a
manually maintained PATH entry.

Ship only the `startup` executable. Add Factory operations below `startup factory`.
Keep `startup skills` for installing agent guidance. Shared engines and worker
entry points stay internal. Never ask users to install a helper or add it to PATH.
Changing this decision requires explicit owner approval and an updated ADR.

The CLI runs the Hub's project runtime at a pinned Git revision in a private
cache. Windmill handles remote jobs and approvals. Local work must also work
with the service stopped and cannot grant approval. Reusing the engine keeps
package reads and action permissions consistent without duplicating them.
Review the engine pin when changing the Hub's project contract. Keep the
desktop upgrade independent so inspecting a skill cannot migrate a workspace.
