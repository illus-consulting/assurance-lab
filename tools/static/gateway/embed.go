// Package gateway carries the GraphQL schema into the running service,
// so the service can only answer with fields the schema declares.
package gateway

import _ "embed"

//go:embed schema.graphql
var Schema string
