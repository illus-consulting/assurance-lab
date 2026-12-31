package processor

// Policy-owned. The gate copies this file next to the processor, runs the real code
// through a fixed schedule and records what it did after every step.
// TLC then checks that each recorded step is one tla/TripCount.tla allows.

import (
	"encoding/json"
	"os"
	"sort"
	"testing"
)

type traceStep struct {
	Action     string            `json:"action"`
	State      map[string]string `json:"state"`
	Counted    map[string]int    `json:"counted"`
	Seen       []string          `json:"seen"`
	Deliveries map[string]int    `json:"deliveries"`
}

func TestPolicyTrace(t *testing.T) {
	out := os.Getenv("TRACE_OUT")
	if out == "" {
		t.Skip("TRACE_OUT is not set")
	}
	points := []string{"p1", "p2"}
	p := New()
	state := map[string]string{"p1": "queued", "p2": "queued"}
	deliveries := map[string]int{"p1": 0, "p2": 0}
	steps := []traceStep{}
	record := func(action string) {
		s := traceStep{Action: action, State: map[string]string{}, Counted: map[string]int{}, Seen: []string{}, Deliveries: map[string]int{}}
		for _, id := range points {
			s.State[id] = state[id]
			s.Counted[id] = int(p.TripKm("trip-" + id))
			s.Deliveries[id] = deliveries[id]
			if p.seen[id] {
				s.Seen = append(s.Seen, id)
			}
		}
		sort.Strings(s.Seen)
		steps = append(steps, s)
	}
	deliver := func(id string) {
		state[id] = "inflight"
		deliveries[id]++
		record("deliver " + id)
	}
	handle := func(id string) {
		if p.Handle(Point{ID: id, TripID: "trip-" + id, Km: 1}) {
			state[id] = "counted"
		} else {
			state[id] = "acked"
		}
		record("handle " + id)
	}
	ack := func(id string) {
		p.Ack(id)
		state[id] = "acked"
		record("ack " + id)
	}
	crash := func(id string) {
		state[id] = "queued"
		record("crash before ack of " + id)
	}

	record("start")
	deliver("p1")
	handle("p1")
	crash("p1")
	deliver("p1")
	handle("p1")
	deliver("p2")
	handle("p2")
	ack("p2")

	data, err := json.MarshalIndent(map[string]interface{}{
		"points": points, "constants": map[string]int{"MaxDeliveries": 2}, "steps": steps}, "", " ")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(out, data, 0o644); err != nil {
		t.Fatal(err)
	}
}
