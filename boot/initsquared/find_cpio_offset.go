package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
)

const trailerPattern = "TRAILER!!!"

func findTrailerOffset(file *os.File) (int64, error) {
	const bufferSize = 65536
	buffer := make([]byte, bufferSize)
	trailer := []byte(trailerPattern)
	var offset int64 = 0
	overlap := len(trailer) - 1

	// Reset to beginning
	file.Seek(0, io.SeekStart)

	for {
		n, err := file.Read(buffer[overlap:])
		if err != nil && err != io.EOF {
			return -1, err
		}
		if n == 0 {
			break
		}

		// Search in the buffer
		searchLen := n + overlap
		if pos := bytes.Index(buffer[:searchLen], trailer); pos != -1 {
			return offset + int64(pos) - int64(overlap), nil
		}

		if n == bufferSize-overlap {
			// Move last overlap bytes to beginning
			copy(buffer, buffer[bufferSize-overlap:])
			offset += int64(bufferSize - overlap)
		} else {
			break
		}
	}

	return -1, nil // Not found
}

func align512(offset int64) int64 {
	return ((offset + 511) / 512) * 512
}

func skipNullPadding(file *os.File, offset int64) (int64, error) {
	buffer := make([]byte, 1)

	for {
		if _, err := file.Seek(offset, io.SeekStart); err != nil {
			return -1, err
		}
		if n, err := file.Read(buffer); err != nil || n == 0 {
			return -1, fmt.Errorf("unexpected end of file")
		}

		if buffer[0] != 0 {
			return offset, nil
		}

		offset += 512 // Skip in 512-byte chunks
	}
}

func main() {
	if len(os.Args) < 2 || len(os.Args) > 3 {
		fmt.Fprintf(os.Stderr, "Usage: %s <initramfs_file> [-d]\n", os.Args[0])
		fmt.Fprintf(os.Stderr, "Outputs the byte offset where main CPIO starts (after early CPIO)\n")
		fmt.Fprintf(os.Stderr, "Use -d for debug output\n")
		os.Exit(1)
	}

	debug := len(os.Args) == 3 && os.Args[2] == "-d"
	filename := os.Args[1]

	file, err := os.Open(filename)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error opening file: %v\n", err)
		os.Exit(1)
	}
	defer file.Close()

	// Get file size
	stat, err := file.Stat()
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error getting file stats: %v\n", err)
		os.Exit(1)
	}

	if debug {
		fmt.Fprintf(os.Stderr, "File size: %d bytes\n", stat.Size())
	}

	trailerOffset, err := findTrailerOffset(file)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error searching for trailer: %v\n", err)
		os.Exit(1)
	}

	if trailerOffset < 0 {
		if debug {
			fmt.Fprintf(os.Stderr, "No TRAILER!!! found - no early CPIO\n")
		}
		fmt.Println("0")
		return
	}

	if debug {
		fmt.Fprintf(os.Stderr, "TRAILER!!! found at offset: %d\n", trailerOffset)
	}

	// Calculate main CPIO offset
	mainOffset := trailerOffset + int64(len(trailerPattern))
	if debug {
		fmt.Fprintf(os.Stderr, "After TRAILER!!!: %d\n", mainOffset)
	}

	mainOffset = align512(mainOffset)
	if debug {
		fmt.Fprintf(os.Stderr, "After 512-byte alignment: %d\n", mainOffset)
	}

	mainOffset, err = skipNullPadding(file, mainOffset)
	if err != nil {
		if debug {
			fmt.Fprintf(os.Stderr, "Error finding main CPIO start: %v\n", err)
		}
		os.Exit(1)
	}

	if debug {
		fmt.Fprintf(os.Stderr, "Main CPIO starts at: %d\n", mainOffset)
	}

	fmt.Println(mainOffset)
}
