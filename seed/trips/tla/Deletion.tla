---- MODULE Deletion ----
\* Models deletion/deletion.go. A driver asks for their raw points to be deleted
\* while some points are still being processed.
CONSTANTS Points
VARIABLES queue, inflight, raw, requested, swept
vars == <<queue, inflight, raw, requested, swept>>

Init == /\ queue = Points /\ inflight = {} /\ raw = {}
        /\ requested = FALSE /\ swept = FALSE

Take(p) == /\ p \in queue /\ ~requested
           /\ queue' = queue \ {p}
           /\ inflight' = inflight \cup {p}
           /\ UNCHANGED <<raw, requested, swept>>

\* Put: a point still in flight when deletion was requested is dropped.
Store(p) == /\ p \in inflight
            /\ inflight' = inflight \ {p}
            /\ raw' = IF requested THEN raw ELSE raw \cup {p}
            /\ UNCHANGED <<queue, requested, swept>>

Request == /\ ~requested
           /\ requested' = TRUE
           /\ UNCHANGED <<queue, inflight, raw, swept>>

\* Sweep runs once and clears what is stored and what is queued.
Sweep == /\ requested /\ ~swept
         /\ swept' = TRUE
         /\ raw' = {}
         /\ queue' = {}
         /\ UNCHANGED <<inflight, requested>>

Next == Request \/ Sweep \/ \E p \in Points : Take(p) \/ Store(p)
Fairness == WF_vars(Sweep) /\ \A p \in Points : WF_vars(Store(p))
Spec == Init /\ [][Next]_vars /\ Fairness
====
