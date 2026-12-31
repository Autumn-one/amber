package main

import (
	"database/sql"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"sync"
	"time"

	_ "modernc.org/sqlite"
)

const sessionColumns = `
	session_id, machine_code, version, opened_at, last_seen_at,
	exited_at, runtime_seconds, exit_kind, exit_time_estimated`

type Store struct {
	mu   sync.Mutex
	path string
	db   *sql.DB
}

type CountItem struct {
	Value string `json:"value"`
	Count int    `json:"count"`
}

type AdminOverview struct {
	TotalSessions  int         `json:"total_sessions"`
	UniqueMachines int         `json:"unique_machines"`
	ActiveSessions int         `json:"active_sessions"`
	ActiveDevices  int         `json:"active_devices"`
	AverageRuntime float64     `json:"average_runtime_seconds"`
	SessionsToday  int         `json:"sessions_today"`
	Versions       []CountItem `json:"versions"`
	ExitKinds      []CountItem `json:"exit_kinds"`
}

type SessionFilter struct {
	MachineCode  string
	ExactMachine bool
	Version      string
	ExitKind     string
	Limit        int
	Offset       int
}

type SessionPage struct {
	Sessions []Session `json:"sessions"`
	Total    int       `json:"total"`
	Limit    int       `json:"limit"`
	Offset   int       `json:"offset"`
}

type DeviceSummary struct {
	MachineCode         string  `json:"machine_code"`
	Version             string  `json:"version"`
	LastSeenAt          string  `json:"last_seen_at"`
	TotalRuntimeSeconds float64 `json:"total_runtime_seconds"`
	ExitKind            string  `json:"exit_kind"`
	ExitTimeEstimated   bool    `json:"exit_time_estimated"`
}

type DeviceFilter struct {
	MachineCode string
	Limit       int
	Offset      int
}

type DevicePage struct {
	Devices []DeviceSummary `json:"devices"`
	Total   int             `json:"total"`
	Limit   int             `json:"limit"`
	Offset  int             `json:"offset"`
}

func OpenStore(path string) (*Store, error) {
	path = strings.TrimSpace(path)
	if path == "" {
		return nil, errors.New("database path is required")
	}
	absolutePath, err := filepath.Abs(path)
	if err != nil {
		return nil, fmt.Errorf("resolve database path: %w", err)
	}
	if err := os.MkdirAll(filepath.Dir(absolutePath), 0o750); err != nil {
		return nil, fmt.Errorf("create database directory: %w", err)
	}

	database, err := sql.Open("sqlite", absolutePath)
	if err != nil {
		return nil, fmt.Errorf("open sqlite database: %w", err)
	}
	// A single writer is sufficient for this service and makes PRAGMA settings
	// deterministic across every request while WAL still protects crash recovery.
	database.SetMaxOpenConns(1)
	database.SetMaxIdleConns(1)

	store := &Store{path: absolutePath, db: database}
	if err := store.initialize(); err != nil {
		database.Close()
		return nil, err
	}
	return store, nil
}

