import Risk

-- Policy-owned. Prints what the model says across a grid of inputs.
-- The gate runs the Go function on the same inputs and compares.
#eval show IO Unit from do
  for km in [0, 150, 299, 300, 45000, 150000, 299999, 300000, 400000, 900000] do
    for h in [0, 400, 1000, 7000] do
      for r in [0, 1, 3, 50] do
        IO.println s!"{km} {h} {r} {Risk.score km h r}"
