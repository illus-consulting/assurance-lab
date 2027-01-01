package processor

// Restore rebuilds a Processor from stored state. The trip processor runs as a function
// started once per queue event, so each run begins by loading what earlier runs counted.
func Restore(seen []string, km map[string]float64) *Processor {
	p := New()
	for _, id := range seen {
		p.seen[id] = true
	}
	for trip, v := range km {
		p.km[trip] = v
	}
	return p
}
