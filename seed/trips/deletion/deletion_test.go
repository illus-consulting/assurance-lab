package deletion

import "testing"

func TestSweepRemovesStoredPoints(t *testing.T) {
	s := New()
	s.Put("p-1")
	s.Put("p-2")
	s.RequestDelete()
	s.Sweep()
	if s.Len() != 0 {
		t.Fatalf("%d points left after deletion", s.Len())
	}
}
