namespace Risk

/-- Mirrors `Score` in risk/risk.go. Risk is in thousandths. Change both together. -/
def wear (km : Nat) : Nat := min 1000 (km / 300)

def city (highway : Nat) : Nat := (1000 - min 1000 highway) / 10

def score (km highway recalls : Nat) : Nat :=
  min 1000 (wear km * (800 + city highway) / 1000 + 100 * recalls)

theorem score_le (km highway recalls : Nat) : score km highway recalls ≤ 1000 :=
  Nat.min_le_left _ _

theorem wear_mono {a b : Nat} (h : a ≤ b) : wear a ≤ wear b := by
  unfold wear
  have := Nat.div_le_div_right (c := 300) h
  omega

theorem score_mono (highway recalls : Nat) {a b : Nat} (h : a ≤ b) :
    score a highway recalls ≤ score b highway recalls := by
  unfold score
  have h1 := Nat.mul_le_mul_right (800 + city highway) (wear_mono h)
  have h2 := Nat.div_le_div_right (c := 1000) h1
  omega

end Risk
