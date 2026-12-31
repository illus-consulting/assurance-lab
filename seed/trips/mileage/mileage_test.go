package mileage

import "testing"

func TestSplitAddsUp(t *testing.T) {
	b, p, total := Split([]Trip{{12000, true}, {3500, false}, {800, true}})
	if b != 12800 || p != 3500 || total != 16300 {
		t.Fatalf("Split = %d, %d, %d", b, p, total)
	}
}
