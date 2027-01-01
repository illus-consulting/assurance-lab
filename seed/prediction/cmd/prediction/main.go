// The prediction service scores failure risk for a vehicle.
// It reads trip facts and the vehicles store. It has no access to raw GPS points.
package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"

	"lab.example/prediction/risk"
)

type vehicle struct {
	VehicleID  string  `json:"vehicle_id"`
	DriverID   string  `json:"driver_id"`
	Make       string  `json:"make"`
	Model      string  `json:"model"`
	ModelYear  int     `json:"model_year"`
	OdometerKm float64 `json:"odometer_km"`
}

type recall struct {
	Make      string `json:"make"`
	Model     string `json:"model"`
	ModelYear int    `json:"model_year"`
	Component string `json:"component"`
}

type fact struct {
	DriverID   string  `json:"driver_id"`
	DistanceKm float64 `json:"distance_km"`
	RoadType   string  `json:"road_type"`
}

type score struct {
	VehicleID string  `json:"vehicle_id"`
	Component string  `json:"component"`
	Risk      float64 `json:"risk"`
}

var components = []string{"brakes", "battery", "tires", "suspension"}

func load(path string, v interface{}) {
	if data, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(data, v)
	}
}

func main() {
	vehiclesDir, factsDir, token := os.Getenv("VEHICLES_DIR"), os.Getenv("FACTS_DIR"), os.Getenv("INTERNAL_TOKEN")
	http.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "ok") })
	http.HandleFunc("/risk", func(w http.ResponseWriter, r *http.Request) {
		if token == "" || r.Header.Get("X-Internal-Token") != token {
			http.Error(w, "internal callers only", http.StatusUnauthorized)
			return
		}
		var vehicles []vehicle
		var recalls []recall
		var facts []fact
		load(filepath.Join(vehiclesDir, "vehicles.json"), &vehicles)
		load(filepath.Join(vehiclesDir, "recalls.json"), &recalls)
		load(filepath.Join(factsDir, "trip_facts.json"), &facts)
		out := []score{}
		for _, v := range vehicles {
			if v.VehicleID != r.URL.Query().Get("vehicle_id") {
				continue
			}
			total, highway := 0.0, 0.0
			for _, f := range facts {
				if f.DriverID != v.DriverID {
					continue
				}
				total += f.DistanceKm
				if f.RoadType == "highway" {
					highway += f.DistanceKm
				} else if f.RoadType == "mixed" {
					highway += f.DistanceKm / 2
				}
			}
			share := 0
			if total > 0 {
				share = int(highway / total * 1000)
			}
			for _, c := range components {
				open := 0
				for _, rc := range recalls {
					if rc.Make == v.Make && rc.Model == v.Model && rc.ModelYear == v.ModelYear && rc.Component == c {
						open++
					}
				}
				s := risk.Score(risk.Inputs{OdometerKm: int(v.OdometerKm + total), HighwayPermille: share, OpenRecalls: open})
				out = append(out, score{VehicleID: v.VehicleID, Component: c, Risk: float64(s) / 1000})
			}
		}
		data, _ := json.MarshalIndent(out, "", " ")
		_ = os.WriteFile(filepath.Join(vehiclesDir, "risk_scores.json"), data, 0o644)
		println(`{"event":"scored","vehicle_id":"` + r.URL.Query().Get("vehicle_id") + `"}`)
		w.Header().Set("Content-Type", "application/json")
		w.Write(data)
	})
	addr := ":8082"
	if v := os.Getenv("LISTEN"); v != "" {
		addr = v
	}
	if err := http.ListenAndServe(addr, nil); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
