// The trip processor runs once per queue event and then exits.
// It is the only code that reads or writes the raw points store.
package main

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"lab.example/trips/deletion"
	"lab.example/trips/internal/geo"
	"lab.example/trips/lowering"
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
	Point    *point `json:"point"`
	DriverID string `json:"driver_id"`
}

// timing is kept beside the raw points. It never leaves the raw points store.
type timing struct {
	Km      float64 `json:"km"`
	StartAt int64   `json:"start_at"`
	LastAt  int64   `json:"last_at"`
}

type state struct {
	DeleteRequested bool               `json:"delete_requested"`
	Last            *point             `json:"last"`
	TripSeq         int                `json:"trip_seq"`
	CurrentTrip     string             `json:"current_trip"`
	Trips           map[string]*timing `json:"trips"`
}

// fact is one row of trip_facts, as published in contracts/trip-facts.json.
type fact struct {
	TripID      string  `json:"trip_id"`
	DriverID    string  `json:"driver_id"`
	DistanceKm  float64 `json:"distance_km"`
	DurationMin float64 `json:"duration_min"`
	RoadType    string  `json:"road_type"`
	ClimateZone string  `json:"climate_zone"`
	StartCell   string  `json:"start_cell"`
	Business    bool    `json:"business"`
}

const tripGapSeconds = 300

func load(path string, v interface{}) {
	if data, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(data, v)
	}
}

func save(path string, v interface{}) {
	data, _ := json.MarshalIndent(v, "", " ")
	must(os.WriteFile(path+".tmp", data, 0o644))
	must(os.Rename(path+".tmp", path))
}

func must(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func round(x float64, places int) float64 {
	m := math.Pow(10, float64(places))
	return math.Round(x*m) / m
}

func main() {
	if len(os.Args) != 2 {
		must(fmt.Errorf("usage: trip-processor <message file>"))
	}
	var m message
	data, err := os.ReadFile(os.Args[1])
	must(err)
	must(json.Unmarshal(data, &m))
	rawDir, factsFile := os.Getenv("RAW_DIR"), filepath.Join(os.Getenv("FACTS_DIR"), "trip_facts.json")
	id := m.DriverID
	if m.Kind == "point" {
		id = m.Point.DriverID
	}
	if id == "" || strings.ContainsAny(id, "/\\.") {
		must(fmt.Errorf("message has no usable driver id"))
	}
	pointsDir := filepath.Join(rawDir, id, "points")
	must(os.MkdirAll(pointsDir, 0o755))
	statePath := filepath.Join(rawDir, id, "state.json")
	st := state{Trips: map[string]*timing{}}
	load(statePath, &st)
	var stored []string
	entries, _ := os.ReadDir(pointsDir)
	for _, e := range entries {
		stored = append(stored, strings.TrimSuffix(e.Name(), ".json"))
	}
	store := deletion.Restore(stored, st.DeleteRequested)

	if m.Kind == "delete" {
		store.RequestDelete()
		store.Sweep()
		for _, pid := range stored {
			if !store.Has(pid) {
				must(os.Remove(filepath.Join(pointsDir, pid+".json")))
			}
		}
		st.DeleteRequested, st.Last, st.CurrentTrip = true, nil, ""
		save(statePath, st)
		processor.Log("deleted", "", "")
		return
	}

	p := *m.Point
	at, err := time.Parse(time.RFC3339, p.RecordedAt)
	must(err)
	km := map[string]float64{}
	for trip, t := range st.Trips {
		km[trip] = t.Km
	}
	proc := processor.Restore(stored, km)
	trip, step := st.CurrentTrip, 0.0
	newTrip := st.Last == nil
	if !newTrip {
		last, _ := time.Parse(time.RFC3339, st.Last.RecordedAt)
		gap := at.Unix() - last.Unix()
		newTrip = gap < 0 || gap > tripGapSeconds
		if !newTrip {
			step = geo.Km(st.Last.Lat, st.Last.Lon, p.Lat, p.Lon)
		}
	}
	if newTrip {
		trip = fmt.Sprintf("t-%s-%04d", id, st.TripSeq+1)
	}
	if !proc.Handle(processor.Point{ID: p.PointID, TripID: trip, Km: step}) {
		processor.Log("skipped-duplicate", p.PointID, "")
		return
	}
	store.Put(p.PointID)
	if !store.Has(p.PointID) {
		processor.Log("dropped-after-deletion", p.PointID, "")
		return
	}
	save(filepath.Join(pointsDir, p.PointID+".json"), p)
	if newTrip {
		st.TripSeq++
		st.Trips[trip] = &timing{StartAt: at.Unix()}
	}
	st.CurrentTrip, st.Last = trip, &p
	st.Trips[trip].Km, st.Trips[trip].LastAt = proc.TripKm(trip), at.Unix()
	save(statePath, st)

	var facts []fact
	load(factsFile, &facts)
	t := st.Trips[trip]
	minutes := float64(t.LastAt-t.StartAt) / 60
	road := "mixed"
	if minutes > 0 {
		if speed := t.Km / (minutes / 60); speed > 70 {
			road = "highway"
		} else if speed < 35 {
			road = "city"
		}
	}
	zone := "temperate"
	if lat := math.Abs(p.Lat); lat < 25 {
		zone = "hot"
	} else if lat >= 45 {
		zone = "cold"
	}
	row := fact{TripID: trip, DriverID: id, DistanceKm: round(t.Km, 3), DurationMin: round(minutes, 1), RoadType: road, ClimateZone: zone}
	found := false
	for i := range facts {
		if facts[i].TripID == trip {
			row.StartCell, row.Business = facts[i].StartCell, facts[i].Business
			facts[i], found = row, true
		}
	}
	if !found {
		row.StartCell = lowering.Cell(int(math.Round(p.Lat*100000)), int(math.Round(p.Lon*100000)))
		facts = append(facts, row)
	}
	sort.Slice(facts, func(i, j int) bool { return facts[i].TripID < facts[j].TripID })
	save(factsFile, facts)
	processor.Log("counted", p.PointID, trip)
}
