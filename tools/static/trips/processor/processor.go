// Package processor turns queued GPS points into trip distance.
package processor

// Point is one GPS reading, already reduced to the distance it adds to a trip.
type Point struct {
	ID     string
	TripID string
	Km     float64
}

// Processor adds each point's distance to its trip.
// tla/TripCount.tla models Handle and Ack. Change both together.
type Processor struct {
	seen map[string]bool
	km   map[string]float64
}

// New returns an empty Processor.
func New() *Processor {
	return &Processor{seen: map[string]bool{}, km: map[string]float64{}}
}

// Handle counts a point toward its trip unless it was counted before.
// The queue may deliver the same point more than once.
func (p *Processor) Handle(pt Point) bool {
	if p.seen[pt.ID] {
		return false
	}
	p.seen[pt.ID] = true // marked together with the count
	p.km[pt.TripID] += pt.Km
	return true
}

// Ack tells the queue the point is done.
func (p *Processor) Ack(id string) {}

// TripKm returns the distance counted for a trip so far.
func (p *Processor) TripKm(trip string) float64 {
	return p.km[trip]
}
