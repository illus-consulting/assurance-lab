package lowering

import "testing"

func TestCoarsenIsIdempotent(t *testing.T) {
	for _, x := range []int{0, 1, 999, 1000, 3391234, -1, -999, -1000, -11742001} {
		if once := Coarsen(x); Coarsen(once) != once {
			t.Fatalf("Coarsen(%d) = %d is not stable", x, once)
		}
	}
}

func TestPointsInOneCellShareAName(t *testing.T) {
	if Cell(3391234, -11742001) != Cell(3391999, -11742999) {
		t.Fatal("two points in one cell got different names")
	}
	if Cell(3391234, -11742001) == Cell(3392000, -11742001) {
		t.Fatal("points in different cells got the same name")
	}
}
