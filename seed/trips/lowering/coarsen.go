// Package lowering holds the approved ways to lower a column's sensitivity class.
package lowering

import "fmt"

// CellSize is the grid size in units of 0.00001 degrees. 1000 is about one kilometre.
const CellSize = 1000

// Coarsen snaps a coordinate, in units of 0.00001 degrees, to the start of its cell.
func Coarsen(x int) int {
	q := x / CellSize
	if x%CellSize != 0 && x < 0 {
		q--
	}
	return q * CellSize
}

// Cell names the grid cell that holds a point. Every point in the cell gets the same name.
func Cell(lat, lon int) string {
	return fmt.Sprintf("c-%d-%d", Coarsen(lat)/CellSize, Coarsen(lon)/CellSize)
}
