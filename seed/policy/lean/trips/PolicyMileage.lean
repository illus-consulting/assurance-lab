import Mileage

/-!
Policy-owned statement for the trips repo.
It fixes what must be true and closes it with the proof the service supplies.
-/

/-- P3. Business metres plus personal metres equals total metres, for any list of trips. -/
theorem P3_split_total : ∀ ts : List Mileage.Trip,
    Mileage.businessMetres ts + Mileage.personalMetres ts = Mileage.total ts :=
  Mileage.split_total
