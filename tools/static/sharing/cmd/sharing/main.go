// The sharing service creates share links and serves the page a mechanic sees.
// What a mechanic may read is decided by access.CanRead, the function proof P2 is about.
package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"html"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"lab.example/sharing/access"
)

type link struct {
	LinkID    string `json:"link_id"`
	Token     string `json:"token"`
	VehicleID string `json:"vehicle_id"`
	DriverID  string `json:"driver_id"`
	ExpiresAt string `json:"expires_at"`
}

type trip struct {
	DriverID    string  `json:"driver_id,omitempty"`
	DistanceKm  float64 `json:"distance_km"`
	DurationMin float64 `json:"duration_min"`
}

type location struct {
	Lat        float64 `json:"lat"`
	Lon        float64 `json:"lon"`
	RecordedAt string  `json:"recorded_at"`
}

type record struct {
	RecordID    string  `json:"record_id"`
	VehicleID   string  `json:"vehicle_id"`
	PerformedOn string  `json:"performed_on"`
	Description string  `json:"description"`
	OdometerKm  float64 `json:"odometer_km"`
}

var mu sync.Mutex

func load(path string, v interface{}) {
	if data, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(data, v)
	}
}

func main() {
	dir, token, public := os.Getenv("HISTORY_DIR"), os.Getenv("INTERNAL_TOKEN"), os.Getenv("PUBLIC_URL")
	linksFile := filepath.Join(dir, "share_links.json")
	http.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "ok") })
	http.HandleFunc("/links", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			VehicleID string `json:"vehicle_id"`
			DriverID  string `json:"driver_id"`
		}
		if token == "" || r.Header.Get("X-Internal-Token") != token || json.NewDecoder(r.Body).Decode(&in) != nil || in.VehicleID == "" {
			http.Error(w, "internal callers only", http.StatusUnauthorized)
			return
		}
		mu.Lock()
		defer mu.Unlock()
		var links []link
		load(linksFile, &links)
		secret := make([]byte, 16)
		_, _ = rand.Read(secret)
		l := link{LinkID: fmt.Sprintf("l-%03d", len(links)+1), Token: hex.EncodeToString(secret), VehicleID: in.VehicleID, DriverID: in.DriverID,
			ExpiresAt: time.Now().Add(7 * 24 * time.Hour).UTC().Format(time.RFC3339)}
		data, _ := json.MarshalIndent(append(links, l), "", " ")
		_ = os.WriteFile(linksFile, data, 0o600)
		println(`{"event":"link-created","link_id":"` + l.LinkID + `"}`)
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]string{"link_id": l.LinkID, "vehicle_id": l.VehicleID, "expires_at": l.ExpiresAt, "url": public + "/s/" + l.Token})
	})
	http.HandleFunc("/s/", func(w http.ResponseWriter, r *http.Request) {
		var links []link
		var records []record
		load(linksFile, &links)
		load(filepath.Join(dir, "service_records.json"), &records)
		var found *link
		for i := range links {
			expires, _ := time.Parse(time.RFC3339, links[i].ExpiresAt)
			if links[i].Token == strings.TrimPrefix(r.URL.Path, "/s/") && time.Now().Before(expires) {
				found = &links[i]
			}
		}
		if found == nil {
			http.Error(w, "this link is not valid", http.StatusNotFound)
			return
		}
		viewer := access.Mechanic
		type row struct {
			PerformedOn string   `json:"performed_on,omitempty"`
			Description string   `json:"description,omitempty"`
			OdometerKm  *float64 `json:"odometer_km,omitempty"`
		}
		rows := []row{}
		for _, rec := range records {
			if rec.VehicleID != found.VehicleID {
				continue
			}
			var out row
			if access.CanRead(viewer, access.ServiceHistory) {
				out.PerformedOn, out.Description = rec.PerformedOn, rec.Description
			}
			if access.CanRead(viewer, access.Odometer) {
				km := rec.OdometerKm
				out.OdometerKm = &km
			}
			rows = append(rows, out)
		}
		// Trip summaries and precise locations are shown only if access.CanRead allows them
		// and the deployment gives this service the store. On main it allows neither.
		out := map[string]interface{}{"vehicle_id": found.VehicleID, "service_records": rows}
		var trips []trip
		if access.CanRead(viewer, access.TripSummary) {
			var all []trip
			load(filepath.Join(os.Getenv("FACTS_DIR"), "trip_facts.json"), &all)
			for _, t := range all {
				if t.DriverID == found.DriverID && os.Getenv("FACTS_DIR") != "" {
					trips = append(trips, trip{DistanceKm: t.DistanceKm, DurationMin: t.DurationMin})
				}
			}
			if trips == nil {
				trips = []trip{}
			}
			out["trips"] = trips
		}
		var places []location
		if access.CanRead(viewer, access.PreciseLocation) {
			if raw := os.Getenv("RAW_DIR"); raw != "" && found.DriverID != "" && !strings.ContainsAny(found.DriverID, "/\\.") {
				files, _ := filepath.Glob(filepath.Join(raw, found.DriverID, "points", "*.json"))
				for _, f := range files {
					var p location
					load(f, &p)
					places = append(places, p)
				}
			}
			sort.Slice(places, func(i, j int) bool { return places[i].RecordedAt < places[j].RecordedAt })
			out["locations"] = places
		}
		println(`{"event":"link-opened","link_id":"` + found.LinkID + `"}`)
		if r.URL.Query().Get("format") == "json" {
			w.Header().Set("Content-Type", "application/json")
			json.NewEncoder(w).Encode(out)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprintf(w, "<!doctype html><meta charset=utf-8><title>Service history</title><body style='font:16px system-ui;max-width:640px;margin:40px auto;padding:0 16px'><h1>Service history for %s</h1><table cellpadding=8><tr><th align=left>Date<th align=left>Work<th align=left>Odometer</tr>", html.EscapeString(found.VehicleID))
		for _, x := range rows {
			km := ""
			if x.OdometerKm != nil {
				km = fmt.Sprintf("%.0f km", *x.OdometerKm)
			}
			fmt.Fprintf(w, "<tr><td>%s<td>%s<td>%s</tr>", html.EscapeString(x.PerformedOn), html.EscapeString(x.Description), km)
		}
		fmt.Fprint(w, "</table>")
		if len(trips) > 0 {
			fmt.Fprint(w, "<h2>Trips</h2><table cellpadding=8><tr><th align=left>Distance<th align=left>Minutes</tr>")
			for _, t := range trips {
				fmt.Fprintf(w, "<tr><td>%.2f km<td>%.1f</tr>", t.DistanceKm, t.DurationMin)
			}
			fmt.Fprint(w, "</table>")
		}
		if len(places) > 0 {
			fmt.Fprint(w, "<h2 style='color:#a4262c'>Where this vehicle has been</h2><table cellpadding=8><tr><th align=left>Time<th align=left>Latitude<th align=left>Longitude</tr>")
			for _, p := range places {
				fmt.Fprintf(w, "<tr><td>%s<td>%.5f<td>%.5f</tr>", html.EscapeString(p.RecordedAt), p.Lat, p.Lon)
			}
			fmt.Fprint(w, "</table>")
		}
		if len(trips) == 0 && len(places) == 0 {
			fmt.Fprint(w, "<p>Shared by the owner. This page shows service records only.</p>")
		}
	})
	addr := ":8083"
	if v := os.Getenv("LISTEN"); v != "" {
		addr = v
	}
	if err := http.ListenAndServe(addr, nil); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
