// This file tests the full ingest run and holds the shared test helpers.
package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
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

const testUserAgent = "Test Person test@example.com"

// bulkZip builds a small bulk file from the entries.
func bulkZip(t *testing.T, entries map[string]string) []byte {
	t.Helper()
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	for name, body := range entries {
		w, err := zw.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := io.WriteString(w, body); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}

// bulkServer is a test server that serves a bulk file.
type bulkServer struct {
	*httptest.Server
	requests  atomic.Int32
	userAgent atomic.Value
}

// serveBulk starts a test server that serves the bulk file.
func serveBulk(t *testing.T, body []byte) *bulkServer {
	t.Helper()
	s := &bulkServer{}
	s.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		s.requests.Add(1)
		s.userAgent.Store(r.Header.Get("User-Agent"))
		w.Write(body)
	}))
	t.Cleanup(s.Close)
	return s
}

// smallFixture reads the small company document.
func smallFixture(t *testing.T) string {
	t.Helper()
	b, err := os.ReadFile("testdata/companyfacts_small.json")
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

// testConfig makes a config in a temp dir.
func testConfig(t *testing.T, url, ciksCSV string) config {
	t.Helper()
	dir := t.TempDir()
	ciks := filepath.Join(dir, "sec_data", "ciks.csv")
	if err := os.MkdirAll(filepath.Dir(ciks), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(ciks, []byte(ciksCSV), 0o644); err != nil {
		t.Fatal(err)
	}
	return config{
		URL:        url,
		Zip:        filepath.Join(dir, "sec_data", "companyfacts.zip"),
		CIKs:       ciks,
		Mappings:   "../edgar_column_mappings.json",
		Out:        filepath.Join(dir, "sec_data", "companyfacts_cache.csv"),
		Errors:     filepath.Join(dir, "error.txt"),
		EnvFile:    filepath.Join(dir, ".env"),
		Workers:    4,
		MaxMissing: 1,
	}
}

// readFile reads a file or fails the test.
func readFile(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

// exists reports if the file exists.
func exists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

const twoCompanyCIKs = `cik,ticker,company_name
0000000042,SYN,SYNTHETIC CO
0000000007,NONE,"NO FACTS, INC."
0000000042,SYNB,SYNTHETIC CO CLASS B
0000000043,OTH,OTHER CO
`

const otherCompany = `{"cik":43,"facts":{"us-gaap":{"Assets":{"units":{"USD":[{"val":100,"form":"10-K"},{"val":200.5,"form":"10-K"}]}}}}}`

// TestRunWritesOneCacheRowForEachUniqueCIK checks that duplicate CIKs give one row.
func TestRunWritesOneCacheRowForEachUniqueCIK(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{
		"CIK0000000042.json": smallFixture(t),
		"CIK0000000043.json": otherCompany,
		"CIK0000000099.json": otherCompany,
	}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	var out bytes.Buffer
	if _, err := run(context.Background(), cfg, &out); err != nil {
		t.Fatal(err)
	}

	want := `cik,current_assets_last_10years,net_cash_for_investments_last_10years,assets_last_10years,debt_service_last_10years,sales_last_10years,operating_cash_flow_last_10years,net_cash_for_financing_last_10years,liabilities_last_10years,shares_outstanding
42,,,"[3, 4, 5, 6, 7, 8, 9, 10, 11, 12]","[0.5, -1234.25, 1500, 2, 123456789012345678901, 0.0000001]",,,,,"[7519000000, 7464000000]"
7,,,,,,,,,
43,,,"[100, 200.5]",,,,,,
`
	if got := readFile(t, cfg.Out); got != want {
		t.Errorf("cache file:\n got:\n%s\nwant:\n%s", got, want)
	}
	if exists(cfg.Out+".part") || exists(cfg.Zip+".part") {
		t.Error("a .part file is still present")
	}
	if got := srv.requests.Load(); got != 1 {
		t.Errorf("requests = %d, want 1", got)
	}
	if got := srv.userAgent.Load(); got != testUserAgent {
		t.Errorf("User-Agent header = %q", got)
	}
}

// TestRunWritesSummaryWithCounts checks the counts in the summary file.
func TestRunWritesSummaryWithCounts(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{
		"CIK0000000042.json": smallFixture(t),
		"CIK0000000043.json": otherCompany,
	}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	var out bytes.Buffer
	if _, err := run(context.Background(), cfg, &out); err != nil {
		t.Fatal(err)
	}

	var got map[string]float64
	path := filepath.Join(filepath.Dir(cfg.Out), "ingest_summary.json")
	if err := json.Unmarshal([]byte(readFile(t, path)), &got); err != nil {
		t.Fatal(err)
	}
	if got["unique_ciks"] != 3 || got["missing_ciks"] != 1 || got["failed"] != 0 {
		t.Errorf("summary = %v", got)
	}
	if _, ok := got["seconds"]; !ok || len(got) != 4 {
		t.Errorf("summary keys = %v", got)
	}
	if bytes.Contains(out.Bytes(), []byte(testUserAgent)) {
		t.Error("the output holds the SEC_USER_AGENT value")
	}
	for _, s := range []string{"unique CIKs: 3", "CIKs with no entry in the zip file: 1", "failed: 0"} {
		if !bytes.Contains(out.Bytes(), []byte(s)) {
			t.Errorf("output lacks %q:\n%s", s, out.String())
		}
	}
}

// TestRunSkipsDownloadWhenZipIsFresh checks that a fresh bulk file needs no request.
func TestRunSkipsDownloadWhenZipIsFresh(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	for i := 0; i < 2; i++ {
		if _, err := run(context.Background(), cfg, io.Discard); err != nil {
			t.Fatal(err)
		}
	}
	if got := srv.requests.Load(); got != 1 {
		t.Errorf("requests after 2 runs = %d, want 1", got)
	}
}

// TestRunDownloadsAgainWithRefresh checks that the refresh flag forces a download.
func TestRunDownloadsAgainWithRefresh(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	cfg.Refresh = true
	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	if got := srv.requests.Load(); got != 2 {
		t.Errorf("requests = %d, want 2", got)
	}
}

// TestRunDownloadsAgainWhenZipIsOlderThan24Hours checks that an old bulk file is replaced.
func TestRunDownloadsAgainWhenZipIsOlderThan24Hours(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	old := time.Now().Add(-25 * time.Hour)
	if err := os.Chtimes(cfg.Zip, old, old); err != nil {
		t.Fatal(err)
	}
	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	if got := srv.requests.Load(); got != 2 {
		t.Errorf("requests = %d, want 2", got)
	}
}

// TestRunStopsWithoutUserAgentAndSendsNoRequest checks that no request goes out without a User-Agent.
func TestRunStopsWithoutUserAgentAndSendsNoRequest(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", "")
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)

	_, err := run(context.Background(), cfg, io.Discard)
	if err == nil || !strings.Contains(err.Error(), "SEC_USER_AGENT") {
		t.Fatalf("err = %v, want a message that names SEC_USER_AGENT", err)
	}
	if got := srv.requests.Load(); got != 0 {
		t.Errorf("requests = %d, want 0", got)
	}
}

// TestRunReadsUserAgentFromEnvFile checks that the .env file supplies the User-Agent.
func TestRunReadsUserAgentFromEnvFile(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", "")
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	env := "# settings\nFINNHUB_API_KEY=abc\nSEC_USER_AGENT=\"File Person file@example.com\"\n"
	if err := os.WriteFile(cfg.EnvFile, []byte(env), 0o600); err != nil {
		t.Fatal(err)
	}

	var out bytes.Buffer
	if _, err := run(context.Background(), cfg, &out); err != nil {
		t.Fatal(err)
	}
	if got := srv.userAgent.Load(); got != "File Person file@example.com" {
		t.Errorf("User-Agent header = %q", got)
	}
	if strings.Contains(out.String(), "file@example.com") {
		t.Error("the output holds the SEC_USER_AGENT value")
	}
}

// TestRunPrefersEnvironmentOverEnvFile checks that the environment wins over the .env file.
func TestRunPrefersEnvironmentOverEnvFile(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	if err := os.WriteFile(cfg.EnvFile, []byte("SEC_USER_AGENT=other\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	if got := srv.userAgent.Load(); got != testUserAgent {
		t.Errorf("User-Agent header = %q", got)
	}
}

// TestRunKeepsOldZipWhenDownloadFails checks that a failed download leaves the old bulk file.
func TestRunKeepsOldZipWhenDownloadFails(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "no", http.StatusForbidden)
	}))
	defer srv.Close()
	cfg := testConfig(t, srv.URL, twoCompanyCIKs)
	cfg.Refresh = true
	if err := os.WriteFile(cfg.Zip, []byte("old"), 0o644); err != nil {
		t.Fatal(err)
	}

	_, err := run(context.Background(), cfg, io.Discard)
	if err == nil || !strings.Contains(err.Error(), "403") {
		t.Fatalf("err = %v, want the HTTP status", err)
	}
	if strings.Contains(err.Error(), testUserAgent) {
		t.Error("the error holds the SEC_USER_AGENT value")
	}
	if got := readFile(t, cfg.Zip); got != "old" {
		t.Errorf("zip content = %q, want the old content", got)
	}
	if exists(cfg.Zip+".part") || exists(cfg.Out) {
		t.Error("a .part file or a cache file is present after a failed download")
	}
}

