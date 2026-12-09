# legacy/

macOS-only files from before ARIA moved to containers. These kept the
dashboard and trading loop running on a laptop with `launchd`, and they use
hard-coded `/Users/...` paths.

They will be deleted after Phase 4, once the LaunchAgents are unloaded:

```bash
legacy/scripts/uninstall_launch_agents.sh
```

Do not run the LaunchAgents and the Kubernetes CronJob at the same time:
both would trade the same Alpaca paper account.
