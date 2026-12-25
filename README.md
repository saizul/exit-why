# exit-why

[![CI](https://github.com/saizul/exit-why/actions/workflows/ci.yml/badge.svg)](https://github.com/saizul/exit-why/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![No dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)

Find out **why a process or a Docker container ended**: exit code 137, 139, 143, 125, 126, 127 and all the others.

It looks for records (container state, event list, kernel log) and says for each statement whether it is **proven**,
**likely** or only **possible**. It is read-only and changes nothing.

| Exit code | Meaning | What the tool can prove for a container |
| --- | --- | --- |
| 125 | `docker run` itself failed | nothing, there is often no container |
| 126 | command found, but it cannot be run | the message of Docker |
| 127 | command not found | the message of Docker |
| 137 | ended by SIGKILL (128 + 9) | out of memory, a stop that took too long, or `docker kill` |
| 139 | ended by SIGSEGV (128 + 11) | a crash: the reason is in the program |
| 143 | ended by SIGTERM (128 + 15) | a normal `docker stop` |

## Why not only `docker inspect`?

`OOMKilled: false` does not always mean that memory was fine. When a container dies at once, Docker can miss the event.
In our tests with Docker 29 on Ubuntu 24.04, 6 of 12 instant OOM kills were shown as `OOMKilled=false`,
although the kernel log had a line for each. `exit-why` compares both.

## Install

```bash
pipx install git+https://github.com/saizul/exit-why
# or
pip install git+https://github.com/saizul/exit-why
```

Python 3.10+, standard library only.

## Usage

```bash
exit-why 137                 # what does the number mean?
exit-why my-container        # why did this container end?
sudo exit-why my-container   # the same, with the kernel log
```

With `sudo`, a tool from pipx is often not in the path: use `sudo "$(command -v exit-why)" my-container`.

| Option | Meaning |
| --- | --- |
| `--container` | the target is a container, even if its name is a number |
| `--engine podman` | use Podman (tested only with recorded output so far) |
| `--kernel-log FILE` | read kernel messages from a file, for example from `dmesg > FILE` |
| `--no-kernel` | do not read the kernel log |
| `--json` | machine-readable output |

Exit codes: `0` explained, `1` the container cannot be read, `2` bad arguments.

## Example

A container with a limit of 64 MiB that wanted more:

```text
exit-why 0.1.0: demo

  container     demo (fc910c39439f), exited
  exit code     137: ended by SIGKILL (128 + 9)
  OOMKilled     true
  memory limit  64 MiB
  ended         2026-12-25 12:58:53 UTC

PROVEN    The kernel killed a process in this container because memory ran out. It was tail, which
          used 63.5 MiB. The limit of the container is 64 MiB.
            docker stats --no-stream
            docker update --memory 1g --memory-swap 1g demo   # your own value, after you know why
```

The same code 137, but another reason:

```text
  signals sent  15, 9  (from the event list)

PROVEN    docker was asked to stop the container. It sent the stop signal, the program was still
          there after the waiting time, and docker used SIGKILL.
```

## Limits

- The container must still exist. One started with `--rm` is gone, and so are its records.
- Docker keeps the last 256 events. On a busy host the record of a stop disappears soon.
- The kernel log is read since the last boot, and normally only root may read it.
- Docker Desktop runs containers in a virtual machine, so the kernel log of a Mac or Windows PC does not help.
- A number alone proves nothing, because a program may end with any code it likes.
- Signal numbers are those of Linux on x86 and ARM.

## Related

- [docker-sock-check](https://github.com/saizul/docker-sock-check): find out why Docker says permission denied
- [port-in-use](https://github.com/saizul/port-in-use): find out who holds a port
- [pg-conn-check](https://github.com/saizul/pg-conn-check): find out why PostgreSQL refuses a connection

## License

MIT, by [Saizul Amin](https://saizul.com/).