// manyCIKs makes a CIK list and the matching entries. Some entries can be broken.
func manyCIKs(n int, bad ...int) (string, map[string]string) {
	isBad := map[int]bool{}
	for _, b := range bad {
		isBad[b] = true
	}
	csv := "cik,ticker,company_name\n"
	entries := map[string]string{}
	for i := 1; i <= n; i++ {
		csv += fmt.Sprintf("%010d,T%d,CO %d\n", i, i, i)
		body := otherCompany
		if isBad[i] {
			body = `{"facts": {"us-gaap": {"Assets": [1, 2`
		}
		entries[fmt.Sprintf("CIK%010d.json", i)] = body
	}
	return csv, entries
}

// TestRunLogsBadEntryAndContinues checks that one bad entry is logged and the run completes.
func TestRunLogsBadEntryAndContinues(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	ciks, entries := manyCIKs(20, 3)
	srv := serveBulk(t, bulkZip(t, entries))
	cfg := testConfig(t, srv.URL, ciks)
	if err := os.WriteFile(cfg.Errors, []byte("old line\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	sum, err := run(context.Background(), cfg, io.Discard)
	if err != nil {
		t.Fatal(err)
	}
	if sum.Failed != 1 || sum.UniqueCIKs != 20 || sum.MissingCIKs != 0 {
		t.Errorf("summary = %+v", sum)
	}
	lines := strings.Split(strings.TrimSuffix(readFile(t, cfg.Errors), "\n"), "\n")
	if len(lines) != 2 || lines[0] != "old line" || !strings.HasPrefix(lines[1], "error in ingest: 3, ") {
		t.Errorf("error log = %q", lines)
	}
	rows := strings.Split(strings.TrimSuffix(readFile(t, cfg.Out), "\n"), "\n")
	if len(rows) != 21 {
		t.Fatalf("cache file has %d lines, want 21", len(rows))
	}
	if rows[3] != "3,,,,,,,,," {
		t.Errorf("row of the bad CIK = %q", rows[3])
	}
	if rows[4] != `4,,,"[100, 200.5]",,,,,,` {
		t.Errorf("row after the bad CIK = %q", rows[4])
	}
}

// TestRunFailsWhenMoreThanFivePercentOfJobsFail checks that too many failures stop the run.
func TestRunFailsWhenMoreThanFivePercentOfJobsFail(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	ciks, entries := manyCIKs(20, 3, 17)
	srv := serveBulk(t, bulkZip(t, entries))
	cfg := testConfig(t, srv.URL, ciks)

	sum, err := run(context.Background(), cfg, io.Discard)
	if !errors.Is(err, errTooManyFailures) {
		t.Fatalf("err = %v, want errTooManyFailures", err)
	}
	if sum.Failed != 2 {
		t.Errorf("failed = %d, want 2", sum.Failed)
	}
	var onDisk map[string]float64
	path := filepath.Join(filepath.Dir(cfg.Out), "ingest_summary.json")
	if err := json.Unmarshal([]byte(readFile(t, path)), &onDisk); err != nil {
		t.Fatal(err)
	}
	if onDisk["failed"] != 2 {
		t.Errorf("summary file = %v", onDisk)
	}
}

// TestRunWritesNoCacheFileWhenCancelled checks that a cancelled run writes no cache file.
func TestRunWritesNoCacheFileWhenCancelled(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	ciks, entries := manyCIKs(50)
	srv := serveBulk(t, bulkZip(t, entries))
	cfg := testConfig(t, srv.URL, ciks)
	if _, err := run(context.Background(), cfg, io.Discard); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(cfg.Out); err != nil {
		t.Fatal(err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := run(ctx, cfg, io.Discard)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("err = %v, want context.Canceled", err)
	}
	if exists(cfg.Out) || exists(cfg.Out+".part") {
		t.Error("a cancelled run wrote a cache file")
	}
}

// TestRunRejectsCIKListWithoutCIKColumn checks that a CIK list with no CIK column fails.
func TestRunRejectsCIKListWithoutCIKColumn(t *testing.T) {
	t.Setenv("SEC_USER_AGENT", testUserAgent)
	srv := serveBulk(t, bulkZip(t, map[string]string{"CIK0000000043.json": otherCompany}))
	cfg := testConfig(t, srv.URL, "ticker,name\nMSFT,MICROSOFT\n")

	_, err := run(context.Background(), cfg, io.Discard)
	if err == nil || !strings.Contains(err.Error(), "cik") {
		t.Fatalf("err = %v, want a message about the cik column", err)
	}
}
