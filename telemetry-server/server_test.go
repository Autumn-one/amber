package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func testSession(openedAt time.Time) Session {
	opened := openedAt.UTC().Format(time.RFC3339Nano)
	return Session{
		SessionID:         "12345678-1234-4123-8123-123456789abc",
		MachineCode:       "am1_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
		Version:           "0.1.1-beta.9",
		OpenedAt:          opened,
		LastSeenAt:        opened,
		ExitedAt:          nil,
		RuntimeSeconds:    0,
		ExitKind:          "active",
		ExitTimeEstimated: false,
	}
}

func openTestStore(t *testing.T) *Store {
	t.Helper()
	store, err := OpenStore(filepath.Join(t.TempDir(), "telemetry.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = store.Close() })
	return store
}

func TestUpsertPersistsLatestSessionState(t *testing.T) {
	path := filepath.Join(t.TempDir(), "telemetry.db")
	store, err := OpenStore(path)
	if err != nil {
		t.Fatal(err)
	}
	session := testSession(time.Date(2026, 8, 28, 0, 0, 0, 0, time.UTC))
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	exitedAt := "2026-08-28T00:02:00Z"
	session.LastSeenAt = exitedAt
	session.ExitedAt = &exitedAt
	session.RuntimeSeconds = 120
	session.ExitKind = "user_exit"
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	if err := store.Close(); err != nil {
		t.Fatal(err)
	}

	reloaded, err := OpenStore(path)
	if err != nil {
		t.Fatal(err)
	}
	defer reloaded.Close()
	sessions, err := reloaded.List()
	if err != nil {
		t.Fatal(err)
	}
	if len(sessions) != 1 || sessions[0].ExitKind != "user_exit" || sessions[0].RuntimeSeconds != 120 {
		t.Fatalf("unexpected reloaded sessions: %#v", sessions)
	}
}

func TestSessionTimestampsUseInstantSemantics(t *testing.T) {
	store := openTestStore(t)
	earlier := testSession(time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC))
	earlier.OpenedAt = "2026-01-01T00:00:00Z"
	earlier.LastSeenAt = earlier.OpenedAt
	later := testSession(time.Date(2026, 1, 1, 0, 0, 0, 500000000, time.UTC))
	later.SessionID = "22345678-1234-4123-8123-123456789abc"
	later.OpenedAt = "2026-01-01T00:00:00.5Z"
	later.LastSeenAt = later.OpenedAt
	if _, err := store.Upsert(earlier); err != nil {
		t.Fatal(err)
	}
	if _, err := store.Upsert(later); err != nil {
		t.Fatal(err)
	}

	sessions, err := store.List()
	if err != nil {
		t.Fatal(err)
	}
	if len(sessions) != 2 || sessions[0].SessionID != later.SessionID {
		t.Fatalf("sessions are not ordered by instant: %#v", sessions)
	}
	if sessions[0].OpenedAt != "2026-01-01T00:00:00.500000000Z" {
		t.Fatalf("timestamp was not canonicalised: %s", sessions[0].OpenedAt)
	}

	equivalent := earlier
	equivalent.OpenedAt = "2025-12-31T22:00:00-02:00"
	equivalent.LastSeenAt = equivalent.OpenedAt
	if _, err := store.Upsert(equivalent); err != nil {
		t.Fatalf("equivalent opened_at caused conflict: %v", err)
	}
}

func TestOverviewCountsOffsetTimestampByUTCDate(t *testing.T) {
	store := openTestStore(t)
	session := testSession(time.Date(2026, 1, 2, 1, 30, 0, 0, time.UTC))
	session.OpenedAt = "2026-01-01T23:30:00-02:00"
	session.LastSeenAt = session.OpenedAt
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	overview, err := store.Overview(time.Date(2026, 1, 2, 12, 0, 0, 0, time.UTC))
	if err != nil {
		t.Fatal(err)
	}
	if overview.SessionsToday != 1 {
		t.Fatalf("sessions_today=%d, want 1", overview.SessionsToday)
	}
}

func TestActualExitCannotBeOverwrittenByLateHeartbeat(t *testing.T) {
	store := openTestStore(t)
	session := testSession(time.Now().UTC().Add(-time.Minute))
	exitedAt := time.Now().UTC().Format(time.RFC3339Nano)
	session.LastSeenAt = exitedAt
	session.ExitedAt = &exitedAt
	session.RuntimeSeconds = 60
	session.ExitKind = "system_shutdown"
	stored, err := store.Upsert(session)
	if err != nil {
		t.Fatal(err)
	}

	lateHeartbeat := session
	lateHeartbeat.ExitedAt = nil
	lateHeartbeat.ExitKind = "active"
	lateHeartbeat.RuntimeSeconds = 61
	lateHeartbeat.LastSeenAt = time.Now().UTC().Add(time.Second).Format(time.RFC3339Nano)
	stored, err = store.Upsert(lateHeartbeat)
	if err != nil {
		t.Fatal(err)
	}
	if stored.ExitKind != "system_shutdown" {
		t.Fatalf("late heartbeat overwrote actual exit: %#v", stored)
	}
}

func TestHeartbeatTimeoutCanBeReopenedAfterComputerResumes(t *testing.T) {
	store := openTestStore(t)
	now := time.Date(2026, 8, 28, 1, 0, 0, 0, time.UTC)
	session := testSession(now.Add(-2 * time.Minute))
	session.LastSeenAt = now.Add(-100 * time.Second).Format(time.RFC3339Nano)
	session.RuntimeSeconds = 20
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	count, err := store.FinalizeStale(now, 90*time.Second)
	if err != nil || count != 1 {
		t.Fatalf("FinalizeStale count=%d err=%v", count, err)
	}
	sessions, err := store.List()
	if err != nil {
		t.Fatal(err)
	}
	if stored := sessions[0]; stored.ExitKind != "heartbeat_timeout" || !stored.ExitTimeEstimated {
		t.Fatalf("unexpected stale state: %#v", stored)
	}

	session.LastSeenAt = now.Add(time.Second).Format(time.RFC3339Nano)
	session.RuntimeSeconds = 121
	reopened, err := store.Upsert(session)
	if err != nil {
		t.Fatal(err)
	}
	if reopened.ExitedAt != nil || reopened.ExitKind != "active" {
		t.Fatalf("session was not reopened: %#v", reopened)
	}
}

func TestAPIStoresOnlyDeclaredSessionPayload(t *testing.T) {
	store := openTestStore(t)
	handler := NewAPIServer(store, "test-token").Handler()
	session := testSession(time.Now().UTC())
	body, _ := json.Marshal(session)

	unauthorised := httptest.NewRequest(http.MethodPost, "/v1/sessions", bytes.NewReader(body))
	unauthorisedResult := httptest.NewRecorder()
	handler.ServeHTTP(unauthorisedResult, unauthorised)
	if unauthorisedResult.Code != http.StatusUnauthorized {
		t.Fatalf("unauthorised status=%d", unauthorisedResult.Code)
	}

	request := httptest.NewRequest(http.MethodPost, "/v1/sessions", bytes.NewReader(body))
	request.Header.Set("Authorization", "Bearer test-token")
	result := httptest.NewRecorder()
	handler.ServeHTTP(result, request)
	if result.Code != http.StatusOK {
		t.Fatalf("post status=%d body=%s", result.Code, result.Body.String())
	}

	listRequest := httptest.NewRequest(http.MethodGet, "/v1/sessions", nil)
	listRequest.Header.Set("Authorization", "Bearer test-token")
	listResult := httptest.NewRecorder()
	handler.ServeHTTP(listResult, listRequest)
	if listResult.Code != http.StatusOK {
		t.Fatalf("list status=%d", listResult.Code)
	}
	var payload struct {
		Sessions []Session `json:"sessions"`
	}
	if err := json.Unmarshal(listResult.Body.Bytes(), &payload); err != nil {
		t.Fatal(err)
	}
	if len(payload.Sessions) != 1 || payload.Sessions[0].MachineCode != session.MachineCode {
		t.Fatalf("unexpected API payload: %#v", payload)
	}
}

func TestAPIRejectsRawHardwareFields(t *testing.T) {
	handler := NewAPIServer(openTestStore(t), "").Handler()
	session := testSession(time.Now().UTC())
	payload := map[string]any{}
	encoded, _ := json.Marshal(session)
	_ = json.Unmarshal(encoded, &payload)
	payload["baseboard_serial"] = "raw-board-value"
	body, _ := json.Marshal(payload)

	request := httptest.NewRequest(http.MethodPost, "/v1/sessions", bytes.NewReader(body))
	result := httptest.NewRecorder()
	handler.ServeHTTP(result, request)
	if result.Code != http.StatusBadRequest {
		t.Fatalf("raw hardware payload status=%d", result.Code)
	}
}

func TestIngestTokenCannotReadOrExportTelemetry(t *testing.T) {
	store := openTestStore(t)
	handler := NewAPIServerWithTokens(store, "ingest-secret", "admin-secret").Handler()
	session := testSession(time.Now().UTC())
	body, _ := json.Marshal(session)
	post := httptest.NewRequest(http.MethodPost, "/v1/sessions", bytes.NewReader(body))
	post.Header.Set("Authorization", "Bearer ingest-secret")
	postResult := httptest.NewRecorder()
	handler.ServeHTTP(postResult, post)
	if postResult.Code != http.StatusOK {
		t.Fatalf("ingest status=%d", postResult.Code)
	}

	for _, path := range []string{"/v1/sessions", "/v1/export"} {
		request := httptest.NewRequest(http.MethodGet, path, nil)
		request.Header.Set("Authorization", "Bearer ingest-secret")
		result := httptest.NewRecorder()
		handler.ServeHTTP(result, request)
		if result.Code != http.StatusUnauthorized {
			t.Fatalf("ingest token read %s status=%d", path, result.Code)
		}
	}
	loginForm := url.Values{"token": {"ingest-secret"}}
	login := httptest.NewRequest(http.MethodPost, "/admin/login", strings.NewReader(loginForm.Encode()))
	login.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	loginResult := httptest.NewRecorder()
	handler.ServeHTTP(loginResult, login)
	if loginResult.Code != http.StatusSeeOther || !strings.Contains(loginResult.Header().Get("Location"), "error=1") {
		t.Fatalf("ingest token admin login status=%d", loginResult.Code)
	}

	admin := httptest.NewRequest(http.MethodGet, "/v1/sessions", nil)
	admin.Header.Set("Authorization", "Bearer admin-secret")
	adminResult := httptest.NewRecorder()
	handler.ServeHTTP(adminResult, admin)
	if adminResult.Code != http.StatusOK {
		t.Fatalf("admin read status=%d", adminResult.Code)
	}
}

func TestLegacyJSONLIsImportedOnceAndPreservedAsBackup(t *testing.T) {
	directory := t.TempDir()
	legacyPath := filepath.Join(directory, "sessions.jsonl")
	databasePath := filepath.Join(directory, "telemetry.db")
	session := testSession(time.Date(2026, 8, 28, 0, 0, 0, 0, time.UTC))
	started, _ := json.Marshal(session)
	exitedAt := "2026-08-28T00:02:00Z"
	session.LastSeenAt = exitedAt
	session.ExitedAt = &exitedAt
	session.RuntimeSeconds = 120
	session.ExitKind = "user_exit"
	finished, _ := json.Marshal(session)
	legacy := string(started) + "\nnot-json\n" + string(finished) + "\n"
	if err := os.WriteFile(legacyPath, []byte(legacy), 0o600); err != nil {
		t.Fatal(err)
	}

	store, err := OpenStore(databasePath)
	if err != nil {
		t.Fatal(err)
	}
	defer store.Close()
	result, err := store.ImportLegacyJSONL(legacyPath)
	if err != nil {
		t.Fatal(err)
	}
	if result.Imported != 1 || result.Invalid != 1 || result.BackupPath == "" {
		t.Fatalf("unexpected migration result: %#v", result)
	}
	if _, err := os.Stat(result.BackupPath); err != nil {
		t.Fatalf("legacy backup missing: %v", err)
	}
	if _, err := os.Stat(legacyPath); !os.IsNotExist(err) {
		t.Fatalf("legacy source was not renamed: %v", err)
	}
	sessions, err := store.List()
	if err != nil {
		t.Fatal(err)
	}
	if len(sessions) != 1 || sessions[0].ExitKind != "user_exit" {
		t.Fatalf("migration did not retain latest state: %#v", sessions)
	}
	again, err := store.ImportLegacyJSONL(legacyPath)
	if err != nil {
		t.Fatal(err)
	}
	if !again.AlreadyDone {
		t.Fatalf("migration was not idempotent: %#v", again)
	}
}

func TestExportEndpointReturnsConsistentSQLiteSnapshot(t *testing.T) {
	store := openTestStore(t)
	session := testSession(time.Now().UTC())
	if _, err := store.Upsert(session); err != nil {
		t.Fatal(err)
	}
	handler := NewAPIServer(store, "test-token").Handler()

	unauthorised := httptest.NewRequest(http.MethodGet, "/v1/export", nil)
	unauthorisedResult := httptest.NewRecorder()
	handler.ServeHTTP(unauthorisedResult, unauthorised)
	if unauthorisedResult.Code != http.StatusUnauthorized {
		t.Fatalf("unauthorised export status=%d", unauthorisedResult.Code)
	}

	request := httptest.NewRequest(http.MethodGet, "/v1/export", nil)
	request.Header.Set("Authorization", "Bearer test-token")
	result := httptest.NewRecorder()
	handler.ServeHTTP(result, request)
	if result.Code != http.StatusOK {
		t.Fatalf("export status=%d body=%s", result.Code, result.Body.String())
	}
	if !bytes.HasPrefix(result.Body.Bytes(), []byte("SQLite format 3\x00")) {
		t.Fatal("export is not a SQLite database")
	}
	digest := sha256.Sum256(result.Body.Bytes())
	if got := result.Header().Get("X-Amber-SHA256"); got != hex.EncodeToString(digest[:]) {
		t.Fatalf("export digest mismatch: %s", got)
	}
	if contentType := result.Header().Get("Content-Type"); !strings.Contains(contentType, "application/vnd.sqlite3") {
		t.Fatalf("unexpected export content type: %s", contentType)
	}

	snapshotPath := filepath.Join(t.TempDir(), "snapshot.db")
	if err := os.WriteFile(snapshotPath, result.Body.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	snapshot, err := OpenStore(snapshotPath)
	if err != nil {
		t.Fatal(err)
	}
	defer snapshot.Close()
	if err := snapshot.IntegrityCheck(); err != nil {
		t.Fatal(err)
	}
	if count, err := snapshot.Count(); err != nil || count != 1 {
		t.Fatalf("snapshot count=%d err=%v", count, err)
	}
}

func TestConcurrentSessionWritesRemainConsistent(t *testing.T) {
	store := openTestStore(t)
	const writers = 64
	errorsChannel := make(chan error, writers)
	var waitGroup sync.WaitGroup
	for index := 0; index < writers; index++ {
		waitGroup.Add(1)
		go func(value int) {
			defer waitGroup.Done()
			session := testSession(time.Now().UTC())
			session.SessionID = fmt.Sprintf("%08x-1234-4123-8123-%012x", value+1, value+1)
			_, err := store.Upsert(session)
			errorsChannel <- err
		}(index)
	}
	waitGroup.Wait()
	close(errorsChannel)
	for err := range errorsChannel {
		if err != nil {
			t.Fatal(err)
		}
	}
	if count, err := store.Count(); err != nil || count != writers {
		t.Fatalf("concurrent count=%d err=%v", count, err)
	}
	if err := store.IntegrityCheck(); err != nil {
		t.Fatal(err)
	}
}
