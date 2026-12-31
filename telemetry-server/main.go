package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"
)

func envOrDefault(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}

func durationFromEnv(name string, fallback time.Duration) (time.Duration, error) {
	value := strings.TrimSpace(os.Getenv(name))
	if value == "" {
		return fallback, nil
	}
	parsed, err := time.ParseDuration(value)
	if err != nil {
		return 0, fmt.Errorf("invalid %s: %w", name, err)
	}
	return parsed, nil
}

func boolFromEnv(name string, fallback bool) (bool, error) {
	value := strings.TrimSpace(os.Getenv(name))
	if value == "" {
		return fallback, nil
	}
	parsed, err := strconv.ParseBool(value)
	if err != nil {
		return false, fmt.Errorf("invalid %s: %w", name, err)
	}
	return parsed, nil
}

func loopbackListen(address string) bool {
	host, _, err := net.SplitHostPort(address)
	if err != nil {
		return false
	}
	if host == "localhost" {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

func validateServerSecurity(listenAddress, ingestToken, adminToken, certPath, keyPath string) error {
	publicListen := !loopbackListen(listenAddress)
	if publicListen && (ingestToken == "" || adminToken == "") {
		return errors.New("a non-loopback listener requires ingest and admin tokens")
	}
	if publicListen && subtleTokenCompare(ingestToken, adminToken) {
		return errors.New(
			"a non-loopback listener requires distinct ingest and admin tokens; " +
				"replace AMBER_TELEMETRY_TOKEN with AMBER_TELEMETRY_INGEST_TOKEN " +
				"and AMBER_TELEMETRY_ADMIN_TOKEN",
		)
	}
	if (certPath == "") != (keyPath == "") {
		return errors.New("TLS certificate and key must both be configured")
	}
	if publicListen && certPath == "" {
		return errors.New("a non-loopback listener requires TLS")
	}
	return nil
}

func runServer(arguments []string) error {
	staleDefault, err := durationFromEnv("AMBER_TELEMETRY_STALE_AFTER", 90*time.Second)
	if err != nil {
		return err
	}
	secureCookiesDefault, err := boolFromEnv("AMBER_TELEMETRY_SECURE_COOKIES", false)
	if err != nil {
		return err
	}
	flags := flag.NewFlagSet("serve", flag.ContinueOnError)
	listenAddress := flags.String(
		"listen",
		envOrDefault("AMBER_TELEMETRY_LISTEN", "127.0.0.1:8787"),
		"HTTP listen address",
	)
	databasePath := flags.String(
		"database",
		envOrDefault("AMBER_TELEMETRY_DATABASE", "data/telemetry.db"),
		"SQLite database file",
	)
	legacyJSONL := flags.String(
		"legacy-jsonl",
		envOrDefault("AMBER_TELEMETRY_LEGACY_JSONL", "data/sessions.jsonl"),
		"legacy JSONL file imported once and preserved as a backup",
	)
	tlsCert := flags.String(
		"tls-cert",
		os.Getenv("AMBER_TELEMETRY_TLS_CERT"),
		"TLS certificate path; generated with the key when both are absent",
	)
	tlsKey := flags.String(
		"tls-key",
		os.Getenv("AMBER_TELEMETRY_TLS_KEY"),
		"TLS private key path",
	)
	secureCookies := flags.Bool(
		"secure-cookies",
		secureCookiesDefault,
		"force Secure on admin cookies when HTTPS terminates at a reverse proxy",
	)
	staleAfter := flags.Duration(
		"stale-after",
		staleDefault,
		"time without a heartbeat before estimating an interrupted exit",
	)
	if err := flags.Parse(arguments); err != nil {
		return err
	}
	if *staleAfter < 5*time.Second {
		return errors.New("stale-after must be at least 5s")
	}
	legacyToken := strings.TrimSpace(os.Getenv("AMBER_TELEMETRY_TOKEN"))
	ingestToken := strings.TrimSpace(envOrDefault("AMBER_TELEMETRY_INGEST_TOKEN", legacyToken))
	adminToken := strings.TrimSpace(envOrDefault("AMBER_TELEMETRY_ADMIN_TOKEN", legacyToken))
	if err := validateServerSecurity(*listenAddress, ingestToken, adminToken, *tlsCert, *tlsKey); err != nil {
		return err
	}

	store, err := OpenStore(*databasePath)
	if err != nil {
		return err
	}
	defer store.Close()
	migration, err := store.ImportLegacyJSONL(*legacyJSONL)
	if err != nil {
		return err
	}
	if migration.Imported > 0 || migration.Invalid > 0 {
		log.Printf(
			"legacy JSONL migration imported=%d invalid=%d backup=%s",
			migration.Imported,
			migration.Invalid,
			migration.BackupPath,
		)
	}
	if count, err := store.FinalizeStale(time.Now().UTC(), *staleAfter); err != nil {
		return err
	} else if count > 0 {
		log.Printf("finalized stale sessions count=%d", count)
	}

	protocol := "http"
	if *tlsCert != "" {
		fingerprint, generated, err := EnsureTLSCertificate(*tlsCert, *tlsKey)
		if err != nil {
			return err
		}
		protocol = "https"
		log.Printf("TLS certificate fingerprint_sha256=%s generated=%v", fingerprint, generated)
	}

	api := NewAPIServerWithOptions(store, ingestToken, adminToken, *secureCookies)
	httpServer := &http.Server{
		Addr:              *listenAddress,
		Handler:           api.Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      2 * time.Minute,
		IdleTimeout:       60 * time.Second,
	}

	stopSweeper := make(chan struct{})
	go func() {
		interval := min(*staleAfter/3, 30*time.Second)
		ticker := time.NewTicker(interval)
		defer ticker.Stop()
		for {
			select {
			case now := <-ticker.C:
				count, err := store.FinalizeStale(now.UTC(), *staleAfter)
				if err != nil {
					log.Printf("stale session finalization failed: %v", err)
				} else if count > 0 {
					log.Printf("finalized stale sessions count=%d", count)
				}
			case <-stopSweeper:
				return
			}
		}
	}()

	serverErrors := make(chan error, 1)
	go func() {
		log.Printf(
			"Amber telemetry listening on %s://%s database=%s admin=%s://%s/admin/",
			protocol,
			*listenAddress,
			*databasePath,
			protocol,
			*listenAddress,
		)
		if *tlsCert != "" {
			serverErrors <- httpServer.ListenAndServeTLS(*tlsCert, *tlsKey)
		} else {
			serverErrors <- httpServer.ListenAndServe()
		}
	}()

	signals := make(chan os.Signal, 1)
	signal.Notify(signals, os.Interrupt, syscall.SIGTERM)
	var serveErr error
	select {
	case signalValue := <-signals:
		log.Printf("shutdown signal=%s", signalValue)
	case serveErr = <-serverErrors:
	}
	signal.Stop(signals)
	close(stopSweeper)

	shutdownContext, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := httpServer.Shutdown(shutdownContext); err != nil {
		log.Printf("HTTP shutdown failed: %v", err)
	}
	if serveErr != nil && !errors.Is(serveErr, http.ErrServerClosed) {
		return fmt.Errorf("serve HTTP: %w", serveErr)
	}
	return nil
}

func runFingerprint(arguments []string) error {
	flags := flag.NewFlagSet("fingerprint", flag.ContinueOnError)
	certificate := flags.String("cert", "", "TLS certificate path")
	if err := flags.Parse(arguments); err != nil {
		return err
	}
	if *certificate == "" {
		return errors.New("certificate path is required")
	}
	fingerprint, err := CertificateFingerprint(*certificate)
	if err != nil {
		return err
	}
	fmt.Println(fingerprint)
	return nil
}

func main() {
	command := "serve"
	arguments := os.Args[1:]
	if len(arguments) > 0 && (arguments[0] == "serve" || arguments[0] == "sync" || arguments[0] == "fingerprint") {
		command = arguments[0]
		arguments = arguments[1:]
	}
	var err error
	switch command {
	case "serve":
		err = runServer(arguments)
	case "sync":
		err = runSync(arguments)
	case "fingerprint":
		err = runFingerprint(arguments)
	}
	if err != nil {
		log.Fatal(err)
	}
}