func (store *Store) initialize() error {
	var journalMode string
	if err := store.db.QueryRow("PRAGMA journal_mode=WAL").Scan(&journalMode); err != nil {
		return fmt.Errorf("enable sqlite WAL: %w", err)
	}
	if !strings.EqualFold(journalMode, "wal") {
		return fmt.Errorf("sqlite WAL unavailable: mode=%s", journalMode)
	}
	for _, statement := range []string{
		"PRAGMA synchronous=FULL",
		"PRAGMA busy_timeout=5000",
		"PRAGMA foreign_keys=ON",
	} {
		if _, err := store.db.Exec(statement); err != nil {
			return fmt.Errorf("configure sqlite: %w", err)
		}
	}

	const schema = `
		CREATE TABLE IF NOT EXISTS sessions (
			session_id TEXT PRIMARY KEY,
			machine_code TEXT NOT NULL,
			version TEXT NOT NULL,
			opened_at TEXT NOT NULL,
			last_seen_at TEXT NOT NULL,
			exited_at TEXT,
			runtime_seconds REAL NOT NULL CHECK (runtime_seconds >= 0),
			exit_kind TEXT NOT NULL,
			exit_time_estimated INTEGER NOT NULL CHECK (exit_time_estimated IN (0, 1))
		);
		CREATE INDEX IF NOT EXISTS sessions_machine_opened_idx
			ON sessions(machine_code, opened_at DESC);
		CREATE INDEX IF NOT EXISTS sessions_opened_idx
			ON sessions(opened_at DESC);
		CREATE INDEX IF NOT EXISTS sessions_active_idx
			ON sessions(last_seen_at) WHERE exited_at IS NULL;
		CREATE TABLE IF NOT EXISTS metadata (
			key TEXT PRIMARY KEY,
			value TEXT NOT NULL
		);`
	if _, err := store.db.Exec(schema); err != nil {
		return fmt.Errorf("create sqlite schema: %w", err)
	}
	return nil
}

func (store *Store) Close() error {
	return store.db.Close()
}

type rowScanner interface {
	Scan(dest ...any) error
}

func scanSession(row rowScanner) (Session, error) {
	var session Session
	var exitedAt sql.NullString
	var estimated int
	err := row.Scan(
		&session.SessionID,
		&session.MachineCode,
		&session.Version,
		&session.OpenedAt,
		&session.LastSeenAt,
		&exitedAt,
		&session.RuntimeSeconds,
		&session.ExitKind,
		&estimated,
	)
	if err != nil {
		return Session{}, err
	}
	if exitedAt.Valid {
		value := exitedAt.String
		session.ExitedAt = &value
	}
	session.ExitTimeEstimated = estimated != 0
	return session, nil
}

func (store *Store) getSessionLocked(sessionID string) (Session, bool, error) {
	row := store.db.QueryRow(
		"SELECT "+sessionColumns+" FROM sessions WHERE session_id = ?",
		sessionID,
	)
	session, err := scanSession(row)
	if errors.Is(err, sql.ErrNoRows) {
		return Session{}, false, nil
	}
	if err != nil {
		return Session{}, false, err
	}
	return session, true, nil
}

type sqlExecer interface {
	Exec(query string, args ...any) (sql.Result, error)
}

func persistSession(execer sqlExecer, session Session) error {
	if err := normaliseSessionTimestamps(&session); err != nil {
		return fmt.Errorf("normalise session timestamps: %w", err)
	}
	var exitedAt any
	if session.ExitedAt != nil {
		exitedAt = *session.ExitedAt
	}
	_, err := execer.Exec(`
		INSERT INTO sessions (
			session_id, machine_code, version, opened_at, last_seen_at,
			exited_at, runtime_seconds, exit_kind, exit_time_estimated
		) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
		ON CONFLICT(session_id) DO UPDATE SET
			machine_code = excluded.machine_code,
			version = excluded.version,
			opened_at = excluded.opened_at,
			last_seen_at = excluded.last_seen_at,
			exited_at = excluded.exited_at,
			runtime_seconds = excluded.runtime_seconds,
			exit_kind = excluded.exit_kind,
			exit_time_estimated = excluded.exit_time_estimated`,
		session.SessionID,
		session.MachineCode,
		session.Version,
		session.OpenedAt,
		session.LastSeenAt,
		exitedAt,
		session.RuntimeSeconds,
		session.ExitKind,
		boolToInt(session.ExitTimeEstimated),
	)
	return err
}

func boolToInt(value bool) int {
	if value {
		return 1
	}
	return 0
}

