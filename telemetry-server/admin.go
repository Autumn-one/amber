package main

import (
	"embed"
	"io/fs"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const adminCookieName = "amber_admin"

var adminMachineQuery = regexp.MustCompile(`^[A-Za-z0-9_-]{0,68}$`)

//go:embed web/*
var adminAssets embed.FS

func adminSecurityHeaders(writer http.ResponseWriter) {
	writer.Header().Set("Cache-Control", "no-store")
	writer.Header().Set(
		"Content-Security-Policy",
		"default-src 'self'; script-src 'self'; style-src 'self'; "+
			"connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'",
	)
	writer.Header().Set("Referrer-Policy", "no-referrer")
	writer.Header().Set("X-Content-Type-Options", "nosniff")
	writer.Header().Set("X-Frame-Options", "DENY")
}

func serveEmbedded(writer http.ResponseWriter, name, contentType string) {
	adminSecurityHeaders(writer)
	content, err := fs.ReadFile(adminAssets, "web/"+name)
	if err != nil {
		http.Error(writer, "asset not found", http.StatusNotFound)
		return
	}
	writer.Header().Set("Content-Type", contentType)
	_, _ = writer.Write(content)
}

func (server *APIServer) adminPage(writer http.ResponseWriter, request *http.Request) {
	if request.URL.Path != "/admin/" {
		http.NotFound(writer, request)
		return
	}
	if !server.authorised(request) {
		http.Redirect(writer, request, "/admin/login", http.StatusSeeOther)
		return
	}
	serveEmbedded(writer, "admin.html", "text/html; charset=utf-8")
}

func (server *APIServer) adminDevicePage(writer http.ResponseWriter, request *http.Request) {
	if request.URL.Path != "/admin/device" {
		http.NotFound(writer, request)
		return
	}
	if !server.authorised(request) {
		http.Redirect(writer, request, "/admin/login", http.StatusSeeOther)
		return
	}
	serveEmbedded(writer, "device.html", "text/html; charset=utf-8")
}

func (server *APIServer) adminLogin(writer http.ResponseWriter, request *http.Request) {
	switch request.Method {
	case http.MethodGet:
		if server.authorised(request) {
			http.Redirect(writer, request, "/admin/", http.StatusSeeOther)
			return
		}
		serveEmbedded(writer, "login.html", "text/html; charset=utf-8")
	case http.MethodPost:
		request.Body = http.MaxBytesReader(writer, request.Body, 4096)
		if err := request.ParseForm(); err != nil {
			http.Redirect(writer, request, "/admin/login?error=1", http.StatusSeeOther)
			return
		}
		provided := strings.TrimSpace(request.FormValue("token"))
		if len(provided) != len(server.adminToken) ||
			subtleTokenCompare(provided, server.adminToken) == false {
			time.Sleep(350 * time.Millisecond)
			http.Redirect(writer, request, "/admin/login?error=1", http.StatusSeeOther)
			return
		}
		http.SetCookie(writer, &http.Cookie{
			Name:     adminCookieName,
			Value:    server.cookieValue,
			Path:     "/admin",
			MaxAge:   12 * 60 * 60,
			HttpOnly: true,
			Secure:   request.TLS != nil || server.secureCookie,
			SameSite: http.SameSiteStrictMode,
		})
		http.Redirect(writer, request, "/admin/", http.StatusSeeOther)
	default:
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
	}
}

func subtleTokenCompare(first, second string) bool {
	if len(first) != len(second) {
		return false
	}
	var difference byte
	for index := range len(first) {
		difference |= first[index] ^ second[index]
	}
	return difference == 0
}

func (server *APIServer) adminLogout(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodPost {
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
		return
	}
	http.SetCookie(writer, &http.Cookie{
		Name:     adminCookieName,
		Value:    "",
		Path:     "/admin",
		MaxAge:   -1,
		HttpOnly: true,
		Secure:   request.TLS != nil || server.secureCookie,
		SameSite: http.SameSiteStrictMode,
	})
	http.Redirect(writer, request, "/admin/login", http.StatusSeeOther)
}

func (server *APIServer) requireAdminJSON(writer http.ResponseWriter, request *http.Request) bool {
	adminSecurityHeaders(writer)
	if !server.authorised(request) {
		writeJSON(writer, http.StatusUnauthorized, map[string]string{"error": "unauthorised"})
		return false
	}
	if request.Method != http.MethodGet {
		writeJSON(writer, http.StatusMethodNotAllowed, map[string]string{"error": "method not allowed"})
		return false
	}
	return true
}

func (server *APIServer) adminOverview(writer http.ResponseWriter, request *http.Request) {
	if !server.requireAdminJSON(writer, request) {
		return
	}
	overview, err := server.store.Overview(time.Now().UTC())
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read overview failed"})
		return
	}
	writeJSON(writer, http.StatusOK, overview)
}

