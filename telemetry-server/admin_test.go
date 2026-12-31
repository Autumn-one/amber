package main

import (
	"crypto/tls"
	"encoding/json"
	"io"
	"math"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

func TestOverviewAndJSONStayValidForLargeFiniteRuntimes(t *testing.T) {
	store := openTestStore(t)
	first := testSession(time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC))
	first.RuntimeSeconds = 1e308
	second := testSession(time.Date(2026, 1, 1, 0, 0, 1, 0, time.UTC))
	second.SessionID = "22345678-1234-4123-8123-123456789abc"
	second.RuntimeSeconds = 1e308
	if _, err := store.Upsert(first); err != nil {
		t.Fatal(err)
	}
	if _, err := store.Upsert(second); err != nil {
		t.Fatal(err)
	}
	overview, err := store.Overview(time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC))
	if err != nil {
		t.Fatal(err)
	}
	if math.IsInf(overview.AverageRuntime, 0) || math.IsNaN(overview.AverageRuntime) {
		t.Fatalf("non-finite average runtime: %v", overview.AverageRuntime)
	}

	result := httptest.NewRecorder()
	writeJSON(result, http.StatusOK, overview)
	if result.Code != http.StatusOK || !json.Valid(result.Body.Bytes()) {
		t.Fatalf("invalid overview response status=%d body=%q", result.Code, result.Body.String())
	}
}

func TestOverviewCountsActiveDevicesDistinctly(t *testing.T) {
	store := openTestStore(t)
	base := time.Date(2026, 9, 2, 8, 0, 0, 0, time.UTC)

	firstActive := testSession(base)
	if _, err := store.Upsert(firstActive); err != nil {
		t.Fatal(err)
	}
	secondActive := testSession(base.Add(time.Minute))
	secondActive.SessionID = "22345678-1234-4123-8123-123456789abc"
	if _, err := store.Upsert(secondActive); err != nil {
		t.Fatal(err)
	}
	finished := testSession(base.Add(2 * time.Minute))
	finished.SessionID = "32345678-1234-4123-8123-123456789abc"
	finished.MachineCode = "am1_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	finishedAt := base.Add(3 * time.Minute).Format(time.RFC3339Nano)
	finished.LastSeenAt = finishedAt
	finished.ExitedAt = &finishedAt
	finished.ExitKind = "normal"
	finished.RuntimeSeconds = 60
	if _, err := store.Upsert(finished); err != nil {
		t.Fatal(err)
	}

	overview, err := store.Overview(base.Add(4 * time.Minute))
	if err != nil {
		t.Fatal(err)
	}
	if overview.UniqueMachines != 2 || overview.ActiveSessions != 2 || overview.ActiveDevices != 1 {
		t.Fatalf("unexpected device counts: %#v", overview)
	}
}

func TestWriteJSONEncodesBeforeCommittingStatus(t *testing.T) {
	result := httptest.NewRecorder()
	writeJSON(result, http.StatusOK, map[string]float64{"invalid": math.Inf(1)})
	if result.Code != http.StatusInternalServerError || !json.Valid(result.Body.Bytes()) {
		t.Fatalf("status=%d body=%q", result.Code, result.Body.String())
	}
}

func adminRequest(method, target string, cookie *http.Cookie) *http.Request {
	request := httptest.NewRequest(method, target, nil)
	if cookie != nil {
		request.AddCookie(cookie)
	}
	return request
}

