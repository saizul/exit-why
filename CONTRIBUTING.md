# Contributing to exit-why

Thanks for helping out.

## Development setup

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

All four must pass; CI runs them on Python 3.10 to 3.13.
`bash tests/containers.sh` ends small containers in known ways and needs Docker.

## Good first issues

- Test the tool with Podman and correct what differs
- Read the last state of a Kubernetes pod from `kubectl get pod -o json`
- Explain a systemd unit from `systemctl show`
- More exit codes of systemd

## Pull requests

- One change per PR, with a test.
- Update `CHANGELOG.md` under *Unreleased*.
- Say "proven" only if a record exists. A guess is "likely" or "possible".
- Keep the tool dependency-free (standard library only).
