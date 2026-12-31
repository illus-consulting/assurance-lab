---- MODULE DeletionCheck ----
\* Policy-owned. Judges the Deletion spec in the trips repo.
EXTENDS Deletion

Gone == queue = {} /\ inflight = {} /\ raw = {}

\* P5. After a deletion request, every raw point is eventually gone and stays gone.
EventuallyGone == requested ~> []Gone
====
