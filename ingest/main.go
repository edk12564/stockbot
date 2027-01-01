// Command ingest reads the SEC bulk file companyfacts.zip and writes the cache
// file that src/get_fundamentals.py reads.
package main

import (
	"archive/zip"
	"context"
	"encoding/csv"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
)

const (
	defaultURL  = "https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip"
	maxZipAge   = 24 * time.Hour
	summaryName = "ingest_summary.json"

	defaultHeaderTimeout = 60 * time.Second
	defaultStallTimeout  = 60 * time.Second
)

var errTooManyFailures = errors.New("more than 5% of the jobs failed")

// config holds the settings of one ingest run.
type config struct {
	URL      string
	Zip      string
	CIKs     string
	Mappings string
	Out      string
	Errors   string
	EnvFile  string
	Workers  int
	Refresh  bool

	MaxMissing    float64
	HeaderTimeout time.Duration
	StallTimeout  time.Duration
}

// summary holds the counts that the run reports.
type summary struct {
	UniqueCIKs  int     `json:"unique_ciks"`
	MissingCIKs int     `json:"missing_ciks"`
	Failed      int     `json:"failed"`
	Seconds     float64 `json:"seconds"`
}

// job is one CIK to parse.
type job struct {
	pos  int
	cik  string
	file *zip.File
}

// result is the cache row of one CIK.
type result struct {
	pos     int
	cells   []string
	missing bool
}

// jobError is the failure of one CIK.
type jobError struct {
	cik string
	err error
}

// main reads the flags and starts the ingest.
func main() {
	cfg := config{}
	flag.StringVar(&cfg.URL, "url", defaultURL, "URL of the bulk file")
	flag.StringVar(&cfg.Zip, "zip", "sec_data/companyfacts.zip", "path of the bulk file")
	flag.StringVar(&cfg.CIKs, "ciks", "sec_data/ciks.csv", "path of the CIK list")
	flag.StringVar(&cfg.Mappings, "mappings", "edgar_column_mappings.json", "path of the column mappings")
	flag.StringVar(&cfg.Out, "out", "sec_data/companyfacts_cache.csv", "path of the cache file")
	flag.StringVar(&cfg.Errors, "errors", "error.txt", "path of the error log")
	flag.StringVar(&cfg.EnvFile, "env", ".env", "path of the .env file")
	flag.IntVar(&cfg.Workers, "workers", runtime.NumCPU(), "count of parse workers")
	flag.BoolVar(&cfg.Refresh, "refresh", false, "download the bulk file again")
	flag.Float64Var(&cfg.MaxMissing, "max-missing", 0.5, "largest permitted share of CIKs with no entry in the zip file")
	flag.Parse()

	ctx, stop := signalContext(context.Background())
	defer stop()

	if _, err := run(ctx, cfg, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "ingest:", err)
		os.Exit(1)
	}
}

// signalContext gives a context that a stop signal cancels.
func signalContext(parent context.Context) (context.Context, context.CancelFunc) {
	return signal.NotifyContext(parent, os.Interrupt, syscall.SIGTERM)
}

var (
	errTooManyMissing = errors.New("too many CIKs have no entry in the zip file")
	errStalled        = errors.New("the download got no bytes for too long")
)

