package main

import (
	"os"
	"strings"
	"testing"
)

func TestPublicListenerRequiresSeparateTokensAndTLS(t *testing.T) {
	valid := func(ingest, admin, cert, key string) bool {
		return validateServerSecurity("0.0.0.0:8787", ingest, admin, cert, key) == nil
	}
	if valid("", "", "", "") {
		t.Fatal("public listener accepted an unauthenticated HTTP configuration")
	}
	if valid("same", "", "server.crt", "server.key") {
		t.Fatal("public listener accepted a missing admin token")
	}
	sharedError := validateServerSecurity(
		"0.0.0.0:8787", "shared", "shared", "server.crt", "server.key")
	if sharedError == nil {
		t.Fatal("public listener accepted shared ingest and admin tokens")
	}
	if !strings.Contains(sharedError.Error(), "AMBER_TELEMETRY_INGEST_TOKEN") ||
		!strings.Contains(sharedError.Error(), "AMBER_TELEMETRY_ADMIN_TOKEN") {
		t.Fatalf("shared-token migration error is unclear: %v", sharedError)
	}
	if valid("ingest", "admin", "server.crt", "") {
		t.Fatal("public listener accepted an incomplete TLS pair")
	}
	if !valid("ingest", "admin", "server.crt", "server.key") {
		t.Fatal("public listener rejected a complete secure configuration")
	}
	if err := validateServerSecurity("127.0.0.1:8787", "", "", "", ""); err != nil {
		t.Fatalf("loopback development configuration rejected: %v", err)
	}
	if err := validateServerSecurity(
		"127.0.0.1:8787", "shared", "shared", "", ""); err != nil {
		t.Fatalf("loopback shared-token configuration rejected: %v", err)
	}
}

func TestDeploymentScriptsKeepVerificationAndPersistenceGates(t *testing.T) {
	linux, err := os.ReadFile("install.sh")
	if err != nil {
		t.Fatal(err)
	}
	windows, err := os.ReadFile("scripts/install-windows-sync.ps1")
	if err != nil {
		t.Fatal(err)
	}
	service, err := os.ReadFile("amber-telemetry.service")
	if err != nil {
		t.Fatal(err)
	}
	for name, content := range map[string]string{
		"linux checksum":        string(linux),
		"linux admin token":     string(linux),
		"linux ingest token":    string(linux),
		"linux distinct tokens": string(linux),
		"windows checksum":      string(windows),
		"windows DPAPI":         string(windows),
		"windows schedule":      string(windows),
		"systemd state":         string(service),
		"systemd no privileges": string(service),
	} {
		var expected string
		switch name {
		case "linux checksum", "windows checksum":
			expected = "SHA256"
			if name == "linux checksum" {
				expected = "sha256sum -c"
			}
		case "linux admin token":
			expected = "AMBER_TELEMETRY_ADMIN_TOKEN"
		case "linux ingest token":
			expected = "AMBER_TELEMETRY_INGEST_TOKEN"
		case "linux distinct tokens":
			expected = `"$INGEST_TOKEN" == "$ADMIN_TOKEN"`
		case "windows DPAPI":
			expected = "ConvertFrom-SecureString"
		case "windows schedule":
			expected = "Register-ScheduledTask"
		case "systemd state":
			expected = "StateDirectory=amber-telemetry"
		case "systemd no privileges":
			expected = "NoNewPrivileges=yes"
		}
		if !strings.Contains(content, expected) {
			t.Fatalf("%s gate missing: %s", name, expected)
		}
	}
}

func TestDistributionUsesProjectRepository(t *testing.T) {
	linux, err := os.ReadFile("install.sh")
	if err != nil {
		t.Fatal(err)
	}
	windows, err := os.ReadFile("scripts/install-windows-sync.ps1")
	if err != nil {
		t.Fatal(err)
	}
	workflow, err := os.ReadFile(".github/workflows/release.yml")
	if err != nil {
		t.Fatal(err)
	}

	for name, content := range map[string]string{
		"linux installer":   string(linux),
		"windows installer": string(windows),
		"release workflow":  string(workflow),
	} {
		retiredRepository := "Autumn-one/" + "one" + "install"
		retiredSecret := "DISTRIBUTION_" + "REPO_TOKEN"
		if strings.Contains(content, retiredRepository) ||
			strings.Contains(content, retiredSecret) {
			t.Fatalf("%s still references the retired distribution repository", name)
		}
	}
	if !strings.Contains(string(linux), "Autumn-one/amber") ||
		!strings.Contains(string(windows), "Autumn-one/amber") ||
		!strings.Contains(string(workflow), `GH_TOKEN: ${{ github.token }}`) ||
		!strings.Contains(string(workflow), "contents: write") {
		t.Fatal("project-repository distribution contract is incomplete")
	}
}
