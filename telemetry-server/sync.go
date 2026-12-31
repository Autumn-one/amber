package main

import (
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"crypto/tls"
	"database/sql"
	"encoding/hex"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const maxSnapshotBytes int64 = 2 * 1024 * 1024 * 1024

type SyncOptions struct {
	ServerURL              string
	Token                  string
	CertificateFingerprint string
	OutputPath             string
	AllowInsecureHTTP      bool
	Timeout                time.Duration
}

func normaliseFingerprint(value string) (string, error) {
	value = strings.ToLower(strings.TrimSpace(value))
	value = strings.NewReplacer(":", "", " ", "", "-", "").Replace(value)
	if len(value) != sha256.Size*2 {
		return "", errors.New("certificate fingerprint must be a SHA-256 value")
	}
	if _, err := hex.DecodeString(value); err != nil {
		return "", errors.New("certificate fingerprint must be hexadecimal")
	}
	return value, nil
}

func exportURL(value string, allowInsecureHTTP bool) (*url.URL, error) {
	parsed, err := url.Parse(strings.TrimSpace(value))
	if err != nil || parsed.Hostname() == "" || parsed.User != nil || parsed.RawQuery != "" || parsed.Fragment != "" {
		return nil, errors.New("invalid telemetry server URL")
	}
	if parsed.Scheme != "https" && parsed.Scheme != "http" {
		return nil, errors.New("telemetry server URL must use HTTPS")
	}
	if parsed.Scheme == "http" && !allowInsecureHTTP {
		host := net.ParseIP(parsed.Hostname())
		if parsed.Hostname() != "localhost" && (host == nil || !host.IsLoopback()) {
			return nil, errors.New("plain HTTP is allowed only for a loopback server")
		}
	}
	if parsed.Path == "" || parsed.Path == "/" {
		parsed.Path = "/v1/export"
	} else {
		parsed.Path = strings.TrimRight(parsed.Path, "/") + "/v1/export"
	}
	return parsed, nil
}

func pinnedTransport(fingerprint string) (*http.Transport, error) {
	normalised, err := normaliseFingerprint(fingerprint)
	if err != nil {
		return nil, err
	}
	expected, _ := hex.DecodeString(normalised)
	return &http.Transport{
		Proxy: http.ProxyFromEnvironment,
		TLSClientConfig: &tls.Config{
			MinVersion:         tls.VersionTLS12,
			InsecureSkipVerify: true, // Verification is replaced by the pinned certificate below.
			VerifyConnection: func(state tls.ConnectionState) error {
				if len(state.PeerCertificates) == 0 {
					return errors.New("telemetry server did not provide a certificate")
				}
				actual := sha256.Sum256(state.PeerCertificates[0].Raw)
				if subtle.ConstantTimeCompare(actual[:], expected) != 1 {
					return errors.New("telemetry server certificate fingerprint mismatch")
				}
				return nil
			},
		},
	}, nil
}

func sqliteReadOnlyDSN(path string) (string, error) {
	absolutePath, err := filepath.Abs(path)
	if err != nil {
		return "", err
	}
	normalisedPath := filepath.ToSlash(absolutePath)
	normalisedPath = strings.ReplaceAll(normalisedPath, "%", "%25")
	normalisedPath = strings.ReplaceAll(normalisedPath, "?", "%3F")
	normalisedPath = strings.ReplaceAll(normalisedPath, "#", "%23")
	return "file:" + normalisedPath + "?mode=ro", nil
}

func verifySQLiteSnapshot(path string) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	header := make([]byte, 16)
	_, readErr := io.ReadFull(file, header)
	closeErr := file.Close()
	if readErr != nil {
		return errors.New("downloaded snapshot is truncated")
	}
	if closeErr != nil {
		return closeErr
	}
	if string(header) != "SQLite format 3\x00" {
		return errors.New("downloaded file is not a SQLite database")
	}
	dsn, err := sqliteReadOnlyDSN(path)
	if err != nil {
		return err
	}
	database, err := sql.Open("sqlite", dsn)
	if err != nil {
		return err
	}
	defer database.Close()
	var result string
	if err := database.QueryRow("PRAGMA integrity_check").Scan(&result); err != nil {
		return fmt.Errorf("verify SQLite snapshot: %w", err)
	}
	if result != "ok" {
		return fmt.Errorf("SQLite snapshot integrity check failed: %s", result)
	}
	return nil
}

