package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestTLSCertificateIsGeneratedOnceWithStableFingerprint(t *testing.T) {
	directory := t.TempDir()
	certPath := filepath.Join(directory, "server.crt")
	keyPath := filepath.Join(directory, "server.key")
	first, generated, err := EnsureTLSCertificate(certPath, keyPath)
	if err != nil {
		t.Fatal(err)
	}
	if !generated || len(first) != 64 {
		t.Fatalf("unexpected generated certificate fingerprint=%s generated=%v", first, generated)
	}
	if _, err := os.Stat(certPath); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(keyPath); err != nil {
		t.Fatal(err)
	}
	second, generated, err := EnsureTLSCertificate(certPath, keyPath)
	if err != nil {
		t.Fatal(err)
	}
	if generated || second != first {
		t.Fatalf("certificate was not stable first=%s second=%s generated=%v", first, second, generated)
	}
}

func TestTLSCertificateRejectsIncompletePair(t *testing.T) {
	directory := t.TempDir()
	certPath := filepath.Join(directory, "server.crt")
	keyPath := filepath.Join(directory, "server.key")
	if err := os.WriteFile(certPath, []byte("incomplete"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, _, err := EnsureTLSCertificate(certPath, keyPath); err == nil {
		t.Fatal("incomplete TLS pair was accepted")
	}
}
