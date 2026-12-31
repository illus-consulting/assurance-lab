// Package risk estimates the chance that a component fails soon.
package risk

// Inputs come from trip facts.
type Inputs struct {
	OdometerKm      int
	HighwayPermille int // share of distance driven on highways, in thousandths
	OpenRecalls     int
}

func clamp(x, lo, hi int) int {
	return max(lo, min(hi, x))
}

// Score returns a failure risk in thousandths, from 0 to 1000. It never falls as mileage rises.
// lean/Risk.lean models this function. Change both together.
func Score(in Inputs) int {
	km := max(0, in.OdometerKm)
	recalls := max(0, in.OpenRecalls)
	wear := min(1000, km/300)
	city := (1000 - clamp(in.HighwayPermille, 0, 1000)) / 10
	return min(1000, wear*(800+city)/1000+100*recalls)
}
