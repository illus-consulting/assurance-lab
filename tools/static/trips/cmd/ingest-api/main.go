// The ingest API accepts GPS points from a driver's phone and queues them.
// It never stores or reads raw points itself. See api/openapi.json.
package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"lab.example/trips/internal/session"
	"lab.example/trips/processor"
)

type point struct {
	PointID    string  `json:"point_id"`
	DriverID   string  `json:"driver_id"`
	Lat        float64 `json:"lat"`
	Lon        float64 `json:"lon"`
	RecordedAt string  `json:"recorded_at"`
}

type message struct {
	Kind     string `json:"kind"`
	Point    *point `json:"point,omitempty"`
	DriverID string `json:"driver_id,omitempty"`
}

var queueDir, secret, origin = os.Getenv("QUEUE_DIR"), os.Getenv("SESSION_SECRET"), os.Getenv("ALLOWED_ORIGIN")

func enqueue(name string, m message) error {
	data, _ := json.Marshal(m)
	tmp := filepath.Join(queueDir, ".tmp-"+name)
	if err := os.WriteFile(tmp, data, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(queueDir, fmt.Sprintf("%d-%s.json", time.Now().UnixNano(), name)))
}

func driver(w http.ResponseWriter, r *http.Request) (string, bool) {
	w.Header().Set("Access-Control-Allow-Origin", origin)
	w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type")
	w.Header().Set("Access-Control-Allow-Methods", "POST, DELETE, OPTIONS")
	if r.Method == http.MethodOptions {
		w.WriteHeader(http.StatusNoContent)
		return "", false
	}
	id, ok := session.Driver(secret, strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer "))
	if !ok {
		http.Error(w, "no valid driver session", http.StatusUnauthorized)
	}
	return id, ok
}

func main() {
	http.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "ok") })
	http.HandleFunc("/points", func(w http.ResponseWriter, r *http.Request) {
		id, ok := driver(w, r)
		if !ok {
			return
		}
		var p point
		if r.Method != http.MethodPost || json.NewDecoder(r.Body).Decode(&p) != nil {
			http.Error(w, "send one GPS point as JSON with POST", http.StatusBadRequest)
			return
		}
		_, badTime := time.Parse(time.RFC3339, p.RecordedAt)
		if p.PointID == "" || strings.ContainsAny(p.PointID, "/\\.") || p.Lat < -90 || p.Lat > 90 || p.Lon < -180 || p.Lon > 180 || badTime != nil {
			http.Error(w, "the point is not valid", http.StatusBadRequest)
			return
		}
		if p.DriverID != id {
			http.Error(w, "the point belongs to another driver", http.StatusForbidden)
			return
		}
		if err := enqueue(p.PointID, message{Kind: "point", Point: &p}); err != nil {
			http.Error(w, "could not queue the point", http.StatusInternalServerError)
			return
		}
		processor.Log("queued", p.PointID, "")
		w.WriteHeader(http.StatusAccepted)
	})
	http.HandleFunc("/drivers/", func(w http.ResponseWriter, r *http.Request) {
		id, ok := driver(w, r)
		if !ok {
			return
		}
		if r.Method != http.MethodDelete || r.URL.Path != "/drivers/"+id+"/points" {
			http.Error(w, "a driver can only delete their own points", http.StatusForbidden)
			return
		}
		if err := enqueue("delete-"+id, message{Kind: "delete", DriverID: id}); err != nil {
			http.Error(w, "could not queue the request", http.StatusInternalServerError)
			return
		}
		processor.Log("deletion-queued", "", "")
		w.WriteHeader(http.StatusAccepted)
	})
	addr := ":8081"
	if v := os.Getenv("LISTEN"); v != "" {
		addr = v
	}
	if err := http.ListenAndServe(addr, nil); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
