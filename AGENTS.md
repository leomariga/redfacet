# Notes for coding agents

See [CONTRIBUTING.md](CONTRIBUTING.md) for the rules and [README.md](README.md) for what this is.

- Run everything through `make` (or `docker compose run --rm dev ...`); Blood is pinned in the image.
- Blood is young: check the guide of the pinned version (`blood guide`) rather than assuming syntax.
- A new public function needs a `///` comment, a test and `make api`.
- Look at the pictures after `make media`; tests do not see a camera pointing the wrong way.
