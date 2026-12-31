// Package deletion removes a driver's raw points on request.
package deletion

// Store holds raw points for one driver.
// tla/Deletion.tla models Put, RequestDelete and Sweep. Change both together.
type Store struct {
	raw       map[string]bool
	requested bool
}

// New returns an empty Store.
func New() *Store {
	return &Store{raw: map[string]bool{}}
}

// Put stores a raw point.
func (s *Store) Put(id string) {
	if s.requested {
		return // a point still in flight when deletion was requested is dropped
	}
	s.raw[id] = true
}

// RequestDelete records that the driver asked for deletion.
func (s *Store) RequestDelete() {
	s.requested = true
}

// Sweep runs once after a request and removes everything stored.
func (s *Store) Sweep() {
	if s.requested {
		s.raw = map[string]bool{}
	}
}

// Len returns how many raw points are stored.
func (s *Store) Len() int {
	return len(s.raw)
}