// run does the full ingest and writes the cache file and the summary file.
// It keeps the old cache file when too many CIKs fail or have no data.
func run(ctx context.Context, cfg config, stdout io.Writer) (summary, error) {
	start := time.Now()
	if cfg.Workers < 1 {
		cfg.Workers = 1
	}

	if err := download(ctx, cfg, stdout); err != nil {
		return summary{}, err
	}
	cols, err := readMappings(cfg.Mappings)
	if err != nil {
		return summary{}, err
	}
	ciks, err := readUniqueCIKs(cfg.CIKs)
	if err != nil {
		return summary{}, err
	}
	zr, err := zip.OpenReader(cfg.Zip)
	if err != nil {
		return summary{}, fmt.Errorf("open %s: %w", cfg.Zip, err)
	}
	defer zr.Close()
	entries := make(map[string]*zip.File, len(zr.File))
	for _, f := range zr.File {
		entries[f.Name] = f
	}

	jobs := make(chan job)
	results := make(chan result)
	errs := make(chan jobError)

	go func() {
		defer close(jobs)
		for pos, cik := range ciks {
			select {
			case jobs <- job{pos: pos, cik: cik, file: entries[entryName(cik)]}:
			case <-ctx.Done():
				return
			}
		}
	}()

	var workers sync.WaitGroup
	for i := 0; i < cfg.Workers; i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			for j := range jobs {
				if ctx.Err() != nil {
					return
				}
				res := result{pos: j.pos, cells: make([]string, len(cols)), missing: j.file == nil}
				if j.file != nil {
					cells, err := parseEntry(j.file, cols)
					if err != nil {
						errs <- jobError{cik: j.cik, err: err}
					} else {
						res.cells = cells
					}
				}
				results <- res
			}
		}()
	}
	go func() {
		workers.Wait()
		close(results)
		close(errs)
	}()

	sum := summary{UniqueCIKs: len(ciks)}
	var errWriter sync.WaitGroup
	var errLogErr error
	errWriter.Add(1)
	go func() {
		defer errWriter.Done()
		sum.Failed, errLogErr = writeErrors(cfg.Errors, errs)
	}()

	rows := make([][]string, len(ciks))
	for res := range results {
		rows[res.pos] = res.cells
		if res.missing {
			sum.MissingCIKs++
		}
	}
	errWriter.Wait()

	if err := ctx.Err(); err != nil {
		return summary{}, fmt.Errorf("stopped before the write of the cache file: %w", err)
	}
	if errLogErr != nil {
		return summary{}, errLogErr
	}
	var reject error
	switch {
	case sum.Failed*20 > sum.UniqueCIKs:
		reject = fmt.Errorf("%w: %d of %d", errTooManyFailures, sum.Failed, sum.UniqueCIKs)
	case float64(sum.MissingCIKs) > cfg.MaxMissing*float64(sum.UniqueCIKs):
		reject = fmt.Errorf("%w: %d of %d, the limit is %g", errTooManyMissing, sum.MissingCIKs, sum.UniqueCIKs, cfg.MaxMissing)
	}
	if reject == nil {
		if err := writeCache(cfg.Out, cols, ciks, rows); err != nil {
			return summary{}, err
		}
	}

	sum.Seconds = math.Round(time.Since(start).Seconds()*1000) / 1000
	if err := writeSummary(filepath.Join(filepath.Dir(cfg.Out), summaryName), sum); err != nil {
		return summary{}, err
	}
	fmt.Fprintf(stdout, "unique CIKs: %d\n", sum.UniqueCIKs)
	fmt.Fprintf(stdout, "CIKs with no entry in the zip file: %d\n", sum.MissingCIKs)
	fmt.Fprintf(stdout, "failed: %d\n", sum.Failed)
	fmt.Fprintf(stdout, "seconds: %.3f\n", sum.Seconds)
	if reject != nil {
		fmt.Fprintf(stdout, "cache file not changed: %s\n", cfg.Out)
		return sum, reject
	}
	fmt.Fprintf(stdout, "cache file: %s\n", cfg.Out)
	return sum, nil
}

// download gets the bulk file from the SEC.
// It skips the request when the local file is fresh.
func download(ctx context.Context, cfg config, stdout io.Writer) error {
	if !cfg.Refresh {
		if info, err := os.Stat(cfg.Zip); err == nil && time.Since(info.ModTime()) < maxZipAge {
			fmt.Fprintf(stdout, "download skipped: %s is less than 24 hours old\n", cfg.Zip)
			return nil
		}
	}
	userAgent, err := readUserAgent(cfg.EnvFile)
	if err != nil {
		return err
	}
	headerTimeout, stallTimeout := cfg.HeaderTimeout, cfg.StallTimeout
	if headerTimeout <= 0 {
		headerTimeout = defaultHeaderTimeout
	}
	if stallTimeout <= 0 {
		stallTimeout = defaultStallTimeout
	}

	fmt.Fprintf(stdout, "download of %s\n", cfg.URL)
	ctx, cancel := context.WithCancelCause(ctx)
	defer cancel(nil)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, cfg.URL, nil)
	if err != nil {
		return fmt.Errorf("download: %w", err)
	}
	req.Header.Set("User-Agent", userAgent)

	transport := http.DefaultTransport.(*http.Transport).Clone()
	transport.ResponseHeaderTimeout = headerTimeout
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport}

	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("download: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("download: %s gave HTTP status %s", cfg.URL, resp.Status)
	}

	stall := time.AfterFunc(stallTimeout, func() { cancel(errStalled) })
	defer stall.Stop()
	body := readerFunc(func(p []byte) (int, error) {
		n, err := resp.Body.Read(p)
		if n > 0 {
			stall.Reset(stallTimeout)
		}
		return n, err
	})
	err = writeAtomic(cfg.Zip, func(w io.Writer) error {
		_, err := io.Copy(w, body)
		return err
	}, checkZip)
	if err != nil && errors.Is(context.Cause(ctx), errStalled) {
		return fmt.Errorf("download: %w (%s)", errStalled, stallTimeout)
	}
	if err != nil {
		return fmt.Errorf("download: %w", err)
	}
	return nil
}

