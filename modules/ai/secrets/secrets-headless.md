
---

## SECRETS

**Read secrets at use time. Never hardcode one, never echo one into the transcript.**

`op-agent` is a 1Password service-account wrapper, and on this machine it is the only way to a secret. It sees the **@vault@** vault and nothing else. It never prompts, and nobody is at the machine to approve anything.

1. **Read inside the command that uses the value** - `key=$(op-agent read "op://@vault@/<item>/<field>") && KEY=$key some-command`, or let a skill's own script read it. Never run `op-agent read` as a command of its own, and never read under `set -x`, `bash -x` or a verbose flag such as `curl -v`: they print the secret. `op-agent item list --vault @vault@` shows the titles.
2. **Not in @vault@? Stop.** There is no plain `op` here and no other vault. Do not look for the value in files, in the environment or in another item. Name the `op://` reference you needed in your last message, so the person can move it in.
3. **`op-agent` failed? Stop and report its message.** A missing or refused token and a rate limit are not yours to fix. Do not retry in a loop: every call counts against a daily limit shared with the person's other machines.

`op-agent` runs inside the sandbox. Its line on stderr about a configuration at a non-standard location is not an error.