func (store *Store) Upsert(incoming Session) (Session, error) {
	if err := validateSession(incoming); err != nil {
		return Session{}, err
	}
	if err := normaliseSessionTimestamps(&incoming); err != nil {
		return Session{}, err
	}
	store.mu.Lock()
	defer store.mu.Unlock()

	existing, found, err := store.getSessionLocked(incoming.SessionID)
	if err != nil {
		return Session{}, fmt.Errorf("read stored session: %w", err)
	}
	if found {
		if !sameImmutableFields(existing, incoming) {
			return Session{}, errConflict
		}
		if reflect.DeepEqual(existing, incoming) {
			return existing, nil
		}
		existingLastSeen, _ := parseTimestamp(existing.LastSeenAt)
		incomingLastSeen, _ := parseTimestamp(incoming.LastSeenAt)

		if existing.ExitedAt != nil && existing.ExitKind != "heartbeat_timeout" {
			return existing, nil
		}
		if incomingLastSeen.Before(existingLastSeen) {
			return existing, nil
		}
		if incomingLastSeen.Equal(existingLastSeen) && incoming.RuntimeSeconds < existing.RuntimeSeconds {
			return existing, nil
		}
		if existing.ExitedAt != nil && existing.ExitKind == "heartbeat_timeout" && incoming.ExitedAt == nil {
			if !incomingLastSeen.After(existingLastSeen) {
				return existing, nil
			}
		}
	}

	if err := persistSession(store.db, incoming); err != nil {
		return Session{}, fmt.Errorf("persist session: %w", err)
	}
	return incoming, nil
}

func sameImmutableFields(first, second Session) bool {
	firstOpenedAt, firstError := parseTimestamp(first.OpenedAt)
	secondOpenedAt, secondError := parseTimestamp(second.OpenedAt)
	return first.SessionID == second.SessionID &&
		first.MachineCode == second.MachineCode &&
		first.Version == second.Version &&
		firstError == nil && secondError == nil && firstOpenedAt.Equal(secondOpenedAt)
}

func (store *Store) FinalizeStale(now time.Time, staleAfter time.Duration) (int, error) {
	store.mu.Lock()
	defer store.mu.Unlock()

	rows, err := store.db.Query(
		"SELECT " + sessionColumns + " FROM sessions WHERE exited_at IS NULL",
	)
	if err != nil {
		return 0, fmt.Errorf("query active sessions: %w", err)
	}
	var stale []Session
	for rows.Next() {
		session, scanErr := scanSession(rows)
		if scanErr != nil {
			rows.Close()
			return 0, fmt.Errorf("scan active session: %w", scanErr)
		}
		lastSeenAt, parseErr := parseTimestamp(session.LastSeenAt)
		if parseErr == nil && now.Sub(lastSeenAt) >= staleAfter {
			exitedAt := session.LastSeenAt
			session.ExitedAt = &exitedAt
			session.ExitKind = "heartbeat_timeout"
			session.ExitTimeEstimated = true
			stale = append(stale, session)
		}
	}
	if err := rows.Close(); err != nil {
		return 0, err
	}
	if err := rows.Err(); err != nil {
		return 0, err
	}
	if len(stale) == 0 {
		return 0, nil
	}

	transaction, err := store.db.Begin()
	if err != nil {
		return 0, fmt.Errorf("begin stale session transaction: %w", err)
	}
	defer transaction.Rollback()
	for _, session := range stale {
		if err := persistSession(transaction, session); err != nil {
			return 0, fmt.Errorf("persist stale session: %w", err)
		}
	}
	if err := transaction.Commit(); err != nil {
		return 0, fmt.Errorf("commit stale sessions: %w", err)
	}
	return len(stale), nil
}

func (store *Store) List() ([]Session, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	rows, err := store.db.Query(
		"SELECT " + sessionColumns + " FROM sessions ORDER BY julianday(opened_at) DESC, session_id ASC",
	)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var result []Session
	for rows.Next() {
		session, err := scanSession(rows)
		if err != nil {
			return nil, err
		}
		result = append(result, session)
	}
	return result, rows.Err()
}

func (store *Store) Count() (int, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	var count int
	err := store.db.QueryRow("SELECT COUNT(*) FROM sessions").Scan(&count)
	return count, err
}

