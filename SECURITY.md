# Security policy

## Supported versions

Security fixes go into the latest release.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/Space-Paragon1/Probability-puzzle-Engine/security/advisories/new)
instead. Include the affected version, how to reproduce the problem, and its impact.
You should get a reply within a week.

## Scope

Of particular interest:

- script injection in the web UI or playground (share links, puzzle text, results);
- requests that make the server use unbounded memory or CPU despite the body-size
  limit, the state limit and the request timeout.

The server is meant to run behind a reverse proxy if exposed to the internet; it has no
authentication and no rate limiting of its own.
