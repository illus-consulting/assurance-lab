package risk

// Policy-owned. The gate copies this file in and gives it what lean/Risk.lean says
// across a grid of inputs. The Go function must agree on each one.

import (
	"bufio"
	"fmt"
	"os"
	"testing"
)

func TestPolicyModel(t *testing.T) {
	path := os.Getenv("MODEL_VECTORS")
	if path == "" {
		t.Skip("MODEL_VECTORS is not set")
	}
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	n := 0
	for sc := bufio.NewScanner(f); sc.Scan(); {
		var km, highway, recalls, want int
		if _, err := fmt.Sscanf(sc.Text(), "%d %d %d %d", &km, &highway, &recalls, &want); err != nil {
			continue
		}
		n++
		if got := Score(Inputs{OdometerKm: km, HighwayPermille: highway, OpenRecalls: recalls}); got != want {
			t.Errorf("MISMATCH %d km, highway %d, %d recalls: the model says %d, the code says %d", km, highway, recalls, want, got)
		}
	}
	if n == 0 {
		t.Fatal("MISMATCH no cases were read from the model")
	}
	fmt.Printf("CASES %d\n", n)
}
