package processor

import "testing"

func TestEachPointCountsOnce(t *testing.T) {
	p := New()
	a := Point{ID: "p-1", TripID: "t-1", Km: 1.5}
	b := Point{ID: "p-2", TripID: "t-1", Km: 2.0}
	p.Handle(a)
	p.Ack(a.ID)
	p.Handle(b)
	p.Ack(b.ID)
	if got := p.TripKm("t-1"); got != 3.5 {
		t.Fatalf("trip distance = %v, want 3.5", got)
	}
}

func TestRedeliveryAfterAckIsIgnored(t *testing.T) {
	p := New()
	a := Point{ID: "p-1", TripID: "t-1", Km: 1.5}
	p.Handle(a)
	p.Ack(a.ID)
	if p.Handle(a) {
		t.Fatal("a redelivered point was counted again")
	}
	if got := p.TripKm("t-1"); got != 1.5 {
		t.Fatalf("trip distance = %v, want 1.5", got)
	}
}
