package deletion

// Restore rebuilds a Store from stored state, for a function that starts fresh on every event.
func Restore(ids []string, requested bool) *Store {
	s := New()
	for _, id := range ids {
		s.raw[id] = true
	}
	s.requested = requested
	return s
}

// Has reports whether a raw point is stored.
func (s *Store) Has(id string) bool {
	return s.raw[id]
}
