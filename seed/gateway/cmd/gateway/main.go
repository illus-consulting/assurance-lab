// The gateway serves the web app and the GraphQL API. It is the only service a driver signs in to.
// It reads accounts and trip facts, and calls the prediction and sharing services. It cannot read raw GPS points.
package main

import (
	"bytes"
	"embed"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"

	gateway "lab.example/gateway"
	"lab.example/gateway/internal/gql"
	"lab.example/gateway/internal/session"
)

//go:embed web/index.html
var web embed.FS

type account struct {
	AccountID   string `json:"account_id"`
	Email       string `json:"email"`
	DisplayName string `json:"display_name"`
	VehicleID   string `json:"vehicle_id"`
}

var (
	secret        = os.Getenv("SESSION_SECRET")
	internalToken = os.Getenv("INTERNAL_TOKEN")
	accountsDir   = os.Getenv("ACCOUNTS_DIR")
	factsDir      = os.Getenv("FACTS_DIR")
	predictionURL = os.Getenv("PREDICTION_URL")
	sharingURL    = os.Getenv("SHARING_URL")
	ingestURL     = os.Getenv("INGEST_PUBLIC_URL")
	schema        = gql.Schema(gateway.Schema)
)

func accounts() []account {
	var out []account
	if data, err := os.ReadFile(filepath.Join(accountsDir, "accounts.json")); err == nil {
		_ = json.Unmarshal(data, &out)
	}
	return out
}

func logEvent(event, accountID string) {
	println(`{"account_id":"` + accountID + `","event":"` + event + `"}`)
}

func internal(method, target string, body interface{}, out interface{}) error {
	var rd io.Reader
	if body != nil {
		data, _ := json.Marshal(body)
		rd = bytes.NewReader(data)
	}
	req, err := http.NewRequest(method, target, rd)
	if err != nil {
		return err
	}
	req.Header.Set("X-Internal-Token", internalToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("status %d", resp.StatusCode)
	}
	return json.NewDecoder(resp.Body).Decode(out)
}

// risk asks the prediction service for a vehicle's scores. It answers only for the vehicle's own driver.
func risk(me account, vehicleID string) ([]map[string]interface{}, error) {
	if vehicleID != me.VehicleID {
		return nil, fmt.Errorf("that vehicle belongs to another driver")
	}
	var rows []map[string]interface{}
	if err := internal("GET", predictionURL+"/risk?vehicle_id="+url.QueryEscape(vehicleID), nil, &rows); err != nil {
		return nil, fmt.Errorf("the prediction service did not answer")
	}
	return rows, nil
}

// resolve returns the value of one top-level field, keyed by the names in schema.graphql.
func resolve(kind string, f gql.Field, me account) (interface{}, error) {
	switch kind + "." + f.Name {
	case "query.me":
		return map[string]interface{}{"id": me.AccountID, "email": me.Email, "displayName": me.DisplayName}, nil
	case "query.trips":
		var facts []map[string]interface{}
		if data, err := os.ReadFile(filepath.Join(factsDir, "trip_facts.json")); err == nil {
			_ = json.Unmarshal(data, &facts)
		}
		out := []interface{}{}
		for _, t := range facts {
			if t["driver_id"] == me.AccountID {
				out = append(out, map[string]interface{}{"id": t["trip_id"], "distanceKm": t["distance_km"], "durationMin": t["duration_min"],
					"roadType": t["road_type"], "business": t["business"]})
			}
		}
		return out, nil
	case "query.risk":
		rows, err := risk(me, f.Args["vehicleId"])
		if err != nil {
			return nil, err
		}
		out := []interface{}{}
		for _, r := range rows {
			out = append(out, map[string]interface{}{"component": r["component"], "risk": r["risk"]})
		}
		return out, nil
	case "mutation.createShareLink":
		if f.Args["vehicleId"] != me.VehicleID {
			return nil, fmt.Errorf("that vehicle belongs to another driver")
		}
		var link map[string]interface{}
		if err := internal("POST", sharingURL+"/links", map[string]string{"vehicle_id": f.Args["vehicleId"], "driver_id": me.AccountID}, &link); err != nil {
			return nil, fmt.Errorf("the sharing service did not answer")
		}
		logEvent("share-link-created", me.AccountID)
		return map[string]interface{}{"id": link["link_id"], "expiresAt": link["expires_at"], "url": link["url"]}, nil
	}
	return nil, fmt.Errorf("the gateway has no data for %s", f.Name)
}

