package geo

import (
	"math"
	"testing"
)

func TestKm(t *testing.T) {
	if d := Km(33.9, -117.5, 33.9, -117.5); d != 0 {
		t.Fatalf("same point is %v km apart", d)
	}
	if d := Km(0, 0, 0, 1); math.Abs(d-111.19) > 0.1 {
		t.Fatalf("one degree of longitude at the equator = %v km", d)
	}
}
