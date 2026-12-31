package access

import "testing"

func TestOwnerReadsEverything(t *testing.T) {
	for _, f := range []Field{ServiceHistory, Odometer, TripSummary, PreciseLocation} {
		if !CanRead(Owner, f) {
			t.Fatalf("owner cannot read field %d", f)
		}
	}
}

func TestMechanicAndPreciseLocation(t *testing.T) {
	if CanRead(Mechanic, PreciseLocation) {
		t.Fatal("mechanic access to precise location is not what this version intends")
	}
}

func TestMechanicReadsServiceHistory(t *testing.T) {
	if !CanRead(Mechanic, ServiceHistory) {
		t.Fatal("mechanic cannot read service history")
	}
}
