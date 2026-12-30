# Contributing

## Setup

Docker is the only requirement: `make build-image`, then `make check test`.

## Rules

- Code, comments, commit messages and documentation are in English.
- The library (`core/`) is pure Blood: no C and no new dependencies without a strong reason.
- `view/shim.c` only moves data to the GPU and reports input; decisions belong in Blood.
- Every operation has a test with a known answer (`core/src/*_tests.blood`).
- An operation that Open3D also has should behave like it, and belongs in the benchmarks, which
  compare results as well as time (`bench/`).
- Performance claims in the documentation come from `make bench`, including the ones where redfacet
  loses.

## Before a pull request

```sh
make check test
make api        # if a public function changed
```
