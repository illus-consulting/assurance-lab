package gql

import "testing"

func TestParse(t *testing.T) {
	kind, fields, err := Parse(`mutation { createShareLink(vehicleId: "v-001") { url expiresAt } }`)
	if err != nil || kind != "mutation" || len(fields) != 1 || fields[0].Args["vehicleId"] != "v-001" || len(fields[0].Sub) != 2 {
		t.Fatalf("parsed %v %v %v", kind, fields, err)
	}
	if _, _, err := Parse(`{ me { trips { distanceKm } }`); err == nil {
		t.Fatal("an unclosed query parsed")
	}
}

func TestSchema(t *testing.T) {
	s := Schema("type Trip {\n  id: ID! @sensitivity(class: LOW)\n  cells(first: Int): [String!]! @sensitivity(class: MODERATE)\n}\n")
	if s["Trip"]["id"].Sensitivity != "low" || !s["Trip"]["cells"].List || s["Trip"]["cells"].Sensitivity != "moderate" {
		t.Fatalf("schema read as %v", s)
	}
}
