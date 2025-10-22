#!/bin/sh
# POSIX shell script to extract initramfs images
# Supports compressed and uncompressed cpio archives with early microcode

set -e

die() {
	printf 'Error: %s\n' "$*" >&2
	exit 1
}

usage() {
	cat <<EOF
Usage: $0 [options] <initramfs> [output_dir]

Options:
  -h, --help     Show this help
  -e, --early    Extract only early CPIO image
  -m, --main     Extract only main CPIO image
  -v, --verbose  Verbose output

Default: Extract both early and main images to current directory
EOF
}

# Detect compression type by reading file header
detect_compression() {
	local file="$1" offset="${2:-0}"
	local bytes

	# Read first 6 bytes as hex
	bytes=$(od -An -t x1 -N6 -j "$offset" "$file" | tr -dc '[:alnum:]')

	case "$bytes" in
	'1f8b08'*) echo 'gzip' ;;
	'425a68'*) echo 'bzip2' ;;
	'fd377a'*) echo 'xz' ;;
	'894c5a'*) echo 'lz4' ;;
	'28b52f'*) echo 'zstd' ;;
	'303730373031') echo '' ;; # uncompressed cpio
	*) return 1 ;;
	esac
}

# Decompress based on type
decompress() {
	local file="$1" offset="${2:-0}" compress="$3"

	if [ "$offset" -gt 0 ]; then
		dd if="$file" skip=$((offset / 512)) bs=512 2>/dev/null
	else
		cat "$file"
	fi | case "$compress" in
	'gzip') gzip -cd ;;
	'bzip2') bzip2 -cd ;;
	'xz') xz -cd ;;
	'lz4') lz4 -cd ;;
	'zstd') zstd -cd ;;
	'') cat ;;
	*) die "Unsupported compression: $compress" ;;
	esac
}

# Check if file has early CPIO by looking for microcode files
has_early_cpio() {
	local file="$1"

	# Try to find microcode files in the archive
	if cpio -t <"$file" 2>/dev/null | grep -q '^kernel/.*/microcode/.*\.bin$'; then
		return 0
	fi

	# Also check for early_cpio marker file
	if cpio -t <"$file" 2>/dev/null | grep -q '^early_cpio$'; then
		return 0
	fi

	return 1
}

# Find offset where main CPIO starts (after early CPIO)
find_main_offset() {
	local file="$1"
	find_cpio_offset "$file"
}

# Extract CPIO archive from stdin
extract_cpio() {
	local verbose="$1"
	local cpio_args="-id"
	if [ "$verbose" = "1" ]; then
		cpio_args="${cpio_args}v"
	fi
	cpio "$cpio_args"
}

# Main extraction function
extract_initramfs() {
	local file="$1" output_dir="$2" extract_early="$3" extract_main="$4" verbose="$5"
	local main_offset=0 compression early_data main_data

	[ -f "$file" ] || die "File not found: $file"
	[ -r "$file" ] || die "Cannot read file: $file"

	# Create output directory
	mkdir -p "$output_dir"
	cd "$output_dir"

	# Check for early CPIO
	if has_early_cpio "$file"; then
		main_offset=$(find_main_offset "$file")
		[ "$verbose" = "1" ] && printf 'Found early CPIO, main starts at offset %d\n' "$main_offset" >&2
	else
		[ "$verbose" = "1" ] && printf 'No early CPIO found\n' >&2
	fi

	# Extract early CPIO if present and requested
	if [ "$extract_early" = "1" ] && [ "$main_offset" -gt 0 ]; then
		[ "$verbose" = "1" ] && printf 'Extracting early CPIO...\n' >&2
		dd if="$file" bs=1 count="$main_offset" | extract_cpio "$verbose"
	fi

	# Extract main CPIO if requested
	if [ "$extract_main" = "1" ]; then
		compression=$(detect_compression "$file" "$main_offset") || die "Cannot detect compression type"
		[ "$verbose" = "1" ] && printf 'Extracting main CPIO (compression: %s)...\n' "${compression:-none}" >&2
		decompress "$file" "$main_offset" "$compression" | extract_cpio "$main_data" "$output_dir" "$verbose"
	fi
}

# Parse command line options
extract_early=1
extract_main=1
verbose=0
output_dir="."

while [ $# -gt 0 ]; do
	case "$1" in
	-h | --help)
		usage
		exit 0
		;;
	-e | --early)
		extract_early=1
		extract_main=0
		;;
	-m | --main)
		extract_early=0
		extract_main=1
		;;
	-v | --verbose)
		verbose=1
		;;
	-*)
		die "Unknown option: $1"
		;;
	*)
		if [ -z "$input_file" ]; then
			input_file="$1"
		else
			output_dir="$1"
		fi
		;;
	esac
	shift
done

[ -n "$input_file" ] || die "No input file specified (use -h for help)"

extract_initramfs "$input_file" "$output_dir" "$extract_early" "$extract_main" "$verbose"
