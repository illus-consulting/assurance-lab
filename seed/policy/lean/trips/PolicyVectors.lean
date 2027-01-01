import Mileage
open Mileage

-- Policy-owned. Prints what the model says for a fixed set of trip lists.
-- The gate runs the Go function on the same inputs and compares.
def cases : List (List Trip) := [
  [], [⟨12000, true⟩], [⟨3500, false⟩], [⟨12000, true⟩, ⟨3500, false⟩, ⟨800, true⟩],
  [⟨1, false⟩, ⟨2, false⟩, ⟨3, false⟩], [⟨0, true⟩, ⟨999999, true⟩, ⟨1, false⟩]]

#eval show IO Unit from do
  for ts in cases do
    let enc := if ts.isEmpty then "-" else String.intercalate "," (ts.map fun t => s!"{t.metres}:{if t.business then "b" else "p"}")
    IO.println s!"{enc} {businessMetres ts} {personalMetres ts} {total ts}"
