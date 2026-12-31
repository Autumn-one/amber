package main

import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

const maxRequestBytes = 16 * 1024
const storedTimestampLayout = "2006-01-02T15:04:05.000000000Z"

var (
	sessionIDPattern   = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`)
	machineCodePattern = regexp.MustCompile(`^am1_[0-9a-f]{64}$`)
	errConflict        = errors.New("session conflicts with stored immutable data")
	allowedExitKinds   = map[string]bool{
		"active":                   true,
		"normal":                   true,
		"user_exit":                true,
		"window_close":             true,
		"system_shutdown":          true,
		"task_manager":             true,
		"app_update":               true,
		"runtime_error":            true,
		"replaced_by_new_instance": true,
		"previous_run_interrupted": true,
		"heartbeat_timeout":        true,
	}
)

type Session struct {
	SessionID         string  `json:"session_id"`
	MachineCode       string  `json:"machine_code"`
	Version           string  `json:"version"`
	OpenedAt          string  `json:"opened_at"`
	LastSeenAt        string  `json:"last_seen_at"`
	ExitedAt          *string `json:"exited_at"`
	RuntimeSeconds    float64 `json:"runtime_seconds"`
	ExitKind          string  `json:"exit_kind"`
	ExitTimeEstimated bool    `json:"exit_time_estimated"`
}

func parseTimestamp(value string) (time.Time, error) {
	parsed, err := time.Parse(time.RFC3339Nano, value)
	if err != nil {
		return time.Time{}, err
	}
	return parsed.UTC(), nil
}

func normaliseSessionTimestamps(session *Session) error {
	openedAt, err := parseTimestamp(session.OpenedAt)
	if err != nil {
		return err
	}
	lastSeenAt, err := parseTimestamp(session.LastSeenAt)
	if err != nil {
		return err
	}
	session.OpenedAt = openedAt.Format(storedTimestampLayout)
	session.LastSeenAt = lastSeenAt.Format(storedTimestampLayout)
	if session.ExitedAt != nil {
		exitedAt, err := parseTimestamp(*session.ExitedAt)
		if err != nil {
			return err
		}
		value := exitedAt.Format(storedTimestampLayout)
		session.ExitedAt = &value
	}
	return nil
}

func validateSession(session Session) error {
	if !sessionIDPattern.MatchString(session.SessionID) {
		return errors.New("invalid session_id")
	}
	if !machineCodePattern.MatchString(session.MachineCode) {
		return errors.New("invalid machine_code")
	}
	if !utf8.ValidString(session.Version) || strings.TrimSpace(session.Version) == "" || len(session.Version) > 128 {
		return errors.New("invalid version")
	}
	for _, character := range session.Version {
		if character < 0x20 {
			return errors.New("invalid version")
		}
	}
	if !allowedExitKinds[session.ExitKind] {
		return errors.New("invalid exit_kind")
	}
	if math.IsNaN(session.RuntimeSeconds) || math.IsInf(session.RuntimeSeconds, 0) || session.RuntimeSeconds < 0 {
		return errors.New("invalid runtime_seconds")
	}

	openedAt, err := parseTimestamp(session.OpenedAt)
	if err != nil {
		return errors.New("invalid opened_at")
	}
	lastSeenAt, err := parseTimestamp(session.LastSeenAt)
	if err != nil || lastSeenAt.Before(openedAt) {
		return errors.New("invalid last_seen_at")
	}
	if session.ExitedAt == nil {
		if session.ExitKind != "active" || session.ExitTimeEstimated {
			return errors.New("active session has invalid exit fields")
		}
		return nil
	}
	if session.ExitKind == "active" {
		return errors.New("finished session cannot be active")
	}
	exitedAt, err := parseTimestamp(*session.ExitedAt)
	if err != nil || exitedAt.Before(openedAt) || lastSeenAt.After(exitedAt) {
		return errors.New("invalid exited_at")
	}
	return nil
}

type APIServer struct {
	store        *Store
	ingestToken  string
	adminToken   string
	cookieValue  string
	secureCookie bool
}

func NewAPIServer(store *Store, token string) *APIServer {
	return NewAPIServerWithTokens(store, token, token)
}

func NewAPIServerWithTokens(store *Store, ingestToken, adminToken string) *APIServer {
	return NewAPIServerWithOptions(store, ingestToken, adminToken, false)
}

func NewAPIServerWithOptions(
	store *Store,
	ingestToken,
	adminToken string,
	secureCookie bool,
) *APIServer {
	ingestToken = strings.TrimSpace(ingestToken)
	adminToken = strings.TrimSpace(adminToken)
	cookieDigest := sha256.Sum256([]byte("amber-admin-cookie/v1\x00" + adminToken))
	return &APIServer{
		store:        store,
		ingestToken:  ingestToken,
		adminToken:   adminToken,
		cookieValue:  hex.EncodeToString(cookieDigest[:]),
		secureCookie: secureCookie,
	}
}

func (server *APIServer) authorised(request *http.Request) bool {
	if server.adminToken == "" {
		return true
	}
	provided := strings.TrimPrefix(request.Header.Get("Authorization"), "Bearer ")
	if len(provided) == len(server.adminToken) &&
		subtle.ConstantTimeCompare([]byte(provided), []byte(server.adminToken)) == 1 {
		return true
	}
	cookie, err := request.Cookie(adminCookieName)
	if err != nil || len(cookie.Value) != len(server.cookieValue) {
		return false
	}
	return subtle.ConstantTimeCompare([]byte(cookie.Value), []byte(server.cookieValue)) == 1
}

func (server *APIServer) ingestAuthorised(request *http.Request) bool {
	if server.ingestToken == "" {
		return true
	}
	provided := strings.TrimPrefix(request.Header.Get("Authorization"), "Bearer ")
	if len(provided) == len(server.ingestToken) &&
		subtle.ConstantTimeCompare([]byte(provided), []byte(server.ingestToken)) == 1 {
		return true
	}
	return len(provided) == len(server.adminToken) &&
		subtle.ConstantTimeCompare([]byte(provided), []byte(server.adminToken)) == 1
}

func writeJSON(writer http.ResponseWriter, status int, payload any) {
	body, err := json.Marshal(payload)
	if err != nil {
		status = http.StatusInternalServerError
		body = []byte(`{"error":"encode response failed"}`)
	}
	writer.Header().Set("Cache-Control", "no-store")
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	writer.Header().Set("X-Content-Type-Options", "nosniff")
	writer.WriteHeader(status)
	_, _ = writer.Write(append(body, '\n'))
}

func (server *APIServer) handleHealth(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodGet {
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
		return
	}
	writeJSON(writer, http.StatusOK, map[string]string{"status": "ok"})
}

func (server *APIServer) handleSessions(writer http.ResponseWriter, request *http.Request) {
	switch request.Method {
	case http.MethodGet:
		if !server.authorised(request) {
			writeJSON(writer, http.StatusUnauthorized, map[string]string{"error": "unauthorised"})
			return
		}
		sessions, err := server.store.List()
		if err != nil {
			writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read sessions failed"})
			return
		}
		writeJSON(writer, http.StatusOK, map[string]any{"sessions": sessions})
	case http.MethodPost:
		if !server.ingestAuthorised(request) {
			writeJSON(writer, http.StatusUnauthorized, map[string]string{"error": "unauthorised"})
			return
		}
		request.Body = http.MaxBytesReader(writer, request.Body, maxRequestBytes)
		decoder := json.NewDecoder(request.Body)
		decoder.DisallowUnknownFields()
		var session Session
		if err := decoder.Decode(&session); err != nil {
			writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid JSON payload"})
			return
		}
		if err := decoder.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
			writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid JSON payload"})
			return
		}
		stored, err := server.store.Upsert(session)
		if err != nil {
			status := http.StatusBadRequest
			if errors.Is(err, errConflict) {
				status = http.StatusConflict
			}
			writeJSON(writer, status, map[string]string{"error": err.Error()})
			return
		}
		writeJSON(writer, http.StatusOK, stored)
	default:
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
	}
}

func (server *APIServer) handleExport(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodGet {
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
		return
	}
	if !server.authorised(request) {
		writeJSON(writer, http.StatusUnauthorized, map[string]string{"error": "unauthorised"})
		return
	}
	tempDirectory, err := os.MkdirTemp("", "amber-telemetry-export-")
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "create export failed"})
		return
	}
	defer os.RemoveAll(tempDirectory)
	filename := fmt.Sprintf("amber-telemetry-%s.db", time.Now().UTC().Format("20060102-150405"))
	snapshotPath := filepath.Join(tempDirectory, filename)
	if err := server.store.ExportSnapshot(snapshotPath); err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "create export failed"})
		return
	}
	file, err := os.Open(snapshotPath)
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "open export failed"})
		return
	}
	defer file.Close()
	digest := sha256.New()
	if _, err := io.Copy(digest, file); err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "hash export failed"})
		return
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read export failed"})
		return
	}
	info, err := file.Stat()
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read export failed"})
		return
	}
	writer.Header().Set("Cache-Control", "no-store")
	writer.Header().Set("Content-Disposition", fmt.Sprintf("attachment; filename=%q", filename))
	writer.Header().Set("Content-Type", "application/vnd.sqlite3")
	writer.Header().Set("X-Amber-SHA256", hex.EncodeToString(digest.Sum(nil)))
	writer.Header().Set("X-Content-Type-Options", "nosniff")
	http.ServeContent(writer, request, filename, info.ModTime(), file)
}

func (server *APIServer) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", server.handleHealth)
	mux.HandleFunc("/v1/sessions", server.handleSessions)
	mux.HandleFunc("/v1/export", server.handleExport)
	server.registerAdminRoutes(mux)
	return mux
}