func queryInteger(request *http.Request, name string, fallback int) (int, error) {
	value := request.URL.Query().Get(name)
	if value == "" {
		return fallback, nil
	}
	return strconv.Atoi(value)
}

func (server *APIServer) adminSessions(writer http.ResponseWriter, request *http.Request) {
	if !server.requireAdminJSON(writer, request) {
		return
	}
	limit, err := queryInteger(request, "limit", 50)
	if err != nil {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid limit"})
		return
	}
	offset, err := queryInteger(request, "offset", 0)
	if err != nil {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid offset"})
		return
	}
	filter := SessionFilter{
		MachineCode:  strings.TrimSpace(request.URL.Query().Get("machine")),
		ExactMachine: request.URL.Query().Get("exact_machine") == "1",
		Version:      strings.TrimSpace(request.URL.Query().Get("version")),
		ExitKind:     strings.TrimSpace(request.URL.Query().Get("exit_kind")),
		Limit:        limit,
		Offset:       offset,
	}
	exactMachine := request.URL.Query().Get("exact_machine")
	if (exactMachine != "" && exactMachine != "1") ||
		!adminMachineQuery.MatchString(filter.MachineCode) ||
		(filter.ExactMachine && !machineCodePattern.MatchString(filter.MachineCode)) ||
		len(filter.Version) > 128 {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid filter"})
		return
	}
	if filter.ExitKind != "" && !allowedExitKinds[filter.ExitKind] {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid exit kind"})
		return
	}
	page, err := server.store.QuerySessions(filter)
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read sessions failed"})
		return
	}
	writeJSON(writer, http.StatusOK, page)
}

func (server *APIServer) adminDevices(writer http.ResponseWriter, request *http.Request) {
	if !server.requireAdminJSON(writer, request) {
		return
	}
	limit, err := queryInteger(request, "limit", 50)
	if err != nil {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid limit"})
		return
	}
	offset, err := queryInteger(request, "offset", 0)
	if err != nil {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid offset"})
		return
	}
	filter := DeviceFilter{
		MachineCode: strings.TrimSpace(request.URL.Query().Get("machine")),
		Limit:       limit,
		Offset:      offset,
	}
	if !adminMachineQuery.MatchString(filter.MachineCode) {
		writeJSON(writer, http.StatusBadRequest, map[string]string{"error": "invalid filter"})
		return
	}
	page, err := server.store.QueryDevices(filter)
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "read devices failed"})
		return
	}
	writeJSON(writer, http.StatusOK, page)
}

func (server *APIServer) adminExport(writer http.ResponseWriter, request *http.Request) {
	server.handleExport(writer, request)
}

func (server *APIServer) registerAdminRoutes(mux *http.ServeMux) {
	mux.HandleFunc("/admin", func(writer http.ResponseWriter, request *http.Request) {
		http.Redirect(writer, request, "/admin/", http.StatusMovedPermanently)
	})
	mux.HandleFunc("/admin/device", server.adminDevicePage)
	mux.HandleFunc("/admin/", server.adminPage)
	mux.HandleFunc("/admin/login", server.adminLogin)
	mux.HandleFunc("/admin/logout", server.adminLogout)
	mux.HandleFunc("/admin/api/overview", server.adminOverview)
	mux.HandleFunc("/admin/api/devices", server.adminDevices)
	mux.HandleFunc("/admin/api/sessions", server.adminSessions)
	mux.HandleFunc("/admin/api/export", server.adminExport)
	mux.HandleFunc("/admin/assets/admin.css", func(writer http.ResponseWriter, _ *http.Request) {
		serveEmbedded(writer, "admin.css", "text/css; charset=utf-8")
	})
	mux.HandleFunc("/admin/assets/admin.js", func(writer http.ResponseWriter, _ *http.Request) {
		serveEmbedded(writer, "admin.js", "text/javascript; charset=utf-8")
	})
	mux.HandleFunc("/admin/assets/device.js", func(writer http.ResponseWriter, _ *http.Request) {
		serveEmbedded(writer, "device.js", "text/javascript; charset=utf-8")
	})
	mux.HandleFunc("/admin/assets/login.js", func(writer http.ResponseWriter, _ *http.Request) {
		serveEmbedded(writer, "login.js", "text/javascript; charset=utf-8")
	})
}
