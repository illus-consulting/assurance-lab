package access

// Policy-owned. The gate copies this file in and gives it what lean/Sharing.lean says
// for every viewer and field. The Go function must agree on each one.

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
	viewers := []string{"owner", "mechanic"}
	fields := []string{"service history", "odometer", "trip summary", "precise location"}
	n := 0
	for sc := bufio.NewScanner(f); sc.Scan(); {
		var v, fl int
		var want bool
		if _, err := fmt.Sscanf(sc.Text(), "%d %d %t", &v, &fl, &want); err != nil {
			continue
		}
		n++
		if got := CanRead(Viewer(v), Field(fl)); got != want {
			t.Errorf("MISMATCH %s reading %s: the model says %t, the code says %t", viewers[v], fields[fl], want, got)
		}
	}
	if n == 0 {
		t.Fatal("MISMATCH no cases were read from the model")
	}
	fmt.Printf("CASES %d\n", n)
}
