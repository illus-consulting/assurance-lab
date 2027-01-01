// Package gql parses the small part of GraphQL the lab's gateway serves:
// one operation, nested field selections, and arguments with string, number or boolean values.
// It also reads the object types and @sensitivity labels out of schema.graphql.
package gql

import (
	"fmt"
	"regexp"
	"strings"
)

// Field is one selected field.
type Field struct {
	Name string
	Args map[string]string
	Sub  []Field
}

type parser struct {
	toks []string
	pos  int
}

var tokenRe = regexp.MustCompile(`"(?:[^"\\]|\\.)*"|[A-Za-z_][A-Za-z0-9_]*|-?[0-9]+(?:\.[0-9]+)?|[{}():,!$=\[\]@]`)

func (p *parser) peek() string {
	if p.pos < len(p.toks) {
		return p.toks[p.pos]
	}
	return ""
}

func (p *parser) next() string {
	t := p.peek()
	p.pos++
	return t
}

// Parse returns the operation kind ("query" or "mutation") and its selections.
func Parse(src string) (string, []Field, error) {
	p := &parser{toks: tokenRe.FindAllString(src, -1)}
	kind := "query"
	if t := p.peek(); t == "query" || t == "mutation" {
		kind = p.next()
		for p.peek() != "{" && p.peek() != "" {
			p.next()
		}
	}
	fields, err := p.selection()
	if err == nil && p.peek() != "" {
		err = fmt.Errorf("unexpected %q after the operation", p.peek())
	}
	return kind, fields, err
}

func (p *parser) selection() ([]Field, error) {
	if p.next() != "{" {
		return nil, fmt.Errorf("expected {")
	}
	var out []Field
	for p.peek() != "}" {
		name := p.next()
		if name == "" || !regexp.MustCompile(`^[A-Za-z_]`).MatchString(name) {
			return nil, fmt.Errorf("expected a field name, found %q", name)
		}
		f := Field{Name: name, Args: map[string]string{}}
		if p.peek() == "(" {
			p.next()
			for p.peek() != ")" {
				key := p.next()
				if p.next() != ":" {
					return nil, fmt.Errorf("expected : after argument %s", key)
				}
				val := p.next()
				if val == "" || val == ")" {
					return nil, fmt.Errorf("argument %s has no value", key)
				}
				if strings.HasPrefix(val, `"`) {
					val = strings.NewReplacer(`\"`, `"`, `\\`, `\`).Replace(val[1 : len(val)-1])
				}
				f.Args[key] = val
				if p.peek() == "," {
					p.next()
				}
			}
			p.next()
		}
		if p.peek() == "{" {
			sub, err := p.selection()
			if err != nil {
				return nil, err
			}
			f.Sub = sub
		}
		out = append(out, f)
		if p.peek() == "," {
			p.next()
		}
	}
	p.next()
	return out, nil
}

// FieldDef is one field of an object type in the schema.
type FieldDef struct {
	Type        string
	List        bool
	Sensitivity string
}

var (
	typeRe  = regexp.MustCompile(`(?s)type\s+(\w+)\s*\{(.*?)\}`)
	fieldRe = regexp.MustCompile(`(?m)^\s*(\w+)\s*(?:\([^)]*\))?\s*:\s*(\[?)\s*(\w+)[!\]]*\s*(?:@sensitivity\(\s*class:\s*(\w+)\s*\))?`)
)

// Schema reads the object types of a schema document.
func Schema(sdl string) map[string]map[string]FieldDef {
	out := map[string]map[string]FieldDef{}
	for _, t := range typeRe.FindAllStringSubmatch(sdl, -1) {
		fields := map[string]FieldDef{}
		for _, f := range fieldRe.FindAllStringSubmatch(t[2], -1) {
			fields[f[1]] = FieldDef{Type: f[3], List: f[2] == "[", Sensitivity: strings.ToLower(f[4])}
		}
		out[t[1]] = fields
	}
	return out
}
