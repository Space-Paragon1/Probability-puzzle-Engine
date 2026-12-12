# Playground

The playground is the same web UI as `ppe serve`, but the solver runs **in your
browser**: [Pyodide](https://pyodide.org) loads Python compiled to WebAssembly, and the
`probability-puzzle-engine` wheel is installed into it. Nothing is sent to a server.

[Open the playground](playground/){ .md-button .md-button--primary }

The first visit downloads about 15 MB (cached afterwards). Large exact solves run on the
page's main thread, so the page pauses while they work. Monte Carlo runs are capped at
10 seconds.

Share links work the same way as in the server UI: the puzzle is encoded in the `?p=`
query parameter.

## Building it yourself

```console
python scripts/build_playground.py --out site/playground
python -m http.server -d site/playground
```

`--pyodide-url` points the page at another copy of the Pyodide distribution, for
example a self-hosted one.
