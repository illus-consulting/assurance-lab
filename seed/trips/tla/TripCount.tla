---- MODULE TripCount ----
\* Models processor/processor.go. A queue may deliver a GPS point more than once,
\* and the processor may crash after counting a point but before acknowledging it.
EXTENDS Naturals
CONSTANTS Points, MaxDeliveries
VARIABLES state, counted, seen, deliveries
vars == <<state, counted, seen, deliveries>>

Init == /\ state = [p \in Points |-> "queued"]
        /\ counted = [p \in Points |-> 0]
        /\ seen = {}
        /\ deliveries = [p \in Points |-> 0]

Deliver(p) == /\ state[p] = "queued" /\ deliveries[p] < MaxDeliveries
              /\ state' = [state EXCEPT ![p] = "inflight"]
              /\ deliveries' = [deliveries EXCEPT ![p] = @ + 1]
              /\ UNCHANGED <<counted, seen>>

\* Handle, first time: count the point and remember it.
Count(p) == /\ state[p] = "inflight" /\ p \notin seen
            /\ state' = [state EXCEPT ![p] = "counted"]
            /\ counted' = [counted EXCEPT ![p] = @ + 1]
            /\ seen' = seen \cup {p}
            /\ UNCHANGED deliveries

\* Handle, repeat delivery: ignore it.
Skip(p) == /\ state[p] = "inflight" /\ p \in seen
           /\ state' = [state EXCEPT ![p] = "acked"]
           /\ UNCHANGED <<counted, seen, deliveries>>

Ack(p) == /\ state[p] = "counted"
          /\ state' = [state EXCEPT ![p] = "acked"]
          /\ UNCHANGED <<counted, seen, deliveries>> \* ack

CrashBeforeAck(p) == /\ state[p] = "counted"
                     /\ state' = [state EXCEPT ![p] = "queued"]
                     /\ UNCHANGED <<counted, seen, deliveries>>

Next == \E p \in Points : Deliver(p) \/ Count(p) \/ Skip(p) \/ Ack(p) \/ CrashBeforeAck(p)
Spec == Init /\ [][Next]_vars
====
