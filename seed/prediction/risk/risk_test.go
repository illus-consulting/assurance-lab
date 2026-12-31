package risk

import "testing"

func TestScoreStaysBetweenZeroAndOneThousand(t *testing.T) {
	for _, in := range []Inputs{{}, {OdometerKm: 900000000, OpenRecalls: 50}, {OdometerKm: -5, HighwayPermille: 7000}, {OdometerKm: 5000000, HighwayPermille: 1000}} {
		if s := Score(in); s < 0 || s > 1000 {
			t.Fatalf("Score(%+v) = %v", in, s)
		}
	}
}

func TestScoreNeverFallsAsMileageRises(t *testing.T) {
	prev := -1
	for km := 0; km <= 500000; km += 5000 {
		s := Score(Inputs{OdometerKm: km, OpenRecalls: 1})
		if s < prev {
			t.Fatalf("risk fell from %v to %v at %v km", prev, s, km)
		}
		prev = s
	}
}
