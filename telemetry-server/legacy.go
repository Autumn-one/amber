package main

import (
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"time"
)

type MigrationResult struct {
	Imported    int
	Invalid     int
	AlreadyDone bool
	BackupPath  string
}

func legacyMigrationKey(path string) string {
	digest := sha256.Sum256([]byte(filepath.Clean(path)))
	return "legacy-jsonl:" + hex.EncodeToString(digest[:])
}

func (store *Store) ImportLegacyJSONL(path string) (MigrationResult, error) {
	if path == "" {
		return MigrationResult{}, nil
	}
	absolutePath, err := filepath.Abs(path)
	if err != nil {
		return MigrationResult{}, fmt.Errorf("resolve legacy JSONL path: %w", err)
	}
	key := legacyMigrationKey(absolutePath)
	if _, found, err := store.metadata(key); err != nil {
		return MigrationResult{}, err
	} else if found {
		return MigrationResult{AlreadyDone: true}, nil
	}

	file, err := os.Open(absolutePath)
	if errors.Is(err, os.ErrNotExist) {
		return MigrationResult{}, nil
	}
	if err != nil {
		return MigrationResult{}, fmt.Errorf("open legacy JSONL: %w", err)
	}
	defer file.Close()

	latest := make(map[string]Session)
	result := MigrationResult{}
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 64*1024), 256*1024)
	for scanner.Scan() {
		var session Session
		if err := json.Unmarshal(scanner.Bytes(), &session); err != nil {
			result.Invalid++
			continue
		}
		if err := validateSession(session); err != nil {
			result.Invalid++
			continue
		}
		latest[session.SessionID] = session
	}
	if err := scanner.Err(); err != nil {
		return result, fmt.Errorf("read legacy JSONL: %w", err)
	}
	if err := file.Close(); err != nil {
		return result, fmt.Errorf("close legacy JSONL: %w", err)
	}

	ids := make([]string, 0, len(latest))
	for sessionID := range latest {
		ids = append(ids, sessionID)
	}
	sort.Strings(ids)
	for _, sessionID := range ids {
		if _, err := store.Upsert(latest[sessionID]); err != nil {
			return result, fmt.Errorf("import legacy session: %w", err)
		}
		result.Imported++
	}
	backupPath := absolutePath + ".migrated.bak"
	if _, err := os.Stat(backupPath); errors.Is(err, os.ErrNotExist) {
		if err := os.Rename(absolutePath, backupPath); err != nil {
			return result, fmt.Errorf("preserve legacy JSONL backup: %w", err)
		}
		result.BackupPath = backupPath
	} else if err == nil {
		result.BackupPath = backupPath
	} else {
		return result, fmt.Errorf("inspect legacy JSONL backup: %w", err)
	}
	if err := store.setMetadata(key, time.Now().UTC().Format(time.RFC3339Nano)); err != nil {
		return result, fmt.Errorf("record legacy migration: %w", err)
	}
	return result, nil
}
