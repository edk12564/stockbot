// This file tests the safety limits of the download and of the cache write.
package main

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// blockingServer starts a test server that holds the response open.
func blockingServer(t *testing.T, before func(w http.ResponseWriter)) *httptest.Server {
	t.Helper()
	release := make(chan struct{})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if before != nil {
			before(w)
		}
		select {
		case <-release:
		case <-r.Context().Done():
		}
	}))
	t.Cleanup(srv.Close)
	t.Cleanup(func() { close(release) })
	return srv
}

// runWithLimit calls run and fails the test if run takes too long.
func runWithLimit(t *testing.T, ctx context.Context, cfg config) error {
	t.Helper()
	done := make(chan error, 1)
	go func() {
		_, err := run(ctx, cfg, io.Discard)
		done <- err
	}()
	select {
	case err := <-done:
		return err
	case <-time.After(10 * time.Second):
		t.Fatal("run did not return in 10 seconds")
		return nil
	}
}

// writeOldCache puts an old cache file on disk.
func writeOldCache(t *testing.T, cfg config) {
	t.Helper()
	if err := os.WriteFile(cfg.Out, []byte("old cache\n"), 0o644); err != nil {
		t.Fatal(err)
	}
}

// TestRunKeepsOldCacheWhenNoZipEntryMatchesACIK checks that a bulk file with no matching data keeps the old cache.
func TestRunKeepsOldCacheWhenNoZipEntryMatchesACIK(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"companyfacts/CIK0000000042.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.MaxMissing = 0.5
	writeOldCache(t, cfg)

	sum, err := run(context.Background(), cfg, io.Discard)
	if !errors.Is(err, errTooManyMissing) {
		t.Fatalf("err = %v, want errTooManyMissing", err)
	}
	if sum.MissingCIKs != 3 {
		t.Errorf("missing = %d, want 3", sum.MissingCIKs)
	}
	if got := readFile(t, cfg.Out); got != "old cache\n" {
		t.Errorf("cache file = %q, want the old cache", got)
	}
	if exists(cfg.Out + ".part") {
		t.Error("a .part file is still present")
	}
}

// TestRunPermitsHalfOfTheCIKsWithNoZipEntry checks that the run passes at the limit for missing CIKs.
func TestRunPermitsHalfOfTheCIKsWithNoZipEntry(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, "cik\n43\n7\n")
	cfg.MaxMissing = 0.5

	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	if !exists(cfg.Out) {
		t.Error("no cache file")
	}
}

// TestDownloadStopsWhenNoResponseHeadersArrive checks that a silent server does not hang the download.
func TestDownloadStopsWhenNoResponseHeadersArrive(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := blockingServer(t, nil)
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.HeaderTimeout = 50 * time.Millisecond

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	err := runWithLimit(t, ctx, cfg)
	if err == nil || ctx.Err() != nil {
		t.Fatalf("err = %v, want a timeout before the 3 s limit of the test", err)
	}
	if exists(cfg.Zip) || exists(cfg.Zip+".part") {
		t.Error("a zip file or a .part file is present")
	}
}

// TestDownloadStopsWhenTheBodyStalls checks that a stalled download stops.
func TestDownloadStopsWhenTheBodyStalls(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := blockingServer(t, func(w http.ResponseWriter) {
		w.Write(make([]byte, 1024))
		w.(http.Flusher).Flush()
	})
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.StallTimeout = 50 * time.Millisecond

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	err := runWithLimit(t, ctx, cfg)
	if !errors.Is(err, errStalled) {
		t.Fatalf("err = %v, want errStalled", err)
	}
	if exists(cfg.Zip) || exists(cfg.Zip+".part") {
		t.Error("a zip file or a .part file is present")
	}
}

// TestDownloadPermitsSlowBodyThatKeepsMoving checks that a slow but active download completes.
func TestDownloadPermitsSlowBodyThatKeepsMoving(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	body := bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		const parts = 6
		for i := 0; i < parts; i++ {
			w.Write(body[i*len(body)/parts : (i+1)*len(body)/parts])
			w.(http.Flusher).Flush()
			time.Sleep(100 * time.Millisecond)
		}
	}))
	defer srv.Close()
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.StallTimeout = 400 * time.Millisecond

	if err := runWithLimit(t, context.Background(), cfg); err != nil {
		t.Fatal(err)
	}
}

// TestRunKeepsOldCacheWhenMoreThanFivePercentOfJobsFail checks that too many failures keep the old cache.
func TestRunKeepsOldCacheWhenMoreThanFivePercentOfJobsFail(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	ciks, entries := manyCIKs(20, 3, 17)
	srv := serveBulk(t, bulkZip(t, entries))
	cfg := testConfig(t, srv.URL, ciks)
	writeOldCache(t, cfg)

	_, err := run(context.Background(), cfg, io.Discard)
	if !errors.Is(err, errTooManyFailures) {
		t.Fatalf("err = %v, want errTooManyFailures", err)
	}
	if got := readFile(t, cfg.Out); got != "old cache\n" {
		t.Errorf("cache file starts with %.40q, want the old cache", got)
	}
	if got := strings.Count(readFile(t, cfg.Errors), "error in ingest: "); got != 2 {
		t.Errorf("error lines = %d, want 2", got)
	}
}

