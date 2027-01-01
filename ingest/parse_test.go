// This file tests the parse of the mappings and of the company documents.
package main

import (
	"os"
	"strings"
	"testing"
)

// loadRepoMappings reads the column mappings of the repo.
func loadRepoMappings(t *testing.T) []column {
	t.Helper()
	f, err := os.Open("../edgar_column_mappings.json")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	cols, err := loadMappings(f)
	if err != nil {
		t.Fatal(err)
	}
	return cols
}

// TestParseSampleCompanyMatchesPythonRule checks a real company document against known values.
func TestParseSampleCompanyMatchesPythonRule(t *testing.T) {
	cols := loadRepoMappings(t)
	f, err := os.Open("../CIK0001140215.json")
	if err != nil {
		t.Skip("sample file not present")
	}
	defer f.Close()

	cells, err := parseFacts(f, cols)
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]string{
		"current_assets_last_10years":           "[10938000, 14296000, 14296000, 18455000, 18455000, 24705000, 24705000, 24095000, 24095000, 17761000]",
		"net_cash_for_investments_last_10years": "[942000, -277000, -277000, -161000, -161000, -335000, -335000, -2000, -2000, -20000]",
		"assets_last_10years":                   "[12492000, 15992000, 15992000, 20057000, 20057000, 26321000, 26321000, 25487000, 25487000, 18883000]",
		"debt_service_last_10years":             "[2201000, 1286000, 1286000, 1307000, 1307000, 1201000, 1201000, 5223000, 5223000, 6106000]",
		"sales_last_10years":                    "[27424000, 25944000, 25944000, 28849000, 28849000, 36001000, 36001000, 40929000, 40929000, 31884000]",
		"operating_cash_flow_last_10years":      "[-9258000, -18161000, -18161000, -9496000, -9496000, -17589000, -17589000, -15530000, -15530000, -4266000]",
		"net_cash_for_financing_last_10years":   "[-3187000, 18727000, 18727000, 9339000, 9339000, 17378000, 17378000, 16016000, 16016000, 4356000]",
		"liabilities_last_10years":              "[19235000, 14845000, 14845000, 9653000, 9653000, 22118000, 22118000, 33957000, 33957000, 38064000]",
		"shares_outstanding":                    "[25729461, 47595206, 47595206, 86317096, 86317096, 93733975, 1874866, 2519485, 2519485, 4187291]",
	}
	if len(cells) != len(want) {
		t.Fatalf("got %d cells, want %d", len(cells), len(want))
	}
	for i, c := range cols {
		if cells[i] != want[c.Name] {
			t.Errorf("%s:\n got %s\nwant %s", c.Name, cells[i], want[c.Name])
		}
	}
}

// TestMappingsKeepTheOrderOfTheFile checks that the columns keep the order of the file.
func TestMappingsKeepTheOrderOfTheFile(t *testing.T) {
	cols := loadRepoMappings(t)
	var names []string
	for _, c := range cols {
		names = append(names, c.Name)
	}
	want := "current_assets_last_10years,net_cash_for_investments_last_10years,assets_last_10years,debt_service_last_10years,sales_last_10years,operating_cash_flow_last_10years,net_cash_for_financing_last_10years,liabilities_last_10years,shares_outstanding"
	if got := strings.Join(names, ","); got != want {
		t.Errorf("got %s\nwant %s", got, want)
	}
	last := cols[len(cols)-1]
	if last.Taxonomy != "us-gaap" || last.Unit != "shares" || last.Tag != "CommonStockSharesOutstanding" {
		t.Errorf("last column = %+v", last)
	}
}

// parseSmallFixture parses the small company document into cells by column name.
func parseSmallFixture(t *testing.T) map[string]string {
	t.Helper()
	cols := loadRepoMappings(t)
	f, err := os.Open("testdata/companyfacts_small.json")
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	cells, err := parseFacts(f, cols)
	if err != nil {
		t.Fatal(err)
	}
	got := map[string]string{}
	for i, c := range cols {
		got[c.Name] = cells[i]
	}
	return got
}

// TestParseKeepsLastTen10KValuesInFileOrder checks that a cell holds the last 10 values in order.
func TestParseKeepsLastTen10KValuesInFileOrder(t *testing.T) {
	got := parseSmallFixture(t)["assets_last_10years"]
	want := "[3, 4, 5, 6, 7, 8, 9, 10, 11, 12]"
	if got != want {
		t.Errorf("got %s, want %s", got, want)
	}
}

// TestParseLeavesCellEmptyWithNo10KValue checks that a tag with no 10-K value gives an empty cell.
func TestParseLeavesCellEmptyWithNo10KValue(t *testing.T) {
	got := parseSmallFixture(t)
	for _, name := range []string{
		"current_assets_last_10years",
		"liabilities_last_10years",
		"sales_last_10years",
	} {
		if got[name] != "" {
			t.Errorf("%s = %q, want empty", name, got[name])
		}
	}
}

// TestParseUsesTheUnitOfTheMapping checks that the parse reads the mapped unit.
func TestParseUsesTheUnitOfTheMapping(t *testing.T) {
	got := parseSmallFixture(t)["shares_outstanding"]
	want := "[7519000000, 7464000000]"
	if got != want {
		t.Errorf("got %s, want %s", got, want)
	}
}

// TestParseWritesNumbersAsPlainPythonLiterals checks the number format of the cells.
func TestParseWritesNumbersAsPlainPythonLiterals(t *testing.T) {
	got := parseSmallFixture(t)["debt_service_last_10years"]
	want := "[0.5, -1234.25, 1500, 2, 123456789012345678901, 0.0000001]"
	if got != want {
		t.Errorf("got %s, want %s", got, want)
	}
}

// TestParseReportsBadJSON checks that broken JSON gives an error.
func TestParseReportsBadJSON(t *testing.T) {
	_, err := parseFacts(strings.NewReader(`{"facts": {"us-gaap": `), loadRepoMappings(t))
	if err == nil {
		t.Fatal("want an error for truncated JSON")
	}
}
