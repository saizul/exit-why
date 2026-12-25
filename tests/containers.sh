#!/usr/bin/env bash
# Ends small throw-away containers in known ways and compares the explanation.
# usage: bash tests/containers.sh        (needs Docker; removes only the containers it created)
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
image=alpine:3.22
prefix=exit-why-test-$$
failed=0
trap 'docker rm -f $(docker ps -aq --filter "name=$prefix") >/dev/null 2>&1 || true' EXIT

# With sudo the kernel log is readable. Docker alone misses some very fast OOM kills.
admin=()
if sudo -n true 2>/dev/null; then admin=(sudo -n env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1); fi
why() { ${admin[@]+"${admin[@]}"} python3 -m exit_why --json "$@"; }

check() { # name, expected "code kind:level ..."
  local got
  got=$(why "$prefix-$1" | python3 -c '
import json, sys
r = json.load(sys.stdin)
print(r["code"], *[f["kind"] + ":" + f["level"] for f in r["findings"]])')
  if [ "$got" = "$2" ]; then echo "ok    $1: $2"; else echo "FAIL  $1: expected '$2', got '$got'"; failed=1; fi
}

start() { # name, docker options and command...
  local name=$prefix-$1
  shift
  docker run --name "$name" "$@" >/dev/null 2>&1 || true
}

docker pull -q "$image"
small=(--memory 24m --memory-swap 24m)

for i in 1 2 3 4; do
  start "oom$i" "${small[@]}" "$image" tail /dev/zero
  sleep 1
  check "oom$i" "137 oom:proven"
  echo "      Docker says OOMKilled=$(docker inspect -f '{{.State.OOMKilled}}' "$prefix-oom$i")"
done

start child "${small[@]}" "$image" sh -c 'tail /dev/zero; exit 1'
check child "1 oom:proven oom-child:likely"

start shell "${small[@]}" "$image" sh -c 'tail /dev/zero; exit $?'
check shell "137 oom:proven"

start killed -d "$image" sleep 60
docker kill "$prefix-killed" >/dev/null
check killed "137 kill:proven"

start slow -d "$image" sleep 60
docker stop -t 1 "$prefix-slow" >/dev/null
check slow "137 stop-timeout:proven"

start polite -d --init "$image" sleep 60
docker stop -t 5 "$prefix-polite" >/dev/null
check polite "143 stopped:proven"

start self "$image" sh -c 'exit 137'
check self "137 no-oom-record:proven kill:likely program:possible"

got=$(why --no-kernel "$prefix-self" | grep -c '"kind": "oom"' || true)
if [ "$got" = 1 ]; then echo "ok    self without the kernel log"; else echo "FAIL  self without the kernel log"; failed=1; fi

start missing "$image" no-such-command
check missing "127 engine-error:proven not-found:likely"

start noexec "$image" /etc/passwd
check noexec "126 engine-error:proven not-executable:likely"

start fine "$image" true
check fine "0 success:likely"

start crash "$image" sh -c 'exit 3'
check crash "3 program:likely"

start running -d "$image" sleep 60
check running "None running:proven"

start alive -d "${small[@]}" "$image" sh -c 'tail /dev/zero; sleep 60'
sleep 3
check alive "None oom:proven running:proven"

docker create --name "$prefix-created" "$image" true >/dev/null
check created "None not-started:proven"

start loop -d --restart on-failure:2 "$image" sh -c 'exit 4'
sleep 4
check loop "4 program:likely"

if why "$prefix-nobody" 2>/dev/null; then echo "FAIL  unknown container accepted"; failed=1; else echo "ok    unknown container"; fi
exit $failed