// TestDownloadRejectsBodyThatIsNotAZip checks that a response that is not a zip file fails.
func TestDownloadRejectsBodyThatIsNotAZip(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, []byte("<html>Your request rate is too high</html>"))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	for i := 0; i < 2; i++ {
		_, err := run(context.Background(), cfg, io.Discard)
		if err == nil || !strings.Contains(err.Error(), "download") {
			t.Fatalf("run %d: err = %v, want a download error", i+1, err)
		}
		if exists(cfg.Zip) || exists(cfg.Zip+".part") {
			t.Fatalf("run %d: a zip file or a .part file is present", i+1)
		}
	}
	if got := srv.requests.Load(); got != 2 {
		t.Errorf("requests = %d, want 2: a bad body must not stop the next download", got)
	}
}

// TestDownloadKeepsOldZipWhenBodyIsNotAZip checks that a bad response leaves the old bulk file.
func TestDownloadKeepsOldZipWhenBodyIsNotAZip(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, []byte("not a zip"))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.Refresh = true
	old := bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany})
	if err := os.WriteFile(cfg.Zip, old, 0o644); err != nil {
		t.Fatal(err)
	}

	if _, err := run(context.Background(), cfg, io.Discard); err == nil {
		t.Fatal("err = nil, want a download error")
	}
	if got := readFile(t, cfg.Zip); got != string(old) {
		t.Error("the old zip file changed")
	}
}

// TestRunNeedsNoUserAgentWhenZipIsFresh checks that a fresh bulk file needs no User-Agent.
func TestRunNeedsNoUserAgentWhenZipIsFresh(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", "")
	var requests atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
	}))
	defer srv.Close()
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	fresh := bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany})
	if err := os.WriteFile(cfg.Zip, fresh, 0o644); err != nil {
		t.Fatal(err)
	}

	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatalf("err = %v, want nil: no request is necessary", err)
	}
	if got := requests.Load(); got != 0 {
		t.Errorf("requests = %d, want 0", got)
	}
}

// TestReadEnvFileMatchesPythonDotenv checks that .env values match the values that python-dotenv gives.
func TestReadEnvFileMatchesPythonDotenv(t *testing.T) {
	tests := []struct{ line, want string }{
		{`SEC_USER_AGENT="Name a@b.c" # contact`, `Name a@b.c`},
		{`SEC_USER_AGENT='Name a@b.c' # contact`, `Name a@b.c`},
		{`SEC_USER_AGENT="Name a@b.c"#contact`, `Name a@b.c`},
		{`SEC_USER_AGENT="Name a@b.c"`, `Name a@b.c`},
		{`SEC_USER_AGENT="Name #1 a@b.c" # contact`, `Name #1 a@b.c`},
		{`SEC_USER_AGENT="Name \"N\" a@b.c" # contact`, `Name "N" a@b.c`},
		{`SEC_USER_AGENT='it\'s a@b.c' # contact`, `it's a@b.c`},
		{`SEC_USER_AGENT=Name a@b.c # contact`, `Name a@b.c`},
		{"SEC_USER_AGENT=Name a@b.c\t# contact", `Name a@b.c`},
		{`SEC_USER_AGENT=Name#1 a@b.c`, `Name#1 a@b.c`},
		{`export SEC_USER_AGENT = "Name a@b.c"   # contact`, `Name a@b.c`},
	}
	for _, tt := range tests {
		path := filepath.Join(t.TempDir(), ".env")
		if err := os.WriteFile(path, []byte(tt.line+"\n"), 0o600); err != nil {
			t.Fatal(err)
		}
		got, err := readEnvFile(path, userAgentVar)
		if err != nil {
			t.Fatal(err)
		}
		if got != tt.want {
			t.Errorf("%s\n got %q\nwant %q", tt.line, got, tt.want)
		}
	}
}

// TestCancelDuringDownloadRemovesPartFile checks that a cancelled download leaves no partial file.
func TestCancelDuringDownloadRemovesPartFile(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	started := make(chan struct{})
	srv := blockingServer(t, func(w http.ResponseWriter) {
		w.Write(make([]byte, 1024))
		w.(http.Flusher).Flush()
		close(started)
	})
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go func() {
		<-started
		for i := 0; i < 200 && !exists(cfg.Zip+".part"); i++ {
			time.Sleep(5 * time.Millisecond)
		}
		cancel()
	}()
	err := runWithLimit(t, ctx, cfg)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("err = %v, want context.Canceled", err)
	}
	if exists(cfg.Zip) || exists(cfg.Zip+".part") {
		t.Error("a zip file or a .part file is present after the cancel")
	}
}
