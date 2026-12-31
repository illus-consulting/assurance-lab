// Package access decides which fields a viewer may read.
package access

// Viewer is who is asking.
type Viewer int

const (
	Owner Viewer = iota
	Mechanic
)

// Field is what they are asking for.
type Field int

const (
	ServiceHistory Field = iota
	Odometer
	TripSummary
	PreciseLocation
)

// CanRead mirrors canRead in lean/Sharing.lean. Change both together.
func CanRead(v Viewer, f Field) bool {
	if v == Owner {
		return true
	}
	switch f {
	case ServiceHistory:
		return true
	case Odometer:
		return true
	case TripSummary:
		return false
	case PreciseLocation:
		return false
	}
	return false
}