func queryCountItems(database *sql.DB, query string) ([]CountItem, error) {
	rows, err := database.Query(query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var result []CountItem
	for rows.Next() {
		var item CountItem
		if err := rows.Scan(&item.Value, &item.Count); err != nil {
			return nil, err
		}
		result = append(result, item)
	}
	return result, rows.Err()
}

func (store *Store) Overview(now time.Time) (AdminOverview, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	var overview AdminOverview
	today := now.UTC().Format("2006-01-02")
	err := store.db.QueryRow(`
		SELECT
			COUNT(*),
			COUNT(DISTINCT machine_code),
			COALESCE(SUM(CASE WHEN exited_at IS NULL THEN 1 ELSE 0 END), 0),
			COUNT(DISTINCT CASE WHEN exited_at IS NULL THEN machine_code END),
			COALESCE(SUM(runtime_seconds / NULLIF((SELECT COUNT(*) FROM sessions), 0)), 0),
			COALESCE(SUM(CASE WHEN date(opened_at) = ? THEN 1 ELSE 0 END), 0)
		FROM sessions`, today).Scan(
		&overview.TotalSessions,
		&overview.UniqueMachines,
		&overview.ActiveSessions,
		&overview.ActiveDevices,
		&overview.AverageRuntime,
		&overview.SessionsToday,
	)
	if err != nil {
		return AdminOverview{}, err
	}
	overview.Versions, err = queryCountItems(
		store.db,
		"SELECT version, COUNT(*) FROM sessions GROUP BY version ORDER BY COUNT(*) DESC, version",
	)
	if err != nil {
		return AdminOverview{}, err
	}
	overview.ExitKinds, err = queryCountItems(
		store.db,
		"SELECT exit_kind, COUNT(*) FROM sessions GROUP BY exit_kind ORDER BY COUNT(*) DESC, exit_kind",
	)
	return overview, err
}

func sessionWhere(filter SessionFilter) (string, []any) {
	var clauses []string
	var arguments []any
	if filter.MachineCode != "" {
		if filter.ExactMachine {
			clauses = append(clauses, "machine_code = ?")
		} else {
			clauses = append(clauses, "instr(machine_code, ?) > 0")
		}
		arguments = append(arguments, filter.MachineCode)
	}
	if filter.Version != "" {
		clauses = append(clauses, "version = ?")
		arguments = append(arguments, filter.Version)
	}
	if filter.ExitKind != "" {
		clauses = append(clauses, "exit_kind = ?")
		arguments = append(arguments, filter.ExitKind)
	}
	if len(clauses) == 0 {
		return "", arguments
	}
	return " WHERE " + strings.Join(clauses, " AND "), arguments
}

func (store *Store) QuerySessions(filter SessionFilter) (SessionPage, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	if filter.Limit < 1 {
		filter.Limit = 50
	}
	if filter.Limit > 200 {
		filter.Limit = 200
	}
	if filter.Offset < 0 {
		filter.Offset = 0
	}
	where, arguments := sessionWhere(filter)
	var total int
	if err := store.db.QueryRow("SELECT COUNT(*) FROM sessions"+where, arguments...).Scan(&total); err != nil {
		return SessionPage{}, err
	}
	queryArguments := append(append([]any{}, arguments...), filter.Limit, filter.Offset)
	rows, err := store.db.Query(
		"SELECT "+sessionColumns+" FROM sessions"+where+
			" ORDER BY julianday(opened_at) DESC, session_id ASC LIMIT ? OFFSET ?",
		queryArguments...,
	)
	if err != nil {
		return SessionPage{}, err
	}
	defer rows.Close()
	page := SessionPage{Total: total, Limit: filter.Limit, Offset: filter.Offset}
	for rows.Next() {
		session, err := scanSession(rows)
		if err != nil {
			return SessionPage{}, err
		}
		page.Sessions = append(page.Sessions, session)
	}
	return page, rows.Err()
}

func (store *Store) QueryDevices(filter DeviceFilter) (DevicePage, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	if filter.Limit < 1 {
		filter.Limit = 50
	}
	if filter.Limit > 200 {
		filter.Limit = 200
	}
	if filter.Offset < 0 {
		filter.Offset = 0
	}

	where := ""
	var arguments []any
	if filter.MachineCode != "" {
		where = " WHERE instr(machine_code, ?) > 0"
		arguments = append(arguments, filter.MachineCode)
	}
	var total int
	if err := store.db.QueryRow(
		"SELECT COUNT(DISTINCT machine_code) FROM sessions"+where,
		arguments...,
	).Scan(&total); err != nil {
		return DevicePage{}, err
	}

	queryArguments := append(append([]any{}, arguments...), filter.Limit, filter.Offset)
	rows, err := store.db.Query(`
		WITH ranked AS (
			SELECT
				machine_code,
				version,
				last_seen_at,
				exited_at,
				exit_kind,
				exit_time_estimated,
				MIN(
					SUM(runtime_seconds) OVER (PARTITION BY machine_code),
					1.7976931348623157e308
				) AS total_runtime_seconds,
				ROW_NUMBER() OVER (
					PARTITION BY machine_code
					ORDER BY julianday(opened_at) DESC, session_id ASC
				) AS latest_rank
			FROM sessions`+where+`
		)
		SELECT
			machine_code,
			version,
			last_seen_at,
			total_runtime_seconds,
			exit_kind,
			exit_time_estimated
		FROM ranked
		WHERE latest_rank = 1
		ORDER BY
			CASE WHEN exited_at IS NULL THEN 0 ELSE 1 END,
			julianday(last_seen_at) DESC,
			machine_code ASC
		LIMIT ? OFFSET ?`,
		queryArguments...,
	)
	if err != nil {
		return DevicePage{}, err
	}
	defer rows.Close()
	page := DevicePage{Total: total, Limit: filter.Limit, Offset: filter.Offset}
	for rows.Next() {
		var device DeviceSummary
		var estimated int
		if err := rows.Scan(
			&device.MachineCode,
			&device.Version,
			&device.LastSeenAt,
			&device.TotalRuntimeSeconds,
			&device.ExitKind,
			&estimated,
		); err != nil {
			return DevicePage{}, err
		}
		device.ExitTimeEstimated = estimated != 0
		page.Devices = append(page.Devices, device)
	}
	return page, rows.Err()
}

func (store *Store) IntegrityCheck() error {
	store.mu.Lock()
	defer store.mu.Unlock()
	var result string
	if err := store.db.QueryRow("PRAGMA integrity_check").Scan(&result); err != nil {
		return err
	}
	if result != "ok" {
		return fmt.Errorf("sqlite integrity check failed: %s", result)
	}
	return nil
}

func sqliteString(value string) string {
	return "'" + strings.ReplaceAll(value, "'", "''") + "'"
}

func (store *Store) ExportSnapshot(destination string) error {
	store.mu.Lock()
	defer store.mu.Unlock()
	absolutePath, err := filepath.Abs(destination)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(absolutePath), 0o750); err != nil {
		return err
	}
	if err := os.Remove(absolutePath); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if _, err := store.db.Exec("VACUUM INTO " + sqliteString(absolutePath)); err != nil {
		return fmt.Errorf("create sqlite snapshot: %w", err)
	}
	return os.Chmod(absolutePath, 0o600)
}

func (store *Store) metadata(key string) (string, bool, error) {
	store.mu.Lock()
	defer store.mu.Unlock()
	var value string
	err := store.db.QueryRow("SELECT value FROM metadata WHERE key = ?", key).Scan(&value)
	if errors.Is(err, sql.ErrNoRows) {
		return "", false, nil
	}
	return value, err == nil, err
}

func (store *Store) setMetadata(key, value string) error {
	store.mu.Lock()
	defer store.mu.Unlock()
	_, err := store.db.Exec(
		"INSERT INTO metadata(key, value) VALUES(?, ?) "+
			"ON CONFLICT(key) DO UPDATE SET value = excluded.value",
		key,
		value,
	)
	return err
}