func replaceDatabase(downloadPath, outputPath string) error {
	previousPath := outputPath + ".previous"
	if err := os.Remove(previousPath); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	hadPrevious := false
	if _, err := os.Stat(outputPath); err == nil {
		if err := os.Rename(outputPath, previousPath); err != nil {
			return fmt.Errorf("preserve previous database: %w", err)
		}
		hadPrevious = true
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if err := os.Rename(downloadPath, outputPath); err != nil {
		if hadPrevious {
			_ = os.Rename(previousPath, outputPath)
		}
		return fmt.Errorf("install synchronized database: %w", err)
	}
	return os.Chmod(outputPath, 0o600)
}

func syncOutputPath(value string) (string, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return "", errors.New("output path is required")
	}
	absolutePath, err := filepath.Abs(value)
	if err != nil {
		return "", fmt.Errorf("resolve output path: %w", err)
	}
	info, err := os.Stat(absolutePath)
	if err == nil && info.IsDir() {
		return "", errors.New("output path must be a file")
	}
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		return "", fmt.Errorf("inspect output path: %w", err)
	}
	return absolutePath, nil
}

func SyncDatabase(ctx context.Context, options SyncOptions) (string, error) {
	if options.Timeout <= 0 {
		options.Timeout = 90 * time.Second
	}
	outputPath, err := syncOutputPath(options.OutputPath)
	if err != nil {
		return "", err
	}
	endpoint, err := exportURL(options.ServerURL, options.AllowInsecureHTTP)
	if err != nil {
		return "", err
	}
	transport := http.DefaultTransport.(*http.Transport).Clone()
	if endpoint.Scheme == "https" {
		transport, err = pinnedTransport(options.CertificateFingerprint)
		if err != nil {
			return "", err
		}
	}
	client := &http.Client{Transport: transport, Timeout: options.Timeout}
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint.String(), nil)
	if err != nil {
		return "", err
	}
	if options.Token != "" {
		request.Header.Set("Authorization", "Bearer "+options.Token)
	}
	response, err := client.Do(request)
	if err != nil {
		return "", fmt.Errorf("download telemetry database: %w", err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		_, _ = io.Copy(io.Discard, io.LimitReader(response.Body, 4096))
		return "", fmt.Errorf("telemetry server returned HTTP %d", response.StatusCode)
	}
	if response.ContentLength > maxSnapshotBytes {
		return "", errors.New("telemetry database exceeds the download limit")
	}

	if err := os.MkdirAll(filepath.Dir(outputPath), 0o750); err != nil {
		return "", err
	}
	download, err := os.CreateTemp(filepath.Dir(outputPath), ".amber-telemetry-*.download")
	if err != nil {
		return "", err
	}
	downloadPath := download.Name()
	defer os.Remove(downloadPath)
	digest := sha256.New()
	written, copyErr := io.Copy(io.MultiWriter(download, digest), io.LimitReader(response.Body, maxSnapshotBytes+1))
	if syncErr := download.Sync(); copyErr == nil {
		copyErr = syncErr
	}
	if closeErr := download.Close(); copyErr == nil {
		copyErr = closeErr
	}
	if copyErr != nil {
		return "", fmt.Errorf("save telemetry database: %w", copyErr)
	}
	if written > maxSnapshotBytes {
		return "", errors.New("telemetry database exceeds the download limit")
	}
	actualDigest := hex.EncodeToString(digest.Sum(nil))
	expectedDigest := strings.ToLower(response.Header.Get("X-Amber-SHA256"))
	if expectedDigest == "" ||
		subtle.ConstantTimeCompare([]byte(actualDigest), []byte(expectedDigest)) != 1 {
		return "", errors.New("telemetry database checksum mismatch")
	}
	if err := verifySQLiteSnapshot(downloadPath); err != nil {
		return "", err
	}
	if err := replaceDatabase(downloadPath, outputPath); err != nil {
		return "", err
	}
	return actualDigest, nil
}

func runSync(arguments []string) error {
	flags := flag.NewFlagSet("sync", flag.ContinueOnError)
	serverURL := flags.String("url", os.Getenv("AMBER_TELEMETRY_URL"), "telemetry server base URL")
	tokenDefault := envOrDefault("AMBER_TELEMETRY_TOKEN", os.Getenv("AMBER_TELEMETRY_ADMIN_TOKEN"))
	token := flags.String("token", tokenDefault, "admin token (prefer the environment variable)")
	fingerprint := flags.String(
		"fingerprint",
		os.Getenv("AMBER_TELEMETRY_FINGERPRINT"),
		"pinned TLS certificate SHA-256 fingerprint",
	)
	output := flags.String("output", "telemetry.db", "local SQLite database path")
	allowHTTP := flags.Bool("allow-insecure-http", false, "allow plain HTTP to a non-loopback server")
	if err := flags.Parse(arguments); err != nil {
		return err
	}
	digest, err := SyncDatabase(context.Background(), SyncOptions{
		ServerURL:              *serverURL,
		Token:                  *token,
		CertificateFingerprint: *fingerprint,
		OutputPath:             *output,
		AllowInsecureHTTP:      *allowHTTP,
	})
	if err != nil {
		return err
	}
	fmt.Printf("synchronized database=%s sha256=%s\n", *output, digest)
	return nil
}
