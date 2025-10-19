#!/bin/bash

source "$(readlink -f "$(dirname "${BASH_SOURCE[0]}")")/common.sh"

modified="false"

for f in $(git ls-files --modified); do
    # repos.yml might be modified, e.g. to enable HTTP mirrors for caching
    [[ "$(basename $f)" !=  "repos.yml" ]] || continue

    modified=true
    echoerr "\nNag: file $f has been modified by the CI:" >&2
    git --no-pager diff --color=auto -- "$f"
done
[ "$modified" == "false" ]
