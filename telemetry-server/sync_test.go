package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func certificateFingerprint(server *httptest.Server) string {
	digest := sha256.Sum256(server.Certificate().Raw)
	return hex.EncodeToString(digest[:])
}

func rejectedRequestServer(requests *atomic.Int32) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(writer http.ResponseWriter, _ *http.Request) {
		requests.Add(1)
		http.Error(writer, "request should not have been sent", http.StatusInternalServerError)
	}))
}

func TestSyncDownloadsPinnedSQLiteAndPreservesPreviousCopy(t *testing.T) {
	store := openTestStore(t)
	first := testSession(time.Now().UTC())
	if _, err := store.Upsert(first); err != nil {
		t.Fatal(err)
	}
	server := httptest.NewTLSServer(NewAPIServer(store, "sync-secret").Handler())
	defer server.Close()
	outputPath := filepath.Join(t.TempDir(), "telemetry.db")
	options := SyncOptions{
		ServerURL:              server.URL,
		Token:                  "sync-secret",
		CertificateFingerprint: certificateFingerprint(server),
		OutputPath:             outputPath,
	}
	if _, err := SyncDatabase(context.Background(), options); err != nil {
		t.Fatal(err)
	}
	if err := verifySQLiteSnapshot(outputPath); err != nil {
		t.Fatal(err)
	}

	second := testSession(time.Now().UTC().Add(time.Second))
	second.SessionID = "22345678-1234-4123-8123-123456789abc"
	if _, err := store.Upsert(second); err != nil {
		t.Fatal(err)
	}
	if _, err := SyncDatabase(context.Background(), options); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(outputPath + ".previous"); err != nil {
		t.Fatalf("previous synchronized database missing: %v", err)
	}
	synchronized, err := OpenStore(outputPath)
	if err != nil {
		t.Fatal(err)
	}
	defer synchronized.Close()
	if count, err := synchronized.Count(); err != nil || count != 2 {
		t.Fatalf("synchronized count=%d err=%v", count, err)
	}
}

func TestSyncRejectsWrongCertificateFingerprint(t *testing.T) {
	store := openTestStore(t)
	server := httptest.NewTLSServer(NewAPIServer(store, "sync-secret").Handler())
	defer server.Close()
	_, err := SyncDatabase(context.Background(), SyncOptions{
		ServerURL:              server.URL,
		Token:                  "sync-secret",
		CertificateFingerprint: strings.Repeat("0", 64),
		OutputPath:             filepath.Join(t.TempDir(), "telemetry.db"),
	})
	if err == nil {
		t.Fatal("sync accepted the wrong certificate fingerprint")
	}
}

func TestSyncAllowsLoopbackHTTPForLocalTesting(t *testing.T) {
	store := openTestStore(t)
	session := testSession(time.Now().UTC())
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	server := httptest.NewServer(NewAPIServer(store, "").Handler())
	defer server.Close()
	outputPath := filepath.Join(t.TempDir(), "telemetry.db")
	if _, err := SyncDatabase(context.Background(), SyncOptions{
		ServerURL:  server.URL,
		OutputPath: outputPath,
	}); err != nil {
		t.Fatal(err)
	}
	if err := verifySQLiteSnapshot(outputPath); err != nil {
		t.Fatal(err)
	}
}

func TestSyncRejectsBlankOutputBeforeNetworkRequest(t *testing.T) {
	var requests atomic.Int32
	server := rejectedRequestServer(&requests)
	defer server.Close()

	_, err := SyncDatabase(context.Background(), SyncOptions{
		ServerURL:  server.URL,
		OutputPath: " \t\r\n ",
	})
	if err == nil || err.Error() != "output path is required" {
		t.Fatalf("unexpected blank output error: %v", err)
	}
	if requests.Load() != 0 {
		t.Fatalf("blank output triggered %d network requests", requests.Load())
	}
}

func TestSyncRejectsDirectoryOutputBeforeNetworkRequest(t *testing.T) {
	var requests atomic.Int32
	server := rejectedRequestServer(&requests)
	defer server.Close()
	directory := t.TempDir()
	marker := filepath.Join(directory, "keep.txt")
	if err := os.WriteFile(marker, []byte("keep"), 0o600); err != nil {
		t.Fatal(err)
	}

	_, err := SyncDatabase(context.Background(), SyncOptions{
		ServerURL:  server.URL,
		OutputPath: directory,
	})
	if err == nil || err.Error() != "output path must be a file" {
		t.Fatalf("unexpected directory output error: %v", err)
	}
	if requests.Load() != 0 {
		t.Fatalf("directory output triggered %d network requests", requests.Load())
	}
	if _, err := os.Stat(marker); err != nil {
		t.Fatalf("directory output was modified: %v", err)
	}
	if _, err := os.Stat(directory + ".previous"); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("directory output was moved to .previous: %v", err)
	}
}
