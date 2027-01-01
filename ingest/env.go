// This file gets the SEC User-Agent from the environment or the .env file.
package main

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"strings"
)

const userAgentVar = "SEC_USER_AGENT"

// readUserAgent gets the SEC User-Agent from the environment or the .env file.
func readUserAgent(envFile string) (string, error) {
	if v := strings.TrimSpace(os.Getenv(userAgentVar)); v != "" {
		return v, nil
	}
	v, err := readEnvFile(envFile, userAgentVar)
	if err != nil {
		return "", err
	}
	if v == "" {
		return "", fmt.Errorf("%s is empty: set it in the environment or in %s (see .env.example)", userAgentVar, envFile)
	}
	return v, nil
}

// readEnvFile gets the value of one key from a .env file.
func readEnvFile(path, key string) (string, error) {
	f, err := os.Open(path)
	if errors.Is(err, os.ErrNotExist) {
		return "", nil
	}
	if err != nil {
		return "", fmt.Errorf("open %s: %w", path, err)
	}
	defer f.Close()

	value := ""
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		line = strings.TrimSpace(strings.TrimPrefix(line, "export "))
		k, v, ok := strings.Cut(line, "=")
		if !ok || strings.TrimSpace(k) != key {
			continue
		}
		value = unquote(strings.TrimSpace(v))
	}
	if err := sc.Err(); err != nil {
		return "", fmt.Errorf("read %s: %w", path, err)
	}
	return value, nil
}

// unquote removes the quotes and the comment from a .env value.
func unquote(v string) string {
	if v != "" && (v[0] == '"' || v[0] == '\'') {
		if inner, rest, ok := cutQuoted(v); ok {
			if rest = strings.TrimSpace(rest); rest == "" || rest[0] == '#' {
				return inner
			}
		}
	}
	for i := 1; i < len(v); i++ {
		if v[i] == '#' && (v[i-1] == ' ' || v[i-1] == '\t') {
			return strings.TrimSpace(v[:i])
		}
	}
	return v
}

// cutQuoted splits a quoted value from the text after it.
func cutQuoted(v string) (inner, rest string, ok bool) {
	quote := v[0]
	var b strings.Builder
	for i := 1; i < len(v); i++ {
		switch {
		case v[i] == '\\' && i+1 < len(v) && (v[i+1] == quote || v[i+1] == '\\'):
			i++
			b.WriteByte(v[i])
		case v[i] == quote:
			return b.String(), v[i+1:], true
		default:
			b.WriteByte(v[i])
		}
	}
	return "", "", false
}
