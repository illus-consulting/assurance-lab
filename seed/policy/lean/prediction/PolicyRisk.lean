import Risk

/-!
Policy-owned statements for the prediction repo.
Risk is in thousandths, so 1000 means certain failure.
-/

/-- P4. Failure risk never exceeds 1000 thousandths. (It is a natural number, so it is never below 0.) -/
theorem P4_bounded : ∀ km highway recalls : Nat, Risk.score km highway recalls ≤ 1000 :=
  Risk.score_le

/-- P4. Failure risk never falls as mileage rises, whatever the other inputs are. -/
theorem P4_never_falls : ∀ (highway recalls a b : Nat), a ≤ b →
    Risk.score a highway recalls ≤ Risk.score b highway recalls :=
  fun highway recalls _ _ h => Risk.score_mono highway recalls h
