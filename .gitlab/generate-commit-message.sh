#!/bin/bash

find_pkg_files() {
    local filter_arg="${1:-}"
    local arch_folder="${2:-}"
    shift 2

    local args=()
    if [[ -n "$arch_folder" ]]; then
        args+=(--relative="$arch_folder")
    fi
    args+=("$@")
    git diff --cached --name-only --diff-filter="$filter_arg" "${args[@]}" | grep '\.pkg\.tar\.'
}
get_pkg_attr() {
    local attr="$1"
    local dir="$2"
    grep "$attr = " "$dir"/.PKGINFO | cut -d " " -f 3
}

list_architecture_changes() {
    local arch="$1"
    local -A packages=()
    local -A packages_new=()
    local -A packages_upgraded=()
    local -A packages_deleted=()
    local changed=0
    local ind="   "
    # work on deleted packages first, then new ones
    for file in $(find_pkg_files D "$arch"); do
        repo="$(dirname "$file")"
        dir=$(mktemp -d)
        git show "HEAD:./$file" | bsdtar -C "$dir" -x .PKGINFO
        pkgname="$(get_pkg_attr pkgname "$dir")"
        pkgver="$(get_pkg_attr pkgver "$dir")"
        identifier="$repo/$pkgname"
        packages_deleted["$identifier"]="$pkgver"
        rm -r "$dir"
        changed=1
    done

    for file in $(find_pkg_files AR "$arch"); do
        repo="$(dirname "$file")"
        dir=$(mktemp -d)
        bsdtar -xf "$file" -C "$dir" .PKGINFO
        pkgname="$(get_pkg_attr pkgname "$dir")"
        pkgver="$(get_pkg_attr pkgver "$dir")"
        identifier="$repo/$pkgname"
        packages["$identifier"]="$pkgver"
        if [[ -n "${packages_deleted["$identifier"]}" ]]; then
            # pkg had an older version deleted -> it was upgraded
            packages_upgraded["$identifier"]="${packages_deleted["$identifier"]} -> ${pkgver}"
            # drop pkg from deleted
            unset packages_deleted["$identifier"]
        else
            packages_new["$identifier"]="$pkgver"
        fi
        rm -r "$dir"
        changed=1
    done

    if (( changed )); then
        echo -e "\n\nArchitecture: ${arch}"
    fi
    if (( ${#packages_new[@]} )); then
        echo "${ind}Added:"
        for pkg in "${!packages_new[@]}"; do
            echo "${ind}- new pkg $pkg: ${packages_new[$pkg]}"
        done
        echo  # empty line to mark paragraph for git
    fi
    if (( ${#packages_deleted[@]} )); then
        echo "${ind}Removed:"
        for pkg in "${!packages_deleted[@]}"; do
            echo "${ind}- dropped pkg $pkg: ${packages_deleted[$pkg]}"
        done
        echo  # empty line as separator
    fi
    if (( ${#packages_upgraded[@]} )); then
        echo "${ind}Updated:"
        for pkg in "${!packages_upgraded[@]}"; do
            echo "${ind}- updated pkg $pkg: ${packages_upgraded[$pkg]}"
        done
        echo  # empty line as separator
    fi
}


_main() {
    if [[ -z "${1:-}" ]]; then
        echo "
        USAGE: $0 ARCHITECTURE_FOLDER [ARCHITECTURE_FOLDER..]
" >&2
        return 1
    fi

    pkgbuilds_dir="$(dirname "${BASH_SOURCE[0]}")"
    commithash="$(cd "$pkgbuilds_dir" && git rev-parse HEAD)"
    committag="$(cd "$pkgbuilds_dir" && ( git describe --tags --abbrev=4 HEAD || (echo "(couldn't retrieve git tag)" | tee /dev/stderr) ) )"

    echo -e "Build for pkgbuilds.git commit $commithash, $committag"
    for arch_folder in "$@"; do
        # assert folder exists
        [[ -e "$arch_folder" ]]
        arch="$(basename "$arch_folder")"
        (cd "$arch_folder" && list_architecture_changes "$arch")
    done
}

# don't execute main if imported via source
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    (set -e && _main "$@")
fi

