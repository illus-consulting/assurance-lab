namespace Sharing

inductive Viewer where
  | owner | mechanic
  deriving DecidableEq, Repr

inductive Field where
  | serviceHistory | odometer | tripSummary | preciseLocation
  deriving DecidableEq, Repr

/-- Mirrors `CanRead` in access/access.go. Change both together. -/
def canRead : Viewer → Field → Bool
  | .owner, _ => true
  | .mechanic, .serviceHistory => true
  | .mechanic, .odometer => true
  | .mechanic, .tripSummary => false
  | .mechanic, .preciseLocation => false

theorem mechanic_never_precise : canRead .mechanic .preciseLocation = false := by decide

theorem owner_reads_all : ∀ f : Field, canRead .owner f = true := by
  intro f
  cases f <;> rfl

end Sharing
