// This file turns the column mappings and one company document into cache cells.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"strconv"
	"strings"
)

// column is one output column of the cache file.
type column struct {
	Taxonomy string
	Unit     string
	Tag      string
	Name     string
}

// companyFacts is the document of one company in the bulk file.
type companyFacts struct {
	Facts map[string]map[string]json.RawMessage `json:"facts"`
}

// concept holds the facts of one XBRL tag.
type concept struct {
	Units map[string][]fact `json:"units"`
}

// fact is one reported value and the form that reported it.
type fact struct {
	Val  *json.Number `json:"val"`
	Form string       `json:"form"`
}

const keepLast = 10

// loadMappings reads the column mappings and keeps the order of the file.
func loadMappings(r io.Reader) ([]column, error) {
	dec := json.NewDecoder(r)
	var cols []column
	err := eachKey(dec, func(taxonomy string) error {
		return eachKey(dec, func(unit string) error {
			return eachKey(dec, func(tag string) error {
				var name string
				if err := dec.Decode(&name); err != nil {
					return err
				}
				cols = append(cols, column{Taxonomy: taxonomy, Unit: unit, Tag: tag, Name: name})
				return nil
			})
		})
	})
	if err != nil {
		return nil, fmt.Errorf("read mappings: %w", err)
	}
	if len(cols) == 0 {
		return nil, fmt.Errorf("read mappings: no column found")
	}
	return cols, nil
}

// eachKey calls the function for each key of a JSON object, in file order.
func eachKey(dec *json.Decoder, fn func(key string) error) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	if d, ok := tok.(json.Delim); !ok || d != '{' {
		return fmt.Errorf("expected an object, got %v", tok)
	}
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		key, ok := tok.(string)
		if !ok {
			return fmt.Errorf("expected a key, got %v", tok)
		}
		if err := fn(key); err != nil {
			return err
		}
	}
	_, err = dec.Token()
	return err
}

// parseFacts makes one cell for each column from one company document.
// A cell holds the last 10 values from 10-K filings.
func parseFacts(r io.Reader, cols []column) ([]string, error) {
	var cf companyFacts
	if err := json.NewDecoder(r).Decode(&cf); err != nil {
		return nil, fmt.Errorf("decode companyfacts: %w", err)
	}
	cells := make([]string, len(cols))
	for i, col := range cols {
		raw, ok := cf.Facts[col.Taxonomy][col.Tag]
		if !ok {
			continue
		}
		var c concept
		if err := json.Unmarshal(raw, &c); err != nil {
			return nil, fmt.Errorf("decode tag %s: %w", col.Tag, err)
		}
		var vals []string
		for _, f := range c.Units[col.Unit] {
			if f.Form != "10-K" || f.Val == nil {
				continue
			}
			s, err := formatNumber(*f.Val)
			if err != nil {
				return nil, fmt.Errorf("tag %s: %w", col.Tag, err)
			}
			vals = append(vals, s)
		}
		if len(vals) > keepLast {
			vals = vals[len(vals)-keepLast:]
		}
		if len(vals) > 0 {
			cells[i] = "[" + strings.Join(vals, ", ") + "]"
		}
	}
	return cells, nil
}

// formatNumber writes a number as a plain Python literal.
func formatNumber(n json.Number) (string, error) {
	s := n.String()
	if isPlainInteger(s) {
		return s, nil
	}
	f, err := strconv.ParseFloat(s, 64)
	if err != nil {
		return "", fmt.Errorf("bad number %q", s)
	}
	return strconv.FormatFloat(f, 'f', -1, 64), nil
}

// isPlainInteger reports if the text is a whole number.
func isPlainInteger(s string) bool {
	s = strings.TrimPrefix(s, "-")
	if s == "" {
		return false
	}
	for _, r := range s {
		if r < '0' || r > '9' {
			return false
		}
	}
	return true
}
