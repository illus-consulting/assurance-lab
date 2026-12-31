import Sharing
open Sharing

/-!
Policy-owned statements for the sharing repo.
Each theorem fixes a statement and closes it with the proof the service supplies.
If the service proves something else, this file does not compile.
-/

/-- P2. A mechanic share never reads precise location. -/
theorem P2_mechanic_never_precise : canRead Viewer.mechanic Field.preciseLocation = false :=
  Sharing.mechanic_never_precise

/-- P2. The owner can read every field. -/
theorem P2_owner_reads_all : ∀ f : Field, canRead Viewer.owner f = true :=
  Sharing.owner_reads_all
