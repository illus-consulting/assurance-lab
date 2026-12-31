// Package mileage splits a driver's distance into business and personal use.
package mileage

// Trip is one finished trip. Distance is in whole metres.
type Trip struct {
	Metres   int
	Business bool
}

// Split returns business, personal and total metres.
// lean/Mileage.lean models this function. Change both together.
func Split(trips []Trip) (business, personal, total int) {
	for _, t := range trips {
		total += t.Metres
		if t.Business {
			business += t.Metres
		} else {
			personal += t.Metres
		}
	}
	return business, personal, total
}