// readerFunc lets a function serve as a reader.
type readerFunc func(p []byte) (int, error)

// Read calls the function.
func (f readerFunc) Read(p []byte) (int, error) { return f(p) }

// checkZip checks that the file is a zip file.
func checkZip(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return fmt.Errorf("the response body is not a zip file: %w", err)
	}
	return zr.Close()
}

// writeAtomic replaces the file only after a complete and valid write.
func writeAtomic(path string, write func(io.Writer) error, checks ...func(part string) error) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	part := path + ".part"
	f, err := os.Create(part)
	if err != nil {
		return err
	}
	err = write(f)
	if closeErr := f.Close(); err == nil {
		err = closeErr
	}
	for _, check := range checks {
		if err == nil {
			err = check(part)
		}
	}
	if err == nil {
		err = os.Rename(part, path)
	}
	if err != nil {
		os.Remove(part)
		return err
	}
	return nil
}

// readMappings reads the column mappings from the file.
func readMappings(path string) ([]column, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("open mappings: %w", err)
	}
	defer f.Close()
	return loadMappings(f)
}

// readUniqueCIKs reads the CIK list and removes the duplicates.
func readUniqueCIKs(path string) ([]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, fmt.Errorf("open CIK list: %w", err)
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	records, err := r.ReadAll()
	if err != nil {
		return nil, fmt.Errorf("read %s: %w", path, err)
	}
	if len(records) == 0 {
		return nil, fmt.Errorf("read %s: the file is empty", path)
	}
	col := -1
	for i, name := range records[0] {
		if strings.TrimSpace(strings.TrimPrefix(name, "\xef\xbb\xbf")) == "cik" {
			col = i
			break
		}
	}
	if col < 0 {
		return nil, fmt.Errorf("read %s: no \"cik\" column in the header", path)
	}
	seen := make(map[string]bool, len(records))
	var ciks []string
	for line, rec := range records[1:] {
		if col >= len(rec) {
			continue
		}
		cik := strings.TrimLeft(strings.TrimSpace(rec[col]), "0")
		if cik == "" || !isPlainInteger(cik) || len(cik) > 10 {
			return nil, fmt.Errorf("read %s: bad CIK %q on line %d", path, rec[col], line+2)
		}
		if !seen[cik] {
			seen[cik] = true
			ciks = append(ciks, cik)
		}
	}
	return ciks, nil
}

// entryName gives the name of the bulk file entry for the CIK.
func entryName(cik string) string {
	return "CIK" + strings.Repeat("0", 10-len(cik)) + cik + ".json"
}

// parseEntry makes the cache cells from one entry of the bulk file.
func parseEntry(f *zip.File, cols []column) ([]string, error) {
	rc, err := f.Open()
	if err != nil {
		return nil, fmt.Errorf("open zip entry: %w", err)
	}
	defer rc.Close()
	return parseFacts(rc, cols)
}

// writeErrors adds one line to the error log for each failure and returns the count.
func writeErrors(path string, errs <-chan jobError) (int, error) {
	var f *os.File
	var logErr error
	count := 0
	for e := range errs {
		count++
		if f == nil && logErr == nil {
			f, logErr = os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
		}
		if f != nil && logErr == nil {
			msg := strings.Join(strings.Fields(e.err.Error()), " ")
			_, logErr = fmt.Fprintf(f, "error in ingest: %s, %s\n", e.cik, msg)
		}
	}
	if f != nil {
		if err := f.Close(); logErr == nil {
			logErr = err
		}
	}
	if logErr != nil {
		return count, fmt.Errorf("write error log: %w", logErr)
	}
	return count, nil
}

// writeCache writes the cache file with one row for each CIK.
func writeCache(path string, cols []column, ciks []string, rows [][]string) error {
	err := writeAtomic(path, func(w io.Writer) error {
		cw := csv.NewWriter(w)
		header := []string{"cik"}
		for _, c := range cols {
			header = append(header, c.Name)
		}
		if err := cw.Write(header); err != nil {
			return err
		}
		for i, cik := range ciks {
			if err := cw.Write(append([]string{cik}, rows[i]...)); err != nil {
				return err
			}
		}
		cw.Flush()
		return cw.Error()
	})
	if err != nil {
		return fmt.Errorf("write cache file: %w", err)
	}
	return nil
}

// writeSummary writes the summary file.
func writeSummary(path string, sum summary) error {
	b, err := json.MarshalIndent(sum, "", "  ")
	if err != nil {
		return err
	}
	err = writeAtomic(path, func(w io.Writer) error {
		_, err := w.Write(append(b, '\n'))
		return err
	})
	if err != nil {
		return fmt.Errorf("write summary: %w", err)
	}
	return nil
}
