package main

import (
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

func main() {
	root := os.Args[1]
	type fc struct {
		p string
		n int
	}
	var all []fc
	filepath.Walk(root, func(p string, i os.FileInfo, err error) error {
		if err != nil || i.IsDir() || !strings.HasSuffix(p, ".go") || strings.HasSuffix(p, "_test.go") {
			return nil
		}
		f, err := parser.ParseFile(token.NewFileSet(), p, nil, 0)
		if err != nil {
			fmt.Println("ERR", p, err)
			return nil
		}
		n := 0
		for _, d := range f.Decls {
			if _, ok := d.(*ast.FuncDecl); ok {
				n++
			}
		}
		rel, _ := filepath.Rel(root, p)
		all = append(all, fc{rel, n})
		return nil
	})
	sort.Slice(all, func(i, j int) bool { return all[i].n > all[j].n })
	fmt.Println("M1 top 8:")
	for _, x := range all[:8] {
		fmt.Println("  ", x.n, x.p)
	}
	for _, c := range []struct {
		def string
		min int
	}{{"guard.go", 1}, {"runs.go", 2}} {
		dir := filepath.Join(root, "subagent")
		fs := token.NewFileSet()
		df, _ := parser.ParseFile(fs, filepath.Join(dir, c.def), nil, 0)
		defs := map[string]bool{}
		for _, d := range df.Decls {
			if fd, ok := d.(*ast.FuncDecl); ok && fd.Recv == nil {
				defs[fd.Name.Name] = true
			}
		}
		fmt.Println(c.def, "package-level funcs:", len(defs), "min", c.min)
		ents, _ := os.ReadDir(dir)
		for _, e := range ents {
			n := e.Name()
			if !strings.HasSuffix(n, ".go") || strings.HasSuffix(n, "_test.go") {
				continue
			}
			f, _ := parser.ParseFile(token.NewFileSet(), filepath.Join(dir, n), nil, 0)
			called := map[string]bool{}
			refd := map[string]bool{}
			ast.Inspect(f, func(x ast.Node) bool {
				switch v := x.(type) {
				case *ast.CallExpr:
					if id, ok := v.Fun.(*ast.Ident); ok && defs[id.Name] {
						called[id.Name] = true
					}
				case *ast.Ident:
					if defs[v.Name] {
						refd[v.Name] = true
					}
				}
				return true
			})
			var k, rk []string
			for s := range called {
				k = append(k, s)
			}
			for s := range refd {
				if !called[s] {
					rk = append(rk, s)
				}
			}
			sort.Strings(k)
			sort.Strings(rk)
			mark := " "
			if len(k) >= c.min {
				mark = "*"
			}
			if len(k) > 0 || len(rk) > 0 {
				fmt.Println("  ", mark, n, len(k), k, "ident-only(not call; may be decl/shadow):", rk)
			}
		}
	}
}