// project keeps only the selected fields, and only fields the schema declares for the type.
func project(typeName string, sel []gql.Field, value interface{}) (interface{}, error) {
	if list, ok := value.([]interface{}); ok {
		out := []interface{}{}
		for _, item := range list {
			v, err := project(typeName, sel, item)
			if err != nil {
				return nil, err
			}
			out = append(out, v)
		}
		return out, nil
	}
	obj, ok := value.(map[string]interface{})
	if !ok {
		return value, nil
	}
	if len(sel) == 0 {
		return nil, fmt.Errorf("choose which fields of %s to return", typeName)
	}
	out := map[string]interface{}{}
	for _, f := range sel {
		def, ok := schema[typeName][f.Name]
		if !ok {
			return nil, fmt.Errorf("%s has no field %s", typeName, f.Name)
		}
		v, err := project(def.Type, f.Sub, obj[f.Name])
		if err != nil {
			return nil, err
		}
		out[f.Name] = v
	}
	return out, nil
}

func signedIn(r *http.Request) (account, bool) {
	c, err := r.Cookie("session")
	if err != nil {
		return account{}, false
	}
	id, ok := session.Driver(secret, c.Value)
	for _, a := range accounts() {
		if ok && a.AccountID == id {
			return a, true
		}
	}
	return account{}, false
}

func writeJSON(w http.ResponseWriter, status int, v interface{}) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func main() {
	http.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) { fmt.Fprint(w, "ok") })
	http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		page, _ := web.ReadFile("web/index.html")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self' "+ingestURL)
		_, _ = w.Write(page)
	})
	// The lab has two demo drivers and no passwords. A real gateway would authenticate the driver here.
	http.HandleFunc("/login", func(w http.ResponseWriter, r *http.Request) {
		var in struct {
			AccountID string `json:"account_id"`
		}
		if r.Method != http.MethodPost || !strings.HasPrefix(r.Header.Get("Content-Type"), "application/json") || json.NewDecoder(r.Body).Decode(&in) != nil {
			http.Error(w, "send the account id as JSON with POST", http.StatusBadRequest)
			return
		}
		for _, a := range accounts() {
			if a.AccountID == in.AccountID {
				http.SetCookie(w, &http.Cookie{Name: "session", Value: session.Issue(secret, a.AccountID), Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
				logEvent("signed-in", a.AccountID)
				w.WriteHeader(http.StatusNoContent)
				return
			}
		}
		http.Error(w, "no such demo driver", http.StatusUnauthorized)
	})
	http.HandleFunc("/logout", func(w http.ResponseWriter, r *http.Request) {
		http.SetCookie(w, &http.Cookie{Name: "session", Value: "", Path: "/", MaxAge: -1, HttpOnly: true, SameSite: http.SameSiteStrictMode})
		w.WriteHeader(http.StatusNoContent)
	})
	// The page needs the driver's token to send GPS points straight to the ingest API.
	http.HandleFunc("/session", func(w http.ResponseWriter, r *http.Request) {
		me, ok := signedIn(r)
		if !ok {
			writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "not signed in"})
			return
		}
		writeJSON(w, http.StatusOK, map[string]string{"driver_id": me.AccountID, "vehicle_id": me.VehicleID,
			"ingest_url": ingestURL, "ingest_token": session.Issue(secret, me.AccountID)})
	})
	http.HandleFunc("/graphql", func(w http.ResponseWriter, r *http.Request) {
		me, ok := signedIn(r)
		if !ok {
			writeJSON(w, http.StatusUnauthorized, map[string]interface{}{"errors": []map[string]string{{"message": "not signed in"}}})
			return
		}
		var in struct {
			Query string `json:"query"`
		}
		if r.Method != http.MethodPost || !strings.HasPrefix(r.Header.Get("Content-Type"), "application/json") || json.NewDecoder(io.LimitReader(r.Body, 1<<16)).Decode(&in) != nil {
			writeJSON(w, http.StatusBadRequest, map[string]interface{}{"errors": []map[string]string{{"message": "send {\"query\": ...} as JSON with POST"}}})
			return
		}
		kind, fields, err := gql.Parse(in.Query)
		data := map[string]interface{}{}
		root := map[string]string{"query": "Query", "mutation": "Mutation"}[kind]
		for _, f := range fields {
			if err != nil {
				break
			}
			def, known := schema[root][f.Name]
			if !known {
				err = fmt.Errorf("%s has no field %s", root, f.Name)
				break
			}
			var v interface{}
			if v, err = resolve(kind, f, me); err == nil {
				data[f.Name], err = project(def.Type, f.Sub, v)
			}
		}
		if err != nil {
			writeJSON(w, http.StatusOK, map[string]interface{}{"errors": []map[string]string{{"message": err.Error()}}})
			return
		}
		writeJSON(w, http.StatusOK, map[string]interface{}{"data": data})
	})
	addr := ":8080"
	if v := os.Getenv("LISTEN"); v != "" {
		addr = v
	}
	if err := http.ListenAndServe(addr, nil); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
