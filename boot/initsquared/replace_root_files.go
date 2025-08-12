package main

import (
	"fmt"
	"os"
	"path/filepath"
	"syscall"
)

/*
#include <sys/mount.h>
#include <errno.h>
*/
import "C"

// isMountPoint checks if a directory is a mount point
func isMountPoint(path string) (bool, error) {
	var stat1, stat2 syscall.Stat_t

	// Get stat of the directory
	err := syscall.Stat(path, &stat1)
	if err != nil {
		return false, fmt.Errorf("failed to stat %s: %v", path, err)
	}

	// Get stat of parent directory
	parent := filepath.Dir(path)
	err = syscall.Stat(parent, &stat2)
	if err != nil {
		return false, fmt.Errorf("failed to stat parent %s: %v", parent, err)
	}

	// If device IDs are different, it's a mount point
	return stat1.Dev != stat2.Dev, nil
}

// moveContents moves all top-level contents from src to dst, skipping mount points and specified directories
func moveContents(src, dst string, skipDirs []string, allowExisting bool) error {
	// Open source directory
	srcDir, err := os.Open(src)
	if err != nil {
		return fmt.Errorf("failed to open source directory %s: %v", src, err)
	}
	defer srcDir.Close()

	// Read directory entries
	entries, err := srcDir.Readdir(-1)
	if err != nil {
		return fmt.Errorf("failed to read directory %s: %v", src, err)
	}

	// Process each entry
	for _, entry := range entries {
		srcPath := filepath.Join(src, entry.Name())
		dstPath := filepath.Join(dst, entry.Name())

		// Skip specified directories (like new root and temp dir)
		shouldSkip := false
		for _, skipDir := range skipDirs {
			// Clean and resolve paths for comparison
			cleanSrcPath, _ := filepath.Abs(srcPath)
			cleanDstPath, _ := filepath.Abs(dstPath)
			cleanSkipDir, _ := filepath.Abs(skipDir)
			if (cleanSrcPath == cleanSkipDir) || (cleanDstPath == cleanSkipDir) {
				fmt.Printf("Skipping specified directory: %s\n", srcPath)
				shouldSkip = true
				break
			}
		}
		if shouldSkip {
			continue
		}

		if _, err := os.Stat(dstPath); err == nil {
			if allowExisting {
				fmt.Printf("Skipping existing target: %s\n", dstPath)
				continue
			} else {
				return fmt.Errorf("failed to move %s to %s: destination already exists", srcPath, dstPath)
			}
		}
		// Skip mount points for directories
		if entry.IsDir() {
			isMount, err := isMountPoint(srcPath)
			if err != nil {
				fmt.Fprintf(os.Stderr, "Warning: failed to check mount point status for %s: %v\n", srcPath, err)
				continue
			}
			if isMount {
				fmt.Printf("Skipping mount point: %s\n", srcPath)
				continue
			}
		}

		// Move the entry
		fmt.Printf("Moving: %s -> %s\n", srcPath, dstPath)
		err = os.Rename(srcPath, dstPath)
		if err != nil {
			return fmt.Errorf("failed to move %s to %s: %v", srcPath, dstPath, err)
		}
	}

	return nil
}

// ensureDirectory creates a directory if it doesn't exist
func ensureDirectory(path string) error {
	if _, err := os.Stat(path); os.IsNotExist(err) {
		err = os.MkdirAll(path, 0755)
		if err != nil {
			return fmt.Errorf("failed to create directory %s: %v", path, err)
		}
		fmt.Printf("Created directory: %s\n", path)
	}
	return nil
}

// switchRoot performs the root directory switch operation
func switchRoot(existingRoot, newRoot, tempDir string) error {
	// Validate paths
	if existingRoot == "" || newRoot == "" {
		return fmt.Errorf("existing root and new root paths are required")
	}

	// Default temp directory if not specified
	if tempDir == "" {
		tempDir = filepath.Join(existingRoot, "old_root")
	}

	fmt.Printf("Starting root switch operation:\n")
	fmt.Printf("  Existing root: %s\n", existingRoot)
	fmt.Printf("  New root: %s\n", newRoot)
	fmt.Printf("  Temp directory: %s\n", tempDir)

	// Ensure temp directory exists
	err := ensureDirectory(tempDir)
	if err != nil {
		return err
	}

	// Step 1: Move contents of existing root to temp directory
	// Skip the new root and temp directory when moving from existing root
	skipDirs := []string{newRoot, tempDir, "/tmp"}
	fmt.Printf("\nStep 1: Moving existing root contents to temp directory...\n")
	err = moveContents(existingRoot, tempDir, skipDirs, false)
	if err != nil {
		return fmt.Errorf("failed to move existing root contents: %v", err)
	}

	// Step 2: Move contents of new root to existing root
	fmt.Printf("\nStep 2: Moving new root contents to existing root...\n")
	err = moveContents(newRoot, existingRoot, []string{}, true)
	if err != nil {
		return fmt.Errorf("failed to move new root contents: %v", err)
	}

	fmt.Printf("\nRoot switch completed successfully!\n")
	return nil
}

func main() {
	if len(os.Args) < 3 {
		fmt.Fprintf(os.Stderr, "Usage: %s <existing_root> <new_root> [temp_dir]\n", os.Args[0])
		fmt.Fprintf(os.Stderr, "\n")
		fmt.Fprintf(os.Stderr, "Arguments:\n")
		fmt.Fprintf(os.Stderr, "  existing_root  Path to the current root directory\n")
		fmt.Fprintf(os.Stderr, "  new_root       Path to the new root directory\n")
		fmt.Fprintf(os.Stderr, "  temp_dir       Optional path for temporary storage (default: existing_root/old_root)\n")
		fmt.Fprintf(os.Stderr, "\n")
		fmt.Fprintf(os.Stderr, "Description:\n")
		fmt.Fprintf(os.Stderr, "  Moves all contents of existing_root to temp_dir (skipping mount points),\n")
		fmt.Fprintf(os.Stderr, "  then moves all contents of new_root to existing_root.\n")
		os.Exit(1)
	}

	existingRoot := os.Args[1]
	newRoot := os.Args[2]
	var tempDir string
	if len(os.Args) > 3 {
		tempDir = os.Args[3]
	}

	err := switchRoot(existingRoot, newRoot, tempDir)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error: %v\n", err)
		os.Exit(1)
	}
}

// Export functions for use as a static library
//
//export SwitchRoot
func SwitchRoot(existingRoot, newRoot, tempDir *C.char) C.int {
	goExistingRoot := C.GoString(existingRoot)
	goNewRoot := C.GoString(newRoot)
	goTempDir := ""
	if tempDir != nil {
		goTempDir = C.GoString(tempDir)
	}

	err := switchRoot(goExistingRoot, goNewRoot, goTempDir)
	if err != nil {
		fmt.Fprintf(os.Stderr, "SwitchRoot error: %v\n", err)
		return -1
	}
	return 0
}

//export IsMountPoint
func IsMountPoint(path *C.char) C.int {
	goPath := C.GoString(path)
	isMount, err := isMountPoint(goPath)
	if err != nil {
		fmt.Fprintf(os.Stderr, "IsMountPoint error: %v\n", err)
		return -1
	}
	if isMount {
		return 1
	}
	return 0
}
