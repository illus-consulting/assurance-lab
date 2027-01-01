// The recall fetcher is a scheduled job. It copies public recall data into the vehicles store and exits.
// In the lab the public source is a file in this repo.
package main

import (
	"fmt"
	"os"
	"path/filepath"
)

func main() {
	data, err := os.ReadFile(os.Getenv("RECALL_SOURCE"))
	if err == nil {
		err = os.WriteFile(filepath.Join(os.Getenv("VEHICLES_DIR"), "recalls.json"), data, 0o644)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	println(`{"event":"recalls-fetched","vehicle_id":""}`)
}
