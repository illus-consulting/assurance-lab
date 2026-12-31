---- MODULE TripCountCheck ----
\* Policy-owned. Judges the TripCount spec in the trips repo.
EXTENDS TripCount

\* P1. Each GPS point counts toward mileage at most once.
CountedOnce == \A p \in Points : counted[p] <= 1
====
