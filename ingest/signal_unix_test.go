//go:build unix

// This file tests the stop signal on Unix.
package main

import (
	"context"
	"os"
	"syscall"
	"testing"
	"time"
)

// TestSignalContextCancelsOnSIGTERM checks that SIGTERM cancels the context.
func TestSignalContextCancelsOnSIGTERM(t *testing.T) {
	ctx, stop := signalContext(context.Background())
	defer stop()
	if err := syscall.Kill(os.Getpid(), syscall.SIGTERM); err != nil {
		t.Fatal(err)
	}
	select {
	case <-ctx.Done():
	case <-time.After(5 * time.Second):
		t.Fatal("SIGTERM did not cancel the context")
	}
}
