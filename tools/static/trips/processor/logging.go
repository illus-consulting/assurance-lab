package processor

// LogFields lists what the processor writes to its log. flows.json records the same list.
var LogFields = []string{"point_id", "trip_id", "event"}

// Log writes one log line. It can only carry the fields named in LogFields.
func Log(event, pointID, tripID string) {
	line := "{"
	for i, f := range LogFields {
		v := map[string]string{"point_id": pointID, "trip_id": tripID, "event": event}[f]
		if i > 0 {
			line += ","
		}
		line += "\"" + f + "\":\"" + v + "\""
	}
	println(line + "}")
}
