package mileage

// Policy-owned. The gate copies this file in and gives it what lean/Mileage.lean says
// for a fixed set of trip lists. The Go function must agree on each one.

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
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
		parts := strings.Fields(sc.Text())
		if len(parts) != 4 {
			continue
		}
		var trips []Trip
		if parts[0] != "-" {
			for _, item := range strings.Split(parts[0], ",") {
				kv := strings.Split(item, ":")
				m, _ := strconv.Atoi(kv[0])
				trips = append(trips, Trip{Metres: m, Business: kv[1] == "b"})
			}
		}
		wb, _ := strconv.Atoi(parts[1])
		wp, _ := strconv.Atoi(parts[2])
		wt, _ := strconv.Atoi(parts[3])
		n++
		if b, p, total := Split(trips); b != wb || p != wp || total != wt {
			t.Errorf("MISMATCH trips %s: the model says %d business, %d personal, %d total; the code says %d, %d, %d", parts[0], wb, wp, wt, b, p, total)
		}
	}
	if n == 0 {
		t.Fatal("MISMATCH no cases were read from the model")
	}
	fmt.Printf("CASES %d\n", n)
}
