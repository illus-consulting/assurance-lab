import Sharing
open Sharing

-- Policy-owned. Prints what the model says for every viewer and field.
-- The gate runs the Go function on the same inputs and compares.
#eval show IO Unit from do
  for (v, vi) in [(Viewer.owner, 0), (Viewer.mechanic, 1)] do
    for (f, fi) in [(Field.serviceHistory, 0), (Field.odometer, 1), (Field.tripSummary, 2), (Field.preciseLocation, 3)] do
      IO.println s!"{vi} {fi} {canRead v f}"
