namespace Mileage

/-- One finished trip. Distance is in whole metres. -/
structure Trip where
  metres : Nat
  business : Bool

/-- Mirrors `Split` in mileage/mileage.go. Change both together. -/
def total : List Trip → Nat
  | [] => 0
  | t :: ts => t.metres + total ts

def businessMetres : List Trip → Nat
  | [] => 0
  | t :: ts => (if t.business then t.metres else 0) + businessMetres ts

def personalMetres : List Trip → Nat
  | [] => 0
  | t :: ts => (if t.business then 0 else t.metres) + personalMetres ts

theorem split_total (ts : List Trip) : businessMetres ts + personalMetres ts = total ts := by
  induction ts with
  | nil => rfl
  | cons t ts ih =>
    simp only [businessMetres, personalMetres, total]
    split <;> omega

end Mileage
