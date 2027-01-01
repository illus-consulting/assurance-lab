// Package session checks the driver session token the gateway issues.
// A token is the driver id, a dot, and an HMAC-SHA256 of the driver id under a shared secret.
package session

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"strings"
)

// Driver returns the driver id a valid token belongs to.
func Driver(secret, token string) (string, bool) {
	i := strings.LastIndex(token, ".")
	if i < 1 || secret == "" {
		return "", false
	}
	driver, sig := token[:i], token[i+1:]
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(driver))
	if !hmac.Equal([]byte(hex.EncodeToString(mac.Sum(nil))), []byte(sig)) {
		return "", false
	}
	return driver, true
}

// Issue makes the token for a driver.
func Issue(secret, driver string) string {
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(driver))
	return driver + "." + hex.EncodeToString(mac.Sum(nil))
}
