package deletion

// Policy-owned. The gate copies this file next to the deletion code, runs the real Store
// through a fixed schedule and records what it did after every step.
// TLC then checks that each recorded step is one tla/Deletion.tla allows.

import (
	"encoding/json"
	"os"
	"sort"
	"testing"
)

type deletionStep struct {
	Action    string   `json:"action"`
	Queue     []string `json:"queue"`
	Inflight  []string `json:"inflight"`
	Raw       []string `json:"raw"`
	Requested bool     `json:"requested"`
	Swept     bool     `json:"swept"`
}

func TestPolicyDeletionTrace(t *testing.T) {
	out := os.Getenv("TRACE_OUT")
	if out == "" {
		t.Skip("TRACE_OUT is not set")
	}
	points := []string{"p1", "p2"}
	s := New()
	queue := map[string]bool{"p1": true, "p2": true}
	inflight := map[string]bool{}
	swept := false
	keys := func(m map[string]bool) []string {
		ks := []string{}
		for k, v := range m {
			if v {
				ks = append(ks, k)
			}
		}
		sort.Strings(ks)
		return ks
	}
	steps := []deletionStep{}
	record := func(action string) {
		steps = append(steps, deletionStep{Action: action, Queue: keys(queue), Inflight: keys(inflight), Raw: keys(s.raw), Requested: s.requested, Swept: swept})
	}
	take := func(id string) {
		delete(queue, id)
		inflight[id] = true
		record("take " + id)
	}
	store := func(id string) {
		delete(inflight, id)
		s.Put(id)
		record("store " + id)
	}

	record("start")
	take("p1")
	store("p1")
	take("p2")
	s.RequestDelete()
	record("request deletion")
	s.Sweep()
	queue = map[string]bool{}
	swept = true
	record("sweep")
	store("p2")

	data, err := json.MarshalIndent(map[string]interface{}{"points": points, "constants": map[string]int{}, "steps": steps}, "", " ")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(out, data, 0o644); err != nil {
		t.Fatal(err)
	}
}
