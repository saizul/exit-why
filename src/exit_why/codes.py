"""What an exit code means by convention. Signal numbers are those of Linux on x86 and ARM."""

from __future__ import annotations

from exit_why.model import LIKELY, POSSIBLE, Finding, Meaning

SIGNALS = {
    1: ("SIGHUP", "the terminal or the parent went away, or a reload was asked for"),
    2: ("SIGINT", "somebody pressed Ctrl+C, or a program sent the same signal"),
    3: ("SIGQUIT", "quit from the keyboard (Ctrl+\\), or a graceful stop for programs such as nginx"),
    4: ("SIGILL", "the processor did not know an instruction, often a binary built for a newer CPU"),
    5: ("SIGTRAP", "a breakpoint or a deliberate crash of the program"),
    6: ("SIGABRT", "the program stopped itself after a failed internal check, usually with a message before it"),
    7: ("SIGBUS", "a memory access failed, for example because /dev/shm or a mapped file was too small"),
    8: ("SIGFPE", "a forbidden calculation, for example an integer division by zero"),
    9: ("SIGKILL", "somebody or something ended the process by force; a program cannot catch this signal"),
    10: ("SIGUSR1", "a signal that the program did not expect"),
    11: ("SIGSEGV", "the program touched memory that is not its own, a bug in native code or a broken library"),
    12: ("SIGUSR2", "a signal that the program did not expect"),
    13: ("SIGPIPE", "the program wrote to a pipe that nobody reads any more, for example in 'cmd | head'"),
    14: ("SIGALRM", "a timer of the program ran out"),
    15: ("SIGTERM", "somebody asked the process to stop; the normal way to end a service"),
    24: ("SIGXCPU", "the CPU time limit was reached"),
    25: ("SIGXFSZ", "the file size limit was reached"),
    31: ("SIGSYS", "a system call was forbidden, usually by a seccomp profile"),
}
SYSEXITS = {
    64: "wrong usage of the command",
    65: "wrong input data",
    66: "cannot open the input",
    67: "unknown user",
    68: "unknown host",
    69: "a service is not available",
    70: "internal software error",
    71: "operating system error",
    72: "a system file is missing",
    73: "cannot create the output file",
    74: "input or output error",
    75: "temporary failure, try again",
    76: "protocol error",
    77: "permission denied",
    78: "configuration error",
}
SYSTEMD = {
    200: "cannot change to WorkingDirectory=",
    203: "cannot run the program in ExecStart= (wrong path, not executable, or a bad first line)",
    209: "cannot set up standard output",
    216: "cannot set the group",
    217: "cannot set the user in User=",
    226: "cannot set up the file system view (namespace) of the unit",
    238: "cannot create StateDirectory=",
}


def meaning(code: int) -> Meaning:
    """Accepts 0-255, and -1 to -64 as Python's subprocess reports signals."""
    number = -code if code < 0 else code - 128
    if 1 <= number <= 64:
        name = SIGNALS.get(number, ("",))[0] or f"signal {number}"
        how = f"128 + {number}" if code > 0 else "a negative number, as Python reports a signal"
        return Meaning(code, f"ended by {name} ({how})", number, name)
    titles = {
        0: "success",
        1: "general error",
        2: "error, in many tools wrong options",
        124: "time limit reached (timeout command)",
        125: "the container tool itself failed",
        126: "command found, but it cannot be run",
        127: "command not found",
        128: "invalid argument to exit, or an error of git",
        255: "error outside the usual range",
    }
    if code in titles:
        return Meaning(code, titles[code])
    if code in SYSEXITS:
        return Meaning(code, SYSEXITS[code] + " (sysexits.h)")
    if code in SYSTEMD:
        return Meaning(code, "systemd: " + SYSTEMD[code])
    return Meaning(code, "a code that the program chose itself")


def by_number(m: Meaning) -> list[Finding]:
    """Findings that need no container. A number alone never proves a reason."""
    c = m.code
    if m.signal:
        return _signal(m)
    if c == 0:
        return [
            Finding(LIKELY, "success", "The program reported success. A service that should keep running ended early.")
        ]
    if c == 125:
        return [
            Finding(
                LIKELY,
                "container-tool",
                "docker run or podman run failed before your program started: an unknown option, a name in use, "
                "a port that is taken, or no access to the daemon. The message is on your screen, not in the container "
                "log.",
                ["docker info   # does the daemon answer?"],
            ),
            Finding(POSSIBLE, "timeout-tool", "The command timeout also uses 125 when timeout itself fails."),
        ]
    if c == 126:
        return [
            Finding(
                LIKELY,
                "not-executable",
                "The file exists, but the system could not run it: no execute permission, a directory, a file system "
                "mounted with noexec, or no permission for this user.",
                ["ls -l FILE", "chmod +x FILE   # in a Dockerfile: COPY --chmod=755"],
            )
        ]
    if c == 127:
        return [
            Finding(
                LIKELY,
                "not-found",
                "The command does not exist in PATH, or not in this image. Check the spelling. A script also counts as "
                "not found when the program in its first line is missing (#!/bin/bash in an image without bash, or a "
                "Windows line ending after it).",
                ["command -v NAME", "head -1 SCRIPT | od -c   # \\r at the end is a Windows line ending"],
            )
        ]
    if c == 124:
        return [Finding(LIKELY, "timeout-tool", "The command timeout ended the program because it took too long.")]
    if c == 255:
        return [
            Finding(POSSIBLE, "ssh", "ssh uses 255 for its own errors, such as a refused connection."),
            Finding(POSSIBLE, "minus-one", "The program ended with -1, which becomes 255."),
        ]
    if c in SYSTEMD:
        return [
            Finding(
                LIKELY,
                "systemd",
                "systemd uses this code if it could not start the program. It applies only to a systemd service.",
                ["systemctl status UNIT", "journalctl -u UNIT -n 50"],
            )
        ]
    return [
        Finding(
            LIKELY,
            "program",
            "The program ended by itself and chose this number. Its own log or documentation has the reason.",
        )
    ]


def _signal(m: Meaning) -> list[Finding]:
    n = m.signal
    if n == 9:
        return [
            Finding(
                LIKELY,
                "oom",
                "The kernel ran out of memory, in a container or on the whole machine, and killed the process.",
                ["sudo dmesg -T | grep -i 'killed process'", "sudo journalctl -k | grep -i 'killed process'"],
            ),
            Finding(
                POSSIBLE,
                "stop-timeout",
                "A stop that took too long. docker stop, Kubernetes and systemd first ask with SIGTERM and use SIGKILL "
                "when the time is over.",
            ),
            Finding(POSSIBLE, "kill", "Somebody ran kill -9 or docker kill."),
        ]
    text = SIGNALS.get(n, ("", "a signal that this tool does not know in detail"))[1]
    out = [Finding(LIKELY, "signal", text[0].upper() + text[1:] + ".")]
    out.append(Finding(POSSIBLE, "program", f"The program ended with {m.code} on its own, without any signal."))
    return out if m.code > 0 else out[:1]