func loginCookie(t *testing.T, handler http.Handler, token string) *http.Cookie {
	t.Helper()
	form := url.Values{"token": {token}}
	request := httptest.NewRequest(http.MethodPost, "/admin/login", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	request.TLS = &tls.ConnectionState{}
	result := httptest.NewRecorder()
	handler.ServeHTTP(result, request)
	if result.Code != http.StatusSeeOther || result.Header().Get("Location") != "/admin/" {
		t.Fatalf("login status=%d location=%s", result.Code, result.Header().Get("Location"))
	}
	cookies := result.Result().Cookies()
	if len(cookies) != 1 {
		t.Fatalf("login cookies=%d", len(cookies))
	}
	if !cookies[0].HttpOnly || !cookies[0].Secure || cookies[0].SameSite != http.SameSiteStrictMode {
		t.Fatalf("insecure admin cookie: %#v", cookies[0])
	}
	return cookies[0]
}

func TestAdminCookieCanBeForcedSecureBehindReverseProxy(t *testing.T) {
	store := openTestStore(t)
	handler := NewAPIServerWithOptions(store, "ingest-secret", "admin-secret", true).Handler()
	form := url.Values{"token": {"admin-secret"}}
	request := httptest.NewRequest(
		http.MethodPost,
		"/admin/login",
		strings.NewReader(form.Encode()),
	)
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	result := httptest.NewRecorder()
	handler.ServeHTTP(result, request)
	cookies := result.Result().Cookies()
	if len(cookies) != 1 || !cookies[0].Secure {
		t.Fatalf("reverse proxy cookie is not Secure: %#v", cookies)
	}
}

func TestAdminRequiresTokenAndServesEmbeddedDashboard(t *testing.T) {
	store := openTestStore(t)
	handler := NewAPIServer(store, "admin-secret").Handler()

	unauthorised := httptest.NewRecorder()
	handler.ServeHTTP(unauthorised, adminRequest(http.MethodGet, "/admin/", nil))
	if unauthorised.Code != http.StatusSeeOther || unauthorised.Header().Get("Location") != "/admin/login" {
		t.Fatalf("unauthorised admin status=%d", unauthorised.Code)
	}
	unauthorisedDevice := httptest.NewRecorder()
	handler.ServeHTTP(unauthorisedDevice, adminRequest(http.MethodGet, "/admin/device", nil))
	if unauthorisedDevice.Code != http.StatusSeeOther ||
		unauthorisedDevice.Header().Get("Location") != "/admin/login" {
		t.Fatalf("unauthorised device page status=%d", unauthorisedDevice.Code)
	}
	unauthorisedDevicesAPI := httptest.NewRecorder()
	handler.ServeHTTP(
		unauthorisedDevicesAPI,
		adminRequest(http.MethodGet, "/admin/api/devices", nil),
	)
	if unauthorisedDevicesAPI.Code != http.StatusUnauthorized {
		t.Fatalf("unauthorised devices API status=%d", unauthorisedDevicesAPI.Code)
	}

	badForm := url.Values{"token": {"wrong"}}
	badRequest := httptest.NewRequest(http.MethodPost, "/admin/login", strings.NewReader(badForm.Encode()))
	badRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	badResult := httptest.NewRecorder()
	handler.ServeHTTP(badResult, badRequest)
	if badResult.Code != http.StatusSeeOther || !strings.Contains(badResult.Header().Get("Location"), "error=1") {
		t.Fatalf("bad login status=%d", badResult.Code)
	}

	cookie := loginCookie(t, handler, "admin-secret")
	page := httptest.NewRecorder()
	handler.ServeHTTP(page, adminRequest(http.MethodGet, "/admin/", cookie))
	if page.Code != http.StatusOK || !strings.Contains(page.Body.String(), "Amber 遥测") {
		t.Fatalf("admin page status=%d", page.Code)
	}
	if csp := page.Header().Get("Content-Security-Policy"); !strings.Contains(csp, "frame-ancestors 'none'") {
		t.Fatalf("admin CSP missing: %s", csp)
	}
	if strings.Contains(page.Body.String(), "admin-secret") {
		t.Fatal("admin page leaked the token")
	}
	if !strings.Contains(page.Body.String(), `id="device-rows"`) ||
		!strings.Contains(page.Body.String(), `id="total-devices"`) ||
		!strings.Contains(page.Body.String(), `id="active-devices"`) ||
		strings.Contains(page.Body.String(), `id="session-rows"`) {
		t.Fatalf("admin landing page is not device-only: %s", page.Body.String())
	}

	devicePage := httptest.NewRecorder()
	handler.ServeHTTP(devicePage, adminRequest(http.MethodGet, "/admin/device", cookie))
	if devicePage.Code != http.StatusOK ||
		!strings.Contains(devicePage.Body.String(), `id="session-rows"`) {
		t.Fatalf("device history page status=%d body=%s", devicePage.Code, devicePage.Body.String())
	}
}

func TestDeviceSummariesAggregateLatestStateAndPutActiveDevicesFirst(t *testing.T) {
	store := openTestStore(t)
	base := time.Date(2026, 8, 30, 8, 0, 0, 0, time.UTC)

	firstFinished := testSession(base)
	firstExit := base.Add(2 * time.Minute).Format(time.RFC3339Nano)
	firstFinished.LastSeenAt = firstExit
	firstFinished.ExitedAt = &firstExit
	firstFinished.RuntimeSeconds = 120
	firstFinished.ExitKind = "normal"
	if _, err := store.Upsert(firstFinished); err != nil {
		t.Fatal(err)
	}

	latestFinished := testSession(base.Add(3 * time.Hour))
	latestFinished.SessionID = "22345678-1234-4123-8123-123456789abc"
	latestFinished.Version = "0.2.0"
	latestExit := base.Add(3*time.Hour + 3*time.Minute).Format(time.RFC3339Nano)
	latestFinished.LastSeenAt = latestExit
	latestFinished.ExitedAt = &latestExit
	latestFinished.RuntimeSeconds = 180
	latestFinished.ExitKind = "user_exit"
	if _, err := store.Upsert(latestFinished); err != nil {
		t.Fatal(err)
	}

	active := testSession(base.Add(time.Hour))
	active.SessionID = "32345678-1234-4123-8123-123456789abc"
	active.MachineCode = "am1_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	active.Version = "0.3.0"
	active.LastSeenAt = base.Add(time.Hour + time.Minute).Format(time.RFC3339Nano)
	active.RuntimeSeconds = 60
	if _, err := store.Upsert(active); err != nil {
		t.Fatal(err)
	}

	page, err := store.QueryDevices(DeviceFilter{Limit: 50})
	if err != nil {
		t.Fatal(err)
	}
	if page.Total != 2 || len(page.Devices) != 2 {
		t.Fatalf("unexpected device page: %#v", page)
	}
	if page.Devices[0].MachineCode != active.MachineCode || page.Devices[0].ExitKind != "active" {
		t.Fatalf("active device is not first: %#v", page.Devices)
	}
	finished := page.Devices[1]
	if finished.Version != latestFinished.Version || finished.ExitKind != latestFinished.ExitKind {
		t.Fatalf("device does not use latest state: %#v", finished)
	}
	if finished.TotalRuntimeSeconds != 300 {
		t.Fatalf("unexpected cumulative runtime: %v", finished.TotalRuntimeSeconds)
	}

	filtered, err := store.QueryDevices(DeviceFilter{MachineCode: "bbbb", Limit: 1})
	if err != nil {
		t.Fatal(err)
	}
	if filtered.Total != 1 || len(filtered.Devices) != 1 ||
		filtered.Devices[0].MachineCode != active.MachineCode {
		t.Fatalf("unexpected filtered devices: %#v", filtered)
	}
}

func TestAdminOverviewFiltersPaginationAndExport(t *testing.T) {
	store := openTestStore(t)
	first := testSession(time.Now().UTC())
	if _, err := store.Upsert(first); err != nil {
		t.Fatal(err)
	}
	second := testSession(time.Now().UTC().Add(-time.Hour))
	second.SessionID = "22345678-1234-4123-8123-123456789abc"
	second.MachineCode = "am1_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	second.Version = "0.2.0"
	exitedAt := time.Now().UTC().Format(time.RFC3339Nano)
	second.LastSeenAt = exitedAt
	second.ExitedAt = &exitedAt
	second.RuntimeSeconds = 3600
	second.ExitKind = "normal"
	if _, err := store.Upsert(second); err != nil {
		t.Fatal(err)
	}
	handler := NewAPIServer(store, "admin-secret").Handler()
	cookie := loginCookie(t, handler, "admin-secret")

	overviewResult := httptest.NewRecorder()
	handler.ServeHTTP(overviewResult, adminRequest(http.MethodGet, "/admin/api/overview", cookie))
	if overviewResult.Code != http.StatusOK {
		t.Fatalf("overview status=%d body=%s", overviewResult.Code, overviewResult.Body.String())
	}
	if !strings.Contains(overviewResult.Body.String(), `"unique_machines":2`) ||
		!strings.Contains(overviewResult.Body.String(), `"active_sessions":1`) ||
		!strings.Contains(overviewResult.Body.String(), `"active_devices":1`) {
		t.Fatalf("unexpected overview: %s", overviewResult.Body.String())
	}

	pageResult := httptest.NewRecorder()
	handler.ServeHTTP(
		pageResult,
		adminRequest(http.MethodGet, "/admin/api/sessions?version=0.2.0&limit=1", cookie),
	)
	if pageResult.Code != http.StatusOK || !strings.Contains(pageResult.Body.String(), `"total":1`) ||
		!strings.Contains(pageResult.Body.String(), second.SessionID) {
		t.Fatalf("unexpected filtered page: %s", pageResult.Body.String())
	}

	deviceResult := httptest.NewRecorder()
	handler.ServeHTTP(
		deviceResult,
		adminRequest(http.MethodGet, "/admin/api/devices?machine=bbbb&limit=1", cookie),
	)
	if deviceResult.Code != http.StatusOK ||
		!strings.Contains(deviceResult.Body.String(), `"total":1`) ||
		!strings.Contains(deviceResult.Body.String(), second.MachineCode) ||
		!strings.Contains(deviceResult.Body.String(), `"total_runtime_seconds":3600`) {
		t.Fatalf("unexpected device page: %s", deviceResult.Body.String())
	}

	exactResult := httptest.NewRecorder()
	handler.ServeHTTP(
		exactResult,
		adminRequest(
			http.MethodGet,
			"/admin/api/sessions?machine="+first.MachineCode+"&exact_machine=1",
			cookie,
		),
	)
	if exactResult.Code != http.StatusOK ||
		!strings.Contains(exactResult.Body.String(), first.SessionID) ||
		strings.Contains(exactResult.Body.String(), second.SessionID) {
		t.Fatalf("unexpected exact device history: %s", exactResult.Body.String())
	}

	exportResult := httptest.NewRecorder()
	handler.ServeHTTP(exportResult, adminRequest(http.MethodGet, "/admin/api/export", cookie))
	if exportResult.Code != http.StatusOK || !strings.HasPrefix(exportResult.Body.String(), "SQLite format 3") {
		t.Fatalf("admin export status=%d", exportResult.Code)
	}

	logout := httptest.NewRecorder()
	handler.ServeHTTP(logout, adminRequest(http.MethodPost, "/admin/logout", cookie))
	if logout.Code != http.StatusSeeOther {
		t.Fatalf("logout status=%d", logout.Code)
	}
	response := logout.Result()
	defer response.Body.Close()
	_, _ = io.Copy(io.Discard, response.Body)
}
